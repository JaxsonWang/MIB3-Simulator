"""从本地 4420 的 0412 完整 OTA 读取桌面所需文件，不刷写、不解出整份系统镜像"""

from __future__ import annotations

import bz2
from collections import OrderedDict
import lzma
import os
from pathlib import Path
import stat
import struct
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from dissect.extfs import Error, ExtFS

from asterix_prepare import extract_asterix
from catalog import extract_catalog
from prepare import check_archive, extract, extract_system


# 仅支持这份中国区整包，CRC 用于检测传输损坏，原包须由用户从可信来源提供
BUILD = b"post-build=jnd/aed/aed:1/9/241:user/0412-13.3.0,release-keys"
PAYLOAD_SIZE = 1_016_070_091
PAYLOAD_CRC = 0x79E38DF4
HEADER = struct.Struct(">4sQQI")
CHUNK = 2 << 20
# 0412 原包在开发环境经 aapt 核对后的 versionCode、AndroidManifest.xml 大小和 ZIP CRC
MANIFESTS = {
    "com.ticauto.settings": (22083111, 9964, 0x70D249F0),
    "com.jidouauto.data.volume": (409, 16564, 0xB0C7F585),
    "com.jidouauto.refule": (409, 21748, 0xB82B8456),
    "com.jidouauto.parking": (409, 24108, 0x6CAD2466),
    "com.jidouauto.smartlink": (409, 15884, 0xA89C5042),
}


def _verify_apk(apk: Path, package: str, version: int) -> None:
    check_archive(apk)
    with ZipFile(apk) as archive:
        info = archive.getinfo("AndroidManifest.xml")
        if (version, info.file_size, info.CRC) != MANIFESTS[package]:
            raise ValueError(f"应用 {package} 与 0412 不匹配")
        archive.read(info)  # 读取实际内容以触发 ZIP 校验


def _fields(data: bytes) -> dict[int, list]:
    """0412 CrAU 清单只用 varint 和长度限定字段"""
    pos = 0

    def number() -> int:
        nonlocal pos
        value = 0
        for shift in range(0, 64, 7):
            if pos == len(data):
                raise ValueError("0412 OTA 清单字段截断")
            byte = data[pos]
            pos += 1
            if shift == 63 and byte > 1:
                break
            value |= (byte & 127) << shift
            if byte < 128:
                return value
        raise ValueError("0412 OTA 清单整数超限")

    fields = {}
    while pos < len(data):
        key, wire = divmod(number(), 8)
        if not key or wire not in (0, 2):
            raise ValueError("非预期的 0412 OTA 清单字段")
        value = number()
        if wire == 2:
            end = pos + value
            if end > len(data):
                raise ValueError("0412 OTA 清单子项截断")
            value = data[pos:end]
            pos = end
        fields.setdefault(key, []).append(value)
    return fields


def _operations(data: bytes, base: int, payload_end: int) -> dict[bytes, list]:
    """每个操作必须连续覆盖一个 2 MiB 块，拒绝差分、空洞、重叠或越界"""
    manifest = _fields(data)
    if manifest[3] != [4096] or manifest[12] != [0]:
        raise ValueError("需要 0412 全量 OTA")
    # CrAU 将数据末尾表示为相对首个操作块的偏移，避免把后置元数据当成分区内容
    data_size, = manifest[4]
    trailer_size, = manifest[5]
    limit = base + data_size
    if limit + trailer_size != payload_end:
        raise ValueError("0412 OTA 数据区长度无效")
    required = {b"system": 1536, b"vendor": 512}
    result = {}
    previous = base
    for entry in manifest[13]:
        part = _fields(entry)
        name, = part[1]
        if name not in required:
            continue
        count = required[name]
        info, = part[7]
        if name in result or len(part[8]) != count or _fields(info)[1] != [count * CHUNK]:
            raise ValueError("0412 OTA 分区重复或尺寸不符")
        operations = []
        for i, raw in enumerate(part[8]):
            op = _fields(raw)
            kind, = op[1]
            offset, = op[2]
            length, = op[3]
            extent, = op[6]
            if kind not in (0, 1, 8) or _fields(extent) != {1: [i * 512], 2: [512]}:
                raise ValueError("0412 OTA 分区布局不匹配")
            start = base + offset
            if not 0 < length <= CHUNK or start < previous or start + length > limit:
                raise ValueError("0412 OTA 数据块范围无效")
            operations.append((kind, start, length))
            previous = start + length
        result[name] = operations
    if result.keys() != required.keys():
        raise ValueError("0412 OTA 缺少 system 或 vendor")
    return result


def _index(stream) -> dict[bytes, list]:
    with ZipFile(stream) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("0412 OTA 包含重名文件")
        metadata = archive.getinfo("META-INF/com/android/metadata")
        if metadata.file_size > 4096 or metadata.compress_type != ZIP_STORED:
            raise ValueError("0412 OTA 元数据异常")
        lines = archive.read(metadata).splitlines()
        if not {BUILD, b"ota-type=AB", b"post-sdk-level=28", b"pre-device=aed"}.issubset(lines):
            raise ValueError("请选择含 AED 0412-13.3.0 的 4420 原厂升级包")
        item = archive.getinfo("payload.bin")
        if (item.compress_type, item.file_size, item.compress_size, item.CRC) != (
                ZIP_STORED, PAYLOAD_SIZE, PAYLOAD_SIZE, PAYLOAD_CRC):
            raise ValueError("内嵌 payload.bin 与 0412 原包不匹配")
        with archive.open(item) as payload:
            # 未压缩成员可直接定位，先完整流读校验 CRC，后续用同一文件描述符按块读取
            offset = stream.tell()
            header = HEADER.unpack(payload.read(HEADER.size))
            if header != (b"CrAU", 2, 119445, 264):
                raise ValueError("0412 OTA 头不匹配")
            manifest = payload.read(header[2])
            while payload.read(CHUNK):
                pass
            if payload.tell() != PAYLOAD_SIZE:
                raise ValueError("0412 OTA 数据不完整")
    base = offset + HEADER.size + header[2] + header[3]
    return _operations(manifest, base, offset + PAYLOAD_SIZE)


class _Volume:
    """为 ExtFS 提供随机读，单分区最多缓存 8 个已解压块"""

    def __init__(self, fd: int, operations: list):
        self.fd = fd
        self.ops = operations
        self.position = 0
        self.size = len(operations) * CHUNK
        self.cache = OrderedDict()

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence not in (0, 1, 2):
            raise ValueError("无效的分区定位方式")
        pos = (0, self.position, self.size)[whence] + offset
        if not 0 <= pos <= self.size:
            raise ValueError("0412 分区定位越界")
        self.position = pos
        return pos

    def tell(self) -> int:
        return self.position

    def _chunk(self, index: int) -> bytes:
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        kind, start, size = self.ops[index]
        data = os.pread(self.fd, size, start)
        if len(data) != size:
            raise ValueError("0412 OTA 数据块截断")
        if kind:
            decoder = (bz2.BZ2Decompressor() if kind == 1
                       else lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=96 << 20))
            data = decoder.decompress(data, max_length=CHUNK + 1)
            if not decoder.eof or decoder.unused_data:
                raise ValueError("0412 OTA 压缩块不完整或有多余数据")
        if len(data) != CHUNK:
            raise ValueError("0412 OTA 解压块尺寸不符")
        if len(self.cache) == 8:
            self.cache.popitem(last=False)
        self.cache[index] = data
        return data

    def read(self, size: int = -1) -> bytes:
        remaining = self.size - self.position
        length = remaining if size < 0 else min(remaining, size)
        if length > 64 << 20:
            raise ValueError("0412 分区单次读取超限")
        result = []
        while length:
            index, offset = divmod(self.position, CHUNK)
            take = min(length, CHUNK - offset)
            result.append(self._chunk(index)[offset:offset + take])
            length -= take
            self.position += take
        return b"".join(result)


def import_0412(firmware: Path, runtime: Path) -> None:
    """从可信本地 4420 目录首次导入，全部校验通过后发布到 runtime/payload"""
    target = runtime / "payload"
    if target.exists() or target.is_symlink():
        raise FileExistsError("已存在 AED 资源，保留现有文件")
    matches = list(firmware.glob("Data/AED.OTAFilecopy_*/0/AED_CN_OTA.zip"))
    if len(matches) != 1:
        raise ValueError("请选择含唯一 AED_CN_OTA.zip 的完整 4420 目录")
    ota = matches[0]
    if ota.resolve() != firmware.resolve() / ota.relative_to(firmware) or not stat.S_ISREG(ota.lstat().st_mode):
        raise ValueError("AED_CN_OTA.zip 须为固件目录内的普通文件")
    with ota.open("rb") as stream, TemporaryDirectory(dir=runtime) as temp:
        before = os.fstat(stream.fileno())
        if before.st_size != 1_016_080_991:
            raise ValueError("0412 OTA 包大小不匹配")
        root = Path(temp) / "payload"
        root.mkdir(mode=0o700)
        try:
            table = _index(stream)
            system = ExtFS(_Volume(stream.fileno(), table[b"system"]))
            vendor = ExtFS(_Volume(stream.fileno(), table[b"vendor"]))
            extract_system(system, root)
            extract_catalog(system, root, extract, verify=_verify_apk)
            extract_asterix(system, vendor, root / "asterix")
        except (Error, EOFError, BadZipFile, lzma.LZMAError, ElementTree.ParseError,
                KeyError, TypeError, struct.error) as exc:
            raise ValueError(f"0412 OTA 格式或数据异常，{exc}") from exc
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError("提取期间 0412 OTA 文件已改变")
        root.rename(target)
