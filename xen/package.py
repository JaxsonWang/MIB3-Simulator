"""组装并校验双域 4.4.36 启动包、newc CPIO 完整性与内存 initramfs 叠加层"""

from contextlib import ExitStack
from dataclasses import dataclass
import gzip
from pathlib import Path
import stat
import struct
import zlib

from hmi.firmware import _select
from hmi.tffs import Tffs

from .ext4 import EXT4_MAGIC, extract_ext4_files
from .fdt import FDT_MAGIC
from .manifest import (
    SWUP_HEADER_SIZE,
    resolve_mmx3_component,
    resolve_ui_resource,
)
from .probe import PREINIT_SCRIPT, PROBE_SCRIPT


ARM64_IMAGE_MAGIC = b"ARM\x64"
TFFS_MAGIC = b"\xeb\x7e\x90TFFS"
# wahrheit 镜像末尾 16 字节尾标结构首字段为魔数 0xE5010003
VERITY_TRAILER_OFFSET = 16
VERITY_FOOTER_MAGIC = 0xE5010003
MAX_BOOT_FILE_BYTES = 64 * 1024 * 1024
MAX_INITRD_UNCOMPRESSED = 16 * 1024 * 1024
MAX_INITRD_TRAILER_BYTES = 1024
MAX_CPIO_ENTRIES = 4096

EXT4_HELPER_FILES = (
    ("bin", "mount.util-linux"),
    ("bin", "umount.util-linux"),
    ("lib", "ld-linux-aarch64.so.1"),
    ("lib", "libc.so.6"),
    ("lib", "libm.so.6"),
    ("lib", "libmount.so.1"),
    ("lib", "libblkid.so.1"),
    ("lib", "libuuid.so.1"),
    ("lib", "librt.so.1"),
    ("lib", "libpthread.so.0"),
)


@dataclass(frozen=True, slots=True)
class BootPackage:
    root: Path
    release: str
    slot: str
    xen: bytes
    dom0_kernel: bytes
    dom0_initrd: bytes
    domu_kernel: bytes
    domu_initrd: bytes
    domu_dtb: bytes
    ivi_root: Path
    ivi_lgpl: Path
    opt_ivi: Path
    hmi_ui_res: Path


def _read_boot_payload(path: Path) -> bytes:
    size = path.stat().st_size
    if size - SWUP_HEADER_SIZE > MAX_BOOT_FILE_BYTES:
        raise ValueError(f"启动载荷超出上限 {path.name}")
    return path.read_bytes()[SWUP_HEADER_SIZE:]


def _validate_arm64_image(data: bytes, label: str) -> bytes:
    if len(data) < 0x40 or data[0x38:0x3C] != ARM64_IMAGE_MAGIC:
        raise ValueError(f"{label} 不是有效的 ARM64 Image")
    return data


def _validate_newc_archive(cpio: bytes, label: str) -> None:
    """逐项核对 newc CPIO 归档头、对齐、文件名终止符与 TRAILER!!! 结尾"""
    pos = 0
    total = len(cpio)
    saw_trailer = False
    for _ in range(MAX_CPIO_ENTRIES):
        if pos + 110 > total:
            raise ValueError(f"{label} newc 归档在偏移 {pos} 处截断")
        hdr = cpio[pos : pos + 110]
        if hdr[:6] != b"070701":
            raise ValueError(f"{label} newc 归档魔数无效 (偏移 {pos})")
        try:
            filesize = int(hdr[54:62].decode("ascii"), 16)
            namesize = int(hdr[94:102].decode("ascii"), 16)
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError(f"{label} newc 头部十六进制字段无效") from exc
        if namesize == 0 or namesize > 4096 or pos + 110 + namesize > total:
            raise ValueError(f"{label} newc 文件名长度越界")
        name_raw = cpio[pos + 110 : pos + 110 + namesize]
        if not name_raw.endswith(b"\0"):
            raise ValueError(f"{label} newc 文件名缺少 NUL 终止符")
        name = name_raw[:-1]
        pos = (pos + 110 + namesize + 3) & ~3
        if pos + filesize > total:
            raise ValueError(f"{label} newc 文件内容越界")
        pos = (pos + filesize + 3) & ~3
        if name == b"TRAILER!!!":
            if filesize != 0:
                raise ValueError(f"{label} newc TRAILER!!! 长度不为 0")
            saw_trailer = True
            break
    if not saw_trailer:
        raise ValueError(f"{label} newc 归档缺少 TRAILER!!! 结束项或条目超限")
    if any(b != 0 for b in cpio[pos:]):
        raise ValueError(f"{label} newc TRAILER!!! 之后存在非零残留数据")


def _extract_valid_gzip_initrd(data: bytes, label: str) -> bytes:
    """有限上限解压 initrd，逐项验证 newc CPIO 并区分原厂签名尾与额外归档成员"""
    dec = zlib.decompressobj(31)
    try:
        cpio = dec.decompress(data, MAX_INITRD_UNCOMPRESSED + 1)
    except zlib.error as exc:
        raise ValueError(f"{label} gzip 解压失败") from exc
    if len(cpio) > MAX_INITRD_UNCOMPRESSED or not dec.eof:
        raise ValueError(f"{label} initrd 超出 16 MiB 上限或 gzip 流不完整")
    _validate_newc_archive(cpio, label)

    tail = dec.unused_data.lstrip(b"\0")
    if tail:
        if tail.startswith(b"\x1f\x8b") or tail.startswith(b"070701"):
            raise ValueError(f"{label} 包含未预期的额外压缩或 CPIO 成员")
        if len(tail) > MAX_INITRD_TRAILER_BYTES:
            raise ValueError(f"{label} gzip 尾部未知附加数据过长 ({len(tail)} B)")
    return data[: len(data) - len(dec.unused_data)]


def _check_disk_magic(path: Path, offset: int, kind: str) -> None:
    size = path.stat().st_size
    if size <= offset + 2048:
        raise ValueError(f"磁盘镜像尺寸异常 {path.name}")
    with path.open("rb") as fp:
        if kind == "tffs":
            fp.seek(offset)
            if fp.read(7) != TFFS_MAGIC:
                raise ValueError(f"未识别 TFFS 镜像头 {path.name}")
        elif kind == "ext4":
            fp.seek(offset + 1024 + 56)
            if struct.unpack("<H", fp.read(2))[0] != EXT4_MAGIC:
                raise ValueError(f"未识别 ext4 超级块 {path.name}")
        fp.seek(size - VERITY_TRAILER_OFFSET)
        if struct.unpack("<I", fp.read(4))[0] != VERITY_FOOTER_MAGIC:
            raise ValueError(f"缺少 wahrheit verity 尾标 {path.name}")


def _extract_busybox(ivi_root: Path) -> bytes:
    """复用 Tffs 公开遍历接口提取 /bin/busybox.nosuid，使用后立即释放映射"""
    with ExitStack() as stack:
        tffs = Tffs(ivi_root, stack)
        data: bytes | None = None
        for rel, item in tffs.walk(("bin",)):
            if rel == "busybox.nosuid":
                if not stat.S_ISREG(item.mode):
                    raise ValueError("ivi_root/bin/busybox.nosuid 不是常规文件")
                data = tffs.file(item).read()
                break
    if data is None:
        raise ValueError("ivi_root 缺少 /bin/busybox.nosuid")
    if not data.startswith(b"\x7fELF"):
        raise ValueError("ivi_root/bin/busybox.nosuid 不是 ELF 可执行文件")
    return data


def _build_newc(entries: tuple[tuple[str, int, bytes], ...]) -> bytes:
    buf = bytearray()
    for ino, (name, mode, data) in enumerate(entries, start=1001):
        name_bytes = name.encode("ascii") + b"\0"
        header = (
            f"070701{ino:08x}{mode:08x}{0:08x}{0:08x}{1:08x}{0:08x}"
            f"{len(data):08x}{0:08x}{0:08x}{0:08x}{0:08x}{len(name_bytes):08x}{0:08x}"
        ).encode("ascii")
        buf.extend(header)
        buf.extend(name_bytes)
        while len(buf) & 3:
            buf.append(0)
        buf.extend(data)
        while len(buf) & 3:
            buf.append(0)
    trailer = b"TRAILER!!!\0"
    header = (
        f"070701{0:08x}{0:08x}{0:08x}{0:08x}{1:08x}{0:08x}"
        f"{0:08x}{0:08x}{0:08x}{0:08x}{0:08x}{len(trailer):08x}{0:08x}"
    ).encode("ascii")
    buf.extend(header)
    buf.extend(trailer)
    while len(buf) & 3:
        buf.append(0)
    return bytes(buf)


def _build_domu_initrd(stock_gz: bytes, ivi_root: Path, ivi_lgpl: Path) -> bytes:
    busybox = _extract_busybox(ivi_root)
    ext4_files = extract_ext4_files(ivi_lgpl, SWUP_HEADER_SIZE, EXT4_HELPER_FILES)
    overlay = _build_newc((
        ("lab", 0o040755, b""),
        ("lab/busybox", 0o100755, busybox),
        ("lab/sh", 0o120777, b"busybox"),
        ("lab/mount", 0o100755, ext4_files[("bin", "mount.util-linux")]),
        ("lab/umount", 0o100755, ext4_files[("bin", "umount.util-linux")]),
        ("lab/preinit", 0o100755, PREINIT_SCRIPT.encode("utf-8")),
        ("lab/probe.sh", 0o100755, PROBE_SCRIPT.encode("utf-8")),
        ("lib", 0o040755, b""),
        ("lib/ld-linux-aarch64.so.1", 0o100755, ext4_files[("lib", "ld-linux-aarch64.so.1")]),
        ("gpl", 0o040755, b""),
        ("gpl/lib", 0o040755, b""),
        ("gpl/lib/libc.so.6", 0o100755, ext4_files[("lib", "libc.so.6")]),
        ("gpl/lib/libm.so.6", 0o100755, ext4_files[("lib", "libm.so.6")]),
        ("gpl/lib/libmount.so.1", 0o100755, ext4_files[("lib", "libmount.so.1")]),
        ("gpl/lib/libblkid.so.1", 0o100755, ext4_files[("lib", "libblkid.so.1")]),
        ("gpl/lib/libuuid.so.1", 0o100755, ext4_files[("lib", "libuuid.so.1")]),
        ("gpl/lib/librt.so.1", 0o100755, ext4_files[("lib", "librt.so.1")]),
        ("gpl/lib/libpthread.so.0", 0o100755, ext4_files[("lib", "libpthread.so.0")]),
    ))
    overlay_gz = gzip.compress(overlay, compresslevel=1)
    pad = (-len(stock_gz)) & 3
    return stock_gz + (b"\0" * pad) + overlay_gz


def load_package(root: Path, slot: str | None = None, verify_all_chunks: bool = False) -> BootPackage:
    """校验并加载 MIB3 4.4.36 双域启动所需的全部固件组件，全程只读不改原厂文件"""
    resolved_root = root.resolve(strict=True)
    if not (resolved_root / "Data").is_dir() or not (resolved_root / "Meta").is_dir():
        raise ValueError("缺少 Data 或 Meta 目录，请选择解压后的升级包根目录")

    release, selected_slot, opt_from_hmi, ui_from_hmi = _select(resolved_root, slot)

    # 6 个启动组件通过 Meta/MMX3 核对 A/B 清单与全量分块 SHA-1
    xen_path = resolve_mmx3_component(resolved_root, "hypervisor", selected_slot, True, True)
    d0_k_path = resolve_mmx3_component(resolved_root, "kernel_dom0sl", selected_slot, True, True)
    d0_i_path = resolve_mmx3_component(resolved_root, "initrd_dom0sl", selected_slot, True, True)
    d1_k_path = resolve_mmx3_component(resolved_root, "kernel_domuli", selected_slot, True, True)
    d1_i_path = resolve_mmx3_component(resolved_root, "initrd_domuli", selected_slot, True, True)
    d1_dtb_path = resolve_mmx3_component(resolved_root, "kernel_domuli_dtb", selected_slot, True, True)

    # 4 个只读大镜像核对 Meta 来源、A/B 一致性、尺寸、头摘要与格式（可选全量分块校验）
    ivi_root = resolve_mmx3_component(
        resolved_root, "fs_root_ivi", selected_slot, True, verify_all_chunks,
        expected_dir_name=f"MMX3.fs_root_ivi_{release}",
    )
    ivi_lgpl = resolve_mmx3_component(
        resolved_root, "lgpl_ivi", selected_slot, True, verify_all_chunks,
        expected_dir_name=f"MMX3.lgpl_ivi_{release}",
    )
    opt_ivi = resolve_mmx3_component(
        resolved_root, "fs_opt_ivi", selected_slot, False, verify_all_chunks,
        expected_dir_name=f"MMX3.fs_opt_ivi_{release}",
    )
    if opt_ivi != opt_from_hmi:
        raise ValueError(f"opt_ivi 清单来源与槽位文件不一致 {opt_ivi.name}")
    hmi_ui_res = resolve_ui_resource(resolved_root, ui_from_hmi.parent.name, ui_from_hmi, verify_all_chunks)

    xen_bytes = _validate_arm64_image(_read_boot_payload(xen_path), "Xen hypervisor")
    d0_k_bytes = _validate_arm64_image(_read_boot_payload(d0_k_path), "dom0sl kernel")
    d1_k_bytes = _validate_arm64_image(_read_boot_payload(d1_k_path), "domuli kernel")
    d0_i_bytes = _extract_valid_gzip_initrd(_read_boot_payload(d0_i_path), "dom0sl initrd")
    d1_i_stock = _extract_valid_gzip_initrd(_read_boot_payload(d1_i_path), "domuli initrd")
    d1_dtb_bytes = _read_boot_payload(d1_dtb_path)
    if len(d1_dtb_bytes) < 40 or struct.unpack_from(">I", d1_dtb_bytes, 0)[0] != FDT_MAGIC:
        raise ValueError("domuli DTB 魔数无效")

    _check_disk_magic(ivi_root, SWUP_HEADER_SIZE, "tffs")
    _check_disk_magic(ivi_lgpl, SWUP_HEADER_SIZE, "ext4")
    _check_disk_magic(opt_ivi, SWUP_HEADER_SIZE, "tffs")
    _check_disk_magic(hmi_ui_res, 0, "tffs")

    d1_i_bytes = _build_domu_initrd(d1_i_stock, ivi_root, ivi_lgpl)

    return BootPackage(
        root=resolved_root,
        release=release,
        slot=selected_slot,
        xen=xen_bytes,
        dom0_kernel=d0_k_bytes,
        dom0_initrd=d0_i_bytes,
        domu_kernel=d1_k_bytes,
        domu_initrd=d1_i_bytes,
        domu_dtb=d1_dtb_bytes,
        ivi_root=ivi_root,
        ivi_lgpl=ivi_lgpl,
        opt_ivi=opt_ivi,
        hmi_ui_res=hmi_ui_res,
    )
