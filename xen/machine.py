"""构造 QEMU virt 与 MIB3 Xen 4.8.0 双域启动用宿主和客机设备树"""

import struct

from .fdt import (
    FdtNode,
    collect_phandles,
    fdt_str,
    index_provider_cells,
    parse_fdt,
    serialize_fdt,
    split_strings,
    u32,
    verify_no_dangling_phandles,
)


# 客机透传 DTB 中需要移除的原厂片上外设（QEMU virt 虚拟板无对应硬件）
DROP_PASSTHROUGH_NODES = (
    "usb@15400000", "usb@15510000", "phy@15500000", "phy@15520000",
    "hsi2c@13660000", "uart@14C20000", "uart@14C50000", "arm-pmu",
    "pcie0@157A0000", "wlan", "pci_dom@1", "xbc-fe",
    "pveop@30494165", "pveop@30495265",
    "vsd@30494176", "vsd@31494176", "vsd@32494176", "vsd@33494176",
    "pveop@30495276", "pveop@31545354",
)

# QEMU virt 3 GiB 内存空间内的 Xen 与多引导加载槽，互不重叠
RAM_BASE = 0x40000000
DEFAULT_ARM64_TEXT_OFFSET = 0x80000
ARM64_LOW_OFFSET_PAD = 0x200000
MODULE_SLOTS = {
    "d0_k": (0x44000000, 0x03000000),
    "d0_i": (0x47000000, 0x01000000),
    "d1_k": (0x49000000, 0x02000000),
    "d1_i": (0x4B000000, 0x01000000),
    "d1_dtb": (0x4C000000, 0x00400000),
}


def validate_load_layout(xen_bytes: bytes, module_sizes: dict[str, int]) -> None:
    """按 QEMU ARM64 Image 加载规则计算 Xen 区间，并与全部五个多引导模块统一检查非重叠"""
    if len(xen_bytes) < 0x40:
        raise ValueError("Xen 镜像头长度不足")
    text_offset, image_size = struct.unpack_from("<QQ", xen_bytes, 8)
    # 与 QEMU hw/arm/boot.c 一致：image_size==0 使用默认 0x80000；非零且偏移过小时额外抬高 2 MiB
    if image_size == 0:
        load_offset = DEFAULT_ARM64_TEXT_OFFSET
    elif text_offset < DEFAULT_ARM64_TEXT_OFFSET:
        load_offset = text_offset + ARM64_LOW_OFFSET_PAD
    else:
        load_offset = text_offset
    xen_start = RAM_BASE + load_offset
    xen_span = max(image_size, len(xen_bytes))
    xen_end = xen_start + xen_span

    regions: list[tuple[int, int, str]] = [(xen_start, xen_end, "xen")]
    for key, (addr, max_size) in MODULE_SLOTS.items():
        if key not in module_sizes:
            raise ValueError(f"缺少启动模块尺寸 {key}")
        size = module_sizes[key]
        if not 0 < size <= max_size:
            raise ValueError(f"启动模块 {key} 尺寸 {size} 超出加载区上限 {max_size}")
        regions.append((addr, addr + size, key))

    regions.sort(key=lambda item: item[0])
    for (_, end_a, name_a), (start_b, _, name_b) in zip(regions, regions[1:]):
        if end_a > start_b:
            raise ValueError(f"启动载荷 {name_a} ({end_a:#x}) 与 {name_b} ({start_b:#x}) 加载区间重叠")


def _validate_and_find_virt_devices(
    host: FdtNode,
    bus_indices: tuple[int, ...],
) -> tuple[str, list[FdtNode]]:
    """核对 QEMU virt 机器布局并定位串口、GICv2 与指定序号的 virtio-mmio 节点"""
    compat = split_strings(host.props.get("compatible", b""))
    if "linux,dummy-virt" not in compat:
        raise ValueError(f"不支持的 QEMU 机器设备树 compatible={compat}")
    if host.props.get("#address-cells") != u32(2) or host.props.get("#size-cells") != u32(2):
        raise ValueError("不支持的 QEMU virt 根地址/尺寸单元格宽度")

    int_parent_raw = host.props.get("interrupt-parent")
    if not int_parent_raw or len(int_parent_raw) != 4:
        raise ValueError("QEMU virt DTB 缺少根 interrupt-parent")
    int_parent = struct.unpack(">I", int_parent_raw)[0]

    gic_ok = False
    pl011_name: str | None = None
    virtio_nodes: list[tuple[int, int, FdtNode]] = []

    for child in host.children:
        c_compat = split_strings(child.props.get("compatible", b""))
        if "arm,cortex-a15-gic" in c_compat:
            if (
                child.props.get("phandle") == u32(int_parent)
                and "interrupt-controller" in child.props
                and child.props.get("#interrupt-cells") == u32(3)
            ):
                gic_ok = True
        if "arm,pl011" in c_compat and pl011_name is None:
            pl011_name = child.name
        if "virtio,mmio" in c_compat:
            node_ip = child.props.get("interrupt-parent")
            if node_ip is not None and node_ip != u32(int_parent):
                raise ValueError(f"virtio-mmio 节点 {child.name} 覆盖了非 GICv2 的 interrupt-parent")
            reg = child.props.get("reg", b"")
            intr = child.props.get("interrupts", b"")
            if len(reg) != 16 or len(intr) != 12:
                raise ValueError(f"virtio-mmio 节点 {child.name} reg/interrupts 布局不符合预期")
            addr_hi, addr_lo, sz_hi, sz_lo = struct.unpack(">4I", reg)
            itype, spi, flags = struct.unpack(">3I", intr)
            if addr_hi != 0 or sz_hi != 0 or sz_lo != 0x200 or itype != 0 or flags != 1:
                raise ValueError(f"virtio-mmio 节点 {child.name} 地址或中断标志不受支持")
            if not 0 <= spi < 256:
                raise ValueError(f"virtio-mmio 节点 {child.name} SPI 号 {spi} 越界")
            virtio_nodes.append((addr_lo, spi, child))

    if not gic_ok:
        raise ValueError("QEMU virt DTB 缺少预期的 GICv2 中断控制器布局")
    if not pl011_name:
        raise ValueError("QEMU virt DTB 未找到 arm,pl011 串口节点")
    if len(virtio_nodes) < 32:
        raise ValueError(f"QEMU virt virtio-mmio 槽位数不足 ({len(virtio_nodes)})")

    virtio_nodes.sort(key=lambda item: item[0])
    base_addr = virtio_nodes[0][0]
    selected: list[FdtNode] = []
    seen_spis: set[int] = set()
    for bus_idx in bus_indices:
        if not 0 <= bus_idx < len(virtio_nodes):
            raise ValueError(f"virtio-mmio 总线序号越界 {bus_idx}")
        addr, spi, node = virtio_nodes[bus_idx]
        if addr != base_addr + bus_idx * 0x200:
            raise ValueError(f"virtio-mmio 总线 {bus_idx} 地址步进异常 ({addr:#x})")
        if spi in seen_spis:
            raise ValueError(f"选定透传的 virtio-mmio 节点存在重复 SPI {spi}")
        seen_spis.add(spi)
        selected.append(node)
    return pl011_name, selected


def build_dual_dtbs(
    host_dtb_raw: bytes,
    domu_dtb_raw: bytes,
    xen_bytes: bytes,
    bus_indices: tuple[int, ...],
    module_sizes: dict[str, int],
    domu_bootargs: str,
) -> tuple[bytes, bytes]:
    """根据 QEMU virt 原始 DTB 与原厂 DomU DTB 构造双域启动用宿主与客机 DTB"""
    validate_load_layout(xen_bytes, module_sizes)
    host_img = parse_fdt(host_dtb_raw)
    domu_img = parse_fdt(domu_dtb_raw)
    host = host_img.root
    domu = domu_img.root

    pl011_name, selected_virtio = _validate_and_find_virt_devices(host, bus_indices)

    # 原厂 Xen 4.8.0 期望宿主根节点 #size-cells=1，严格检查每个高位尺寸为 0
    host.props["#size-cells"] = u32(1)
    for child in host.children:
        raw = child.props.get("reg")
        if raw is None:
            continue
        if len(raw) % 16 != 0:
            raise ValueError(f"宿主节点 {child.name} reg 长度 ({len(raw)}) 不是 16 字节整数倍")
        cells = struct.unpack(f">{len(raw) // 4}I", raw)
        compact: list[int] = []
        for i in range(0, len(cells), 4):
            if cells[i + 2] != 0:
                raise ValueError(f"宿主节点 {child.name} reg 尺寸超过 32 位，无法安全转换")
            compact.extend((cells[i], cells[i + 1], cells[i + 3]))
        child.props["reg"] = u32(*compact)

    # 裁剪原厂 DomU 透传节点前先索引 #*-cells，再校验无悬空 phandle 并清理别名
    pt = domu.get_child("passthrough")
    if pt is None:
        raise ValueError("原厂 DomU DTB 缺少 /passthrough 节点")
    if pt.props.get("#address-cells") != u32(2) or pt.props.get("#size-cells") != u32(1):
        raise ValueError("原厂 DomU /passthrough 地址/尺寸单元格宽度不符合 (2, 1)")

    provider_cells: dict[int, dict[str, int]] = {}
    index_provider_cells(domu, provider_cells)

    removed_names: set[str] = set()
    removed_phandles: set[int] = set()
    for name in DROP_PASSTHROUGH_NODES:
        dropped = pt.remove_child(name)
        if dropped is not None:
            removed_names.add(name)
            collect_phandles(dropped, removed_phandles)

    aliases = domu.get_child("aliases")
    if aliases is not None:
        for alias_key in list(aliases.props):
            target = aliases.props[alias_key].rstrip(b"\0").decode("ascii", "replace").strip()
            if target.rsplit("/", 1)[-1] in removed_names:
                del aliases.props[alias_key]

    verify_no_dangling_phandles(domu, removed_phandles, provider_cells)

    eso = pt.ensure_child("eso_node")
    eso.props["extra"] = fdt_str("runmode=normal")

    # 克隆选定 virtio-mmio 到 DomU 透传区（剥离宿主 interrupt-parent），并从宿主移除
    for vnode in selected_virtio:
        cloned_props = {k: v for k, v in vnode.props.items() if k != "interrupt-parent"}
        pt.children.append(FdtNode(vnode.name, props=cloned_props))
        host.remove_child(vnode.name)

    domu_dtb_bytes = serialize_fdt(domu_img)
    final_sizes = dict(module_sizes, d1_dtb=len(domu_dtb_bytes))
    validate_load_layout(xen_bytes, final_sizes)

    _populate_dom0_nodes(host, pl011_name, final_sizes, domu_bootargs)
    return serialize_fdt(host_img), domu_dtb_bytes


def _populate_dom0_nodes(
    host: FdtNode,
    pl011_name: str,
    module_sizes: dict[str, int],
    domu_bootargs: str,
) -> None:
    rm = host.ensure_child("reserved-memory")
    rm.props["#address-cells"] = u32(2)
    rm.props["#size-cells"] = u32(1)
    rm.props["ranges"] = b""

    epm = host.ensure_child("exynos-pm")
    epm.props["compatible"] = fdt_str("samsung,exynos-pm")
    epm.props["reg-names"] = fdt_str("gpio_alive_base", "gicd_ispendrn_base")
    epm.props["num-eint"] = u32(24)
    epm.props["num-gic"] = u32(16)
    epm.props["suspend_mode_idx"] = u32(8)
    epm.props["suspend_psci_idx"] = u32(0x85)

    esusp = host.ensure_child("exynos_suspend")
    esusp.props["compatible"] = fdt_str("samsung,exynos-suspend")
    esusp.props["wakeup-count"] = u32(1)
    esusp.props["wakeup-irq0"] = u32(3)

    cpus = host.get_child("cpus")
    if cpus is None or cpus.props.get("#address-cells") != u32(1):
        raise ValueError("QEMU virt DTB 缺少预期的 /cpus 布局")
    cpus.props["#address-cells"] = u32(2)
    cpus.remove_child("cpu-map")
    cpu_count = 0
    for cpu in cpus.children:
        if cpu.name.startswith("cpu@"):
            reg = cpu.props.get("reg", b"")
            if len(reg) != 4:
                raise ValueError(f"QEMU virt {cpu.name} reg 宽度异常 ({len(reg)})")
            (val,) = struct.unpack(">I", reg)
            cpu.props["reg"] = u32(0, val)
            cpu_count += 1
    if cpu_count < 8:
        raise ValueError(f"QEMU virt CPU 数量不足 ({cpu_count} < 8)")

    hmp = cpus.ensure_child("hmp")
    hmp.props["up_threshold"] = u32(0x20C)
    hmp.props["down_threshold"] = u32(0xD6)
    hmp.props["semiboost_up_threshold"] = u32(0xFE)
    hmp.props["semiboost_down_threshold"] = u32(0xA3)
    hmp.props["bootboost-duration-us"] = u32(0x2625A00)
    hmp.props["slow_cpu_mask"] = fdt_str("0-1")
    hmp.props["fast_cpu_mask"] = fdt_str("2-3")
    hmp.props["down_compensation_timeout"] = u32(0x1E)
    hmp.props["down_compensation_high_freq"] = u32(0x130B00)
    hmp.props["down_compensation_mid_freq"] = u32(0x101148)
    hmp.props["down_compensation_low_freq"] = u32(0xCB200)
    hmp.props["hmp_up_compst_ratio"] = u32(0x200)
    hmp.props["hmp_down_compst_ratio"] = u32(0x800)
    hmp.props["little-id"] = u32(0x01)

    chosen = host.ensure_child("chosen")
    chosen.props["#address-cells"] = u32(2)
    chosen.props["#size-cells"] = u32(2)
    chosen.props["xen,xen-bootargs"] = fdt_str(
        "dom0_mem=512M dom0_max_vcpus=4 domU_mem=1,1024M domU_max_vcpus=1,1 domU_dtb_load=1 "
        "dom_vcpu_pins=0,0x00050406 dom_vcpu_pins=1,0x01 sched=credit2 "
        f"loglvl=warning console=dtuart dtuart=/{pl011_name} noreboot"
    )
    chosen.props["xen,dom0-bootargs"] = fdt_str(
        "console=hvc0 earlycon=xen loglevel=4 pmic_info=3 root=/dev/sda8 rootwait rootfstype=ext4 ro"
    )

    specs = (
        ("d0_k", "linux-zimage", None, None),
        ("d0_i", "linux-initrd", None, None),
        ("d1_k", "domu-zimage", 1, domu_bootargs),
        ("d1_i", "domu-initrd", 1, None),
        ("d1_dtb", "domu-dtb", 1, None),
    )
    for key, kind, domid, bootargs in specs:
        addr, _ = MODULE_SLOTS[key]
        mod = FdtNode(f"module@{addr:x}")
        mod.props["compatible"] = fdt_str(f"xen,{kind}", "xen,multiboot-module")
        mod.props["reg"] = u32(0, addr, 0, module_sizes[key])
        if domid is not None:
            mod.props["domid"] = u32(domid)
        if bootargs is not None:
            mod.props["bootargs"] = fdt_str(bootargs)
        chosen.children.append(mod)
