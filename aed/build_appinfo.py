"""为原厂应用信息页构建普通权限宿主和接线 JAR，不重签、修改或重新打包车载设置 APK"""

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build_android import compile_dex
from build_config import sign_test_apk
from prepare import CAR_API, CAR_SETTINGS, OUTPUT


ROOT = Path(__file__).resolve().parent
INFO = ROOT / "appinfo"
INFO_APK = OUTPUT.parent / "appinfo/appinfo.apk"
VIEWER = INFO_APK.with_name("viewer.jar")


def ensure_appinfo(android: Path, tools: Path) -> None:
    """为本次联动构建生成配套文件，只有两份产物均完成后才替换"""
    if not all((OUTPUT / file).is_file() for file in (CAR_SETTINGS, CAR_API)):
        raise FileNotFoundError("请先用 aed/prepare.py --app-info-only 补提原厂应用信息组件")
    INFO_APK.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with TemporaryDirectory(dir=INFO_APK.parent) as tmp:
        work = Path(tmp)
        compile_dex((INFO / "host", ROOT / "vehicle"), android, tools, work, work)
        classes = work / "classes"
        bridge = work / "bridge"
        bridge.mkdir()
        sources = sorted((INFO / "compile_only").glob("*.java"))
        viewer = work / VIEWER.name
        # 编译时只需原厂接口声明，D8 输入只取自研 Viewer，运行时由 0412 原类解析
        subprocess.run(
            ["javac", "--release", "8", "-encoding", "UTF-8", "-cp", os.pathsep.join(map(str, (android, classes))),
             "-d", bridge, *sources, INFO / "viewer/Viewer.java"],
            check=True, timeout=60,
        )
        subprocess.run(
            [tools / "d8", "--lib", android, "--min-api", "28", "--classpath", classes,
             "--classpath", bridge, "--output", viewer, bridge / "me/i95/mib3simulator/appinfo/Viewer.class"],
            check=True, timeout=60,
        )
        package = work / "base.apk"
        subprocess.run(
            [tools / "aapt2", "link", "-I", android, "--manifest", INFO / "AndroidManifest.xml", "-o", package],
            check=True, timeout=30,
        )
        with ZipFile(package, "a") as archive:
            archive.write(work / "classes.dex", "classes.dex")
        aligned = work / "aligned.apk"
        subprocess.run([tools / "zipalign", "4", package, aligned], check=True, timeout=30)
        signed = work / INFO_APK.name
        sign_test_apk(tools, aligned, signed, INFO_APK.parent / "signing")
        viewer.replace(VIEWER)
        signed.replace(INFO_APK)
