"""本机车辆档案，只接受模拟配置和界面偏好，不保存通话、媒体或行驶数据"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import tempfile

LIMIT = 64 * 1024
_EQUIPMENT = set("""
    drive cockpit climate heat vent massage ambient lights assist acc parking camera
    suspension tpms efficiency etron maintenance wiper joker monitor rs
""".split())


def preferences_path() -> Path:
    """档案与用户账户绑定，重启服务和切换端口时共用"""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path.home() / ".local/share"
    return base / "MIB3-Simulator" / "garage.json"


def _one_of(*choices):
    return lambda v: v in choices


def _number(low, high):
    return lambda v: type(v) in (int, float) and low <= v <= high


def _fields(value, rules):
    return isinstance(value, dict) and all(k in rules and rules[k](v) for k, v in value.items())


def _percentage(value):
    return type(value) is int and 0 <= value <= 100


def _color(value):
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value)


_VEHICLE = {
    "driveMode": _one_of("舒适", "自动", "动态", "个性化"),
    "cockpit": _one_of("经典", "S 性能", "动态"),
    "ambientColor": _color, "ambientContour": _color,
    "ambientBrightness": _percentage, "ambientSurfaceBrightness": _percentage,
    "ambientContourBrightness": _percentage,
}
_EQUALIZER = {
    **dict.fromkeys(("BASS", "TREBLE", "SUBWOOFER", "BALANCE", "FADER"), _number(-9, 9)),
    "SURROUND": _number(0, 9), "GALA": _number(0, 7),
    "THREE_D": _one_of("OFF", "LOW", "MID", "HIGH"),
    "SOUND_FOKUS": _one_of("POSITION1", "POSITION2", "POSITION3", "POSITION4"),
}
_INDIVIDUAL = {
    "individual_driveTrain": _one_of("efficient", "automatic", "sportive"),
    "individual_powerSteeringAssist": _one_of("comfortable", "automatic", "sportive"),
    "individual_chassis": _one_of("comfortable", "automatic", "sportive"),
}
_CONTENT = {
    **dict.fromkeys(("0", "2", "5"), _one_of(
        "blankLine", "consumptionData", "averageSpeed", "drivingTime", "distance", "date"
    )),
    **dict.fromkeys(("1", "6"), _one_of("tachometer", "powermeter", "powermeterAndTachometer")),
    "4": _one_of("date", "consumptionData", "shortTermData", "longTermData", "engineData", "tyrePressureMonitor"),
}
_MMI = {
    "language": _one_of("zh_CN", "ja_JP", "en_GB", "de_DE"),
    "brightness": _number(0, 10),
    "feedback": lambda v: _fields(v, {"status": _one_of("ON", "OFF"),
                                      "intensity": _one_of("SOFT", "MEDIUM", "NORMAL")}),
    "equalizer": lambda v: _fields(v, _EQUALIZER),
    "individual": lambda v: _fields(v, _INDIVIDUAL),
    "ambientProfile": lambda v: type(v) is int and v in (1, 2, 3, 4, 5, 6, 7, 9),
    "additionalContent": lambda v: _fields(v, _CONTENT),
    "traffic": lambda v: type(v) is bool,
}


def _config(config):
    required = {"mode", "model", "region", "steering", "power", "equipment"}
    if not isinstance(config, dict) or config.keys() != required:
        return False
    equipment = config["equipment"]
    if (not isinstance(equipment, dict) or equipment.keys() != _EQUIPMENT
            or not all(type(v) is bool for v in equipment.values())):
        return False
    return (
        config["mode"] in ("full", "model", "custom")
        and type(config["model"]) is int and 10000 <= config["model"] <= 99999
        and config["region"] in ("CN", "US", "DE", "JP")
        and config["steering"] in ("left", "right")
        and config["power"] in ("ice", "phev", "ev")
        and not (equipment["rs"] and equipment["monitor"])
        and (not equipment["camera"] or equipment["parking"])
        and (config["power"] != "ice" or not equipment["etron"])
        and (config["power"] != "phev" or not equipment["efficiency"])
    )


def decode(data: bytes) -> dict:
    """HTTP 输入和本地档案共用的结构及范围检查，车型可用性由当前固件目录核验"""
    if len(data) > LIMIT:
        raise ValueError("车辆档案超过 64 KiB")
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("车辆档案不是有效的 UTF-8 JSON") from exc
    if (not isinstance(doc, dict) or doc.keys() != {"version", "revision", "active", "profiles"}
            or type(doc["version"]) is not int or doc["version"] != 1
            or type(doc["revision"]) is not int or not 0 <= doc["revision"] < 2**53 - 1
            or not isinstance(doc["profiles"], list) or not 1 <= len(doc["profiles"]) <= 12):
        raise ValueError("车辆档案格式或数量无效")
    names = set()
    for profile in doc["profiles"]:
        if not isinstance(profile, dict) or profile.keys() != {"name", "config", "vehicle", "mmi"}:
            raise ValueError("档案字段无效")
        name = profile["name"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 32 or name.strip() != name
                or not name.isprintable() or name in names):
            raise ValueError("档案名称无效或重复")
        names.add(name)
        if not _config(profile["config"]) or not _fields(profile["vehicle"], _VEHICLE):
            raise ValueError("车辆配置或模拟装备无效")
        if not _fields(profile["mmi"], _MMI):
            raise ValueError("MMI 偏好无效")
    if not isinstance(doc["active"], str) or doc["active"] not in names:
        raise ValueError("当前档案不存在")
    return doc


class Conflict(Exception):
    """多个标签页或本机实例不能用过期内容覆盖新版本"""


@contextmanager
def _writer(path):
    # 仅锁定独立的锁文件，允许原子替换 JSON，也不在进程异常退出后留下死锁
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a+b") as lock:
        try:
            if sys.platform == "win32":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Conflict("其他实例正在保存档案，请刷新后再试") from exc
        yield


def read(path: Path | None) -> dict:
    empty = {"version": 1, "revision": 0, "active": "", "profiles": []}
    if path is None:
        return {**empty, "disabled": True}
    try:
        with path.open("rb") as source:
            return decode(source.read(LIMIT + 1))
    except FileNotFoundError:
        return empty


def save(path: Path, doc: dict) -> dict:
    """调用方先使用 decode 校验，持锁核对版本后一次替换完整档案"""
    with _writer(path):
        if read(path)["revision"] != doc["revision"]:
            raise Conflict("其他页面已修改档案，请刷新后再试")
        result = {**doc, "revision": doc["revision"] + 1}
        data = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(data) > LIMIT:
            raise ValueError("车辆档案超过 64 KiB")
        temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        temporary = Path(temp.name)
        try:
            with temp:
                temp.write(data)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return result
