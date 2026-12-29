"""只读检查 MIB3 升级包目录和本机 QEMU，不启动固件"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def inspect_package(root: Path) -> None:
    for name in ("Data", "Meta"):
        if not (root / name).is_dir():
            raise ValueError(f"缺少 {name} 目录，请选择解压后的升级包根目录")

    groups = {
        "内核": [],
        "设备树": [],
        "初始内存盘": [],
        "文件系统": [],
        "其他": [],
    }
    for entry in sorted((root / "Data").iterdir()):
        name = entry.name.lower()
        if not name.startswith("mmx3.") or not entry.is_dir():
            continue
        if name.startswith("mmx3.kernel_"):
            group = "设备树" if "_dtb" in name else "内核"
        elif name.startswith("mmx3.initrd_"):
            group = "初始内存盘"
        elif name.startswith("mmx3.fs_"):
            group = "文件系统"
        else:
            group = "其他"
        groups[group].append(entry.name)

    if not any(groups.values()):
        raise ValueError("Data 下未找到 MMX3.* 组件目录，当前无法识别此布局")

    print("仅列出组件目录，未验证文件完整性或启动能力")
    for group, entries in groups.items():
        print(f"{group} ({len(entries)})")
        for name in entries:
            print(f"  {name}")


def check_qemu(binary: Path | None) -> None:
    executable = binary.resolve(strict=True) if binary else shutil.which("qemu-system-aarch64")
    if not executable:
        raise ValueError("未找到 qemu-system-aarch64，请用 --binary 指定可执行文件")

    def query(*args: str) -> str:
        result = subprocess.run(
            [executable, *args], capture_output=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        if result.returncode:
            raise ValueError(f"QEMU 查询失败 ({result.returncode}) {result.stderr.strip()}")
        return result.stdout

    version = query("--version")
    if not version.startswith("QEMU emulator version"):
        raise ValueError("无法识别 QEMU 版本输出")
    print(version.splitlines()[0])
    machines = query("-machine", "help")
    if not any(line.split()[:1] == ["virt"] for line in machines.splitlines()):
        raise ValueError("未找到 virt 虚拟板")
    print("已找到 virt 虚拟板，未启动虚拟机")


def main() -> int:
    # Windows 将输出重定向到管道时，默认代码页可能无法表示中文
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="列出升级包中的 MMX3 组件目录")
    inspect.add_argument("root", type=Path, help="包含 Data 和 Meta 的目录")
    qemu = commands.add_parser("qemu", help="检查 QEMU 版本与 virt 虚拟板")
    qemu.add_argument("--binary", type=Path, help="本机 qemu-system-aarch64 可执行文件路径")
    args = parser.parse_args()

    try:
        if args.command == "inspect":
            inspect_package(args.root)
        else:
            check_qemu(args.binary)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"检查失败，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
