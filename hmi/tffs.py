"""为 HMI 构建只读 TFFS 文件索引，仅在请求时按物理区间读取内容"""

from contextlib import ExitStack
from dataclasses import dataclass
from mmap import ACCESS_READ, mmap
from pathlib import Path
import stat
import struct


BLOCK = 4096
FAT_SIZE = 0x400000
END = 0xFFFFFFFE
MAX_FILE = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class File:
    image: mmap
    spans: tuple[tuple[int, int], ...]

    def read(self) -> bytes:
        # 切片不移动共享文件指针，多个 HTTP 请求可以并发读取
        return b"".join(self.image[start:end] for start, end in self.spans)


@dataclass(frozen=True, slots=True)
class Entry:
    mode: int
    size: int
    slot: int


class Tffs:
    """按活动目录和分配表遍历一个子树，映射寿命由调用方的 ExitStack 管理"""

    def __init__(self, path: Path, stack: ExitStack):
        offset = 128 if path.name.endswith(".swup") else 0
        self.fat = offset + FAT_SIZE
        self.base = self.fat + FAT_SIZE
        size = path.stat().st_size
        blocks, remainder = divmod(size - self.base, BLOCK)
        if remainder or not 0 < blocks <= FAT_SIZE // 4:
            raise ValueError(f"TFFS 镜像尺寸无效 {path.name}")
        with path.open("rb") as source:
            self.data = stack.enter_context(mmap(source.fileno(), size, access=ACCESS_READ))
        if self.data[offset:offset + 7] != b"\xeb\x7e\x90TFFS":
            raise ValueError(f"未识别 TFFS 头 {path.name}")

        # 只索引一次，目录与文件都不能循环或重复占用同一槽
        self.used = bytearray(blocks)
        self.directory_blocks = 0
        self.entry_count = 0

    def _blocks(self, slot: int):
        while slot != END:
            if slot >= len(self.used) or self.used[slot]:
                raise ValueError("TFFS 槽越界或重复引用")
            self.used[slot] = 1
            yield self.base + slot * BLOCK
            slot = struct.unpack_from("<I", self.data, self.fat + slot * 4)[0]

    def _directory(self, first: int) -> dict[str, Entry]:
        entries = {}
        for block in self._blocks(first):
            self.directory_blocks += 1
            if self.directory_blocks > 8192:
                raise ValueError("TFFS 目录占用超过 32 MiB")
            pos = block
            while pos < block + BLOCK:
                if self.data[pos:pos + 2] != b"\x08\x84":
                    pos += 32
                    continue
                units, length = self.data[pos + 2:pos + 4]
                end = pos + units * 32
                if end > block + BLOCK or not 0 < length <= units * 32 - 100:
                    raise ValueError("TFFS 目录项长度无效")
                name = self.data[pos + 96:pos + 96 + length].decode("utf-8")
                if name in (".", "..") or any(c in name for c in "/\\\0"):
                    raise ValueError("TFFS 目录项名称无效")
                if name in entries:
                    raise ValueError("TFFS 同一目录存在重名项")
                self.entry_count += 1
                if self.entry_count > 65536:
                    raise ValueError("TFFS 目录项超过 65536 个")
                mode = struct.unpack_from("<H", self.data, pos + 6)[0]
                size, slot = struct.unpack_from("<Q4xI", self.data, pos + 32)
                entries[name] = Entry(mode, size, slot)
                pos = end
        return entries

    def walk(self, prefix: tuple[str, ...] = ()):
        """从根目录逐级定位目标，只遍历该子树，输出相对路径与目录项"""
        first = 0
        for part in prefix:
            item = self._directory(first).get(part)
            if item is None or not stat.S_ISDIR(item.mode):
                raise ValueError(f"未找到 TFFS 目录 {'/'.join(prefix)}")
            first = item.slot

        pending = [("", first)]
        while pending:
            parent, slot = pending.pop()
            for name, item in self._directory(slot).items():
                path = parent + name
                if len(path) > 1024 or path.count("/") > 32:
                    raise ValueError("TFFS 路径过长或目录层级过深")
                if stat.S_ISDIR(item.mode):
                    pending.append((path + "/", item.slot))
                yield path, item

    def file(self, item: Entry) -> File:
        """检查文件槽链并合并连续的磁盘区间，不预读文件内容"""
        if item.size > MAX_FILE:
            raise ValueError("HMI 单个资源超过 64 MiB")
        remaining = item.size
        spans = []
        if remaining:
            for block in self._blocks(item.slot):
                if remaining == 0:
                    raise ValueError("TFFS 文件槽链超出声明长度")
                length = min(remaining, BLOCK)
                start = block
                if spans and spans[-1][1] == block:
                    start, _ = spans.pop()
                spans.append((start, block + length))
                remaining -= length
            if remaining:
                raise ValueError("TFFS 文件槽链不完整")
        return File(self.data, tuple(spans))
