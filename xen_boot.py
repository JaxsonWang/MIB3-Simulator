"""Offline Xen/Dom0 diagnostic on the QEMU virt board."""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import ivi_guest
from boot import extract


def archive_serial(source):
    if os.environ.get("MIB3_SERIAL_LOG") != "1" or not source.is_file():
        return
    try:
        folder = Path(__file__).resolve().parent / ".local"
        folder.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix="serial-", suffix=".log", delete=False) as output:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, output)
        print(f"原始串口日志已保存 {output.name}")
    except OSError as exc:
        print(f"保存串口日志失败 {exc}")


def make_tree(work, base, dtc, dual=False):
    subprocess.run([*base, "-machine", "dumpdtb=base.dtb"], cwd=work,
                   check=True, timeout=15)
    subprocess.run([dtc, "-q", "-I", "dtb", "-O", "dts", "-o", "base.dts", "base.dtb"],
                   cwd=work, check=True, timeout=10)
    tree = work / "base.dts"
    # This Xen builds Dom0 memory reg tuples with two address cells and one size cell.
    # Re-encode only direct children of the QEMU root. Nested buses have their own format.
    def convert(match):
        cells = match[1].split()
        if len(cells) % 4 or any(int(x, 0) for x in cells[2::4]):
            raise ValueError("无法转换 virt 设备地址")
        return "\t\treg = <" + " ".join(x for i, x in enumerate(cells) if i % 4 != 2) + ">;"
    source = re.sub(r"^\t\treg = <([^>]+)>;", convert, tree.read_text(encoding="utf8"), flags=re.M)
    if dual:
        source = ivi_guest.map_device(work, source, dtc)
    tree.write_text(source, encoding="utf8")
    # Xen 4.8 expects two address cells for CPU reg. Only edit the generated board.
    with (work / "base.dts").open("a", encoding="ascii") as out:
        out.write("""
&{/} {
    #size-cells = <1>;
    reserved-memory {
        #address-cells = <2>;
        #size-cells = <1>;
        ranges;
        /* Xen adds its own xen-shmem child here. */
    };
    exynos-pm {
        compatible = "samsung,exynos-pm";
        reg-names = "gpio_alive_base", "gicd_ispendrn_base";
        num-eint = <24>;
        num-gic = <16>;
        suspend_mode_idx = <8>;
        suspend_psci_idx = <0x85>;
    };
    exynos_suspend {
        compatible = "samsung,exynos-suspend";
        wakeup-count = <1>;
        wakeup-irq0 = <3>;
    };
};
&{/cpus} {
    #address-cells = <2>;
    /delete-node/ cpu-map;
    /* Model two scheduling groups on the four virtual CPUs. */
    hmp {
        up_threshold = <0x20c>;
        down_threshold = <0xd6>;
        semiboost_up_threshold = <0xfe>;
        semiboost_down_threshold = <0xa3>;
        bootboost-duration-us = <0x2625a00>;
        slow_cpu_mask = "0-1";
        fast_cpu_mask = "2-3";
        down_compensation_timeout = <0x1e>;
        down_compensation_high_freq = <0x130b00>;
        down_compensation_mid_freq = <0x101148>;
        down_compensation_low_freq = <0xcb200>;
        hmp_up_compst_ratio = <0x200>;
        hmp_down_compst_ratio = <0x800>;
        little-id = <0x01>;
    };
};
""")
        for i in range(8 if dual else 4):
            out.write(f"&{{/cpus/cpu@{i}}} {{ reg = <0 {i}>; }};\n")
        out.write("""
&{/chosen} {
    #address-cells = <2>;
    #size-cells = <2>;
    xen,xen-bootargs = "dom0_mem=512M dom0_max_vcpus=4 loglvl=all console=dtuart dtuart=/pl011@9000000 noreboot";
    xen,dom0-bootargs = "console=hvc0 earlycon=xen loglevel=8 pmic_info=3 root=/dev/sda8 rootwait rootfstype=ext4 ro";
""")
        for name, kind, address in (("kernel", "zimage", "44000000"), ("initrd", "initrd", "47000000")):
            size = (work / name).stat().st_size
            if size > 0x3000000:
                raise ValueError("启动模块超出预留空间")
            out.write(f'    module@{address} {{ compatible = "xen,linux-{kind}", "xen,multiboot-module"; '
                      f'reg = <0 0x{address} 0 {size}>; }};\n')
        if dual:
            ivi_guest.add_modules(work, out)
        out.write("};\n")
    if dual:
        extra = "domU_mem=1,512M domU_max_vcpus=1,1 domU_dtb_load=1 dom_vcpu_pins=0,0x00050406 dom_vcpu_pins=1,0x01 sched=credit2"
        tree.write_text(tree.read_text(encoding="utf8").replace("dom0_max_vcpus=4", "dom0_max_vcpus=4 " + extra), encoding="utf8")
    subprocess.run([dtc, "-q", "-I", "dts", "-O", "dtb", "-o", "virt.dtb", "base.dts"],
                   cwd=work, check=True, timeout=10)


def xen_boot(root, binary, variant, seconds, verbose, dual=False):
    dtc = binary.with_name("dtc" + binary.suffix)
    if not dtc.is_file():
        dtc = shutil.which("dtc")
    if not dtc:
        raise ValueError("Xen 模式需要设备树编译器 dtc")
    images = list((root / "Data").glob(f"MMX3.hypervisor_*/{variant}/**/hypervisor.bin.swup"))
    if len(images) != 1:
        raise ValueError("未找到唯一的 Xen 镜像")
    with tempfile.TemporaryDirectory(prefix="mib3-xen-") as folder:
        work = Path(folder)
        extract(root, "dom0sl", variant, work)
        with images[0].open("rb") as stream:
            header = stream.read(128)
            xen = stream.read(0x4000001)
        if header[6:27] != b"___ESO_SWUP_HEADER___" or xen[56:60] != b"ARMd" or len(xen) > 0x4000000:
            raise ValueError("无法识别 ARM64 Xen 镜像")
        (work / "xen").write_bytes(xen)
        base = [binary, "-machine", "virt,gic-version=2,virtualization=on",
                "-cpu", "cortex-a710,pmu=off,cntfrq=26000000" if dual else "cortex-a57,pmu=off", "-smp", "8" if dual else "4", "-m", "3072",
                "-nodefaults", "-nic", "none", "-display", "none", "-serial", "file:serial.log",
                "-no-reboot", "-monitor", "none"]
        if dual:
            base.extend(ivi_guest.prepare(root, variant, work, dtc))
        make_tree(work, base, dtc, dual)
        args = [*base, "-dtb", "virt.dtb", "-kernel", "xen",
                "-device", "loader,addr=0x44000000,file=kernel,force-raw=on",
                "-device", "loader,addr=0x47000000,file=initrd,force-raw=on"]
        if dual:
            args.extend(ivi_guest.loader_args())
        domains = "dom0sl + domuli" if dual else "dom0sl"
        print(f"启动 Xen 和 {domains}，分组 {variant}，限时 {seconds} 秒", flush=True)
        try:
            result = subprocess.run(args, cwd=work, timeout=seconds)
            if result.returncode:
                raise ValueError(f"QEMU 退出码 {result.returncode}")
        except subprocess.TimeoutExpired:
            print("已到时，虚拟机已停止")
        finally:
            archive_serial(work / "serial.log")
        with (work / "serial.log").open("rb") as log:
            serial = log.read(2**20).decode(errors="replace").replace("\r", "")
        for line in serial.splitlines():
            if line and (verbose or re.search(
                    r"Xen version|Loading (zImage|dom0)|construction done|Linux version|"
                    r"Unable to map IRQ|virtio_blk|\[vda\]|Unpacking initramfs|Freeing initrd|undefined instruction|wahrheit|"
                    r"Kernel panic|Panic on CPU|Unexpected Trap|\bPC: |PC is at|FAR_EL2:|"
                    r"failed|Fail to get|fail to get random|Mounted root", line)):
                print(line)
        if re.search(r"Panic on CPU|Unexpected Trap|Kernel panic|Could not set up DOM0", serial):
            print("启动中断，请查看上方串口诊断")
            return 2
        if "Linux version" not in serial:
            print("尚未观察到 Linux 启动日志")
            return 3
        if dual:
            guest = "\n".join(line for line in serial.splitlines() if line.startswith("(d1)"))
            if "Linux version" not in guest:
                print("未确认 IVI 内核启动")
                return 3
            print("IVI 内核已输出版本日志，" + ("已识别 vda" if "[vda]" in guest else "尚未确认识别 vda"))
            print("未验证 MMI 显示和输入")
            return 4
        if "[wahrheit] Version:" in serial:
            print("已进入原厂初始内存盘用户空间。当前未连接 /dev/sda8，未启动 MMI。")
        else:
            print("已观察到 Linux 版本日志，未确认进入用户空间或 MMI。")
        return 0
