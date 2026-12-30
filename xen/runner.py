"""调度标准 QEMU TCG 运行双域 4.4.36 台架并按流式串口与真实客机反馈判定 M1–M3"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import threading
import time

from .machine import MODULE_SLOTS, build_dual_dtbs
from .manifest import SWUP_HEADER_SIZE
from .package import BootPackage


# 4 个只读 virtio-blk 磁盘分别对应 /dev/vda..vdd，bus 序号从 31 递减以固定探测顺序
DISK_BUS_INDICES = (31, 30, 29, 28)
UI_LINK_NAMES = ("esel", "i18n", "icons", "decorators")
MAX_LOG_RETAIN_BYTES = 2 * 1024 * 1024
MAX_PENDING_CHARS = 8192
MAX_STDERR_BYTES = 16 * 1024
DOMU_BOOTARGS = (
    "console=hvc0 xencons=tty loglevel=6 rdinit=/lab/preinit "
    "root=/dev/vda ro rootwait gplpart=/dev/vdb swiotlb=2048 nr_cpus=1 maxcpus=1 "
    "initcall_blacklist=pcie_init,s3c24xx_serial_modinit,s3c64xx_spi_init,i2c_adap_exynos5_init"
)

_MARKER_RE = re.compile(r"(?:^|\(d1\)\s*)XENLAB\s+(.+)$")


@dataclass
class _SerialState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    markers: set[str] = field(default_factory=set)
    opt_index_bytes: int | None = None
    panic: bool = False
    xen_480: bool = False
    dom0_built: bool = False
    dom0_wahrheit: bool = False
    domu_4436: bool = False
    init_done_serial: bool = False
    pending: str = ""
    retained: bytearray = field(default_factory=bytearray)
    retained_truncated: bool = False

    def feed_bytes(self, chunk: bytes) -> None:
        with self.lock:
            if len(self.retained) < MAX_LOG_RETAIN_BYTES:
                room = MAX_LOG_RETAIN_BYTES - len(self.retained)
                self.retained.extend(chunk[:room])
                if len(chunk) > room:
                    self.retained_truncated = True
            else:
                self.retained_truncated = True

            text = self.pending + chunk.decode("utf-8", "replace").replace("\r", "")
            lines = text.split("\n")
            tail = lines.pop()
            for line in lines:
                self._process_line(line)
            # 防止客机持续输出无换行字符导致单行缓冲无限增长
            if len(tail) > MAX_PENDING_CHARS:
                self._process_line(tail[:MAX_PENDING_CHARS])
                self.pending = ""
            else:
                self.pending = tail

    def flush(self) -> None:
        with self.lock:
            if self.pending:
                self._process_line(self.pending)
                self.pending = ""

    def snapshot(self) -> tuple[bool, bool, bool, bool]:
        with self.lock:
            return (
                self.panic,
                "probe_done" in self.markers,
                self.xen_480 and self.domu_4436,
                self.init_done_serial,
            )

    def _process_line(self, line: str) -> None:
        if "Kernel panic" in line or "Panic on CPU" in line:
            self.panic = True
        if "(XEN)" in line and "Xen version 4.8.0" in line:
            self.xen_480 = True
        if "(XEN)" in line and "___Dom0 construction done___" in line:
            self.dom0_built = True
        stripped = line.strip()
        if stripped.startswith("[wahrheit] Version:") and not line.startswith("(d1)"):
            self.dom0_wahrheit = True
        if line.startswith("(d1)") and "Linux version 4.4.36" in line:
            self.domu_4436 = True
        if stripped == "(d1) INIT DONE":
            self.init_done_serial = True
        match = _MARKER_RE.search(line)
        if not match:
            return
        token = match.group(1).strip()
        if token.startswith("opt_index_ok bytes="):
            raw_val = token.removeprefix("opt_index_ok bytes=").strip()
            if raw_val.isdigit():
                self.opt_index_bytes = int(raw_val)
                self.markers.add("opt_index_ok")
        elif token.startswith("viwi_http_body "):
            payload = token.removeprefix("viwi_http_body ").strip()
            try:
                parsed = json.loads(payload)
            except json.JSONDecodeError:
                return
            if isinstance(parsed, dict) and parsed.get("status") == "ok":
                self.markers.add("viwi_http_ok")
        else:
            self.markers.add(token)


@dataclass(frozen=True, slots=True)
class VerificationReport:
    release: str
    slot: str
    qemu_version: str
    elapsed_sec: float
    reason: str
    panic_detected: bool
    xen_480: bool
    dom0_started: bool
    domu_4436: bool
    init_done_serial: bool
    markers: frozenset[str]
    opt_index_bytes: int | None
    log_truncated: bool = False
    error_detail: str = ""

    @property
    def m1_ok(self) -> bool:
        return (
            not self.panic_detected
            and self.xen_480
            and self.dom0_started
            and self.domu_4436
            and self.init_done_serial
            and {"mount_root_ok", "mount_gpl_ok", "challenge_exe_ok"} <= self.markers
        )

    @property
    def m2_ok(self) -> bool:
        ui_links = {f"ui_link_ok {name}" for name in UI_LINK_NAMES}
        return (
            not self.panic_detected
            and {"mount_opt_ok", "mount_ui_res_ok"} <= self.markers
            and self.opt_index_bytes is not None
            and self.opt_index_bytes > 0
            and ui_links <= self.markers
        )

    @property
    def m3_ok(self) -> bool:
        return (
            not self.panic_detected
            and {
                "loopback_only",
                "servicemgr_running",
                "servicemgr_alive",
                "broker_running",
                "broker_alive",
                "viwi_listen_ok",
                "viwi_http_ok",
                "viwi_alive",
            }
            <= self.markers
        )

    @property
    def passed(self) -> bool:
        return self.reason == "probe_done" and self.m1_ok and self.m2_ok and self.m3_ok


def resolve_qemu(binary: Path | None) -> tuple[str, str]:
    """解析并检查标准 qemu-system-aarch64 可执行文件及其 virt 虚拟板支持"""
    executable = str(binary.resolve(strict=True)) if binary else shutil.which("qemu-system-aarch64")
    if not executable:
        raise ValueError("未找到 qemu-system-aarch64，请安装标准 QEMU 或使用 --qemu 指定路径")

    def query(*args: str) -> str:
        res = subprocess.run(
            [executable, *args],
            capture_output=True,
            timeout=10,
            encoding="utf-8",
            errors="replace",
        )
        if res.returncode != 0:
            raise ValueError(f"QEMU 查询失败 ({res.returncode}) {res.stderr.strip()}")
        return res.stdout

    version_out = query("--version")
    if not version_out.startswith("QEMU emulator version"):
        raise ValueError("无法识别 QEMU 版本输出")
    machines = query("-machine", "help")
    if not any(line.split()[:1] == ["virt"] for line in machines.splitlines()):
        raise ValueError("QEMU 不支持 virt 虚拟板")
    return executable, version_out.splitlines()[0]


def _validate_save_log_path(save_log: Path, firmware_root: Path) -> Path:
    """启动前校验日志路径安全：禁止覆盖已有文件、末端符号链接或写入升级包目录"""
    if save_log.is_symlink() or save_log.exists():
        raise ValueError(f"日志目标已存在或为符号链接，拒绝覆盖 {save_log}")
    resolved_parent = save_log.parent.resolve()
    if resolved_parent == firmware_root or resolved_parent.is_relative_to(firmware_root):
        raise ValueError("禁止将串口日志保存到原厂升级包目录内")
    return resolved_parent / save_log.name


def _write_log_exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        fp = os.fdopen(fd, "wb")
    except Exception:
        os.close(fd)
        raise
    with fp:
        fp.write(data)


def _blockdev_args(dev_id: str, path: Path, offset: int, bus_idx: int) -> list[str]:
    size = path.stat().st_size - offset
    if size <= 0:
        raise ValueError(f"磁盘有效载荷长度无效 {path.name}")
    blockdev = {
        "driver": "raw",
        "node-name": dev_id,
        "offset": offset,
        "size": size,
        "read-only": True,
        "file": {"driver": "file", "filename": str(path), "read-only": True},
    }
    return [
        "-blockdev", json.dumps(blockdev, separators=(",", ":")),
        "-device", f"virtio-blk-device,drive={dev_id},bus=virtio-mmio-bus.{bus_idx}",
    ]


def _stop_process(proc: subprocess.Popen[bytes]) -> int | None:
    """停止 QEMU 并返回调用 terminate 前若已自行退出的返回码"""
    early_rc = proc.poll()
    if early_rc is not None:
        return early_rc
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
    return None


def run_bench(
    pkg: BootPackage,
    qemu_binary: Path | None = None,
    timeout: float = 180.0,
    save_log: Path | None = None,
) -> VerificationReport:
    """在隔离临时目录内启动 Xen 4.8.0 + 双域 4.4.36，通过管道流式消费串口避免磁盘日志膨胀"""
    if not 30.0 <= timeout <= 600.0:
        raise ValueError("超时时间须在 30 到 600 秒之间")
    safe_log_path = _validate_save_log_path(save_log, pkg.root) if save_log is not None else None

    total_start = time.monotonic()
    hard_deadline = total_start + timeout
    qemu, qemu_version = resolve_qemu(qemu_binary)

    with TemporaryDirectory(prefix="mib3-xen-") as tmp:
        work = Path(tmp)
        (work / "xen").write_bytes(pkg.xen)
        (work / "d0_k").write_bytes(pkg.dom0_kernel)
        (work / "d0_i").write_bytes(pkg.dom0_initrd)
        (work / "d1_k").write_bytes(pkg.domu_kernel)
        (work / "d1_i").write_bytes(pkg.domu_initrd)

        base_args = [
            qemu,
            "-machine", "virt,gic-version=2,virtualization=on",
            "-accel", "tcg",
            "-cpu", "cortex-a710,pmu=off,cntfrq=26000000",
            "-smp", "8",
            "-m", "3072",
            "-nodefaults",
            "-nic", "none",
            "-display", "none",
            "-monitor", "none",
            "-no-reboot",
            "-global", "virtio-mmio.force-legacy=true",
            *_blockdev_args("iviroot", pkg.ivi_root, SWUP_HEADER_SIZE, DISK_BUS_INDICES[0]),
            *_blockdev_args("ivilgpl", pkg.ivi_lgpl, SWUP_HEADER_SIZE, DISK_BUS_INDICES[1]),
            *_blockdev_args("iviopt", pkg.opt_ivi, SWUP_HEADER_SIZE, DISK_BUS_INDICES[2]),
            *_blockdev_args("hmiui", pkg.hmi_ui_res, 0, DISK_BUS_INDICES[3]),
        ]

        rem = hard_deadline - time.monotonic()
        if rem <= 5.0:
            raise ValueError("准备阶段已耗尽超时预算")
        dump = subprocess.run(
            [*base_args, "-serial", "none", "-machine", "dumpdtb=base.dtb"],
            cwd=work,
            capture_output=True,
            timeout=min(20.0, rem),
            encoding="utf-8",
            errors="replace",
        )
        if dump.returncode != 0 or not (work / "base.dtb").is_file():
            raise ValueError(f"QEMU dumpdtb 失败 ({dump.returncode}) {dump.stderr.strip()}")

        module_sizes = {
            "d0_k": len(pkg.dom0_kernel),
            "d0_i": len(pkg.dom0_initrd),
            "d1_k": len(pkg.domu_kernel),
            "d1_i": len(pkg.domu_initrd),
            "d1_dtb": len(pkg.domu_dtb),
        }
        virt_dtb, d1_dtb = build_dual_dtbs(
            (work / "base.dtb").read_bytes(),
            pkg.domu_dtb,
            pkg.xen,
            DISK_BUS_INDICES,
            module_sizes,
            DOMU_BOOTARGS,
        )
        (work / "virt.dtb").write_bytes(virt_dtb)
        (work / "d1_dtb").write_bytes(d1_dtb)

        loader_args: list[str] = []
        for key in ("d0_k", "d0_i", "d1_k", "d1_i", "d1_dtb"):
            addr, _ = MODULE_SLOTS[key]
            loader_args.extend(["-device", f"loader,addr={addr:#x},file={key},force-raw=on"])

        run_args = [*base_args, "-serial", "stdio", "-dtb", "virt.dtb", "-kernel", "xen", *loader_args]
        vm_start = time.monotonic()
        remaining = hard_deadline - vm_start
        if remaining <= 10.0:
            raise ValueError("启动前准备耗时过长，剩余预算不足以运行客机")
        boot_deadline = vm_start + min(max(45.0, remaining * 0.30), remaining)
        init_deadline = vm_start + min(max(135.0, remaining * 0.80), remaining)

        proc = subprocess.Popen(
            run_args,
            cwd=work,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        state = _SerialState()
        stderr_buf = bytearray()
        stdout_thread: threading.Thread | None = None
        stderr_thread: threading.Thread | None = None
        reason = "timeout"
        exited_before_stop: int | None = None

        def drain_stdout() -> None:
            stream = proc.stdout
            if stream is None:
                return
            try:
                while True:
                    chunk = stream.read(4096)
                    if not chunk:
                        break
                    state.feed_bytes(chunk)
            finally:
                stream.close()

        def drain_stderr() -> None:
            stream = proc.stderr
            if stream is None:
                return
            try:
                while True:
                    chunk = stream.read(4096)
                    if not chunk:
                        break
                    if len(stderr_buf) < MAX_STDERR_BYTES:
                        stderr_buf.extend(chunk[: MAX_STDERR_BYTES - len(stderr_buf)])
            finally:
                stream.close()

        try:
            stdout_thread = threading.Thread(target=drain_stdout, daemon=True)
            stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
            stdout_thread.start()
            stderr_thread.start()

            while True:
                now = time.monotonic()
                rc = proc.poll()
                panic, probe_done, boot_seen, init_seen = state.snapshot()

                if panic:
                    reason = "panic"
                    break
                if rc is not None:
                    reason = f"qemu_exit_{rc}"
                    break
                if now >= hard_deadline:
                    reason = "timeout"
                    break
                if probe_done:
                    reason = "probe_done"
                    break
                if not boot_seen and now >= boot_deadline:
                    reason = "boot_stage_timeout"
                    break
                if not init_seen and now >= init_deadline:
                    reason = "init_stage_timeout"
                    break
                time.sleep(0.25)
        finally:
            exited_before_stop = _stop_process(proc)
            if stdout_thread is not None:
                stdout_thread.join(timeout=5)
            elif proc.stdout is not None:
                proc.stdout.close()
            if stderr_thread is not None:
                stderr_thread.join(timeout=5)
            elif proc.stderr is not None:
                proc.stderr.close()

        state.flush()
        # 若 QEMU 在监控循环与 terminate 之间自行退出，则不得保留 probe_done 成功结论
        if reason == "probe_done" and exited_before_stop is not None:
            reason = f"qemu_exit_{exited_before_stop}"

        if safe_log_path is not None:
            _write_log_exclusive(safe_log_path, bytes(state.retained))

        error_detail = ""
        if reason.startswith("qemu_exit_") and proc.returncode != 0:
            error_detail = stderr_buf.decode("utf-8", "replace").strip()[:300]

        return VerificationReport(
            release=pkg.release,
            slot=pkg.slot,
            qemu_version=qemu_version,
            elapsed_sec=time.monotonic() - total_start,
            reason=reason,
            panic_detected=state.panic,
            xen_480=state.xen_480,
            dom0_started=state.dom0_built and state.dom0_wahrheit,
            domu_4436=state.domu_4436,
            init_done_serial=state.init_done_serial,
            markers=frozenset(state.markers),
            opt_index_bytes=state.opt_index_bytes,
            log_truncated=state.retained_truncated,
            error_detail=error_detail,
        )
