"""联动专用回环服务，沿用 4420 资源读取与校验，隔离 Android 9 的前端和档案"""

import argparse
from contextlib import contextmanager
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from hmi.firmware import Firmware
from hmi.server import HmiServer, VIEWER, choose_directory
from aed.runtime_paths import PORT, runtime_root


WEB = Path(__file__).resolve().with_name("web")
OUTPUT = runtime_root()
ESBUILD = OUTPUT / "node_modules" / ".bin" / "esbuild"
COMPAT = b'<script src="/_aed/compat.js"></script>'


def linked_resources() -> dict[str, bytes]:
    """仅转译本项目的脚本，原厂 JS、图片及大镜像不交给外部编译器"""
    if not ESBUILD.is_file():
        raise FileNotFoundError("缺少联动版 esbuild，请按 aed/README.md 安装项目内依赖")
    sources = {name: file for name, file in VIEWER.items() if file.suffix == ".js"}
    sources["_aed/compat.js"] = WEB / "compat.js"
    sources["_aed/link.js"] = WEB / "link.js"
    resources = {"_aed/link.css": (WEB / "link.css").read_bytes()}
    with TemporaryDirectory(dir=OUTPUT) as work:
        subprocess.run(
            [ESBUILD, *sources.values(), "--target=chrome66", "--charset=utf8",
             "--log-level=warning", f"--outbase={PROJECT}", f"--outdir={work}"],
            cwd=PROJECT, timeout=30, check=True,
        )
        for name, file in sources.items():
            resources[name] = (Path(work) / file.relative_to(PROJECT)).read_bytes()

    additions = COMPAT + (
        b'<link rel="stylesheet" href="/_aed/link.css">'
        b'<script defer src="/_aed/link.js"></script>'
    )
    resources[""] = VIEWER[""].read_bytes().replace(b"</head>", additions + b"</head>", 1)
    return resources


class LinkedServer(HmiServer):
    """只给本次联动实例提供专用页面，不启用本机档案路径"""

    def __init__(self, firmware: Firmware, port: int):
        self.resources = linked_resources()
        super().__init__(firmware, port)
        self.entry = self.entry.replace(b"<head>", b"<head>" + COMPAT, 1)

    def read_resource(self, name: str) -> bytes:
        if name in self.resources:
            return self.resources[name]
        return super().read_resource(name)


@contextmanager
def linked_server(root: Path, slot: str | None, port: int = PORT):
    if sys.maxsize <= 2**31 - 1:
        raise ValueError("请使用 64 位 Python 3.10 或更高版本")
    with Firmware(root, slot) as firmware, LinkedServer(firmware, port) as server:
        print(f"4420 联动页面已就绪，应用槽 {firmware.slot}，仅监听 127.0.0.1:{server.server_port}", flush=True)
        yield server


def arguments(*, http_only: bool = False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, help="包含 Data 和 Meta 的 4420 升级包根目录")
    parser.add_argument("--slot", help="指定 IVI 应用槽位")
    if http_only:
        parser.add_argument("--port", type=int, default=PORT, help="本机网页调试端口")
    args = parser.parse_args()
    if args.root is None:
        args.root = choose_directory()
    return args


if __name__ == "__main__":
    try:
        args = arguments(http_only=True)
        if args.root is not None:
            if not 0 <= args.port <= 65535:
                raise ValueError("端口必须在 0 至 65535 之间")
            with linked_server(args.root, args.slot, args.port) as server:
                server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"联动页面启动失败，{error}")
