"""仅在当前联动的驾驶员会话中打开指定的原厂界面，不启动设备、不切用户"""

import argparse
import subprocess
import sys

import linked
import run


ACTIONS = {
    "settings": "com.ticauto.settings/.SystemSettingsActivity",
    "app-info": "me.i95.mib3simulator.appinfo/.Viewer",
}


def open_activity(action: str) -> None:
    component = ACTIONS[action]
    run.check_avd()
    if run.adb("shell", "am", "get-current-user") != run.DRIVER:
        raise RuntimeError("当前不是专用模拟器的驾驶员用户，未打开应用")
    if (linked.reverse_target() != linked.HOST_SOCKET
            or "Broadcast completed: result=1" not in linked.signal_layer("STATUS").splitlines()):
        raise RuntimeError("请先启动联动并等待桌面、快捷栏及 4420 全部就绪")
    intent = ("-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER")
    result = run.adb("shell", "am", "start", "-W", "--user", run.DRIVER,
                     *(intent if action == "settings" else ()), "-n", component, timeout=45)
    if "Status: ok" not in result.splitlines():
        raise RuntimeError(f"原厂入口启动失败，{result}")
    print(f"已向专用模拟器发送启动请求 {component}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    try:
        open_activity(parser.parse_args().action)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"无法打开原厂入口，{error}")
