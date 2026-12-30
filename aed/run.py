"""在项目专用的 Android 9 开发模拟器上启动 AED 0412 桌面，不接入车辆或独立 HMI"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from asterix_prepare import CONFIGS, DEST as COMM_DIR
from build_appinfo import INFO_APK, VIEWER
from build_config import CONFIG_APK
from build_menu import MENU_JAR
from catalog import STOCK_APPS
from prepare import ACCOUNT, APPS, CAR_API, CAR_SETTINGS, HOME, LIBRARIES, OUTPUT, SYSTEM_UI


ROOT = OUTPUT.parent
SDK = ROOT / "sdk"
AVDS = ROOT / "avd"
NAME = "AED_0412"
PORT = 5568
DRIVER = "10"
PACKAGE = "com.elektrobit.aed.home.app"
ACTIVITY = f"{PACKAGE}/.MainActivity"
HOME_INTENT = ("-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")
DISPLAY = "com.elektrobit.aed.appdisplay"
COMM_SYSTEM = "/system/usr/aed-comm-0412"
OEM_ARCHIVES = {
    f"{COMM_SYSTEM}/ContextManager.apk": COMM_DIR / "ContextManager.apk",
    f"{COMM_SYSTEM}/de.esolutions.gateway.rsi.jar": COMM_DIR / "de.esolutions.gateway.rsi.jar",
    f"{COMM_SYSTEM}/asterix.jar": ROOT / "link/asterix.jar",
    **{f"{COMM_SYSTEM}/{name}.json": COMM_DIR / "conf" / f"{name}.json" for name in (*CONFIGS, "rudi")},
    "/system/usr/aed-ui-0412.apk": OUTPUT / SYSTEM_UI,
    "/system/usr/aed-settings-0412.apk": OUTPUT / CAR_SETTINGS,
    "/system/usr/aed-car-0412.jar": OUTPUT / CAR_API,
    "/system/usr/aed-viewer.jar": VIEWER,
    "/system/usr/aed-adl-0412.jar": OUTPUT / "framework" / f"{DISPLAY}.jar",
}
SYSTEM_UI_PACKAGE = "package:/system/priv-app/SystemUIGoogle/SystemUIGoogle.apk"
HOME_PERMISSIONS = """<?xml version="1.0" encoding="utf-8"?>
<permissions>
    <privapp-permissions package="com.elektrobit.aed.home.app">
        <permission name="android.permission.MEDIA_CONTENT_CONTROL" />
        <permission name="android.permission.BIND_APPWIDGET" />
        <deny-permission name="android.permission.MODIFY_APPWIDGET_BIND_PERMISSIONS" />
    </privapp-permissions>
</permissions>
"""


def adb_bytes(*args: str, timeout: int = 20) -> bytes:
    """所有命令只发往专用端口，保留失败阶段和 Android 给出的原因"""
    result = subprocess.run(
        [SDK / "platform-tools/adb", "-s", f"emulator-{PORT}", *args],
        capture_output=True, timeout=timeout,
    )
    if result.returncode:
        message = (result.stderr or result.stdout).decode(errors="replace").strip()
        raise RuntimeError(f"adb {' '.join(args[:3])} 失败，{message}")
    return result.stdout


def adb(*args: str, timeout: int = 20) -> str:
    return adb_bytes(*args, timeout=timeout).decode(errors="replace").replace("\r", "").strip()


def check_avd() -> None:
    """AVD 名可能与其他 SDK 下的同名设备重复，必须同时核对运行目录"""
    name = adb("emu", "avd", "name").splitlines()
    path = adb("emu", "avd", "path").splitlines()
    if name != [NAME, "OK"] or path != [str(AVDS / f"{NAME}.avd"), "OK"]:
        raise RuntimeError(f"端口 {PORT} 上的模拟器不是本项目的 {NAME}，已停止")


def check_avd_files() -> None:
    """只读检查专用 AVD 和启动镜像，供镜像预检与实际启动共用，不连接设备"""
    config = AVDS / f"{NAME}.ini"
    expected = AVDS / f"{NAME}.avd"
    if not config.is_file() or f"path={expected}" not in config.read_text().splitlines():
        raise ValueError(f"AVD 路径应为 {expected}")
    settings = expected / "config.ini"
    if not settings.is_file():
        raise ValueError(f"专用 AVD 缺少 {NAME}.avd/config.ini")
    lines = settings.read_text().splitlines()
    image = "system-images/android-28/google_apis/arm64-v8a/"
    if f"image.sysdir.1={image}" not in lines or "abi.type=arm64-v8a" not in lines:
        raise ValueError("需要 Android 9 Google APIs ARM64 专用镜像")
    if not {"hw.lcd.width=1540", "hw.lcd.height=800", "hw.lcd.density=160"}.issubset(lines):
        raise ValueError("专用 AVD 的屏幕须为 1540×800，密度为 160")
    for name in ("system.img", "vendor.img", "kernel-ranchu", "ramdisk.img", "userdata.img", "encryptionkey.img"):
        file = SDK / image / name
        if not file.is_file() or not file.stat().st_size:
            raise ValueError(f"Android 9 Google APIs ARM64 镜像缺少有效的 {name}")


def open_avd() -> None:
    check_avd_files()
    try:
        check_avd()
        return
    except RuntimeError as error:
        if "could not connect to TCP port" not in str(error):
            raise

    env = dict(os.environ, ANDROID_HOME=str(SDK), ANDROID_SDK_ROOT=str(SDK), ANDROID_AVD_HOME=str(AVDS))
    print(f"正在启动 {NAME}，启动日志位于 {ROOT / 'emulator.log'}", flush=True)
    with (ROOT / "emulator.log").open("ab") as log:
        subprocess.Popen(
            [SDK / "emulator/emulator", f"@{NAME}", "-port", str(PORT), "-writable-system",
             "-no-snapshot", "-no-audio", "-no-boot-anim", "-no-metrics", "-gpu", "host",
             "-memory", "4096", "-no-location-ui"],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def wait_for_system() -> None:
    adb("wait-for-device", timeout=90)
    check_avd()
    deadline = time.monotonic() + 120
    while adb("shell", "getprop", "sys.boot_completed") != "1":
        if time.monotonic() >= deadline:
            raise RuntimeError("Android 模拟器开机超时，请检查模拟器窗口和启动日志")
        time.sleep(1)

    expected = {
        "ro.kernel.qemu": "1", "ro.build.type": "userdebug",
        "ro.build.version.sdk": "28", "ro.product.cpu.abi": "arm64-v8a",
        "ro.hardware": "ranchu",
    }
    for key, value in expected.items():
        if adb("shell", "getprop", key) != value:
            raise RuntimeError(f"模拟器属性 {key} 不符合专用 Android 9 开发镜像要求")
    # 同名的 0412 APK 绝不能接管 Android 系统，首次进入与部署后重启都核对解析结果
    if adb("shell", "pm", "path", "com.android.systemui") != SYSTEM_UI_PACKAGE:
        raise RuntimeError("系统界面未指向原镜像的 SystemUIGoogle，已停止，请使用全新的专用 AVD")
    # 新版 AAOS 的系统车载类会优先于 0412 所需的旧接口加载
    boot_classpath = adb("shell", "echo", "$BOOTCLASSPATH")
    features = adb("shell", "pm", "list", "features").splitlines()
    if "android.car.jar" in boot_classpath or "feature:android.hardware.type.automotive" in features:
        raise RuntimeError("专用 AVD 不应内置车载框架或声明 automotive 特性")
    # 仅在已确认的专用 AVD 上关闭联网，避免原厂应用访问外部服务
    adb("shell", "cmd", "connectivity", "airplane-mode", "enable")
    adb("shell", "svc", "wifi", "disable")
    adb("shell", "svc", "data", "disable")

    # 原厂桌面会在系统用户 0 下禁用自身，只能在专用驾驶员用户中运行
    current = adb("shell", "am", "get-current-user")
    if current == "0":
        users = re.findall(r"UserInfo\{(\d+):", adb("shell", "pm", "list", "users"))
        if users == ["0"]:
            created = adb("shell", "pm", "create-user", "'AED Driver'", timeout=60)
            if created != f"Success: created user id {DRIVER}":
                raise RuntimeError(f"未能创建驾驶员用户 {DRIVER}，{created}")
            adb("shell", "settings", "--user", DRIVER, "put", "system", "system_locales", "zh-CN")
        elif DRIVER not in users:
            raise RuntimeError(f"专用 AVD 未找到驾驶员用户 {DRIVER}")
    elif current != DRIVER:
        raise RuntimeError(f"专用 AVD 运行在其他用户下，未切换至 {DRIVER}")


def wake_driver() -> None:
    deadline = time.monotonic() + 60
    while (adb("shell", "am", "get-current-user") != DRIVER
           or adb("shell", "am", "get-started-user-state", DRIVER) != "RUNNING_UNLOCKED"):
        if time.monotonic() >= deadline:
            raise RuntimeError(f"未能进入驾驶员用户 {DRIVER}，请检查模拟器窗口")
        time.sleep(1)
    # Android 9 切换用户后可能熄屏，专用 AVD 仅使用无口令的默认锁屏
    adb("shell", "input", "keyevent", "KEYCODE_WAKEUP")
    adb("shell", "wm", "dismiss-keyguard")
    deadline = time.monotonic() + 20
    while not re.search(r"\bshowing=false\b", adb("shell", "dumpsys", "window", "policy")):
        if time.monotonic() >= deadline:
            raise RuntimeError("专用模拟器锁屏仍在显示，请检查驾驶员窗口")
        time.sleep(1)
    adb("shell", "settings", "--user", DRIVER, "put", "system", "screen_off_timeout", "2147483647")


def system_ready(menu_jar: Path = MENU_JAR, *, resident: bool = False) -> bool:
    installed = set(adb("shell", "pm", "list", "libraries").splitlines())
    if any(f"library:{name}" not in installed for name in LIBRARIES):
        return False
    packages = adb("shell", "pm", "list", "packages", "-s", "-f", "--user", DRIVER, PACKAGE)
    active = next(
        (line.removeprefix("package:").rsplit("=", 1)[0]
         for line in packages.splitlines() if line.endswith(f"={PACKAGE}")),
        None,
    )
    if not active:
        return False
    details = adb("shell", "dumpsys", "package", PACKAGE)
    if "android.permission.MEDIA_CONTENT_CONTROL: granted=true" not in details:
        return False
    # 同一原厂 APK 曾作普通安装时，系统可能继续使用 /data/app 的更新副本
    if active != f"/system/{HOME}":
        if not re.fullmatch(r"/data/app/[\w.+=~-]+/base\.apk", active):
            raise RuntimeError("无法核实专用 AVD 的桌面安装路径")
        if adb_bytes("exec-out", "cat", active, timeout=60) != (OUTPUT / HOME).read_bytes():
            raise RuntimeError("当前活动桌面与本地原厂 APK 不同，已停止以保留现有安装")
    # 模拟菜单和原厂目录服务使用相同的库名，单看包名无法判断当前数据源
    if adb_bytes("exec-out", "cat", f"/system/framework/{DISPLAY}.jar") != menu_jar.read_bytes():
        return False
    if not resident:
        return True
    entries = set(adb("shell", "ls", "-1", "/system/usr").splitlines())
    if Path(COMM_SYSTEM).name not in entries:
        return False
    entries.update(adb("shell", "ls", "-1", COMM_SYSTEM).splitlines())
    return all(
        Path(target).name in entries and adb_bytes("exec-out", "cat", target, timeout=60) == source.read_bytes()
        for target, source in OEM_ARCHIVES.items()
    )


def prepare_system(menu_jar: Path, *, resident: bool = False) -> None:
    if system_ready(menu_jar, resident=resident):
        return
    # 切换菜单会重启专用模拟器，设备上的已有反向转发会随之失效
    check_avd()
    if adb("reverse", "--list"):
        raise RuntimeError("菜单切换需要重启模拟器，请先停止占用该模拟器反向转发的服务")
    print("正在准备 AED 桌面和菜单，专用模拟器将重新启动", flush=True)
    jars = [OUTPUT / "framework" / f"{name}.jar" for name in LIBRARIES if name != DISPLAY]
    permissions = [OUTPUT / "etc/permissions" / f"{name}.xml" for name in LIBRARIES]
    adb("root")
    adb("wait-for-device", timeout=60)
    check_avd()
    result = adb("remount", timeout=60)
    if "remount succeeded" not in result:
        raise RuntimeError(f"模拟器系统未就绪，{result}")

    if resident:
        # Android 9 也扫描 /system/framework 中的 APK，原厂归档只能放在扫描目录之外
        adb("shell", "mkdir", "-p", COMM_SYSTEM)
        adb("shell", "chmod", "0755", COMM_SYSTEM)
        adb("shell", "restorecon", COMM_SYSTEM)
        for target, source in OEM_ARCHIVES.items():
            adb("push", str(source), target, timeout=60)
            adb("shell", "chmod", "0644", target)
            adb("shell", "restorecon", target)

    # 原厂媒体卡片依赖系统媒体会话权限，仅按原厂路径预装 Home
    with TemporaryDirectory(dir=ROOT) as stage:
        allowlist = Path(stage) / "privapp-permissions-home.xml"
        allowlist.write_text(HOME_PERMISSIONS, encoding="utf-8")
        home_dir = Path(HOME).parent.as_posix()
        adb("shell", "mkdir", "-p", f"/system/{home_dir}")
        adb("shell", "chmod", "0755", f"/system/{home_dir}")
        adb("shell", "restorecon", f"/system/{home_dir}")
        groups = (
            ("framework", [*jars, menu_jar]),
            ("etc/permissions", [*permissions, allowlist]),
            (home_dir, [OUTPUT / HOME]),
        )
        for folder, files in groups:
            targets = [f"/system/{folder}/{file.name}" for file in files]
            adb("push", *map(str, files), f"/system/{folder}/", timeout=60)
            adb("shell", "chmod", "0644", *targets)
            adb("shell", "restorecon", *targets)
    adb("reboot")
    wait_for_system()
    if not system_ready(menu_jar, resident=resident):
        raise RuntimeError("重启后未能确认原厂桌面、共享库或当前模式的组件")


def install_stock_apps(installed: list[str]) -> None:
    """只给驾驶员安装本地 0412 原包，保留已有安装，不更新或授予运行时权限"""
    for package, code in STOCK_APPS.items():
        if f"package:{package}" not in installed:
            apk = OUTPUT / "catalog/apps" / (package + ".apk")
            result = adb("install", "--user", DRIVER, str(apk), timeout=90)
            if "Success" not in result.splitlines():
                raise RuntimeError(f"安装 {package} 失败，{result}")
        details = adb("shell", "dumpsys", "package", package)
        match = re.search(r"^\s*versionCode=(\d+)\b", details, re.MULTILINE)
        if not match or int(match.group(1)) != code:
            raise RuntimeError(f"应用 {package} 不是已验证的 0412 版本，已保留当前安装")


def install_host(package: str, apk: Path, installed: list[str]) -> None:
    """热重连时复用内容一致的本地宿主，避免重装打断现有窗口与快捷栏绑定"""
    if f"package:{package}" in installed:
        path = adb("shell", "pm", "path", "--user", DRIVER, package).removeprefix("package:")
        if not re.fullmatch(r"/data/app/[\w.+=~-]+/base\.apk", path):
            raise RuntimeError("无法核实驾驶员的模拟器联动 APK 安装路径")
        if adb_bytes("exec-out", "cat", path) == apk.read_bytes():
            return
    result = adb("install", "-t", "-r", "--user", DRIVER, str(apk), timeout=90)
    if "Success" not in result.splitlines():
        raise RuntimeError(f"安装模拟器宿主 {package} 失败，{result}")


def install_driver_apps(link: Path | None) -> None:
    installed = adb("shell", "pm", "list", "packages", "--user", DRIVER).splitlines()
    if "package:com.elektrobit.aed.codingconfigprovider" in installed:
        raise RuntimeError("此 AVD 已含原厂配置提供程序，请使用全新的项目专用 AVD")
    # 在恢复桌面前安装快捷栏宿主，供原厂 Home 首次绑定
    if link is not None:
        install_host("me.i95.mib3simulator.link", link, installed)
        install_host("me.i95.mib3simulator.appinfo", INFO_APK, installed)
    apps = (
        ("me.i95.mib3simulator.emptyconfig", CONFIG_APK),
        ("com.ticauto.account", OUTPUT / ACCOUNT),
    )
    for package, apk in apps:
        if f"package:{package}" not in installed:
            flags = ["-t"] if apk == CONFIG_APK else []
            result = adb("install", *flags, "--user", DRIVER, str(apk), timeout=90)
            if "Success" not in result.splitlines():
                raise RuntimeError(f"安装 {apk.name} 失败，{result}")
            if package == "com.ticauto.account":
                # 账户组件首次启动会主动设为 enabled，提前完成以免回收已绑定的桌面
                adb("shell", "pm", "enable", "--user", DRIVER, package)
    if link is not None:
        install_stock_apps(installed)


def prepare_driver(link: Path | None = None) -> None:
    """只在冷启动切换到驾驶员前暂缓原厂桌面，避免同步服务在依赖就绪前启动"""
    check_avd()
    current = adb("shell", "am", "get-current-user")
    if current == DRIVER:
        wake_driver()
        install_driver_apps(link)
        return
    if current != "0":
        raise RuntimeError("模拟器用户已改变，已停止准备驾驶员")

    enabled = adb("shell", "pm", "list", "packages", "-s", "-e", "--user", DRIVER, PACKAGE)
    if f"package:{PACKAGE}" not in enabled.splitlines():
        raise RuntimeError("驾驶员的原厂桌面未启用，保留现有设置")
    try:
        # 回传超时或中断时，Android 端可能已经完成停用
        adb("shell", "pm", "disable-user", "--user", DRIVER, PACKAGE)
        adb("shell", "am", "switch-user", DRIVER)
        wake_driver()
        install_driver_apps(link)
    finally:
        check_avd()
        adb("shell", "pm", "enable", "--user", DRIVER, PACKAGE)


def home_component() -> str:
    """查询驾驶员当前的 Home 处理程序，保留系统选择器和其他桌面的结果"""
    result = adb("shell", "cmd", "package", "resolve-activity", "--brief", "--user", DRIVER, *HOME_INTENT)
    return result.splitlines()[-1] if result else ""


def check_home_pid(pid: str) -> None:
    if not pid or adb("shell", "pidof", PACKAGE) != pid:
        raise RuntimeError("原厂桌面进程已退出或重新启动，请检查模拟器崩溃日志")


def home_has_focus(focus: str, windows: list[str], *, linked: bool) -> bool:
    """普通窗口须精确匹配主活动，联动时同包浮窗还须由同一个前台活动持有焦点"""
    window = re.fullmatch(r"mCurrentFocus=Window\{[0-9a-f]+ u(\d+) ([^{}]+)\}", focus)
    if not window or window.group(1) != DRIVER:
        return False
    title = window.group(2)
    overlay = linked and title == PACKAGE
    if not overlay and title != f"{PACKAGE}/{PACKAGE}.MainActivity":
        return False

    activities = adb("shell", "dumpsys", "activity", "activities")
    resumed = next((line.partition(":")[2].strip() for line in activities.splitlines()
                    if line.strip().startswith("mResumedActivity:") and f" u{DRIVER} {ACTIVITY} " in line), "")
    if not resumed.startswith("ActivityRecord{") or not resumed.endswith("}"):
        return False
    if not overlay:
        return True
    # 音乐卡片的浮窗只有包名，不能据此把任意同名窗口或其他任务判为桌面
    return any(line.strip().startswith("mFocusedApp=AppWindowToken{") and resumed in line
               for line in windows)


def wait_for_home_focus(pid: str, *, linked: bool = False) -> None:
    """联动从首帧起观察窗口，独立模式由调用方先留出插件启动稳定期"""
    deadline = time.monotonic() + (8 if linked else 3)
    prompted = False
    while True:
        windows = adb("shell", "dumpsys", "window", "windows").splitlines()
        focus = next((line.strip() for line in windows if line.strip().startswith("mCurrentFocus=")), "")
        if "ImmersiveModeConfirmation" in focus and not prompted:
            print("请在模拟器中点击首次全屏提示的「知道了」", flush=True)
            prompted = True
            deadline = time.monotonic() + 45
        if home_has_focus(focus, windows, linked=linked):
            check_home_pid(pid)
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("原厂桌面未能获得驾驶员窗口焦点，请检查模拟器窗口与崩溃日志")
        time.sleep(0.4)


def start_home(*, linked: bool = False) -> str:
    # Android 9 桌面要求读取本地媒体，仅限不含个人资料的测试 AVD 驾驶员
    adb("shell", "pm", "grant", "--user", DRIVER, PACKAGE, "android.permission.READ_EXTERNAL_STORAGE")
    # 显式组件会创建普通任务，系统 Home 随后会另建第二个桌面实例
    target = HOME_INTENT if home_component() == ACTIVITY else ("-n", ACTIVITY)
    result = adb("shell", "am", "start", "-W", "--user", DRIVER, *target, timeout=45)
    if "Status: ok" not in result:
        raise RuntimeError(f"原厂桌面启动失败，{result}")

    # am start 成功后仍可能因插件初始化失败退出，确认进程并核对实际焦点
    pid = adb("shell", "pidof", PACKAGE)
    if not linked:
        time.sleep(5)
    wait_for_home_focus(pid, linked=linked)
    return pid


def prepare_aed(menu_jar: Path, *, resident: bool = False) -> None:
    """准备专用系统，联动时先由调用方提供 4420 服务，再切换驾驶员"""
    if not menu_jar.is_file():
        raise FileNotFoundError(f"缺少 {menu_jar}，请先按 aed/README.md 构建菜单")
    if not CONFIG_APK.is_file():
        raise FileNotFoundError("请先运行 python3 aed/build_config.py 准备离线空配置")
    for file in APPS:
        if not (OUTPUT / file).is_file():
            raise FileNotFoundError(f"缺少 {file}，请先按 aed/README.md 准备本机环境")
    if resident and not (OUTPUT / SYSTEM_UI).is_file():
        raise FileNotFoundError("缺少原厂 SystemUI.apk，请用 aed/prepare.py --system-ui-only 补提")
    if resident and not all((OUTPUT / "catalog/apps" / (name + ".apk")).is_file() for name in STOCK_APPS):
        raise FileNotFoundError("缺少 0412 原厂应用，请用 aed/prepare.py --catalog-only 补提")
    if resident and not INFO_APK.is_file():
        raise FileNotFoundError("缺少应用信息宿主，请用 aed/build_link.py 重新构建")
    if resident and not all(source.is_file() for source in OEM_ARCHIVES.values()):
        raise FileNotFoundError("请核对原厂归档、0412 触摸组件和联动构建产物")
    open_avd()
    wait_for_system()
    prepare_system(menu_jar, resident=resident)


def main() -> int:
    try:
        prepare_aed(MENU_JAR)
        prepare_driver()
        start_home()
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"AED 启动失败，{error}", file=sys.stderr)
        return 1
    print("AED 桌面进程已在驾驶员前台运行，画面和交互请在模拟器窗口中确认")
    return 0


if __name__ == "__main__":
    sys.exit(main())
