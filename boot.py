"""Bounded, offline ARM64 boot test for MIB3 SWUP packages."""
import json
import re
import socket
import subprocess
import tempfile
import time
import zlib
from pathlib import Path


def extract(root, domain, variant, dest):
    if not (root / "Meta").is_dir():
        raise ValueError("请选择包含 Data 和 Meta 的升级包根目录")
    for kind, filename in (("kernel", f"kernel_{domain}.bin.swup"),
                           ("initrd", f"initramfs_{domain}.cpio.gz.swup")):
        matches = list((root / "Data").glob(f"MMX3.{kind}_{domain}_*/{variant}/**/{filename}"))
        if len(matches) != 1:
            raise ValueError(f"{filename} 分组 {variant} 找到 {len(matches)} 份，要求唯一")
        with matches[0].open("rb") as stream:
            header = stream.read(128)
            data = stream.read(64 * 1024 * 1024 + 1)
        if header[6:27] != b"___ESO_SWUP_HEADER___" or len(data) > 64 * 1024 * 1024:
            raise ValueError(f"不支持的 SWUP 文件 {filename}")
        if kind == "kernel":
            if data[56:60] != b"ARM\x64":
                raise ValueError("未识别到 ARM64 Image")
        else:
            gz = zlib.decompressobj(31)
            try:
                archive = gz.decompress(data, 64 * 1024 * 1024)
            except zlib.error as error:
                raise ValueError("初始内存盘 gzip 数据错误") from error
            if not gz.eof or not archive.startswith(b"070701"):
                raise ValueError("未识别到 gzip/newc 初始内存盘")
            data = data[:len(data) - len(gz.unused_data)]
        (dest / kind).write_bytes(data)


def run_vm(root, binary, domain, variant, seconds):
    with tempfile.TemporaryDirectory(prefix="mib3-") as folder:
        work = Path(folder)
        extract(root, domain, variant, work)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(5)
        args = [binary, "-machine", "virt,gic-version=2", "-cpu", "cortex-a57",
                "-m", "1024", "-smp", "2", "-S", "-D", "trace", "-d", "int", "-nodefaults", "-nic", "none",
                "-display", "none", "-serial", "file:serial.log", "-no-reboot",
                "-kernel", "kernel", "-initrd", "initrd", "-append",
                "console=ttyAMA0 earlycon=pl011,0x09000000 loglevel=8 panic=0",
                "-qmp", f"tcp:127.0.0.1:{listener.getsockname()[1]}"]
        print(f"启动离线 ARM64 virt，{domain}，分组 {variant}，运行 {seconds} 秒", flush=True)
        with listener, subprocess.Popen(args, cwd=work, stderr=subprocess.PIPE) as vm:
            try:
                conn, _ = listener.accept()
                with conn, conn.makefile("rb") as stream:
                    conn.settimeout(5)
                    def request(name, **kwargs):
                        conn.sendall(json.dumps(dict(execute=name, arguments=kwargs)).encode()+b"\n")
                        while True:
                            msg = json.loads(stream.readline())
                            if "error" in msg:
                                raise ValueError(msg["error"])
                            if "return" in msg:
                                return msg["return"]
                    request("qmp_capabilities")
                    request("cont")
                    time.sleep(0.03)
                    request("human-monitor-command", **{"command-line": "log none"})
                    if not request("query-status")["running"]:
                        raise ValueError("虚拟机未运行")
                    print("QEMU 已运行，正在检查内核启动状态")
                    time.sleep(seconds)
                    request("stop")
                    regs = request("human-monitor-command", **{"command-line": "info registers"})
                    request("quit")
                    vm.wait(timeout=5)
            finally:
                if vm.poll() is None:
                    vm.kill()
                    vm.wait()
                errors = vm.stderr.read(1024)
                if errors:
                    print(errors.decode(errors="replace"))
        print("虚拟机已退出")
        pc = re.search(r"PC=([0-9a-fA-F]+)", regs)
        if pc:
            print(f"CPU0 停止前 PC=0x{pc[1]}")
        with (work / "trace").open("rb") as log:
            trace = log.read(65536)
        with (work / "serial.log").open("rb") as log:
            serial = log.read(8192)
        if serial:
            print(serial.decode(errors="replace"))
        else:
            print("串口无输出")
        if trace.count(b"[Prefetch Abort]") >= 3:
            print("检测到重复取指异常 (Prefetch Abort)，未确认内核正常启动")
            return 2
        print("启动测试结束，未验证系统或 MMI 就绪")
        return 0
