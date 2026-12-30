"""在专用 AED 桌面就绪前提供 4420 回环服务，确认合成层可用后保持联动"""

from contextlib import contextmanager
import signal
import subprocess
import sys
import time
from threading import Thread

import asterix
import run
from build_link import LINK_APK, LINK_JAR
from linked_server import PORT, arguments, linked_server


SOCKET = "localabstract:aed_4420"
HOST_SOCKET = f"tcp:{PORT}"


def prepare_link() -> None:
    """仅处理固定 AVD 中的驾驶员，不接管已选定的其他桌面"""
    run.check_avd()
    if run.adb("shell", "am", "get-current-user") != run.DRIVER:
        raise RuntimeError("当前不是专用模拟器的驾驶员用户，已停止联动")
    current = run.home_component()
    if current == "android/com.android.internal.app.ResolverActivity":
        result = run.adb("shell", "cmd", "package", "set-home-activity",
                         "--user", run.DRIVER, run.ACTIVITY)
        if result != "Success" or run.home_component() != run.ACTIVITY:
            raise RuntimeError(f"无法设置驾驶员的 Home 返回目标，{result}")
    elif current != run.ACTIVITY:
        print("已保留驾驶员现有的桌面选择，请用 4420 页面内的 Home 返回 AED", flush=True)


def reverse_target() -> str | None:
    for line in run.adb("reverse", "--list").splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[-2] == SOCKET:
            return fields[-1]
    return None


@contextmanager
def reverse():
    """保留已有同向转发，不覆盖冲突映射，退出时只清除本次创建的转发"""
    run.check_avd()
    previous = reverse_target()
    if previous is not None and previous != HOST_SOCKET:
        raise RuntimeError(f"模拟器 {SOCKET} 已转发至其他目标，保留现有映射")
    if previous is None:
        run.adb("reverse", "--no-rebind", SOCKET, HOST_SOCKET)
    try:
        if reverse_target() != HOST_SOCKET:
            raise RuntimeError("未能确认 AED 到 4420 的回环转发")
        yield
    finally:
        if previous is None:
            try:
                run.check_avd()
                if reverse_target() == HOST_SOCKET:
                    run.adb("reverse", "--remove", SOCKET)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                print(f"模拟器已断开或无法确认转发清理，{error}", file=sys.stderr)


def signal_layer(action: str, *, timeout: float = 12) -> str:
    """只通知驾驶员用户的原厂桌面，使用前台广播队列避免等待开机后台广播"""
    return run.adb(
        "shell", "am", "broadcast", "--receiver-foreground", "--user", run.DRIVER, "-a",
        f"me.i95.mib3simulator.link.{action}", "-p", run.PACKAGE, timeout=timeout,
    )


def disconnect_previous_home() -> None:
    """宿主异常退出时旧 WebView 与 MCP 状态仍可能留在 Android 桌面中"""
    if run.adb("shell", "am", "get-current-user") != run.DRIVER:
        return
    # Android pidof 在找不到进程时返回 1，此时保留首次启动的自动加载
    if run.adb("shell", f"pidof {run.PACKAGE} || test $? -eq 1"):
        signal_layer("DISCONNECT")


def wait_for_layer() -> None:
    """原厂桌面首次进入时自动加载，仅在上一会话主动断开后恢复一次"""
    deadline = time.monotonic() + 30
    reconnected = False
    while (remaining := deadline - time.monotonic()) > 0:
        result = signal_layer("STATUS", timeout=min(12, remaining)).splitlines()
        if "Broadcast completed: result=1" in result:
            return
        if "Broadcast completed: result=-1" in result:
            raise RuntimeError("原厂快捷栏、MCP 触摸登记或 4420 常驻页面初始化失败，请检查专用模拟器")
        if "Broadcast completed: result=-2" in result and not reconnected:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            signal_layer("CONNECT", timeout=min(12, remaining))
            reconnected = True
        time.sleep(0.5)
    raise RuntimeError("等待原厂快捷栏与 4420 就绪超时，请核对本地联动组件版本和服务")


def serve(server, comm) -> None:
    """桌面在切换用户时可能自动启动，此时 HTTP 服务及反向映射都须就绪"""
    thread = Thread(target=server.serve_forever, name="aed-http")
    thread.start()
    try:
        run.prepare_driver(LINK_APK)
        prepare_link()
        try:
            pid = run.start_home(linked=True)
            wait_for_layer()
            run.check_home_pid(pid)
            print("AED、原厂快捷栏与 4420 已就绪，按 Ctrl+C 停止联动", flush=True)
            while thread.is_alive():
                thread.join(timeout=5)
                asterix.heartbeat(comm)
                if reverse_target() != HOST_SOCKET:
                    raise RuntimeError("模拟器回环转发已断开，请重新启动联动")
        finally:
            try:
                run.check_avd()
                signal_layer("DISCONNECT")
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                print(f"无法通知桌面停止联动，{error}", file=sys.stderr)
    finally:
        server.shutdown()
        thread.join()


def stop(signum, frame):
    raise KeyboardInterrupt


def main() -> int:
    try:
        args = arguments()
        if args.root is None:
            return 0
        if not LINK_APK.is_file() or not LINK_JAR.is_file():
            raise FileNotFoundError("请先运行 python3 aed/build_link.py 构建联动菜单与合成层")
        asterix.check_components()
        # 先验证固件和主机端口，避免输入无效时改动模拟器
        with linked_server(args.root, args.slot) as server:
            display = asterix.driver_display(args.root, server.firmware)
            run.prepare_aed(LINK_JAR, resident=True)
            with reverse():
                disconnect_previous_home()
                with asterix.session(display) as comm:
                    serve(server, comm)
    except KeyboardInterrupt:
        print("\n已停止联动")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"联动失败，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGHUP, stop)
    signal.signal(signal.SIGTERM, stop)
    sys.exit(main())
