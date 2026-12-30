"""纯 Python FDT (DTB v17) 解析、序列化与设备树语义 phandle 校验，免外部 dtc"""

from dataclasses import dataclass, field
import struct


FDT_MAGIC = 0xD00DFEED
FDT_BEGIN_NODE = 1
FDT_END_NODE = 2
FDT_PROP = 3
FDT_NOP = 4
FDT_END = 9

MAX_DTB_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 64

# 带参数单元的常见设备树引用属性及其对应的提供者 #*-cells 属性名
SPECIFIER_CELL_PROPS = {
    "clocks": "#clock-cells",
    "phys": "#phy-cells",
    "gpios": "#gpio-cells",
    "interrupts-extended": "#interrupt-cells",
    "iommus": "#iommu-cells",
    "resets": "#reset-cells",
    "power-domains": "#power-domain-cells",
}


@dataclass
class FdtNode:
    name: str
    props: dict[str, bytes] = field(default_factory=dict)
    children: list["FdtNode"] = field(default_factory=list)

    def get_child(self, name: str) -> "FdtNode | None":
        for child in self.children:
            if child.name == name:
                return child
        return None

    def ensure_child(self, name: str) -> "FdtNode":
        child = self.get_child(name)
        if child is None:
            child = FdtNode(name)
            self.children.append(child)
        return child

    def remove_child(self, name: str) -> "FdtNode | None":
        for idx, child in enumerate(self.children):
            if child.name == name:
                return self.children.pop(idx)
        return None


@dataclass
class FdtImage:
    root: FdtNode
    boot_cpuid: int
    rsvmap: list[tuple[int, int]]


def u32(*values: int) -> bytes:
    return struct.pack(f">{len(values)}I", *values)


def fdt_str(*values: str) -> bytes:
    return b"".join(val.encode("ascii") + b"\0" for val in values)


def split_strings(raw: bytes) -> list[str]:
    return [part.decode("ascii", "replace") for part in raw.rstrip(b"\0").split(b"\0") if part]


def parse_fdt(data: bytes) -> FdtImage:
    """解析 DTB v17，校验各区块边界互不交叠并完整保留内存保留表"""
    if len(data) < 40 or len(data) > MAX_DTB_BYTES:
        raise ValueError(f"DTB 长度异常 ({len(data)} B)")
    (
        magic, totalsize, off_struct, off_strings, off_rsvmap,
        version, last_comp, boot_cpuid, size_strings, size_struct,
    ) = struct.unpack_from(">10I", data, 0)
    if magic != FDT_MAGIC:
        raise ValueError("DTB 魔数无效")
    if version < 17 or last_comp > 17:
        raise ValueError(f"不支持的 DTB 版本 {version} (兼容 {last_comp})")
    if totalsize > len(data) or totalsize < 40:
        raise ValueError("DTB totalsize 超出文件长度")
    if off_rsvmap < 40 or off_rsvmap >= totalsize or (off_rsvmap & 7):
        raise ValueError("DTB 内存保留表偏移无效")
    if off_struct < 40 or off_struct + size_struct > totalsize or (off_struct & 3):
        raise ValueError("DTB 结构块边界无效")
    if off_strings < 40 or off_strings + size_strings > totalsize:
        raise ValueError("DTB 字符串块边界无效")

    rsvmap: list[tuple[int, int]] = []
    rpos = off_rsvmap
    while True:
        if rpos + 16 > totalsize:
            raise ValueError("DTB 内存保留表缺少结束项")
        addr, size = struct.unpack_from(">QQ", data, rpos)
        rpos += 16
        if addr == 0 and size == 0:
            break
        rsvmap.append((addr, size))
        if len(rsvmap) > 256:
            raise ValueError("DTB 内存保留表项数过多")

    # 校验头、内存保留表、结构块与字符串块四段互不交叠
    regions = sorted([
        (0, 40),
        (off_rsvmap, rpos),
        (off_struct, off_struct + size_struct),
        (off_strings, off_strings + size_strings),
    ])
    for (_, end_a), (start_b, _) in zip(regions, regions[1:]):
        if end_a > start_b:
            raise ValueError("DTB 区块范围存在交叠")

    strings = data[off_strings : off_strings + size_strings]
    pos = off_struct
    end = off_struct + size_struct
    stack: list[FdtNode] = []
    root: FdtNode | None = None
    saw_end = False

    while pos < end:
        if pos + 4 > end:
            raise ValueError("DTB 结构块意外截断")
        token = struct.unpack_from(">I", data, pos)[0]
        pos += 4
        if token == FDT_BEGIN_NODE:
            if len(stack) >= MAX_DEPTH:
                raise ValueError("DTB 节点层级过深")
            nul = data.find(b"\0", pos, end)
            if nul < 0:
                raise ValueError("DTB 节点名缺少终止符")
            name = data[pos:nul].decode("ascii")
            pos = (nul + 4) & ~3
            node = FdtNode(name)
            if stack:
                stack[-1].children.append(node)
            else:
                if root is not None:
                    raise ValueError("DTB 包含多个根节点")
                root = node
            stack.append(node)
        elif token == FDT_END_NODE:
            if not stack:
                raise ValueError("DTB 节点结束标记不匹配")
            stack.pop()
        elif token == FDT_PROP:
            if not stack or pos + 8 > end:
                raise ValueError("DTB 属性头无效")
            plen, nameoff = struct.unpack_from(">II", data, pos)
            pos += 8
            if pos + plen > end or nameoff >= len(strings):
                raise ValueError("DTB 属性值或名称越界")
            nul = strings.find(b"\0", nameoff)
            if nul < 0:
                raise ValueError("DTB 属性名缺少终止符")
            pname = strings[nameoff:nul].decode("ascii")
            stack[-1].props[pname] = data[pos : pos + plen]
            pos = (pos + plen + 3) & ~3
        elif token == FDT_NOP:
            continue
        elif token == FDT_END:
            saw_end = True
            break
        else:
            raise ValueError(f"未知 DTB 令牌 {token:#x}")

    if root is None or stack or not saw_end:
        raise ValueError("DTB 节点树不完整或缺少 FDT_END 结束标记")
    return FdtImage(root=root, boot_cpuid=boot_cpuid, rsvmap=rsvmap)


def serialize_fdt(image: FdtImage) -> bytes:
    """序列化 FdtImage 为合法 DTB v17 并完整写回内存保留表"""
    strings = bytearray()
    str_cache: dict[str, int] = {}

    def intern(name: str) -> int:
        if name not in str_cache:
            str_cache[name] = len(strings)
            strings.extend(name.encode("ascii") + b"\0")
        return str_cache[name]

    body = bytearray()

    def emit(node: FdtNode) -> None:
        body.extend(u32(FDT_BEGIN_NODE))
        body.extend(node.name.encode("ascii") + b"\0")
        while len(body) & 3:
            body.append(0)
        for pname, pval in node.props.items():
            body.extend(u32(FDT_PROP, len(pval), intern(pname)))
            body.extend(pval)
            while len(body) & 3:
                body.append(0)
        for child in node.children:
            emit(child)
        body.extend(u32(FDT_END_NODE))

    emit(image.root)
    body.extend(u32(FDT_END))

    rsvmap = bytearray()
    for addr, size in image.rsvmap:
        rsvmap.extend(struct.pack(">QQ", addr, size))
    rsvmap.extend(b"\0" * 16)

    off_rsvmap = 40
    off_struct = off_rsvmap + len(rsvmap)
    off_strings = off_struct + len(body)
    totalsize = off_strings + len(strings)
    header = struct.pack(
        ">10I",
        FDT_MAGIC, totalsize, off_struct, off_strings, off_rsvmap,
        17, 16, image.boot_cpuid, len(strings), len(body),
    )
    return header + bytes(rsvmap) + bytes(body) + bytes(strings)


def collect_phandles(node: FdtNode, target: set[int]) -> None:
    """收集子树内所有节点声明的 phandle 数值"""
    for key in ("phandle", "linux,phandle"):
        raw = node.props.get(key)
        if raw and len(raw) == 4:
            target.add(struct.unpack(">I", raw)[0])
    for child in node.children:
        collect_phandles(child, target)


def index_provider_cells(node: FdtNode, out: dict[int, dict[str, int]]) -> None:
    """在裁剪前记录各 phandle 节点声明的 #*-cells 步进参数"""
    cells = {
        key: struct.unpack(">I", raw)[0]
        for key, raw in node.props.items()
        if key.startswith("#") and key.endswith("-cells") and len(raw) == 4
    }
    for key in ("phandle", "linux,phandle"):
        raw = node.props.get(key)
        if raw and len(raw) == 4:
            ph = struct.unpack(">I", raw)[0]
            out.setdefault(ph, {}).update(cells)
    for child in node.children:
        index_provider_cells(child, out)


def verify_no_dangling_phandles(
    node: FdtNode,
    removed: set[int],
    provider_cells: dict[int, dict[str, int]],
) -> None:
    """按设备树属性语义与提供者 #*-cells 步进检查残留节点是否引用了已删除的 phandle"""
    if not removed:
        return
    for key, raw in node.props.items():
        if not raw or len(raw) % 4 != 0:
            continue
        cells = struct.unpack(f">{len(raw) // 4}I", raw)
        if key == "interrupt-parent":
            if len(cells) == 1 and cells[0] in removed:
                raise ValueError(f"删除透传节点后 {node.name}.{key} 存在悬空 phandle {cells[0]:#x}")
        elif key.startswith("pinctrl-") and key[8:].isdigit():
            for ph in cells:
                if ph in removed:
                    raise ValueError(f"删除透传节点后 {node.name}.{key} 存在悬空 phandle {ph:#x}")
        else:
            cell_prop = SPECIFIER_CELL_PROPS.get(key)
            if cell_prop is None and key.endswith("-gpios"):
                cell_prop = "#gpio-cells"
            if cell_prop is None:
                continue
            idx = 0
            while idx < len(cells):
                ph = cells[idx]
                if ph in removed:
                    raise ValueError(f"删除透传节点后 {node.name}.{key} 存在悬空 phandle {ph:#x}")
                stride = provider_cells.get(ph, {}).get(cell_prop)
                if stride is None:
                    raise ValueError(f"无法解析 {node.name}.{key} 中 phandle {ph:#x} 的 {cell_prop}")
                idx += 1 + stride
    for child in node.children:
        verify_no_dangling_phandles(child, removed, provider_cells)
