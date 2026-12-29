"""Prepare the IVI guest and its read-only block device for the P4420 Xen board."""
import re
import shutil
import subprocess

from boot import extract

MODULES = (("kernel", "zimage", 0x49000000, 0x2000000),
           ("initrd", "initrd", 0x4B000000, 0x1000000),
           ("dtb", "dtb", 0x4C000000, 0x100000))


def component(root, pattern):
    files = list((root / "Data").glob(pattern))
    if len(files) != 1:
        raise ValueError(f"需要唯一的 {pattern}，找到 {len(files)} 份")
    return files[0]


def copy_payload(source, target, maximum, magic):
    with source.open("rb") as src:
        if src.read(128)[6:27] != b"___ESO_SWUP_HEADER___":
            raise ValueError(f"SWUP 格式错误 {source.name}")
        size = source.stat().st_size - 128
        if not 0 < size <= maximum or src.read(len(magic)) != magic:
            raise ValueError(f"镜像格式或长度错误 {source.name}")
        src.seek(128)
        with target.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)


def prepare(root, variant, work, dtc):
    guest = work / "ivi"
    guest.mkdir()
    extract(root, "domuli", variant, guest)
    tree = component(root, f"MMX3.kernel_domuli_dtb_*/{variant}/**/device-tree_domuli.dtb.swup")
    copy_payload(tree, guest / "board.dtb", 0x100000, bytes.fromhex("d00dfeed"))
    subprocess.run([dtc, "-q", "-I", "dtb", "-O", "dts", "-o", "board.dts", "board.dtb"],
                   cwd=guest, check=True, timeout=10)
    disk = component(root, f"MMX3.fs_root_ivi_*/{variant}/ivi_root_*.img.swup")
    copy_payload(disk, guest / "root.img", 1024**3, b"\xeb~\x90TFFS")
    return ["-global", "virtio-mmio.force-legacy=true", "-drive", "if=none,id=ivi,format=raw,file=ivi/root.img,readonly=on",
            "-device", "virtio-blk-device,drive=ivi,bus=virtio-mmio-bus.31"]


def map_device(work, source, dtc):
    # Only accept the tested QEMU virt layout. Copy the bus address and IRQ from its DTS.
    match = re.search(r"virtio_mmio@a003e00 \{([^{}]+)\};", source)
    if not match or 'compatible = "virtio,mmio"' not in match[1]:
        raise ValueError("QEMU 没有预期的 virtio-mmio 设备节点")
    guest = work / "ivi"
    with (guest / "board.dts").open("a", encoding="ascii") as out:
        out.write("\n&{/passthrough} {\n")
        # QEMU virt has no Exynos USB PHY, UARTs or I2C/PMU interrupt wiring.
        for node in ("usb@15400000", "usb@15510000", "phy@15500000", "phy@15520000",
                     "hsi2c@13660000", "uart@14C20000", "uart@14C50000", "arm-pmu", "pcie0@157A0000", "wlan",
                     "pci_dom@1", "xbc-fe", "pveop@30494165", "pveop@30495265",
                     "vsd@30494176", "vsd@31494176", "vsd@32494176", "vsd@33494176",
                     "pveop@30495276", "pveop@31545354"):
            out.write(f"    /delete-node/ {node};\n")
        out.write(match[0] + "\n};\n")
    subprocess.run([dtc, "-q", "-I", "dts", "-O", "dtb", "-o", "dtb", "board.dts"],
                   cwd=guest, check=True, timeout=10)
    return source.replace(match[0], match[0].replace("{", "{ xen,passthrough;"))


def add_modules(work, out):
    for name, kind, address, limit in MODULES:
        size = (work / "ivi" / name).stat().st_size
        if not 0 < size <= limit:
            raise ValueError(f"IVI {name} 超出预留空间")
        out.write(f'    module@{address:x} {{ compatible = "xen,domu-{kind}", "xen,multiboot-module"; '
                  f'reg = <0 0x{address:x} 0 {size}>; domid = <1>; ')
        if name == "kernel":
            out.write('bootargs = "console=hvc0 xencons=tty loglevel=8 root=/dev/vda ro rootwait '
                      'swiotlb=2048 nr_cpus=1 maxcpus=1 initcall_debug initcall_blacklist=pcie_init,s3c24xx_serial_modinit,s3c64xx_spi_init,i2c_adap_exynos5_init"; ')
        out.write("};\n")


def loader_args():
    args = []
    for name, _, address, _ in MODULES:
        args.extend(["-device", f"loader,addr=0x{address:x},file=ivi/{name},force-raw=on"])
    return args
