"""首次导入时在用户私有目录创建独立的 Android 9 AVD，只引用所选 SDK"""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
from tempfile import mkdtemp

from runtime_paths import RUNTIME_ENV


VOLUME = Path(__file__).resolve().parents[3]
AVD_CONFIG = """avd.ini.encoding=UTF-8
abi.type=arm64-v8a
image.sysdir.1=system-images/android-28/google_apis/arm64-v8a/
tag.id=google_apis
tag.display=Google APIs
PlayStore.enabled=no
disk.cachePartition=yes
disk.cachePartition.size=66MB
disk.dataPartition.size=10G
hw.cpu.arch=arm64
hw.cpu.ncore=4
hw.ramSize=2G
hw.lcd.width=1540
hw.lcd.height=800
hw.lcd.density=160
hw.lcd.depth=32
hw.screen=multi-touch
hw.keyboard=no
hw.mainKeys=no
hw.camera.front=none
hw.camera.back=none
hw.audioInput=no
showDeviceFrame=no
vm.heapSize=192M
"""


def prepare_avd(sdk: Path) -> None:
    import run

    for name in ("emulator/emulator", "platform-tools/adb"):
        tool = sdk / name
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f"请选择含可执行的 {name} 和 Android 9 Google APIs ARM64 镜像的 SDK 根目录")
    run.SDK.mkdir()
    for name in ("emulator", "platform-tools", "system-images"):
        (run.SDK / name).symlink_to(sdk / name, target_is_directory=True)

    avd = run.AVDS / f"{run.NAME}.avd"
    avd.mkdir(parents=True)
    (avd / "config.ini").write_text(AVD_CONFIG, encoding="utf-8")
    (run.AVDS / f"{run.NAME}.ini").write_text(
        f"avd.ini.encoding=UTF-8\npath={avd}\ntarget=android-28\n", encoding="utf-8",
    )
    run.check_avd_files()


@contextmanager
def provision(support: Path, sdk: Path, firmware: Path):
    """目录本身终生不改名，只有调用方通过全部预检并原子保存目录记录后才保留它"""
    environments = support / "Environments"
    environments.mkdir(mode=0o700, parents=True, exist_ok=True)
    runtime = Path(mkdtemp(prefix="AED-", dir=environments)).resolve()
    try:
        os.environ[RUNTIME_ENV] = str(runtime)
        prepare_avd(sdk)
        sys.path.insert(0, str(VOLUME / ".python"))
        from ota import import_0412

        print("正在从 4420 导入原厂 AED 0412 组件，请保留此窗口", flush=True)
        import_0412(firmware, runtime)
        for name in ("empty-config", "appinfo", "link", "node_modules"):
            shutil.copytree(VOLUME / ".seed" / name, runtime / name, copy_function=shutil.copy)
        yield runtime
    except BaseException:
        shutil.rmtree(runtime)
        raise
