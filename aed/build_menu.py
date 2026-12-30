"""为无内建车载框架的专用 Android 模拟器构建离线示例菜单和静止车辆数据源"""

import sys
from pathlib import Path
from zipfile import ZipFile

from build_android import build_component, compile_dex
from prepare import OUTPUT


ROOT = Path(__file__).resolve().parent
MENU_JAR = OUTPUT.parent / "vehicle-menu" / "framework" / "com.elektrobit.aed.appdisplay.jar"


def build_menu(android: Path, tools: Path, jar: Path) -> None:
    compile_dex((ROOT / "menu", ROOT / "vehicle"), android, tools, jar.parent, jar)
    with ZipFile(jar) as archive:
        if "classes.dex" not in archive.namelist():
            raise ValueError("菜单构建产物缺少 classes.dex")


if __name__ == "__main__":
    sys.exit(build_component(__doc__, MENU_JAR, build_menu))
