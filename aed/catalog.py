"""提取 0412 原包和原厂 Home 顺序，编译时只保留台架实际接入的候选项"""

import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


# 五个原始安装包只经驾驶员用户首次安装，是否显示由原厂配置与 PackageManager 共同决定
STOCK_APPS = {
    "com.ticauto.settings": 22083111,
    "com.jidouauto.data.volume": 409,
    "com.jidouauto.refule": 409,
    "com.jidouauto.parking": 409,
    "com.jidouauto.smartlink": 409,
}
# 仅转交 MMI 的已定义命令，呼叫类和 WEB 服务没有可用的本地代理
MMI = {
    "native-radio", "native-media", "native-phone", "native-navi", "native-car",
    "native-settings", "native-favorites", "native-messaging", "native-help",
    "native-users", "native-smart-phone-apps",
}


def menu_entries(config: Path) -> list[str]:
    data = json.loads(config.read_bytes())
    if str(data["version"]) != "2.2":
        raise ValueError("请使用 0412 原厂默认桌面配置")
    result = []
    for entry in data["home"]["elements"]:
        domain = entry["domain"]
        if domain not in ("AED", "MIB"):
            continue
        policy = data[domain.lower()]
        if policy["filterType"] != "blacklist" or entry["type"] != "APP":
            raise ValueError("不支持的 0412 默认菜单类型")
        key = entry["id"]
        if key in (STOCK_APPS if domain == "AED" else MMI) and key not in policy["filteredApps"]:
            result.append(key)
    if len(result) != 15 or len(set(result)) != len(result):
        raise ValueError("0412 预设与当前联动入口不匹配")
    return result


def check_package(apk: Path, package: str, version: int) -> None:
    """开发环境从独立原始镜像提取时，以 aapt 读取真实包名和版本"""
    if not os.environ.get("ANDROID_HOME"):
        raise ValueError("提取 0412 原厂应用需要设置 ANDROID_HOME")
    aapt = Path(os.environ["ANDROID_HOME"]) / "build-tools/36.0.0/aapt"
    report = subprocess.run([aapt, "dump", "badging", apk], capture_output=True,
                            encoding="utf-8", errors="replace", timeout=15)
    prefix = f"package: name='{package}' versionCode='{version}'"
    if report.returncode or not report.stdout.startswith(prefix):
        raise ValueError(f"应用 {package} 不符合 0412 原包版本")


def extract_catalog(fs, payload: Path, extract, verify=check_package) -> None:
    """保留已有原包，首次准备时只提取白名单 APK；早期联动版只需补提配置"""
    target = payload / "catalog"
    if (target / "config.json").exists():
        raise FileExistsError(f"已保留现有菜单配置 {target}")
    with TemporaryDirectory(dir=payload) as temp:
        work = Path(temp)
        config = extract(fs, work, "etc/default-config/config.json", 128 << 10)
        menu_entries(config)
        if target.exists():
            if not all((target / "apps" / (name + ".apk")).is_file() for name in STOCK_APPS):
                raise ValueError("原包目录不完整，请保留现有数据并在新环境准备")
            (target / "config.json").hardlink_to(config)
            return
        apps = work / "catalog/apps"
        apps.mkdir(parents=True)
        for package, version in STOCK_APPS.items():
            folder = "priv-app/" + package
            names = [name for name in fs.get("/system/" + folder).listdir()
                     if re.fullmatch(r"[A-Za-z0-9_.-]{1,128}\.apk", name)]
            if len(names) != 1:
                raise ValueError(f"无法确定 {package} 对应的原厂 APK")
            apk = extract(fs, work, folder + "/" + names[0], 64 << 20)
            verify(apk, package, version)
            apk.rename(apps / (package + ".apk"))
        config.rename(apps.parent / "config.json")
        apps.parent.rename(target)


def menu_source(catalog: Path, work: Path) -> Path:
    """顺序来自配置，生成文件只包含封闭集合中的标识，不携带 APK 或图标"""
    config = catalog / "config.json"
    if not config.is_file():
        raise ValueError("请用 aed/prepare.py --catalog-only 从 0412 补提原厂桌面配置")
    keys = menu_entries(config)
    src = work / "inventory"
    src.mkdir()
    (src / "FirmwareMenu.java").write_text(
        "package me.i95.mib3simulator.link;\nfinal class FirmwareMenu {\n"
        "    static final String[] IDS = {" + ", ".join(json.dumps(i) for i in keys) + "};\n}\n",
        encoding="utf-8",
    )
    return src
