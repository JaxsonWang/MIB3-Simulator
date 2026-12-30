"""在已检查的 0412 AVD 中管理原厂 broker 和离线 MCP 接收进程"""

from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

from asterix_prepare import DEST, LIBRARIES
from build_link import LINK_APK
import run


COMM_JAR = LINK_APK.parent / "asterix.jar"
SESSION = Path(__file__).resolve().parent / "link/asterix/session.sh"


def driver_display(root: Path, firmware) -> tuple[int, int, int, int]:
    """只读同版本、同槽 IVI 根镜像，沿显示编码定位 G45S 的主屏"""
    from hmi.firmware import _children
    from hmi.tffs import Tffs

    directory = root.resolve() / "Data" / ("MMX3.fs_root_ivi_" + firmware.release) / firmware.slot
    candidates = [path for path in _children(directory)
                  if re.fullmatch(r"ivi_root_[A-Za-z0-9_-]+\.img\.swup", path.name)]
    if len(candidates) != 1 or not candidates[0].is_file() or candidates[0].resolve() != candidates[0]:
        raise ValueError("所选 4420 槽缺少唯一且有效的 IVI 根镜像")
    with ExitStack() as stack:
        image = Tffs(candidates[0], stack)
        item = next((entry for name, entry in image.walk(("etc", "eso")) if name == "displaymanager.json"), None)
        if item is None or not stat.S_ISREG(item.mode) or not 0 < item.size <= 128 * 1024:
            raise ValueError("4420 根镜像未提供有效的显示配置")
        data = image.file(item).read().decode()
    try:
        # 该配置文件的行内注释是双斜线，G45S 的显示编码为 3，子编码为 0
        config = json.loads("\n".join(line.partition("//")[0] for line in data.splitlines()))["default"]
        variant, = [entry for entry in config["display_variants"]
                    if entry["coding"] == 3 and entry["subcoding"] == 0]
        ids = {key for terminal in variant["terminals"] for key in terminal["display_variant_ids"]}
        display, = [entry for entry in config["displays"]
                    if entry["variant_id"] in ids and entry["name"] == "Driver_Display"]
        values = (display["id"], display["internal_id"], display["width"], display["height"])
        if (display["touchSupport"] is not True or not all(type(n) is int for n in values)
                or not all(0 <= n <= 255 for n in values[:2]) or not all(0 < n <= 4096 for n in values[2:])):
            raise ValueError("显示参数超出范围")
        return values
    except (KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError("无法从所选 4420 槽识别 G45S 触摸主屏配置") from error


def check_components() -> None:
    if not (DEST / "broker").is_file() or not all((DEST / "lib" / f"{lib}.so").is_file() for lib in LIBRARIES):
        raise FileNotFoundError("请先用 aed/asterix_prepare.py 提取 0412 system 与 vendor 通信组件")
    if not COMM_JAR.is_file():
        raise FileNotFoundError("请重新运行 python3 aed/build_link.py 构建区域通信组件")


def heartbeat(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        raise RuntimeError("0412 通信进程已停止，请检查专用模拟器的 AED-Asterix 日志")
    process.stdin.write(b"\n")
    process.stdin.flush()


def shutdown(process: subprocess.Popen) -> None:
    try:
        process.stdin.close()
    except BrokenPipeError:
        pass  # 远端已先于本机断开
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


@contextmanager
def session(display: tuple[int, int, int, int]):
    """只在本次生成的专有工作目录启动通信服务，不覆盖其他模拟器会话"""
    run.check_avd()
    remote = run.adb("shell", "mktemp", "-d", "/data/local/tmp/aed-0412.XXXXXXXX")
    if not re.fullmatch(r"/data/local/tmp/aed-0412\.[A-Za-z0-9]{8}", remote):
        raise RuntimeError("无法在专用模拟器创建通信临时目录")
    files = [DEST / "broker", SESSION, *(DEST / "lib" / f"{name}.so" for name in LIBRARIES)]
    try:
        run.adb("push", *map(str, files), f"{remote}/", timeout=30)
        command = [run.SDK / "platform-tools/adb", "-s", f"emulator-{run.PORT}",
                   "shell", "sh", f"{remote}/session.sh", *map(str, display)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, start_new_session=True)
        try:
            deadline = time.monotonic() + 28
            while True:
                heartbeat(process)
                if run.adb("shell", f"test -f {remote}/ready && echo ready || echo starting", timeout=4) == "ready":
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("等待 0412 broker 或 MCP 台架启动超时")
                time.sleep(0.2)
            print("0412 原厂 broker 和本机 MCP 接收端已就绪", flush=True)
            yield process
        finally:
            shutdown(process)
    finally:
        try:
            run.check_avd()
            # 正常退出和宿主异常断开由 AVD 端自行清理，这里处理推送或启动中断
            pending = " ".join(path.name for path in files)
            run.adb("shell", f"test ! -e {remote} || (cd -P {remote} && test \"$PWD\" = {remote} "
                    f"&& test \"$(stat -c '%u:%a' .)\" = \"$(id -u):700\" "
                    f"&& rm -f {pending} ready done broker.log provider.log && rmdir {remote})")
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(f"无法确认 AVD 通信临时目录清理结果，{error}", file=sys.stderr)
