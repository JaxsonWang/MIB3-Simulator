"""仅在制作首次导入镜像时收集自研组件、离线解包源码和本机转译工具"""

import csv
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, ZipFile


AED = Path(__file__).resolve().parents[1]
RUNTIME = AED.parent / "output/aed-p1"
# 原厂共享库与联动菜单同名，需核对实际打入的自研类
COMPONENTS = {
    "empty-config/empty-config.apk": "emptyconfig/EmptyConfig",
    "appinfo/appinfo.apk": "appinfo/Archive",
    "appinfo/viewer.jar": "appinfo/Viewer",
    "link/link.apk": "link/SystemUiHost",
    "link/asterix.jar": "asterix/LocalMcp",
    "link/framework/com.elektrobit.aed.appdisplay.jar": "link/DisplayLayers",
}


def local_file(path: Path, limit: int = 1 << 20) -> Path:
    minimum = 0 if path.name == "__init__.py" else 1
    if path.resolve() != path or not path.is_file() or not minimum <= path.stat().st_size <= limit:
        raise ValueError(f"缺少有效的本地构建文件 {path.name}")
    return path


def publish(source: Path, target: Path, mode: int = 0o644) -> None:
    # 只写文件内容，不继承构建机的路径、扩展属性和权限
    data = source.read_bytes()
    if any(marker in data for marker in (b"/Users/", b"/Volumes/", b"PRIVATE KEY-----")):
        raise ValueError(f"导入资源含本机路径或私有材料 {source.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(data)
    target.chmod(mode)


def stage_python(folder: Path, library: Path) -> None:
    # 只读锁定发行版的 RECORD，忽略命令行入口、原生扩展、类型桩和缓存
    for item in (AED / "requirements.txt").read_text(encoding="utf-8").splitlines():
        if not item or item.startswith("#"):
            continue
        match = re.fullmatch(r"dissect\.(extfs|cstruct|util)==([0-9]+\.[0-9]+)", item)
        if not match:
            raise ValueError(f"无法识别的离线提取依赖 {item}")
        package, version = match.groups()
        info = f"dissect_{package}-{version}.dist-info"
        required = {
            f"dissect/{package}/__init__.py",
            f"{info}/licenses/LICENSE",
            f"{info}/licenses/COPYRIGHT",
        }
        record = local_file(library / info / "RECORD")
        with record.open(encoding="utf-8", newline="") as stream:
            for name, _, size in csv.reader(stream):
                if name not in required:
                    if not re.fullmatch(rf"dissect/{package}/(?:[a-z]+/)*[a-z_0-9]+\.py", name):
                        continue
                    if name == "dissect/util/_build.py":
                        continue
                source = local_file(library / name)
                if source.stat().st_size != int(size):
                    raise ValueError(f"依赖文件尺寸与发行记录不符 {name}")
                publish(source, folder / name)
                required.discard(name)
        if required:
            raise ValueError(f"{item} 缺少源码或许可文件")


def stage_assets(folder: Path, library: Path) -> None:
    """在临时卷根生成 .seed 和 .python，失败时由镜像构建器清理整个暂存区"""
    seed = folder / ".seed"
    for name, entry in COMPONENTS.items():
        source = local_file(RUNTIME / name)
        try:
            with ZipFile(source) as archive:
                dex = archive.getinfo("classes.dex")
                marker = f"Lme/i95/mib3simulator/{entry};".encode("ascii")
                if dex.file_size > 1 << 20 or marker not in archive.read(dex):
                    raise ValueError(f"不是预期的自研组件 {name}")
        except (BadZipFile, KeyError) as error:
            raise ValueError(f"自研组件格式无效 {name}") from error
        publish(source, seed / name)

    lock = json.loads((AED / "js-tools/package-lock.json").read_bytes())
    version = lock["packages"]["node_modules/esbuild"]["version"]
    package = RUNTIME / "node_modules/esbuild"
    binary = local_file(package / "bin/esbuild", 32 << 20)
    with binary.open("rb") as stream:
        if stream.read(8) != bytes.fromhex("cffaedfe 0c000001"):
            raise ValueError("esbuild 必须是 Apple Silicon 原生可执行文件")
    result = subprocess.run([binary, "--version"], capture_output=True, text=True, check=True, timeout=10)
    if result.stdout.strip() != version:
        raise ValueError(f"请按项目锁文件准备 esbuild {version}")
    publish(binary, seed / "node_modules/.bin/esbuild", 0o755)
    publish(local_file(package / "LICENSE.md"), seed / "node_modules/esbuild/LICENSE.md")
    stage_python(folder / ".python", library.resolve(strict=True))
