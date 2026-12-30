"""从用户提供的 4420 与 0412 镜像选出无网台架需要的程序、配置和 ARM64 共享库"""

from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
import re
import stat

from dissect.extfs import ExtFS
from elftools.elf.elffile import ELFFile

from hmi.firmware import _select
from hmi.tffs import Tffs


LIMIT = 32 << 20
HAL = "hw/vendor.elektrobit.hardware.remotetouch@1.0-service-aed"
PROGRAMS = {
    "sys": ("broker", "mcp_displaymanager", "mcp_inputmanager", "mcp_viwibridge",
            "mcp_touchserver", "mcp_input_hmi_test"),
    "ivi": ("viwi_registry", "comm_forwarder_rstp_host", "asterix"),
}
COMMON = ("framework", "tracing", "comm_access", "rudi")
CONFIG = {
    "sys": ("displaymanager", "popupmanager", "layerconfig"),
    "ivi": ("asterix", "comm_forwarder_rstp", "frontend_config", "viwibridge_whitelist"),
    "aed": ("comm_forwarder_rstp", "tracepe"),
}


def write(path: Path, data: bytes, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)
    path.chmod(0o555 if executable else 0o444)


def tracing(data: bytes, node: str) -> bytes:
    if node == "sys":
        # 只提高测试源和观察端的日志级别，避免改变原厂显示配置与触摸路由
        output, count = re.subn(
            rb'("client"\s*:\s*\{)',
            rb'\1 "mcp_touchserver":{"levels":{"channel":{"*":"debug"}}},'
            rb'"mcp_developer_combos":{"levels":{"channel":{"*":"debug"}}},',
            data, count=1,
        )
        if count != 1:
            raise ValueError("缺少 SYS 追踪配置的 client 区域")
        return output
    # 客机内只增加原厂握手与心跳事件，保持接口、对端和认证策略原值
    output, count = re.subn(
        rb'("channel"\s*:\s*\{)',
        rb'\1 "RSTP_BRIDGE":"debug", "IPC_UART_TRANSPORT":"debug", "IPC_UART_PROTOCOL":"info", "IPC_UART_EVENTLOGGER":"info", ',
        data, count=1,
    )
    if count != 1:
        raise ValueError("缺少原厂追踪配置的 channel 区域")
    return output


def extfile(fs: ExtFS, name: str) -> bytes:
    """仅解析同目录库的文件名软链接，不将镜像里的绝对路径交给宿主"""
    for _ in range(5):
        item = fs.get("/" + name)
        if stat.S_ISLNK(item.filetype) and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.+-]*", item.link):
            name = str(Path(name).with_name(item.link))
            continue
        if not stat.S_ISREG(item.filetype) or not 0 < item.size <= LIMIT:
            raise ValueError(f"镜像文件类型或大小无效 {name}")
        with item.open() as src:
            data = src.read(item.size)
        if len(data) != item.size:
            raise ValueError(f"读取不完整 {name}")
        return data
    raise ValueError(f"库链接过深 {name}")


def dependencies(data: bytes) -> set[str]:
    elf = ELFFile(BytesIO(data))
    if elf.header.e_machine != "EM_AARCH64" or not elf.little_endian:
        raise ValueError("依赖并非 ARM64 小端程序")
    dynamic = elf.get_section_by_name(".dynamic")
    if dynamic is None:
        raise ValueError("缺少动态库依赖表")
    names = {item.needed for item in dynamic.iter_tags("DT_NEEDED")}
    for name in names:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_@.+-]{1,125}\.so(?:\.[0-9.]+)?|ld-linux-aarch64\.so\.1", name):
            raise ValueError(f"库名无效 {name}")
    return names


def libraries(root: Path, pending: set[str], locate) -> None:
    seen = set()
    total = 0
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        destination, data = locate(name)
        total += len(data)
        if len(seen) > 256 or total > 192 << 20:
            raise ValueError("共享库总数或总容量超过台架上限")
        write(root / destination, data, True)
        pending.update(dependencies(data) - seen)


def linux(root: Path, image: Path, lgpl: Path, node: str) -> None:
    if not 128 < lgpl.stat().st_size <= (64 << 20) + 128:
        raise ValueError("4420 LGPL 镜像大小无效")
    with lgpl.open("rb") as src:
        src.seek(128)
        gpl = ExtFS(BytesIO(src.read(64 << 20)))
    with ExitStack() as stack:
        tree = Tffs(image, stack)
        entries = dict(tree.walk())
        cache = {}

        def read(path: str) -> bytes:
            if path not in cache:
                item = entries[path]
                if not stat.S_ISREG(item.mode) or not 0 < item.size <= LIMIT:
                    raise ValueError(f"4420 文件类型或大小无效 {path}")
                cache[path] = tree.file(item).read()
            return cache[path]

        def locate(name: str):
            target = "lib/" + name
            for folder in ("lib", "usr/lib"):
                path = f"{folder}/{name}"
                if path in entries:
                    item = entries[path]
                    if stat.S_ISLNK(item.mode):
                        if not 4 < item.size <= 256:
                            raise ValueError(f"库链接大小无效 {path}")
                        link = tree.file(item).read()[4:].decode("utf-8")
                        if link == f"../gpl/lib/{name}":
                            break
                        if "/" in link or link in (".", ".."):
                            raise ValueError(f"不支持的库链接 {path}")
                        path = f"{folder}/{link}"
                    return target, read(path)
            return target, extfile(gpl, target)

        needed = {"ld-linux-aarch64.so.1", "libnss_files.so.2", "libtracing.so"}
        for app in PROGRAMS[node]:
            path = f"usr/bin/{app}"
            data = read(path)
            needed.update(dependencies(data))
            write(root / path, data, True)
        libraries(root, needed, locate)

        for item in ("hostname", "hosts", "nsswitch.conf", "group", "passwd", "services"):
            write(root / "etc" / item, read("etc/" + item))
        for name in COMMON + CONFIG[node]:
            path = f"etc/eso/{name}.json"
            write(root / path, tracing(read(path), node) if name == "tracing" else read(path))


def android(root: Path, system: ExtFS, vendor: ExtFS) -> None:
    """只取原厂通信组件与运行依赖，保留 /mcp、转发器和访问策略原值"""
    vendor_names = set(vendor.get("/lib64").listdir())

    def locate(name: str):
        if name in vendor_names:
            return f"vendor/lib64/{name}", extfile(vendor, f"lib64/{name}")
        path = f"system/lib64/{name}"
        return path, extfile(system, path)

    write(root / "system/bin/linker64", extfile(system, "system/bin/linker64"), True)
    needed = {"libtracing.so"}
    for app in ("broker", "comm_forwarder_rstp_remote", HAL):
        data = extfile(vendor, "bin/" + app)
        needed.update(dependencies(data))
        write(root / "vendor/bin" / app, data, True)
    libraries(root, needed, locate)
    for name in COMMON + CONFIG["aed"]:
        path = f"etc/eso/{name}.json"
        data = extfile(vendor, path)
        write(root / "vendor" / path, tracing(data, "aed") if name == "tracing" else data)


def prepare(root: Path, package: Path, system: Path, vendor: Path, slot: str | None) -> str:
    """复用 HMI 的发行版与槽位选择，避免在不同升级包之间拼接文件"""
    release, selected, _, _ = _select(package, slot)
    data = package.resolve() / "Data"

    def single(node: str, medium: str, label: str):
        directory = data / f"MMX3.{medium}_{node}_{release}" / selected
        items = list(directory.glob(f"{node}_{label}_*.img.swup"))
        if len(items) != 1 or not items[0].is_file() or items[0].resolve() != items[0]:
            raise ValueError(f"需要唯一的同版镜像 {directory.name}/{node}_{label}_*.img.swup")
        return items[0]

    for node in PROGRAMS:
        target = root if node == "ivi" else root / "sysroot"
        linux(target, single(node, "fs_root", "root"), single(node, "lgpl", "lgpl"), node)
    with system.open("rb") as main, vendor.open("rb") as auxiliary:
        android(root, ExtFS(main), ExtFS(auxiliary))
    return selected
