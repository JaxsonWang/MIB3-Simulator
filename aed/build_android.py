"""AED 离线菜单和空配置两个测试组件共用的本地编译步骤"""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile


def compile_dex(sources: tuple[Path, ...], android: Path, tools: Path, work: Path, destination: Path) -> None:
    """从自有 Java 源码生成 DEX，目标为 JAR 或临时工作目录"""
    classes = work / "classes"
    classes.mkdir()
    subprocess.run(
        ["javac", "--release", "8", "-encoding", "UTF-8", "-cp", android,
         "-d", classes, *sorted(file for source in sources for file in source.rglob("*.java"))],
        check=True, timeout=60,
    )
    subprocess.run(
        [tools / "d8", "--lib", android, "--min-api", "28", "--output", destination,
         *sorted(classes.rglob("*.class"))],
        check=True, timeout=60,
    )


def build_component(description: str, target: Path, build: Callable[[Path, Path, Path], None]) -> int:
    """使用独立临时目录，只有构建与验证都通过才替换对应产物"""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--sdk", type=Path, default=os.environ.get("ANDROID_HOME"),
                        help="本机 Android 开发 SDK 的路径，默认使用 ANDROID_HOME")
    args = parser.parse_args()
    if args.sdk is None:
        parser.error("请指定 --sdk 或设置 ANDROID_HOME")
    android = args.sdk / "platforms" / "android-28" / "android.jar"
    tools = args.sdk / "build-tools" / "36.0.0"
    try:
        if not android.is_file():
            raise FileNotFoundError(f"SDK 缺少 {android}")
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as work:
            artifact = Path(work) / target.name
            build(android, tools, artifact)
            artifact.replace(target)
    except (OSError, ValueError, subprocess.SubprocessError, BadZipFile) as error:
        print(f"{target.name} 构建失败，{error}", file=sys.stderr)
        return 1
    print(f"已构建至 {target}")
    return 0
