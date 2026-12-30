"""从本机 AED 0412 原始 ext4 系统镜像只读提取桌面文件，不修改镜像或连接设备"""

from __future__ import annotations

import argparse
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

if __package__:
    from .runtime_paths import runtime_root
else:
    from runtime_paths import runtime_root

if TYPE_CHECKING:
    from dissect.extfs import ExtFS


OUTPUT = runtime_root() / "payload"
HOME = "priv-app/Home.HomeApp/Home.HomeApp.apk"
ACCOUNT = "priv-app/com.ticauto.account/Account-release.apk"
SYSTEM_UI = "priv-app/SystemUI/SystemUI.apk"
CAR_SETTINGS = "priv-app/CarSettings/CarSettings.apk"
CAR_API = "framework/android.car.jar"
APPS = (HOME, ACCOUNT)
LIBRARIES = (
    "aedcommonlib",
    "com.elektrobit.aed.appdisplay",
    "com.elektrobit.aed.appinformationservice",
    "com.elektrobit.aed.codingconfigaccesslib",
    "com.elektrobit.aed.recents",
)


def extract(fs: ExtFS, root: Path, relative: str, limit: int) -> Path:
    """只处理固定的系统文件，分块复制并确认完整读取"""
    node = fs.get(f"/system/{relative}")
    if not stat.S_ISREG(node.filetype) or not 0 < node.size <= limit:
        raise ValueError(f"{relative} 类型或大小不符合 0412 镜像布局")

    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    with node.open() as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer, length=1024 * 1024)
        if writer.tell() != node.size:
            raise ValueError(f"{relative} 数据不完整")
    return target


def check_archive(path: Path) -> None:
    with ZipFile(path) as archive:
        if "classes.dex" not in archive.namelist():
            raise ValueError(f"{path.name} 缺少 classes.dex")
        if path.suffix == ".apk" and "AndroidManifest.xml" not in archive.namelist():
            raise ValueError(f"{path.name} 缺少 AndroidManifest.xml")
        if path.name == "SystemUI.apk":
            required = {"resources.arsc", "res/layout/mgda_container_default.xml", "res/layout/mgda_content.xml"}
            if not required.issubset(archive.namelist()):
                raise ValueError("SystemUI.apk 缺少 0412 快捷栏布局或资源表")


def add_system_ui(image: Path, output: Path) -> None:
    """只给已准备的旧桌面补提原厂 SystemUI，拒绝替换已有文件"""
    from dissect.extfs import ExtFS

    target = output / SYSTEM_UI
    if not (output / HOME).is_file():
        raise FileNotFoundError("请先不带 --system-ui-only 提取完整的桌面环境")
    if target.exists():
        raise FileExistsError(f"{target} 已存在，保留原文件")
    with TemporaryDirectory(dir=output) as stage, image.open("rb") as stream:
        apk = extract(ExtFS(stream), Path(stage), SYSTEM_UI, 64 << 20)
        check_archive(apk)
        target.parent.mkdir(mode=0o700, exist_ok=True)
        target.hardlink_to(apk)


def add_app_info(image: Path, output: Path) -> None:
    """旧环境可重复执行补提，只发布本次已校验的缺失文件，不覆盖已有原件"""
    from dissect.extfs import ExtFS

    if not (output / HOME).is_file():
        raise FileNotFoundError("请先完整提取原厂桌面")
    with TemporaryDirectory(dir=output) as stage, image.open("rb") as stream:
        fs = ExtFS(stream)
        missing = []
        for name in (CAR_SETTINGS, CAR_API):
            source = extract(fs, Path(stage), name, 64 << 20)
            check_archive(source)
            target = output / name
            if not target.exists():
                missing.append((source, target))
            elif target.read_bytes() != source.read_bytes():
                raise ValueError(f"{name} 与现有文件不一致，保留原件")
        for source, target in missing:
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            target.hardlink_to(source)


def add_catalog(image: Path, output: Path) -> None:
    """为已准备的桌面单独补提原厂应用与配置，不动已有依赖"""
    from dissect.extfs import ExtFS
    from catalog import extract_catalog

    if not (output / HOME).is_file():
        raise FileNotFoundError("请先完整提取原厂桌面")
    with image.open("rb") as stream:
        extract_catalog(ExtFS(stream), output, extract)


def extract_system(fs: ExtFS, root: Path) -> None:
    """从已打开的 0412 文件系统提取并校验原厂组件，供裸镜像与 OTA 共用"""
    for app in (*APPS, SYSTEM_UI, CAR_SETTINGS, CAR_API):
        check_archive(extract(fs, root, app, 64 << 20))
    for name in LIBRARIES:
        jar = f"framework/{name}.jar"
        check_archive(extract(fs, root, jar, 4 << 20))
        xml = extract(fs, root, f"etc/permissions/{name}.xml", 16 << 10)
        library = ElementTree.parse(xml).find("library")
        if library is None or library.get("name") != name or library.get("file") != f"/system/{jar}":
            raise ValueError(f"{xml.name} 与共享库路径不匹配")


def prepare(image: Path, output: Path) -> None:
    """在临时目录校验整套文件，成功后一次性发布，保留已有实验结果"""
    from dissect.extfs import ExtFS

    if output.exists():
        raise FileExistsError(f"{output} 已存在，已保留原文件并停止提取")
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as stage, image.open("rb") as stream:
        root = Path(stage) / "payload"
        root.mkdir(mode=0o700)
        extract_system(ExtFS(stream), root)
        root.rename(output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog="仅写入项目内的 output/aed-p1/payload，已有文件不会覆盖")
    parser.add_argument("image", type=Path, help="已解出的 AED 0412 系统镜像")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--catalog-only", action="store_true", help="为已准备的桌面提取 0412 桌面配置和原包")
    group.add_argument("--system-ui-only", action="store_true", help="仅为已有桌面补提 0412 SystemUI.apk")
    group.add_argument("--app-info-only", action="store_true", help="为已有桌面补提 0412 应用信息组件")
    args = parser.parse_args()
    try:
        from dissect.extfs import Error
    except ImportError as error:
        print(f"请先安装 aed/requirements.txt 中的提取依赖，{error}", file=sys.stderr)
        return 1
    try:
        if args.app_info_only:
            add_app_info(args.image, OUTPUT)
            print(f"原厂应用信息组件已就绪，位于 {OUTPUT}")
        elif args.catalog_only:
            add_catalog(args.image, OUTPUT)
            print(f"已提取原厂菜单配置和应用至 {OUTPUT / 'catalog'}")
        elif args.system_ui_only:
            add_system_ui(args.image, OUTPUT)
            print(f"已补提原厂快捷栏组件至 {OUTPUT / SYSTEM_UI}")
        else:
            prepare(args.image, OUTPUT)
            print(f"已提取 {len(APPS) + 2} 个 APK、{len(LIBRARIES)} 个共享库及配套 XML、1 个车载接口归档 至 {OUTPUT}")
    except EOFError:
        print("准备 AED 桌面失败，系统镜像不完整或并非原始 ext4 镜像", file=sys.stderr)
        return 1
    except (OSError, ValueError, Error, BadZipFile, ElementTree.ParseError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        print(f"准备 AED 桌面失败，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
