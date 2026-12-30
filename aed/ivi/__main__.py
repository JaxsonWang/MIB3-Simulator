"""运行一个无磁盘、无网卡、进程结束即销毁的原厂 Asterix 通信台架"""

import argparse
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "output/aed-p1/ivi"
PROGRAMS = "sys-broker display input touch-source hmi-test mcp viwi video host aed-broker remote hal".split()
LINKS = {
    "loopback": "客机仅有回环接口",
    "tcp host sys-broker 21100": "4420 转发器连接 SYS broker",
    "tcp remote aed-broker 21000": "0412 转发器连接 AED broker",
    "tcp remote host 14752": "0412 与 4420 转发器在 14752 上的双端套接字匹配",
    "host-ack": "4420 转发器收到 RSTP 初始化应答",
    "remote-ack": "0412 转发器收到 RSTP 初始化应答",
    "host-alive": "4420 原厂转发器收到 RSTP 心跳",
    "remote-alive": "0412 原厂转发器收到 RSTP 心跳",
    "tcp video sys-broker 21100": "4420 视频接收进程连接 SYS broker",
    "video-listen": "视频接收进程监听 4573",
    "input-broker": "SYS 输入管理器连接 broker",
    "mcp-broker": "SYS VIWI 桥接进程连接 broker",
    "display-broker": "SYS 显示管理器连接 broker",
    "hal-rudi": "RemoteTouch 完成 RUDI 初始化",
    "touch-sequence": "原厂 mcp_touchserver 依次解析了主屏的三个固定测试坐标",
}
LIMITS = {
    "rsc-wait": "显示管理器等待 RSC 持久化配置",
    "hmi-wait": "HMI 测试接收端报告正在等待 HID 连接",
    "hal-suspended": "RemoteTouch 尚未初始化输入设备，处于挂起状态",
    "hal-device-error": "RemoteTouch 创建输入设备失败",
    "tee-missing": "当前 Linux 客机缺少车机 TEE 加密驱动",
    "hdcp-failed": "HDCP 初始化失败",
    "video-no-peer": "视频接收进程未确认 AED 对端",
}


def package_vm(work: Path, runtime: Path, args: argparse.Namespace) -> Path:
    from .images import prepare

    root = work / "root"
    root.mkdir()
    slot = prepare(root, args.firmware, args.system, args.vendor, args.slot)
    print(f"已从 4420 槽位 {slot} 和 AED 镜像准备本次台架", flush=True)
    for prefix in (root, root / "sysroot"):
        for folder in ("dev", "sys", "proc", "run", "tmp", "var/log", "var/run", "vm", "opt", "bin"):
            (prefix / folder).mkdir(parents=True, exist_ok=True)
    vm = root / "vm"
    shutil.copyfile(HERE / "init.sh", root / "init")
    (root / "init").chmod(0o555)
    for name in ("busybox", "evdev.ko", "uinput.ko", "binder_linux.ko"):
        shutil.copyfile(runtime / name, vm / name)
    (vm / "busybox").chmod(0o555)
    (vm / "sh").symlink_to("busybox")
    # 仅使用 Go 标准库，编译不联网，不污染用户的全局缓存
    env = dict(os.environ, GOCACHE=str(OUTPUT / "go-cache"), GOOS="linux", GOARCH="arm64",
               CGO_ENABLED="0", GOENV="off", GOPROXY="off", GOWORK="off", GOTOOLCHAIN="local")
    subprocess.run(["go", "build", "-trimpath", "-ldflags=-s -w", "-o", vm / "observe", HERE / "observe.go"],
                   env=env, check=True, timeout=150)
    # 外层工作目录始终私有，内存盘内的普通用户需要能遍历目录
    for folder in root.rglob("*"):
        if folder.is_dir():
            folder.chmod(0o755)
    root.chmod(0o755)
    initrd = work / "guest.cpio"
    subprocess.run(["bsdtar", "--format=newc", "--uid", "0", "--gid", "0", "-cf", initrd, "."],
                   cwd=root, check=True, timeout=40)
    return initrd


def run_vm(args: argparse.Namespace, initrd: Path) -> set[str]:
    acceleration = ["-accel", args.accel, "-cpu", "host" if args.accel == "hvf" else "max"]
    command = [
        args.qemu, "-machine", "virt,highmem=off", *acceleration,
        "-smp", "2", "-m", "1024", "-nodefaults", "-display", "none", "-monitor", "none",
        "-serial", "stdio", "-nic", "none", "-no-reboot",
        "-kernel", args.runtime / "linux", "-initrd", initrd,
        "-append", "console=ttyAMA0 rdinit=/init loglevel=4 panic=1",
    ]
    # 固件日志留在客机，宿主只接收监测程序的阶段标记
    with (initrd.parent / "console.log").open("w+b") as output:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=output, check=True, timeout=90)
        output.seek(0)
        lines = output.read(128 << 10).decode(errors="replace").splitlines()
    return {line[4:] for line in lines if line.startswith("LAB ")}


def summary(seen: set[str]) -> bool:
    if "end" not in seen or "init-error" in seen or "observer-error" in seen:
        raise RuntimeError("台架未完成采样，请检查 BusyBox 与 Linux 内核、模块的架构及版本")
    missing = [name for name in PROGRAMS if "process " + name not in seen]
    print(f"进程存活 {len(PROGRAMS) - len(missing)}/{len(PROGRAMS)}")
    if missing:
        print("未观察到的进程 " + ", ".join(missing))
    for flag, text in LINKS.items():
        print(("已确认 " if flag in seen else "未确认 ") + text)
    if "touch-send-error" in seen and "touch-sequence" not in seen:
        print("限制 客机未能完成本地触摸测试请求")
    for flag, text in LIMITS.items():
        if flag in seen:
            print("限制 " + text)
    print(("已观察到" if "hmi-event" in seen else "未观察到") + " 4420 HMI 测试接收端收到匹配的触点")
    print("固定触点仅在无网客机内产生，本次未验证 AED 终端投递、受保护视频或 Android 窗口合成")
    return not missing and LINKS.keys() <= seen


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path, help="4420 升级包目录")
    parser.add_argument("system", type=Path, help="0412 system 原始 ext4")
    parser.add_argument("vendor", type=Path, help="0412 vendor 原始 ext4")
    parser.add_argument("--slot", help="与独立 HMI 相同的应用槽位")
    parser.add_argument("--runtime", type=Path, required=True, help="Linux 内核、模块与 BusyBox 所在目录")
    parser.add_argument("--qemu", default="qemu-system-aarch64", help="QEMU ARM64 可执行文件")
    parser.add_argument("--accel", choices=("hvf", "tcg"), default="hvf")
    args = parser.parse_args()
    if find_spec("elftools") is None or find_spec("dissect") is None:
        parser.error("请先安装 aed/ivi/requirements.txt 中的镜像工具")
    from dissect.extfs.exceptions import Error
    from elftools.common.exceptions import ELFError
    try:
        OUTPUT.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=OUTPUT) as temp:
            initrd = package_vm(Path(temp), args.runtime, args)
            return 0 if summary(run_vm(args, initrd)) else 2
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError, Error, ELFError, EOFError) as exc:
        print(f"台架失败，{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
