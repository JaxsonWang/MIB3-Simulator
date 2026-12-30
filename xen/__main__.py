"""命令行入口：验证 MIB3 原厂 Xen 4.8.0 + 双域 Linux 4.4.36 启动与核心服务"""

import argparse
from pathlib import Path
import subprocess
import sys

from .package import load_package
from .runner import UI_LINK_NAMES, VerificationReport, run_bench


def _print_report(report: VerificationReport) -> None:
    def mark(ok: bool) -> str:
        return "通过" if ok else "未通过"

    print(f"发行版 {report.release} 槽位 {report.slot}")
    print(f"运行环境 {report.qemu_version}，耗时 {report.elapsed_sec:.1f}s，结束原因 {report.reason}")
    print(f"M1 双域 4.4.36 与原厂 wahrheit 挂载: {mark(report.m1_ok)}")
    print(
        f"  Xen4.8.0={mark(report.xen_480)} "
        f"Dom0={mark(report.dom0_started)} "
        f"IVI4.4.36={mark(report.domu_4436)} "
        f"根卷(/,ro)={mark('mount_root_ok' in report.markers)} "
        f"GPL(/gpl,ro)={mark('mount_gpl_ok' in report.markers)} "
        f"INIT_DONE={mark(report.init_done_serial and 'challenge_exe_ok' in report.markers)} "
        f"无内核崩溃={mark(not report.panic_detected)}"
    )
    print(f"M2 原厂应用盘与 UI 资源只读挂载: {mark(report.m2_ok)}")
    index_info = f"{report.opt_index_bytes} B" if report.opt_index_bytes is not None else "未读取"
    ui_ok = sum(1 for name in UI_LINK_NAMES if f"ui_link_ok {name}" in report.markers)
    print(
        f"  /opt(ro)={mark('mount_opt_ok' in report.markers)} "
        f"index.html={index_info} "
        f"/mnt/hmi_ui_res(ro)={mark('mount_ui_res_ok' in report.markers)} "
        f"UI 链接={ui_ok}/{len(UI_LINK_NAMES)}"
    )
    print(f"M3 原厂 IVI 服务与本地 VIWI 应答: {mark(report.m3_ok)}")
    nft_state = "就绪" if "nft_wait_ok" in report.markers else ("超时" if "nft_wait_timeout" in report.markers else "未知")
    print(
        f"  无网卡仅回环={mark('loopback_only' in report.markers)} "
        f"nft等待={nft_state} "
        f"servicemgrmibhigh={mark({'servicemgr_running', 'servicemgr_alive'} <= report.markers)} "
        f"broker={mark({'broker_running', 'broker_alive'} <= report.markers)} "
        f"viwi_registry:14714={mark({'viwi_listen_ok', 'viwi_http_ok', 'viwi_alive'} <= report.markers)}"
    )
    if report.error_detail:
        print(f"QEMU 错误输出: {report.error_detail}", file=sys.stderr)
    if report.log_truncated:
        print("提示：串口留存缓冲已达 2 MiB 上限，增量验收标记未受截断影响")
    print("本次验证未连接宿主网络，未包含 AED 投射、原厂 GPU 渲染与完整 SYS Dom0 服务")


def main() -> int:
    if sys.version_info < (3, 10):
        sys.exit(f"当前 Python {sys.version.split()[0]} 版本过低，请使用 Python 3.10 或更高版本运行")
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path, help="包含 Data 和 Meta 的 MIB3 升级包根目录")
    parser.add_argument("--slot", help="指定升级包槽位，默认沿用独立 HMI 的最小槽位规则")
    parser.add_argument("--qemu", type=Path, help="指定 qemu-system-aarch64 可执行文件路径")
    parser.add_argument("--timeout", type=float, default=180.0, help="总超时秒数（30–600，含准备与启动），默认 180")
    parser.add_argument("--verify-all-chunks", action="store_true",
                        help="除 6 个启动组件外，也对 4 个大型磁盘镜像做全量 SHA-1 分块校验")
    parser.add_argument("--save-log", type=Path, help="独占新建文件保存本次客机串口采样日志（上限 2 MiB，不覆盖已有文件）")
    args = parser.parse_args()

    try:
        pkg = load_package(args.firmware, args.slot, verify_all_chunks=args.verify_all_chunks)
        report = run_bench(pkg, qemu_binary=args.qemu, timeout=args.timeout, save_log=args.save_log)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"台架启动失败，{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断并清理 QEMU 与临时目录", file=sys.stderr)
        return 130

    _print_report(report)
    return 0 if report.passed else 2


if __name__ == "__main__":
    sys.exit(main())
