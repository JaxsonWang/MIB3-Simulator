"""配对同一发行版的应用与 UI 镜像，仅公开原厂 Web HMI 对应的文件"""

from contextlib import ExitStack
import os
from pathlib import Path
import re
import stat

from .tffs import File, Tffs


APP = "MMX3.fs_opt_ivi_"
UI = "HmiRes.UI_"
MOUNTS = {"esel", "i18n", "icons", "decorators"}


def _children(directory: Path):
    with os.scandir(directory) as children:
        for index, child in enumerate(children):
            if index >= 4096:
                raise ValueError("升级包单层目录项超过 4096 个")
            yield Path(child.path)


def _slots(directory: Path) -> dict[str, Path]:
    return {
        path.name: path for path in _children(directory)
        if re.fullmatch(r"0|[1-9][0-9]{0,8}", path.name) and path.is_dir()
    }


def _select(root: Path, slot: str | None) -> tuple[str, str, Path, Path]:
    data = root.resolve() / "Data"
    if not data.is_dir():
        raise ValueError("请选择包含 Data 的升级包根目录")
    names = {path.name for path in _children(data) if path.is_dir()}
    app_releases = {name.removeprefix(APP) for name in names if name.startswith(APP)}
    ui_releases = {name.removeprefix(UI) for name in names if name.startswith(UI)}
    releases = (app_releases & ui_releases) - {""}
    if not releases:
        raise ValueError("未找到同一发行版的 MMX3.fs_opt_ivi 与 HmiRes.UI")
    if len(releases) != 1:
        raise ValueError("存在多个 HMI 发行版，请使用仅含一套版本的升级包")
    release = releases.pop()
    apps = _slots(data / (APP + release))
    resources = _slots(data / (UI + release))
    if not apps:
        raise ValueError("未找到应用镜像槽")
    # 默认只选择一个完整应用目录，不在不同槽之间拼接或重试
    if slot is None:
        slot = min(apps, key=int)
    if slot not in apps:
        raise ValueError(f"无此应用槽，可用槽为 {', '.join(sorted(apps, key=int))}")
    ui = resources.get(slot, resources.get("0"))
    if ui is None:
        raise ValueError("未找到同槽 UI 资源或公共资源槽 0")
    images = [
        path for path in _children(apps[slot])
        if re.fullmatch(r"opt_ivi_[A-Za-z0-9_-]+\.img\.swup", path.name)
    ]
    if len(images) != 1:
        raise ValueError("所选应用槽须恰好包含一个 opt_ivi_*.img.swup")
    app = images[0]
    res = ui / "hmi_ui_res.img"
    for path in (app, res):
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"镜像缺失或路径包含符号链接 {path.name}")
    return release, slot, app, res


def _index(app: Tffs, resources: Tffs) -> dict[str, File]:
    files = {}
    links = set()
    for name, item in app.walk(("hmi", "ui", "app")):
        if stat.S_ISREG(item.mode):
            files[name] = app.file(item)
        elif stat.S_ISLNK(item.mode):
            expected = f"/mnt/hmi_ui_res/{name}".encode()
            if (
                name not in MOUNTS
                or item.size != 4 + len(expected)
                or app.file(item).read()[4:] != expected
            ):
                raise ValueError("未知的 HMI 挂载链接")
            links.add(name)
        elif not stat.S_ISDIR(item.mode):
            raise ValueError("不支持的 HMI 应用文件类型")
    if links != MOUNTS or "index.html" not in files:
        raise ValueError("缺少 HMI 入口或资源挂载链接")

    mounted = set()
    for name, item in resources.walk():
        if name in links and stat.S_ISDIR(item.mode):
            mounted.add(name)
        elif name.partition("/")[0] not in links or "/" not in name:
            raise ValueError("UI 镜像存在未挂载的资源")
        elif stat.S_ISREG(item.mode):
            files[name] = resources.file(item)
        elif not stat.S_ISDIR(item.mode):
            raise ValueError("不支持的 UI 资源文件类型")
    if mounted != links:
        raise ValueError("UI 资源目录不完整")
    return files


class Firmware:
    """只读 HMI 索引，使用 with 或在所有请求结束后调用 close()"""

    def __init__(self, root: Path, slot: str | None = None):
        with ExitStack() as stack:
            self.release, self.slot, app, res = _select(root, slot)
            self._files = _index(Tffs(app, stack), Tffs(res, stack))
            self.count = len(self._files)
            self._stack = stack.pop_all()

    def read(self, name: str) -> bytes:
        """精确匹配不带前导斜线的相对路径，不访问宿主文件系统"""
        if name not in self._files:
            raise FileNotFoundError(name)
        return self._files[name].read()

    def close(self):
        self._stack.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
