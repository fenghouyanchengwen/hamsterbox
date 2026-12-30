"""分享包导出：生成元数据包并可附带校验过的封面，不修改资料库或原始文件。"""

from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
import stat
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from jsonschema import Draft202012Validator, FormatChecker

from app.application.errors import CodedApplicationError
from app.db.share_export_repository import ExportResource, ShareExportRepository
from app.domain.share_package_schema import SHARE_PACKAGE_V1_SCHEMA

MAX_MANIFEST_BYTES = 10 * 1024 * 1024
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_COVER_BYTES = 5 * 1024 * 1024
COVER_MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
VALIDATOR = Draft202012Validator(SHARE_PACKAGE_V1_SCHEMA, format_checker=FormatChecker())


class ShareExportError(CodedApplicationError, ValueError):
    """不泄露本机路径的导出错误。"""

    code = "SHARE_EXPORT_INVALID"
    status_code = 422


def _utc(value: datetime) -> str:
    # SQLite 将团队约定的 UTC 时间以无时区形式存储。
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def fingerprint_file(path: str) -> tuple[int, int, str]:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ShareExportError("资源不是普通文件")
        digest = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ShareExportError("计算资源指纹时文件发生变化，请重试")
    return after.st_size, after.st_mtime_ns, digest.hexdigest()


def detect_cover_extension(content: bytes) -> str | None:
    """按文件头识别封面格式，不信任文件扩展名。"""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def read_cover(path: str | None) -> tuple[dict, bytes] | None:
    """读取本机封面并生成包内描述。

    封面缺失、不可读、超过 5 MiB 或不是 PNG/JPEG/WebP 时返回 None，
    此时条目照常导出，只是 `cover` 为空。描述对象不包含本机路径。
    """
    if not path:
        return None
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            content = stream.read(MAX_COVER_BYTES + 1)
    except (OSError, ValueError):
        return None
    if not content or len(content) > MAX_COVER_BYTES:
        return None
    extension = detect_cover_extension(content)
    if extension is None:
        return None
    digest = sha256(content).hexdigest()
    return {
        "archive_path": f"covers/{digest}.{extension}",
        "media_type": COVER_MEDIA_TYPES[extension],
        "sha256": digest,
        "size_bytes": len(content),
    }, content


def _resource_snapshot(resource: ExportResource) -> dict:
    name = resource.file_name
    if (not name or name in (".", "..") or any(c in name for c in "/\\:")
            or any(ord(c) < 32 for c in name)):
        raise ShareExportError("资源文件名不安全")
    try:
        size, _, fingerprint = fingerprint_file(resource.path)
        availability = "present"
    except FileNotFoundError:
        size, fingerprint, availability = resource.size_bytes, resource.sha256, "missing"
    except OSError as exc:
        raise ShareExportError("无法读取资源文件") from exc
    return {
        "share_id": resource.share_id, "file_name": name,
        "extension": resource.extension, "size_bytes": size,
        "sha256": fingerprint, "availability_at_export": availability,
    }


def _tag_snapshot(tag, ref: str) -> dict:
    """写入分类名称供预览分组。没有分类时省略，颜色和主键不进入分享包。"""
    item = {"tag_ref": ref, "name": tag.name}
    category = (tag.category_name or "").strip()
    if category:
        item["category_ref"] = category
    return item


def snapshot_share_entries(
    repository: ShareExportRepository,
    entry_ids: list[int],
    include_covers: bool = True,
    cover_files: dict[str, bytes] | None = None,
    share_notes: dict[int, str] | None = None,
) -> list[dict]:
    """生成条目快照；传入 cover_files 时按包内路径收集封面内容，供打包使用。

    ``share_notes`` 是"导出时为条目写的寄语"，按条目主键索引；
    只随分享包发送，不写入既有条目的本地评价。
    """
    if not entry_ids or any(type(item) is not int or item <= 0 for item in entry_ids):
        raise ShareExportError("请选择至少一个有效条目")
    if len(set(entry_ids)) != len(entry_ids):
        raise ShareExportError("所选条目不能重复")

    notes = share_notes or {}
    snapshots = [repository.get(entry_id) for entry_id in entry_ids]
    if any(entry is None for entry in snapshots):
        raise ShareExportError("所选条目不存在或不是正式条目")
    refs = {}
    entries = []
    for entry in snapshots:
        tags, relationships = [], []
        for tag in entry.tags:
            if tag.local_id not in refs:
                refs[tag.local_id] = str(uuid4())
            ref = refs[tag.local_id]
            tags.append(_tag_snapshot(tag, ref))
            relationships.append({"tag_ref": ref, "rating": tag.rating})
        cover = read_cover(entry.cover_path) if include_covers else None
        if cover is not None and cover_files is not None:
            cover_files[cover[0]["archive_path"]] = cover[1]
        raw_note = notes.get(entry.entry_id)
        note = raw_note.strip() if isinstance(raw_note, str) else ""
        entries.append({
            "share_id": entry.share_id, "title": entry.title, "type": entry.type,
            "types": list(entry.types or (entry.type,)),
            "description": entry.description, "review_mode": "original",
            "source_review": entry.review, "share_review": None,
            "share_note": note or None,
            "created_at": _utc(entry.created_at), "updated_at": _utc(entry.updated_at),
            "resources": [_resource_snapshot(resource) for resource in entry.resources],
            "tags": tags, "entry_tags": relationships,
            "cover": None if cover is None else cover[0],
        })
    return entries


def create_share_manifest(entries: list[dict], source_library_id: str, app_version: str) -> dict:
    try:
        library_id = str(UUID(source_library_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ShareExportError("来源资料库标识必须是有效 UUID") from exc

    return {
        "format": "hamsterbox-share-package",
        "format_version": "1.0.0",
        "generated_by": {"name": "HamsterBox", "version": app_version},
        "package_id": str(uuid4()),
        "source_library_id": library_id,
        "created_at": _utc(datetime.now(timezone.utc)),
        "entries": entries,
    }


def encode_share_manifest(manifest: dict) -> bytes:
    if not VALIDATOR.is_valid(manifest):
        raise ShareExportError("分享包元数据不符合格式规范")
    encoded = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_MANIFEST_BYTES:
        raise ShareExportError("分享包元数据超过大小限制")
    return encoded


def pack_share_manifest(manifest: dict, cover_files: dict[str, bytes] | None = None) -> bytes:
    encoded = encode_share_manifest(manifest)
    referenced = {entry["cover"]["archive_path"] for entry in manifest["entries"] if entry["cover"]}
    covers = {path: content for path, content in (cover_files or {}).items() if path in referenced}
    if referenced - covers.keys():
        raise ShareExportError("分享包引用的封面内容缺失")
    if len(encoded) + sum(len(content) for content in covers.values()) > MAX_ARCHIVE_BYTES:
        raise ShareExportError("封面总大小超过分享包上限，请减少条目或不带封面导出")
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", encoded)
        for path in sorted(covers):
            # 图片本身已压缩，直接存储即可。
            archive.writestr(path, covers[path], compress_type=ZIP_STORED)
    data = output.getvalue()
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ShareExportError("封面总大小超过分享包上限，请减少条目或不带封面导出")
    return data


def export_share_package(repository: ShareExportRepository, entry_ids: list[int],
                         source_library_id: str | None = None, app_version: str = "0.3.0",
                         include_covers: bool = True,
                         share_notes: dict[int, str] | None = None) -> bytes:
    cover_files: dict[str, bytes] = {}
    entries = snapshot_share_entries(
        repository, entry_ids, include_covers, cover_files, share_notes=share_notes,
    )
    library_id = source_library_id if source_library_id is not None else repository.get_or_create_library_id()
    return pack_share_manifest(create_share_manifest(entries, library_id, app_version), cover_files)
