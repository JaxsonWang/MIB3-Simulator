"""从只读 ext4 固件镜像按路径提取少量启动辅助文件，仅使用标准库"""

from pathlib import Path
import stat
import struct


EXT4_MAGIC = 0xEF53
EXTENT_MAGIC = 0xF30A
EXT4_EXTENTS_FL = 0x80000
INCOMPAT_64BIT = 0x80
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_DIR_BYTES = 4 * 1024 * 1024
MAX_SYMLINK_DEPTH = 8
MAX_EXTENT_DEPTH = 5
MAX_INDEX_BLOCKS = 256
MAX_EXTENT_SPANS = 4096


def extract_ext4_files(
    image: Path,
    offset: int,
    targets: tuple[tuple[str, str], ...],
) -> dict[tuple[str, str], bytes]:
    """从位于 offset 处的只读 ext4 分区提取指定一级目录与文件名对应的常规文件"""
    file_size = image.stat().st_size
    if offset < 0 or offset + 2048 > file_size:
        raise ValueError(f"ext4 镜像长度不足 {image.name}")
    partition_size = file_size - offset

    with image.open("rb") as fp:
        fp.seek(offset + 1024)
        sb = fp.read(1024)
        inodes_count, blocks_lo = struct.unpack_from("<II", sb, 0)
        log_bs = struct.unpack_from("<I", sb, 24)[0]
        inodes_per_group = struct.unpack_from("<I", sb, 40)[0]
        magic = struct.unpack_from("<H", sb, 56)[0]
        inode_size = struct.unpack_from("<H", sb, 88)[0]
        incompat = struct.unpack_from("<I", sb, 96)[0]
        desc_size = struct.unpack_from("<H", sb, 254)[0] if (incompat & INCOMPAT_64BIT) else 32
        blocks_hi = struct.unpack_from("<I", sb, 336)[0] if (incompat & INCOMPAT_64BIT) else 0
        blocks_count = blocks_lo | (blocks_hi << 32)

        if magic != EXT4_MAGIC:
            raise ValueError(f"未识别 ext4 超级块 {image.name}")
        if log_bs > 6:
            raise ValueError(f"不支持的 ext4 块大小指数 {log_bs}")
        block_size = 1024 << log_bs
        if not (128 <= inode_size <= block_size) or inodes_per_group == 0:
            raise ValueError(f"ext4 inode 参数无效 {image.name}")
        if desc_size < 32 or (incompat & INCOMPAT_64BIT and desc_size < 64):
            raise ValueError(f"ext4 组描述符长度无效 {desc_size}")
        if blocks_count == 0 or blocks_count * block_size > partition_size:
            raise ValueError(f"ext4 块数超出镜像边界 {image.name}")

        # 所有元数据与数据读取均严格限制在超级块声明的文件系统范围内，不越入尾部 verity 区
        fs_end = offset + blocks_count * block_size
        gdt_offset = offset + (block_size if block_size > 1024 else 2048)

        def read_block(block_no: int) -> bytes:
            if block_no >= blocks_count:
                raise ValueError(f"ext4 数据块越界 {block_no}")
            pos = offset + block_no * block_size
            if pos + block_size > fs_end:
                raise ValueError(f"ext4 数据块超出文件系统末端 {block_no}")
            fp.seek(pos)
            data = fp.read(block_size)
            if len(data) != block_size:
                raise ValueError(f"ext4 数据块读取不完整 {block_no}")
            return data

        def read_inode(ino: int) -> tuple[int, int, int, bytes]:
            if not 1 <= ino <= inodes_count:
                raise ValueError(f"ext4 inode 越界 {ino}")
            group, index = divmod(ino - 1, inodes_per_group)
            gd_pos = gdt_offset + group * desc_size
            if gd_pos + desc_size > fs_end:
                raise ValueError(f"ext4 组描述符越界 {group}")
            fp.seek(gd_pos)
            gd = fp.read(desc_size)
            itable_lo = struct.unpack_from("<I", gd, 8)[0]
            itable_hi = struct.unpack_from("<I", gd, 40)[0] if desc_size >= 64 else 0
            itable = itable_lo | (itable_hi << 32)
            inode_pos = offset + itable * block_size + index * inode_size
            if inode_pos + inode_size > fs_end:
                raise ValueError(f"ext4 inode 偏移越界 {ino}")
            fp.seek(inode_pos)
            raw = fp.read(128)
            mode = struct.unpack_from("<H", raw, 0)[0]
            size_lo = struct.unpack_from("<I", raw, 4)[0]
            flags = struct.unpack_from("<I", raw, 32)[0]
            size_hi = struct.unpack_from("<I", raw, 108)[0]
            size = size_lo | (size_hi << 32) if stat.S_ISREG(mode) else size_lo
            return mode, size, flags, raw[40:100]

        def collect_extents(root_node: bytes, max_logical_blocks: int) -> list[tuple[int, int, int]]:
            spans: list[tuple[int, int, int]] = []
            visited_index: set[int] = set()
            prev_end = 0

            def walk(node: bytes, expected_depth: int | None) -> None:
                nonlocal prev_end
                if len(node) < 12:
                    raise ValueError("ext4 extent 节点长度无效")
                eh_magic, eh_entries, _, eh_depth = struct.unpack_from("<HHHH", node, 0)
                if eh_magic != EXTENT_MAGIC:
                    raise ValueError("ext4 extent 魔数无效")
                if eh_depth > MAX_EXTENT_DEPTH:
                    raise ValueError("ext4 extent 树深度超限")
                if expected_depth is not None and eh_depth != expected_depth:
                    raise ValueError("ext4 extent 子节点深度不连续")
                if 12 + eh_entries * 12 > len(node):
                    raise ValueError("ext4 extent 项数超出节点长度")

                if eh_depth == 0:
                    for i in range(eh_entries):
                        ee_block, ee_len, ee_hi, ee_lo = struct.unpack_from("<IHHI", node, 12 + i * 12)
                        # ext4 中超过 0x8000 的长度表示未写入零区间，保持零填充
                        length = ee_len - 0x8000 if ee_len > 0x8000 else ee_len
                        if length == 0:
                            continue
                        if ee_block < prev_end:
                            raise ValueError("ext4 extent 逻辑块号重叠或乱序")
                        prev_end = ee_block + length
                        if ee_len > 0x8000 or ee_block >= max_logical_blocks:
                            continue
                        phys = ee_lo | (ee_hi << 32)
                        if phys + length > blocks_count:
                            raise ValueError("ext4 extent 物理块越界")
                        if len(spans) >= MAX_EXTENT_SPANS:
                            raise ValueError("ext4 extent 区段数超限")
                        spans.append((ee_block, length, phys))
                else:
                    for i in range(eh_entries):
                        _, ei_lo, ei_hi = struct.unpack_from("<IIH", node, 12 + i * 12)
                        child_blk = ei_lo | (ei_hi << 32)
                        if child_blk in visited_index:
                            raise ValueError("ext4 extent 索引块存在循环或重复引用")
                        if len(visited_index) >= MAX_INDEX_BLOCKS:
                            raise ValueError("ext4 extent 索引块遍历数超限")
                        visited_index.add(child_blk)
                        walk(read_block(child_blk), eh_depth - 1)

            walk(root_node, None)
            return spans

        def read_inode_data(ino: int, max_size: int) -> tuple[int, bytes]:
            mode, size, flags, iblock = read_inode(ino)
            if size > max_size:
                raise ValueError(f"ext4 目标文件超出读取上限 {size}")
            if stat.S_ISLNK(mode) and size <= 60:
                return mode, iblock[:size]
            if not (flags & EXT4_EXTENTS_FL):
                raise ValueError(f"不支持非 extent 格式的 ext4 inode {ino}")
            out = bytearray(size)
            max_logical = (size + block_size - 1) // block_size
            for logical_blk, count, phys_blk in collect_extents(iblock, max_logical):
                for j in range(count):
                    pos = (logical_blk + j) * block_size
                    if pos >= size:
                        break
                    chunk = read_block(phys_blk + j)
                    take = min(block_size, size - pos)
                    out[pos : pos + take] = chunk[:take]
            return mode, bytes(out)

        def read_dir(ino: int) -> dict[str, int]:
            mode, data = read_inode_data(ino, MAX_DIR_BYTES)
            if not stat.S_ISDIR(mode):
                raise ValueError(f"ext4 inode {ino} 不是目录")
            pos = 0
            entries: dict[str, int] = {}
            while pos + 8 <= len(data):
                entry_ino, rec_len, name_len, _ = struct.unpack_from("<IHBB", data, pos)
                if rec_len < 8 or pos + rec_len > len(data):
                    raise ValueError("ext4 目录项长度无效")
                if entry_ino:
                    if 8 + name_len > rec_len:
                        raise ValueError("ext4 目录项名称越界")
                    name = data[pos + 8 : pos + 8 + name_len].decode("utf-8")
                    entries[name] = entry_ino
                pos += rec_len
            return entries

        root_entries = read_dir(2)
        dir_cache: dict[str, dict[str, int]] = {}
        for folder, _ in targets:
            if folder not in dir_cache:
                if folder not in root_entries:
                    raise ValueError(f"ext4 根目录缺少 {folder}")
                dir_cache[folder] = read_dir(root_entries[folder])

        extracted: dict[tuple[str, str], bytes] = {}
        for folder, name in targets:
            entries = dir_cache[folder]
            current = name
            for _ in range(MAX_SYMLINK_DEPTH):
                if current not in entries:
                    raise ValueError(f"ext4 缺少 /{folder}/{current}")
                mode, data = read_inode_data(entries[current], MAX_FILE_BYTES)
                if stat.S_ISLNK(mode):
                    link = data.decode("utf-8")
                    if "/" in link or link in ("", ".", ".."):
                        raise ValueError(f"不支持跨目录 ext4 符号链接 {folder}/{current} -> {link}")
                    current = link
                    continue
                if not stat.S_ISREG(mode):
                    raise ValueError(f"ext4 /{folder}/{current} 不是常规文件")
                extracted[(folder, name)] = data
                break
            else:
                raise ValueError(f"ext4 符号链接层级过深 {folder}/{name}")
        return extracted
