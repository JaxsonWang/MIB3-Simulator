"""检查 MIB3 升级包与 QEMU 环境，或在浏览器中运行离线 HMI"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


if __name__ == "__main__" and sys.version_info < (3, 10):
    sys.exit(f"当前 Python {sys.version.split()[0]} 版本过低，请使用 Python 3.10 或更高版本运行")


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
    hmi = commands.add_parser("hmi", help="从本机升级包启动离线 HMI，不启动完整固件")
    hmi.add_argument("root", type=Path, nargs="?", help="包含 Data 和 Meta 的目录，省略时弹窗选择")
    hmi.add_argument("--slot", help="选择升级包中的 IVI 槽位")
    hmi.add_argument("--port", type=int, default=0, help="本机 HTTP 端口，默认自动选择")
    hmi.add_argument("--aed", action="store_true", help="直接打开离线 AED 页，不启动虚拟机")
    hmi.add_argument("--no-browser", action="store_true", help="只打印访问地址，不自动打开浏览器")
    audit = commands.add_parser("audit", help="离线遍历原厂车型和菜单，保存截图与报告")
    audit.add_argument("root", type=Path, help="包含 Data 和 Meta 的升级包根目录")
    audit.add_argument("--slot", help="选择升级包中的 IVI 槽位")
    audit.add_argument("--scope", choices=("all", "matrix", "menus"), default="all",
                       help="全部检查、车型矩阵或多级菜单，默认全部")
    audit.add_argument("--model", type=int, action="append", help="只检查指定车型编号，可重复，仅用于矩阵")
    audit.add_argument("--jobs", type=int, default=4, choices=range(1, 9), help="并发浏览器页面数，默认 4")
    audit.add_argument("--max-depth", type=int, default=5, choices=range(1, 9), help="菜单遍历深度，默认 5")
    audit.add_argument("--browser", choices=("chrome", "msedge", "chromium"), default="chrome",
                       help="使用已安装的 Chrome、Edge 或 Playwright Chromium")
    run = commands.add_parser("run", help="离线限时试启动原厂内核和初始内存盘")
    run.add_argument("root", type=Path)
    run.add_argument("--domain", choices=("domuli", "dom0sl"), default=None)
    run.add_argument("--variant", choices=("9", "11", "12", "13"), default="11")
    run.add_argument("--seconds", type=int, default=5, help="运行秒数（1 到 300）")
    run.add_argument("--binary", type=Path, help="qemu-system-aarch64 可执行文件")
    run.add_argument("--xen", action="store_true", help="通过固件 Xen 试启动 dom0sl")
    run.add_argument("--verbose", action="store_true", help="显示 Xen 串口日志（最多 1 MiB）")
    run.add_argument("--dual", action="store_true", help="同时引导 Xen、Dom0 与 IVI，连接只读 IVI 根镜像")
    args = parser.parse_args()
    if args.command == "run":
        args.xen = args.xen or args.dual
        if args.xen and args.domain == "domuli":
            parser.error("--xen 只支持 dom0sl")
        if args.verbose and not args.xen:
            parser.error("--verbose 需要 --xen")
        args.domain = args.domain or ("dom0sl" if args.xen else "domuli")


    try:
        if args.command == "inspect":
            inspect_package(args.root)
        elif args.command == "run":
            from boot import run_vm
            if not 1 <= args.seconds <= 300:
                raise ValueError("运行时间必须在 1 到 300 秒之间")
            binary = args.binary or shutil.which("qemu-system-aarch64")
            if not binary:
                raise ValueError("请用 --binary 指定 QEMU 路径")
            binary = Path(binary).resolve(strict=True)
            if binary.suffix.lower() == ".cmd":
                # 本机 MSYS2 入口，直接管理 QEMU 子进程，避免退出时遗留虚拟机
                binary = (binary.parent.parent / "msys64/ucrt64/bin/qemu-system-aarch64.exe").resolve(strict=True)
            if args.xen:
                from xen_boot import xen_boot
                return xen_boot(args.root, binary, args.variant, args.seconds, args.verbose, args.dual)
            return run_vm(args.root, binary, args.domain, args.variant, args.seconds)
        elif args.command == "qemu":
            check_qemu(args.binary)
        elif args.command == "audit":
            if args.scope == "menus" and args.model:
                parser.error("--model 仅用于车型矩阵，不能与 --scope menus 一起使用")
            from hmi.audit.runner import run_audit

            return run_audit(args)
        else:
            from hmi.server import run_hmi

            run_hmi(args.root, args.slot, args.port, not args.no_browser, aed=args.aed)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        action = "启动失败" if args.command == "hmi" else "检查失败"
        print(f"{action}，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
