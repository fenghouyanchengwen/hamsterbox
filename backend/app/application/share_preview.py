"""只读分享包预览；不修改数据库，也不将 ZIP 解压到磁盘。"""

from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
import json
import re
import stat
from uuid import UUID
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from app.application.errors import CodedApplicationError
from app.application.share_export import (
    COVER_MEDIA_TYPES,
    MAX_ARCHIVE_BYTES,
    MAX_COVER_BYTES,
    MAX_MANIFEST_BYTES,
    VALIDATOR,
)
from app.domain.share_package_schema import SHARE_PACKAGE_V1_SCHEMA

MAX_ARCHIVE_MEMBERS = 10001
COVER_NAME = re.compile(r"^covers/[0-9a-f]{64}\.(png|jpg|jpeg|webp)$")


class SharePreviewError(CodedApplicationError, ValueError):
    """分享包无效或不安全；错误不包含本机路径。"""

    code = "SHARE_PACKAGE_INVALID"
    status_code = 422


@dataclass(frozen=True)
class SharePreview:
    manifest: dict
    warnings: tuple[str, ...]
    # 通过校验的封面内容，键为包内路径；只在内存中保存，导入确认后才落盘。
    covers: dict[str, bytes] = field(default_factory=dict)

    def cover_status(self, entry: dict) -> str:
        """条目封面状态：none 无封面，valid 可保存，invalid 缺失或校验失败。"""
        cover = entry["cover"]
        if cover is None:
            return "none"
        return "valid" if cover["archive_path"] in self.covers else "invalid"


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SharePreviewError("manifest 含有重复字段")
        result[key] = value
    return result


def _reject_nonfinite(value):
    raise SharePreviewError("manifest 含有非标准 JSON 数值")


def _project_known_fields(value, schema):
    if "$ref" in schema:
        schema = SHARE_PACKAGE_V1_SCHEMA["$defs"][schema["$ref"].rsplit("/", 1)[-1]]
    if isinstance(value, dict):
        if "oneOf" in schema:
            return _project_known_fields(value, schema["oneOf"][0])
        return {
            field: _project_known_fields(value[field], rules)
            for field, rules in schema["properties"].items()
            if field in value
        }
    if isinstance(value, list):
        return [_project_known_fields(item, schema["items"]) for item in value]
    if schema.get("format") == "uuid":
        return str(UUID(value))
    return value


def preview_tag_color_groups(manifest: dict) -> list[dict]:
    """导入预览的着色分组。只给出分组，不包含色值。

    有 category_ref 的标签按该字符串的 Unicode 码点序分组，同组同色。
    没有该字段的标签各自成组，排在分类组之后，顺序为包中首次出现的顺序。
    同一份 manifest 多次计算的结果相同。展示层按这个顺序取调色板。
    """
    categorized: dict[str, list[str]] = {}
    uncategorized: list[str] = []
    seen: set[str] = set()
    for entry in manifest["entries"]:
        for tag in entry["tags"]:
            ref = tag["tag_ref"]
            if ref in seen:
                continue
            seen.add(ref)
            category = tag.get("category_ref")
            if isinstance(category, str) and category.strip():
                categorized.setdefault(category, []).append(ref)
            else:
                uncategorized.append(ref)
    groups = [
        {"category_ref": name, "tag_refs": categorized[name]}
        for name in sorted(categorized)
    ]
    groups.extend({"category_ref": None, "tag_refs": [ref]} for ref in uncategorized)
    return groups


def _check_semantics(manifest):
    entry_ids, resource_ids, tag_defs = set(), set(), {}
    for entry in manifest["entries"]:
        if not entry["title"].strip():
            raise SharePreviewError("条目标题不能为空")
        if entry["share_id"] in entry_ids:
            raise SharePreviewError("条目分享标识重复")
        if "types" in entry and entry["types"][0] != entry["type"]:
            raise SharePreviewError("体裁列表的第一项必须是主体裁 type")
        entry_ids.add(entry["share_id"])
        refs = set()
        for tag in entry["tags"]:
            ref = tag["tag_ref"]
            if not tag["name"].strip():
                raise SharePreviewError("标签名称不能为空")
            definition = (tag["name"], tag.get("category_ref"))
            if ref in refs or (ref in tag_defs and tag_defs[ref] != definition):
                raise SharePreviewError("标签引用重复或定义不一致")
            refs.add(ref)
            tag_defs[ref] = definition
        associated = set()
        for relation in entry["entry_tags"]:
            ref = relation["tag_ref"]
            rating = relation["rating"]
            if rating is not None and type(rating) is not int:
                raise SharePreviewError("标签评分必须是 JSON 整数")
            if ref not in refs or ref in associated:
                raise SharePreviewError("条目标签引用不存在或重复")
            associated.add(ref)
        for resource in entry["resources"]:
            name = resource["file_name"]
            if (name in (".", "..") or any(c in name for c in "/\\:")
                    or any(ord(c) < 32 for c in name)):
                raise SharePreviewError("资源文件名不安全")
            if resource["share_id"] in resource_ids:
                raise SharePreviewError("资源分享标识重复")
            resource_ids.add(resource["share_id"])
            if resource["availability_at_export"] == "present" and (
                resource["sha256"] is None or resource["size_bytes"] is None
            ):
                raise SharePreviewError("可用资源缺少大小或指纹")


def preview_share_package(data: bytes) -> SharePreview:
    """验证包并返回元数据、封面警告和通过校验的封面内容；不自动匹配本地文件或执行导入。"""
    if not isinstance(data, bytes) or len(data) > MAX_ARCHIVE_BYTES:
        raise SharePreviewError("分享包内容无效或超过大小限制")
    try:
        with ZipFile(BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ARCHIVE_MEMBERS:
                raise SharePreviewError("分享包文件数量超过限制")
            if sum(info.file_size for info in infos) > MAX_ARCHIVE_BYTES:
                raise SharePreviewError("分享包解压后大小超过限制")
            names = [info.filename for info in infos]
            if len(names) != len(set(names)) or names.count("manifest.json") != 1:
                raise SharePreviewError("manifest 缺失或压缩包路径重复")
            for info in infos:
                if info.orig_filename != info.filename or (
                    info.filename != "manifest.json" and not COVER_NAME.fullmatch(info.filename)
                ):
                    raise SharePreviewError("分享包包含不允许的文件或路径")
                if (info.is_dir() or info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or (info.create_system == 3 and stat.S_ISLNK(info.external_attr >> 16))):
                    raise SharePreviewError("分享包包含不支持的压缩条目")
                limit = MAX_MANIFEST_BYTES if info.filename == "manifest.json" else MAX_COVER_BYTES
                if info.file_size > limit:
                    raise SharePreviewError("分享包内文件超过大小限制")
            raw = archive.read("manifest.json")
            if raw.startswith(b"\xef\xbb\xbf"):
                raise SharePreviewError("manifest 不允许 UTF-8 BOM")
            manifest = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_json_object,
                parse_constant=_reject_nonfinite,
            )
            if not VALIDATOR.is_valid(manifest):
                raise SharePreviewError("分享包元数据不符合格式规范")
            manifest = _project_known_fields(manifest, SHARE_PACKAGE_V1_SCHEMA)
            json.dumps(manifest, ensure_ascii=False).encode("utf-8")
            _check_semantics(manifest)
            warnings, referenced, covers = [], set(), {}
            for entry in manifest["entries"]:
                cover = entry["cover"]
                if cover is None:
                    continue
                path = cover["archive_path"]
                referenced.add(path)
                if path not in names:
                    warnings.append("条目封面缺失")
                    continue
                try:
                    content = archive.read(path)
                except (BadZipFile, EOFError, zlib.error):
                    warnings.append("条目封面读取失败")
                    continue
                extension = path.rsplit(".", 1)[-1]
                signature_ok = (
                    (extension == "png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
                    or (extension in ("jpg", "jpeg") and content.startswith(b"\xff\xd8\xff"))
                    or (extension == "webp" and len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP")
                )
                if (len(content) != cover["size_bytes"] or sha256(content).hexdigest() != cover["sha256"]
                        or not path.split("/")[-1].startswith(cover["sha256"] + ".")
                        or cover["media_type"] != COVER_MEDIA_TYPES[extension] or not signature_ok):
                    warnings.append("条目封面校验失败")
                    continue
                covers[path] = content
            if any(name != "manifest.json" and name not in referenced for name in names):
                raise SharePreviewError("分享包含未引用的文件")
            return SharePreview(manifest=manifest, warnings=tuple(warnings), covers=covers)
    except SharePreviewError:
        raise
    except (OSError, BadZipFile, RuntimeError, EOFError, zlib.error, ValueError) as exc:
        raise SharePreviewError("无法读取或校验分享包") from exc
