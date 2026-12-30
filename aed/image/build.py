"""从白名单制作 macOS 只读联动镜像，原厂资源、SDK 和用户配置始终留在镜像外"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
OUTPUT = PROJECT / "output/aed-p1/image-p5"
IMAGE = "MIB3-Simulator-AED.dmg"
TITLE = "MIB3 Simulator"
# 仅维护经过检查的源码，禁止整目录打包、复制本机元数据或跟随外部链接
SOURCES = {
    "aed": (
        "asterix.py", "asterix_prepare.py", "build_android.py", "build_appinfo.py", "build_config.py",
        "build_link.py", "build_menu.py", "catalog.py", "linked.py", "linked_server.py",
        "open_oem.py", "prepare.py", "run.py", "runtime_paths.py", "link/asterix/session.sh",
        "image/launch.py",
    ),
    "aed/web": ("compat.js", "link.css", "link.js"),
    "hmi": ("__init__.py", "firmware.py", "preferences.py", "server.py", "tffs.py"),
    "hmi/web": (
        "bridge.js", "cabin.js", "drive.js", "garage.css", "garage.js", "index.html",
        "local-sources.js", "maintenance.js", "media-tags.js", "media.css", "media.js",
        "native-media.js", "native-phone.css", "native-phone.js",
        "phone.css", "phone.js", "profiles.js", "simulation.css", "simulation.js",
        "vehicle.js", "viewer.css", "viewer.js",
    ),
}


def include(source: Path, target: Path, mode: int = 0o644) -> None:
    if source.resolve() != source or not source.is_file():
        raise ValueError(f"需要本地源码文件 {source.relative_to(PROJECT)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    text = source.read_text(encoding="utf-8")
    if any(fragment in text for fragment in ("/Users/", "/Volumes/", "PRIVATE KEY-----")):
        raise ValueError(f"请先移除本机路径或私有材料 {source.relative_to(PROJECT)}")
    target.write_text(text, encoding="utf-8")
    target.chmod(mode)


def stage(folder: Path, library: Path | None = None) -> None:
    for directory, files in SOURCES.items():
        for name in files:
            path = Path(directory) / name
            include(PROJECT / path, folder / ".program" / path)
    include(HERE / "start.command", folder / "启动联动.command", 0o755)
    include(HERE / "settings.command", folder / "Audi connect 设置.command", 0o755)
    include(HERE / "app-info.command", folder / "应用信息.command", 0o755)
    if library is None:
        include(HERE / "guide.txt", folder / "使用说明.txt")
        return

    sys.path.insert(0, str(HERE))
    from assets import stage_assets

    for name in ("first_run.py", "ota.py"):
        include(HERE / name, folder / ".program/aed/image" / name)
    include(HERE / "setup-guide.txt", folder / "使用说明.txt")
    stage_assets(folder, library)


def main() -> None:
    if sys.platform != "darwin" or sys.version_info < (3, 10):
        sys.exit("请在 macOS 上使用 Python 3.10 或更新版本制作联动镜像")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup", action="store_true", help="单独制作首次导入镜像")
    parser.add_argument("--library", type=Path, help="已安装 aed/requirements.txt 的本机依赖目录")
    args = parser.parse_args()
    if args.setup != bool(args.library):
        parser.error("--setup 和 --library 须同时提供")
    title = TITLE + " Setup" if args.setup else TITLE
    image = "MIB3-Simulator-AED-Setup.dmg" if args.setup else IMAGE
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT) as temp:
        work = Path(temp)
        folder = work / title
        stage(folder, args.library)
        result = work / image
        subprocess.run(
            ["/usr/bin/hdiutil", "create", "-quiet", "-srcfolder", folder, "-format", "UDZO",
             "-fs", "HFS+", "-volname", title, "-nospotlight", "-srcowners", "off", result],
            check=True, timeout=120, env=dict(os.environ, COPYFILE_DISABLE="1"),
        )
        result.replace(OUTPUT / image)
    print(f"已生成联动程序镜像 {OUTPUT / image}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"镜像制作失败，{error}")
