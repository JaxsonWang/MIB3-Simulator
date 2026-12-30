"""生成仅供专用 Android 模拟器使用的空配置测试 APK，不读取或修改任何原厂安装包"""

import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from build_android import build_component, compile_dex
from prepare import OUTPUT


SOURCE = Path(__file__).resolve().parent / "config"
CONFIG_APK = OUTPUT.parent / "empty-config" / "empty-config.apk"


def sign_test_apk(tools: Path, source: Path, apk: Path, signing: Path) -> None:
    """测试包独立签名，仅在忽略的私有输出目录保留本机签名材料，便于重建更新"""
    if not signing.exists():
        with TemporaryDirectory(dir=signing.parent) as temp:
            keys = Path(temp) / "keys"
            keys.mkdir(mode=0o700)
            password = secrets.token_hex(20)
            (keys / "avd-only.pass").write_text(password, encoding="ascii")
            subprocess.run(
                ["keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", keys / "avd-only.p12",
                 "-alias", "test", "-keyalg", "RSA", "-keysize", "2048", "-validity", "365",
                 "-dname", "CN=Local AAOS Test Fixture", "-storepass:env", "AED_TEST_PIN"],
                env=dict(os.environ, AED_TEST_PIN=password), check=True, timeout=60,
            )
            keys.rename(signing)

    signer = tools / "apksigner"
    subprocess.run(
        [signer, "sign", "--ks", signing / "avd-only.p12", "--ks-pass", f"file:{signing / 'avd-only.pass'}",
         "--out", apk, source],
        check=True, timeout=60,
    )
    subprocess.run([signer, "verify", apk], check=True, timeout=30)


def build_config(android: Path, tools: Path, apk: Path) -> None:
    work = apk.parent
    compile_dex((SOURCE,), android, tools, work, work)
    package = work / "config.apk"
    subprocess.run(
        [tools / "aapt2", "link", "-I", android, "--manifest", SOURCE / "AndroidManifest.xml", "-o", package],
        check=True, timeout=30,
    )
    with ZipFile(package, "a") as archive:
        archive.write(work / "classes.dex", "classes.dex")
    aligned = work / "aligned.apk"
    subprocess.run([tools / "zipalign", "4", package, aligned], check=True, timeout=30)
    sign_test_apk(tools, aligned, apk, work.parent / "signing")


if __name__ == "__main__":
    sys.exit(build_component(__doc__, CONFIG_APK, build_config))
