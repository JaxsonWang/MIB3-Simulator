"""解析并校验 Meta 索引、A/B installer 清单与 SWUP 分块摘要"""

import hashlib
import json
import math
from pathlib import Path
import re


SWUP_HEADER_SIZE = 128
SWUP_MAGIC = b"___ESO_SWUP_HEADER___"
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MIN_CHUNK_SIZE = 4096
MAX_CHUNK_SIZE = 16 * 1024 * 1024
_SHA1_RE = re.compile(r"^[0-9a-fA-F]{40}$")


def ensure_no_symlink(path: Path, base: Path) -> Path:
    resolved = path.resolve(strict=True)
    if resolved != path or not resolved.is_relative_to(base):
        raise ValueError(f"路径包含符号链接或越界 {path.name}")
    return resolved


def safe_relpath(base_dir: Path, rel: str, expect_file: bool = True) -> Path:
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\\" in rel:
        raise ValueError(f"清单相对路径无效 {rel!r}")
    parts = Path(rel).parts
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"清单路径不允许上级跳转 {rel!r}")
    target = base_dir.joinpath(*parts)
    if expect_file and not target.is_file():
        raise ValueError(f"清单指向的文件缺失 {rel}")
    return ensure_no_symlink(target, base_dir)


def _read_json(path: Path, base: Path) -> dict:
    ensure_no_symlink(path, base)
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"清单文件过大 {path.name}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"清单 JSON 格式无效 {path.name}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"清单根节点须为对象 {path.name}")
    return doc


def _require_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"清单字段 {label} 须为整数")
    return value


def _require_sha1_list(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"清单字段 {label} 须为非空摘要列表")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not _SHA1_RE.fullmatch(item):
            raise ValueError(f"清单字段 {label} 包含无效 SHA-1 摘要")
        out.append(item.lower())
    return tuple(out)


def _validate_chunk_plan(file_size: int, offset: int, chunk_size: int, checksums: tuple[str, ...], label: str) -> None:
    if not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE:
        raise ValueError(f"{label} CheckSumSize ({chunk_size}) 超出安全范围")
    payload_size = file_size - offset
    if payload_size <= 0:
        raise ValueError(f"{label} 有效载荷长度无效")
    expected_count = math.ceil(payload_size / chunk_size)
    if len(checksums) != expected_count:
        raise ValueError(f"{label} 分块摘要数量 ({len(checksums)}) 与文件长度不匹配 (预期 {expected_count})")


def _verify_chunks_streaming(path: Path, offset: int, chunk_size: int, checksums: tuple[str, ...]) -> None:
    with path.open("rb") as fp:
        fp.seek(offset)
        for index, expected in enumerate(checksums):
            chunk = fp.read(chunk_size)
            if not chunk:
                raise ValueError(f"镜像提前截断 {path.name} (块 {index})")
            if hashlib.sha1(chunk).hexdigest() != expected:
                raise ValueError(f"SWUP 分块校验失败 {path.name} (块 {index})")
        if fp.read(1):
            raise ValueError(f"镜像尾部存在多余字节 {path.name}")


def _lookup_meta_installers(root: Path, group: str, component: str, slot: str, ab_pair: bool) -> list[Path]:
    """从 Meta/<group>/<component> 读取指定 HWIndex 的 InstallerFile 并核对组件与 A/B 身份"""
    meta_root = root / "Meta"
    data_root = root / "Data"
    comp_meta = ensure_no_symlink(meta_root / group / component, meta_root)
    targets = (
        [(comp_meta / "A", f"{group}.{component}.A"), (comp_meta / "B", f"{group}.{component}.B")]
        if ab_pair
        else [(comp_meta, f"{group}.{component}")]
    )
    installers: list[Path] = []
    for sub, expected_pkg in targets:
        if not sub.is_dir():
            raise ValueError(f"Meta/{group}/{component} 缺少清单目录 {sub.name}")
        ensure_no_symlink(sub, meta_root)
        mnf_files = [p for p in sub.iterdir() if p.is_file() and p.name.endswith(".mnf")]
        if len(mnf_files) != 1:
            raise ValueError(f"Meta/{group}/{component}/{sub.name} 须恰好包含一个 .mnf 文件")
        doc = _read_json(mnf_files[0], meta_root)
        if doc.get("PackageName") != expected_pkg:
            raise ValueError(f"{mnf_files[0].name} PackageName ({doc.get('PackageName')}) 与预期 {expected_pkg} 不符")
        hw_list = doc.get("HWIndex")
        if not isinstance(hw_list, list):
            raise ValueError(f"{mnf_files[0].name} 缺少 HWIndex 列表")
        matches = [
            entry for entry in hw_list
            if isinstance(entry, dict) and str(entry.get("Index")) == slot
        ]
        if len(matches) != 1:
            raise ValueError(f"Meta/{group}/{component} 中未找到唯一槽位 {slot}")
        inst_rel = matches[0].get("InstallerFile")
        installers.append(safe_relpath(data_root, inst_rel, expect_file=True))
    if ab_pair and installers[0] == installers[1]:
        raise ValueError(f"Meta/{group}/{component} 槽位 {slot} 的 A/B 清单指向了同一文件")
    return installers


def _parse_image_installer(inst_path: Path) -> tuple[Path, str, int, int, tuple[str, ...]]:
    slot_dir = inst_path.parent
    doc = _read_json(inst_path, slot_dir)
    if doc.get("Type") != "image":
        raise ValueError(f"{inst_path.name} 清单类型不是 image")
    revisions = doc.get("Revisions")
    if not isinstance(revisions, list) or not revisions:
        raise ValueError(f"{inst_path.name} 缺少 Revisions")

    parsed = set()
    for rev in revisions:
        if not isinstance(rev, dict):
            raise ValueError(f"{inst_path.name} Revisions 包含非对象项")
        src_rel = rev.get("SourceImage")
        if not isinstance(src_rel, str):
            raise ValueError(f"{inst_path.name} 缺少 SourceImage")
        header_size = _require_int(rev.get("HeaderSize"), "HeaderSize")
        if header_size != SWUP_HEADER_SIZE:
            raise ValueError(f"{inst_path.name} 不支持的 HeaderSize={header_size}")
        header_sha1 = rev.get("HeaderCheckSum")
        if not isinstance(header_sha1, str) or not _SHA1_RE.fullmatch(header_sha1):
            raise ValueError(f"{inst_path.name} 缺少有效的 HeaderCheckSum")
        file_size = _require_int(rev.get("FileSize"), "FileSize")
        chunk_size = _require_int(rev.get("CheckSumSize"), "CheckSumSize")
        checksums = _require_sha1_list(rev.get("CheckSum"), "CheckSum")
        _validate_chunk_plan(file_size, SWUP_HEADER_SIZE, chunk_size, checksums, inst_path.name)
        src_path = safe_relpath(slot_dir, src_rel, expect_file=True)
        parsed.add((src_path, header_sha1.lower(), file_size, chunk_size, checksums))

    if len(parsed) != 1:
        raise ValueError(f"{inst_path.parent.parent.name}/{slot_dir.name} 存在不一致的镜像修订")
    return parsed.pop()


def resolve_mmx3_component(
    root: Path,
    component: str,
    slot: str,
    ab_pair: bool,
    verify_chunks: bool,
    expected_dir_name: str | None = None,
) -> Path:
    """按 Meta/MMX3 清单解析组件并核对 A/B 一致性、SWUP 头及可选分块 SHA-1"""
    installers = _lookup_meta_installers(root, "MMX3", component, slot, ab_pair=ab_pair)
    specs = [_parse_image_installer(inst) for inst in installers]
    if len(set(specs)) != 1:
        raise ValueError(f"MMX3.{component} 槽位 {slot} 的 A/B 清单源镜像或摘要不一致")
    src_path, header_sha1, file_size, chunk_size, checksums = specs[0]
    if expected_dir_name is not None and installers[0].parent.parent.name != expected_dir_name:
        raise ValueError(f"MMX3.{component} 来源目录与所选发行版不一致")

    if src_path.stat().st_size != file_size:
        raise ValueError(f"镜像尺寸与 installer 不一致 {src_path.name}")
    with src_path.open("rb") as fp:
        header = fp.read(SWUP_HEADER_SIZE)
    if len(header) != SWUP_HEADER_SIZE or header[6:27] != SWUP_MAGIC:
        raise ValueError(f"缺少 SWUP 头标识 {src_path.name}")
    if hashlib.sha1(header).hexdigest() != header_sha1:
        raise ValueError(f"SWUP 头摘要校验失败 {src_path.name}")
    if verify_chunks:
        _verify_chunks_streaming(src_path, SWUP_HEADER_SIZE, chunk_size, checksums)
    return src_path


def resolve_ui_resource(root: Path, ui_slot: str, expected_path: Path, verify_chunks: bool) -> Path:
    """按 Meta/HmiRes/UI 清单校验 hmi_ui_res.img 尺寸、来源与可选全量分块摘要"""
    installers = _lookup_meta_installers(root, "HmiRes", "UI", ui_slot, ab_pair=False)
    inst_path = installers[0]
    doc = _read_json(inst_path, inst_path.parent)
    if doc.get("Type") != "filecopy":
        raise ValueError(f"{inst_path.name} 清单类型不是 filecopy")
    ops = doc.get("Operations")
    if not isinstance(ops, list):
        raise ValueError(f"{inst_path.name} 缺少 Operations")
    matches = [
        item
        for op in ops
        if isinstance(op, dict) and op.get("Type") == "Copy" and isinstance(op.get("Files"), list)
        for item in op["Files"]
        if isinstance(item, dict) and item.get("Source") == "hmi_ui_res.img"
    ]
    if len(matches) != 1:
        raise ValueError("HmiRes.UI 清单须恰好声明一个 hmi_ui_res.img")
    entry = matches[0]
    file_size = _require_int(entry.get("FileSize"), "FileSize")
    chunk_size = _require_int(entry.get("CheckSumSize"), "CheckSumSize")
    checksums = _require_sha1_list(entry.get("CheckSum"), "CheckSum")
    _validate_chunk_plan(file_size, 0, chunk_size, checksums, "hmi_ui_res.img")

    src_path = safe_relpath(inst_path.parent, "hmi_ui_res.img", expect_file=True)
    if src_path != expected_path:
        raise ValueError("HmiRes.UI 清单来源与选定资源镜像不一致")
    if src_path.stat().st_size != file_size:
        raise ValueError("UI 资源镜像尺寸与 installer 不一致")
    if verify_chunks:
        _verify_chunks_streaming(src_path, 0, chunk_size, checksums)
    return src_path
