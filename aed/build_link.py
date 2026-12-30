"""构建常驻合成层与图标转发入口，原厂 SystemUI 保持为单独的本机输入"""

import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from build_android import build_component, compile_dex
from build_appinfo import ensure_appinfo
from build_config import sign_test_apk
from prepare import OUTPUT
from catalog import menu_source


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "link"
LINK_APK = OUTPUT.parent / "link" / "link.apk"
LINK_JAR = LINK_APK.parent / "framework" / "com.elektrobit.aed.appdisplay.jar"
# 只标识本项目联动组件的兼容约定，原厂输入不写入此字段
FORMAT_ENTRY = "META-INF/mib3-aed.version"
LINK_FORMAT = b"0412-4420-v1\n"


def build_link(android: Path, tools: Path, apk: Path) -> None:
    """菜单和转发入口共用固定的路由，只有联动菜单加载原厂快捷栏和 MMI"""
    ensure_appinfo(android, tools)
    work = apk.parent
    catalog = OUTPUT / "catalog"
    inventory = menu_source(catalog, work)
    menu = work / "menu"
    shutil.copytree(ROOT / "menu", menu, ignore=shutil.ignore_patterns("LaunchTarget.java"))
    jar = menu / LINK_JAR.name
    linked = (menu, ROOT / "vehicle", SOURCE / "menu", SOURCE / "common",
              SOURCE / "composer", SOURCE / "systemui",
              SOURCE / "asterix" / "home", inventory)
    compile_dex(linked, android, tools, menu, jar)
    comm = work / "comm"
    comm.mkdir()
    compile_dex((SOURCE / "asterix" / "comm",), android, tools, comm, comm / "asterix.jar")
    compile_dex((SOURCE / "app", SOURCE / "common", inventory), android, tools, work, work)
    unsigned = work / "link-unsigned.apk"
    subprocess.run(
        [tools / "aapt2", "link", "-I", android, "--manifest", SOURCE / "AndroidManifest.xml",
         "-o", unsigned],
        check=True, timeout=30,
    )
    with ZipFile(unsigned, "a") as archive:
        archive.write(work / "classes.dex", "classes.dex")
    for component in (unsigned, jar, comm / "asterix.jar"):
        with ZipFile(component, "a") as archive:
            archive.writestr(ZipInfo(FORMAT_ENTRY), LINK_FORMAT)
    aligned = work / "aligned.apk"
    subprocess.run([tools / "zipalign", "4", unsigned, aligned], check=True, timeout=30)
    sign_test_apk(tools, aligned, apk, LINK_APK.parent / "signing")
    LINK_JAR.parent.mkdir(mode=0o700, exist_ok=True)
    jar.replace(LINK_JAR)
    (comm / "asterix.jar").replace(LINK_APK.parent / "asterix.jar")
    print(f"已构建联动菜单至 {LINK_JAR}")


if __name__ == "__main__":
    sys.exit(build_component(__doc__, LINK_APK, build_link))
