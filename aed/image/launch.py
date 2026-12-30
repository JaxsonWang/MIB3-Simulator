"""只读 DMG 的本机入口，绑定外部资源后运行原有 0412 与 4420 联动程序"""

from __future__ import annotations

import argparse
from contextlib import contextmanager, nullcontext
import errno
import json
import os
from pathlib import Path
import platform
import runpy
import socket
import subprocess
import sys
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile, ZipFile


AED = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AED))
from runtime_paths import PORT, RUNTIME_ENV


SETUP = AED.parent.name == ".program" and (AED / "image/first_run.py").is_file()
PREFS = Path.home() / "Library/Application Support/MIB3-Simulator/linked.json"
PICK = """
on run argv
    try
        return POSIX path of (choose folder with prompt (item 1 of argv))
    on error number -128
        return ""
    end try
end run
"""


def busy() -> bool:
    """不访问现有服务或 ADB，真正的并发互斥仍由 LinkedServer 在启动模拟器前完成"""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", PORT))
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return True
            raise
    return False


def choose(title: str) -> Path:
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", PICK, title],
        text=True, capture_output=True, check=True, timeout=300,
    )
    path = result.stdout.removesuffix("\n")
    if not path:
        sys.exit(0)
    return Path(path).resolve(strict=True)


def remembered() -> tuple[Path, Path] | None:
    if not PREFS.is_file():
        return None
    with PREFS.open("rb") as stream:
        data = stream.read(16385)
    if len(data) > 16384:
        raise ValueError("目录记录过大，请重新选择资源")
    try:
        prefs = json.loads(data)
    except (ValueError, RecursionError) as error:
        raise ValueError("目录记录无效，请用 --configure 重新选择") from error
    if not (isinstance(prefs, dict) and isinstance(prefs.get("runtime"), str)
            and isinstance(prefs.get("firmware"), str)):
        raise ValueError("目录记录无效，请用 --configure 重新选择")
    runtime = Path(prefs["runtime"])
    firmware = Path(prefs["firmware"])
    if runtime.is_absolute() and firmware.is_absolute() and runtime.is_dir() and firmware.is_dir():
        return runtime.resolve(), firmware.resolve()
    return None


@contextmanager
def setup_lock():
    """两种映像共用目录记录，必须在判断是否首次启动及弹出选择框前互斥"""
    import fcntl

    PREFS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (PREFS.parent / ".setup.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("另一个窗口正在选择或初始化联动环境，请等待它完成") from error
        yield


def remember(runtime: Path, firmware: Path) -> None:
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=PREFS.parent, delete=False)
    pending = Path(stream.name)
    try:
        with stream:
            json.dump(dict(runtime=str(runtime), firmware=str(firmware)), stream, ensure_ascii=False)
        pending.replace(PREFS)
    finally:
        pending.unlink(missing_ok=True)


def check_runtime(runtime: Path) -> None:
    import asterix
    import linked_server
    import run
    from build_link import FORMAT_ENTRY, LINK_APK, LINK_FORMAT, LINK_JAR

    components = (
        LINK_APK, LINK_JAR, run.CONFIG_APK, run.INFO_APK, *run.OEM_ARCHIVES.values(),
        *(run.OUTPUT / item for item in run.APPS),
        *(run.OUTPUT / "catalog/apps" / f"{app}.apk" for app in run.STOCK_APPS),
        *(run.OUTPUT / "framework" / f"{lib}.jar" for lib in run.LIBRARIES),
        *(run.OUTPUT / "etc/permissions" / f"{lib}.xml" for lib in run.LIBRARIES),
    )
    for file in components:
        if not file.is_file():
            raise ValueError(f"缺少 {file.relative_to(runtime)}，请选已准备联动版的 aed-p1 文件夹")
    asterix.check_components()
    for program in (linked_server.ESBUILD, run.SDK / "emulator/emulator", run.SDK / "platform-tools/adb"):
        if not program.is_file() or not os.access(program, os.X_OK):
            raise ValueError(f"联动资源缺少可执行的 {program.name}，请检查本机 SDK 和工具")
    run.check_avd_files()
    # 在访问模拟器前拒绝旧版或混用的本地构建产物
    for item in (LINK_APK, LINK_JAR, asterix.COMM_JAR):
        with ZipFile(item) as archive:
            if ("classes.dex" not in archive.namelist() or FORMAT_ENTRY not in archive.namelist()
                    or archive.getinfo(FORMAT_ENTRY).file_size != len(LINK_FORMAT)
                    or archive.read(FORMAT_ENTRY) != LINK_FORMAT):
                raise ValueError(f"{item.name} 的联动版本不匹配，请重新运行 aed/build_link.py")


def check_link(firmware: Path) -> None:
    import asterix
    import linked_server
    from hmi.server import prepare_entry

    with linked_server.Firmware(firmware) as source:
        prepare_entry(source)
        display = asterix.driver_display(firmware, source)
        linked_server.linked_resources()
        print(f"联动资源检查通过，4420 槽 {source.slot}，主屏 {display[2]}×{display[3]}")


def select(args: argparse.Namespace) -> Path:
    """先完成本机部署和验证，模拟器启动在目录记录提交之后单独进行"""
    sdk = args.sdk
    save = args.configure or bool(sdk)
    if args.firmware:
        firmware = args.firmware.resolve(strict=True)
        if sdk:
            sdk = sdk.resolve(strict=True)
        else:
            runtime = args.runtime.resolve(strict=True)
    else:
        saved = None if args.configure else remembered()
        if saved:
            runtime, firmware = saved
        elif args.check or args.open:
            raise ValueError("没有可用的本机目录记录，请先用 --configure 选择目录")
        else:
            save = True
            if not SETUP:
                runtime = choose("选择自己的联动资源目录 output/aed-p1，内含可执行程序")
            firmware = choose("选择 4420 升级包根目录，内含 Data 和 Meta")
            if SETUP:
                sdk = choose("选择可信的 Android SDK 根目录，内含 emulator、platform-tools 和 system-images")

    if not (firmware / "Data").is_dir() or not (firmware / "Meta").is_dir():
        raise ValueError("4420 升级包须直接包含 Data 和 Meta")
    if sdk:
        sys.path.insert(0, str(AED / "image"))
        from first_run import provision

        environment = provision(PREFS.parent, sdk, firmware)
    else:
        os.environ[RUNTIME_ENV] = str(runtime)
        environment = nullcontext(runtime)

    with environment as runtime:
        check_runtime(runtime)
        if args.check or save:
            check_link(firmware)
        if save:
            remember(runtime, firmware)
    return firmware


def main() -> None:
    if sys.platform != "darwin" or platform.machine() != "arm64" or sys.version_info < (3, 10):
        raise ValueError("请在 Apple Silicon Mac 上使用原生 64 位 Python 3.10 或更新版本")
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--runtime", type=Path, help="已准备的 aed-p1 文件夹")
    if SETUP:
        sources.add_argument("--sdk", type=Path, help="从完整 4420 和已安装的 Android SDK 创建专用环境")
    else:
        parser.set_defaults(sdk=None)
    parser.add_argument("--firmware", type=Path, help="含 Data 和 Meta 的 4420 文件夹")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--configure", action="store_true", help="重新选择目录并保存，不启动模拟器")
    actions.add_argument("--check", action="store_true", help="只验收资源，不调用 ADB 或改动目录记录")
    actions.add_argument("--open", choices=("settings", "app-info"), help="在已就绪的专用联动中打开原厂界面")
    args = parser.parse_args()
    if bool(args.runtime or args.sdk) != bool(args.firmware):
        source = "--runtime 或 --sdk" if SETUP else "--runtime"
        parser.error(f"{source} 须与 --firmware 同时提供")
    if args.sdk and (args.check or args.open):
        parser.error("--sdk 用于新建环境，不能与 --check 或 --open 同时使用")
    if args.check or args.open:
        if args.open and not busy():
            raise RuntimeError("请先双击启动联动，等桌面和快捷栏就绪后再打开原厂界面")
        select(args)
        if args.open:
            import open_oem
            open_oem.open_activity(args.open)
        return

    with setup_lock():
        if not args.configure and busy():
            print(f"本机 {PORT} 已被占用，若已启动联动请直接使用现有窗口，未操作任何模拟器")
            return
        firmware = select(args)

    if args.configure:
        print("已保存两个本机目录，可双击启动联动")
        return

    sys.argv = [str(AED / "linked.py"), str(firmware)]
    runpy.run_path(sys.argv[0], run_name="__main__")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ImportError, ValueError, RuntimeError, BadZipFile, subprocess.SubprocessError) as error:
        sys.exit(f"启动失败，{error}")
