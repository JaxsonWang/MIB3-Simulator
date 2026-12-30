"""源码默认使用本项目的专用 AVD，镜像启动器只在本次进程内指定已准备的资源根"""

import os
from pathlib import Path


RUNTIME_ENV = "MIB3_AED_RUNTIME"
PORT = 46142


def runtime_root() -> Path:
    selected = os.environ.get(RUNTIME_ENV)
    if selected is None:
        return Path(__file__).resolve().parents[1] / "output" / "aed-p1"
    root = Path(selected)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("联动资源目录须为本机已有的绝对路径")
    return root.resolve()
