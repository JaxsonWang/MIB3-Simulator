"""从同版 0412 system 和 vendor 离线提取触摸区域通信组件，不复制车载证书及外部网关参数"""

import argparse
import json
from pathlib import Path
import shutil
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from prepare import OUTPUT, check_archive


DEST = OUTPUT / "asterix"
LIBRARIES = ("libcomm", "libiplutil", "libosal", "libiplcommon", "libtracing")
CONFIGS = ("framework", "comm_access", "tracing", "tracepe", "rudi_whitelist", "viwi_scopes", "scopes")


def copy(fs, source: str, target: Path, limit: int) -> None:
    node = fs.get(source)
    if not stat.S_ISREG(node.filetype) or not 0 < node.size <= limit:
        raise ValueError(f"{source} 与 0412 预期目录或大小不符")
    with node.open() as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer, length=1024 * 1024)
        if writer.tell() != node.size:
            raise ValueError(f"{source} 数据不完整")


def extract_asterix(android, services, root: Path) -> None:
    """只裁剪联动需要的 0412 文件，输出目录须尚未创建"""
    common = root / "lib"
    config = root / "conf"
    root.mkdir(mode=0o700)
    common.mkdir()
    config.mkdir()
    for path in ("priv-app/ContextManager/ContextManager.apk", "framework/de.esolutions.gateway.rsi.jar"):
        target = root / Path(path).name
        copy(android, "/system/" + path, target, 12 << 20)
        check_archive(target)
    copy(services, "/bin/broker", root / "broker", 1 << 20)
    for lib in LIBRARIES:
        copy(services, f"/lib64/{lib}.so", common / f"{lib}.so", 8 << 20)
    for name in CONFIGS:
        copy(services, f"/etc/eso/{name}.json", config / f"{name}.json", 128 << 10)

    # 台架仅需要本机 broker、服务注册与 MCP，保留固件的进程编号和通信定位符
    with services.get("/etc/eso/rudi.json").open() as reader:
        raw = reader.read(128 << 10).decode()
    rudi = json.loads("\n".join(line.partition("#")[0] for line in raw.splitlines()))
    mcp = [entry for entry in rudi["services"] if entry["path"] == "/mcp"]
    if (len(mcp) != 1 or mcp[0]["locators"] != ["comm://220:19"]
            or rudi["service_registry_locators"] != ["comm://220:1"]
            or rudi["backends"] != ["local", "comm"]):
        raise ValueError("0412 原厂 RUDI 通信定位符不匹配")
    runtime = {key: rudi[key] for key in ("use_registry", "backends", "service_registry_locators")}
    runtime["services"] = mcp
    (config / "rudi.json").write_text(json.dumps(runtime), encoding="utf-8")


def prepare(system: Path, vendor: Path) -> None:
    from dissect.extfs import ExtFS

    if DEST.exists():
        raise FileExistsError(f"已存在 {DEST}，保留本机文件")
    if not (OUTPUT / "framework/aedcommonlib.jar").is_file():
        raise FileNotFoundError("请先运行 aed/prepare.py 准备同一版桌面")
    with TemporaryDirectory(dir=OUTPUT) as temp, system.open("rb") as image, vendor.open("rb") as auxiliary:
        root = Path(temp) / "asterix"
        extract_asterix(ExtFS(image), ExtFS(auxiliary), root)
        root.rename(DEST)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("system", type=Path)
    parser.add_argument("vendor", type=Path)
    args = parser.parse_args()
    try:
        from dissect.extfs import Error
    except ImportError as error:
        sys.exit(f"请先安装 aed/requirements.txt 中的提取依赖，{error}")
    try:
        prepare(args.system, args.vendor)
    except (OSError, ValueError, Error, EOFError, BadZipFile, KeyError, TypeError) as error:
        sys.exit(f"0412 通信组件准备失败，{error}")
    print(f"已提取通信组件至 {DEST}")
