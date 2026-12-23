"""预览并导入分享包元数据，基于接收方已登记的文件完成匹配。"""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import stat
from uuid import UUID, uuid4

from app.application.errors import CodedApplicationError
from app.application.share_export import ShareExportError, fingerprint_file
from app.application.share_preview import preview_share_package, preview_tag_color_groups
from app.db.share_import_repository import ShareImportRepository
from app.db.records import normalize_tag_name
from app.db.session import covers_directory


class ShareImportSelectionError(CodedApplicationError):
    code = "SHARE_IMPORT_SELECTION_INVALID"
    status_code = 422


class ShareImportConflictError(CodedApplicationError):
    code = "SHARE_IMPORT_CONFLICT"
    status_code = 409


@dataclass(frozen=True)
class VerifiedFile:
    resource_id: int
    entry_title: str
    path: Path
    size: int
    mtime_ns: int
    digest: str


@dataclass(frozen=True)
class ResourceMatch:
    share_id: str
    status: str
    candidates: tuple[VerifiedFile, ...] = ()

    def to_response(self) -> dict:
        return {
            "share_id": self.share_id,
            "status": self.status,
            "candidate_count": len(self.candidates),
            # 只给出本机资源主键、文件名和所属条目标题，供用户挑选；不返回本机路径。
            "candidates": [
                {
                    "resource_id": candidate.resource_id,
                    "file_name": candidate.path.name,
                    "entry_title": candidate.entry_title,
                }
                for candidate in self.candidates
            ],
        }


def _tag_categories(repository: ShareImportRepository, entries: list[dict], assignments: list[str]) -> dict[str, int]:
    known_refs = {tag["tag_ref"] for entry in entries for tag in entry["tags"]}
    targets = {}
    for assignment in assignments:
        ref, _, category = assignment.partition(":")
        try:
            ref = str(UUID(ref))
            category_id = int(category)
        except ValueError as exc:
            raise ShareImportSelectionError("标签分类选择格式无效") from exc
        if ref not in known_refs or ref in targets or not 0 < category_id < 2**63:
            raise ShareImportSelectionError("标签或目标分类无效，或标签选择重复")
        if repository.categories.get(category_id) is None:
            raise ShareImportSelectionError("所选标签分类不存在")
        targets[ref] = category_id
    return targets


def _resolved_tag_categories(
    repository: ShareImportRepository, entries: list[dict], assignments: list[str],
) -> dict[str, int]:
    """确定每个包内标签的本地目标分类。

    明确传入的 ``tag_category`` 最优先。没有明确指定时，接收方已有同名标签
    （规范化名称相同）就沿用那个标签所属的本地分类，这样导入后的标签会
    直接继承接收方的分类颜色，而不是先落到「未分类标签」。只有找不到
    已有标签（或有多个同名标签且无法唯一确定）时才留给调用方走未分类兜底。
    """
    targets = _tag_categories(repository, entries, assignments)
    categories = {category.id: category for category in repository.categories.list_all()}
    tags_by_name: dict[str, list] = {}
    for tag in repository.tags.list_all():
        tags_by_name.setdefault(tag.normalized_name, []).append(tag)

    for entry in entries:
        for tag in entry["tags"]:
            ref = tag["tag_ref"]
            if ref in targets:
                continue
            candidates = tags_by_name.get(normalize_tag_name(tag["name"]), [])
            category_ids = {item.category_id for item in candidates if item.category_id in categories}
            if not category_ids:
                continue

            chosen = None
            category_ref = (tag.get("category_ref") or "").strip().casefold()
            if category_ref:
                same_named = [
                    category_id for category_id in category_ids
                    if categories[category_id].name.strip().casefold() == category_ref
                ]
                if len(same_named) == 1:
                    chosen = same_named[0]
            if chosen is None:
                if len(category_ids) == 1:
                    chosen = next(iter(category_ids))
                else:
                    non_uncategorized = [
                        category_id for category_id in category_ids
                        if categories[category_id].system_key != "uncategorized"
                    ]
                    if len(non_uncategorized) == 1:
                        chosen = non_uncategorized[0]
            if chosen is not None:
                targets[ref] = chosen
    return targets


def _resource_choices(entries: list[dict], choices: list[str]) -> dict[str, int]:
    known = {resource["share_id"] for entry in entries for resource in entry["resources"]}
    selected = {}
    for choice in choices:
        ref, _, resource = choice.partition(":")
        try:
            ref = str(UUID(ref))
            resource_id = int(resource)
        except ValueError as exc:
            raise ShareImportSelectionError("资源候选选择格式无效") from exc
        if ref not in known or ref in selected or not 0 < resource_id < 2**63:
            raise ShareImportSelectionError("资源或候选文件无效，或资源选择重复")
        selected[ref] = resource_id
    return selected


def _ratings(
    entry: dict,
    categories: dict[str, int],
    default_category: int | None,
    allowed_refs: set[str] | None = None,
) -> tuple[dict, list[str]]:
    names = {tag["tag_ref"]: tag["name"].strip() for tag in entry["tags"]}
    ratings = {}
    conflicts = set()
    for relation in entry["entry_tags"]:
        ref = relation["tag_ref"]
        # 多粒度导入：只保留用户勾选的标签（allowed_refs 为 None 表示全部）。
        if allowed_refs is not None and ref not in allowed_refs:
            continue
        name = names[ref]
        category = categories.get(ref, default_category)
        key = (category, normalize_tag_name(name))
        if key in ratings and ratings[key][1] != relation["rating"]:
            conflicts.add(name)
        ratings[key] = (name, relation["rating"])
    return ratings, sorted(conflicts)


def _entry_scoped(entries: list[dict], pairs: list[str], *, kind: str) -> dict[str, set[str]]:
    """解析 ``<entry_share_id>:<值>`` 形式的选择参数，按条目的 share_id 归组。

    ``kind`` 为 ``field`` 时值只能是 description / review；
    为 ``tag`` 时值是该条目的 tag_ref。未知条目、未知标签或重复都会报 422。
    """
    known_entries = {entry["share_id"]: entry for entry in entries}
    grouped: dict[str, set[str]] = {}
    for item in pairs:
        entry_part, _, value = item.partition(":")
        try:
            share_id = str(UUID(entry_part))
        except ValueError as exc:
            raise ShareImportSelectionError("选择参数格式无效") from exc
        entry = known_entries.get(share_id)
        if entry is None:
            raise ShareImportSelectionError("选择参数指向的条目不属于当前分享包")
        if kind == "field":
            if value not in ("description", "review"):
                raise ShareImportSelectionError("可选的属性只有 description 与 review")
        else:
            tag_refs = {tag["tag_ref"] for tag in entry["tags"]}
            if value not in tag_refs:
                raise ShareImportSelectionError("所选标签不属于该条目")
        bucket = grouped.setdefault(share_id, set())
        if value in bucket:
            raise ShareImportSelectionError("选择参数重复")
        bucket.add(value)
    return grouped


def _combine_review(review: str | None, note: str | None) -> str | None:
    """把寄语合并进评价：已有评价时另起一段追加，没有评价时直接用寄语。"""
    note = (note or "").strip()
    if not note:
        return review
    if review:
        return f"{review}\n\n{note}"
    return note


def _verified_candidates(repository: ShareImportRepository, digest: str) -> tuple[VerifiedFile, ...]:
    verified = {}
    for resource_id, path, entry_title in repository.resource_candidates_for_hash(digest):
        if not Path(path).is_absolute():
            continue
        try:
            resolved = Path(path).resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if resolved in verified:
            continue
        try:
            size, mtime_ns, current_digest = fingerprint_file(str(resolved))
        except (OSError, RuntimeError, ShareExportError):
            continue
        if current_digest == digest:
            verified[resolved] = VerifiedFile(resource_id, entry_title, resolved, size, mtime_ns, digest)
    return tuple(verified.values())


def _resource_matches(
    repository: ShareImportRepository, entries: list[dict], choices: dict[str, int] | None = None,
) -> dict[str, list[ResourceMatch]]:
    choices = choices or {}
    candidates_by_digest = {}
    by_entry = {}
    for entry in entries:
        used_paths = set()
        matches = []
        for resource in entry["resources"]:
            share_id, digest = resource["share_id"], resource["sha256"]
            if repository.has_resource(share_id):
                matches.append(ResourceMatch(share_id, "conflict"))
                continue
            if digest is None:
                matches.append(ResourceMatch(share_id, "missing"))
                continue
            if digest not in candidates_by_digest:
                candidates_by_digest[digest] = _verified_candidates(repository, digest)
            candidates = candidates_by_digest[digest]
            if resource["size_bytes"] is not None:
                candidates = tuple(candidate for candidate in candidates if candidate.size == resource["size_bytes"])
            if share_id in choices:
                chosen = next(
                    (candidate for candidate in candidates if candidate.resource_id == choices[share_id]), None,
                )
                if chosen is None:
                    raise ShareImportConflictError("所选本地文件已不是该资源的有效候选，请重新预览")
                if chosen.path in used_paths:
                    status = "conflict"
                else:
                    status = "selected"
                    used_paths.add(chosen.path)
                matches.append(ResourceMatch(share_id, status, (chosen,)))
                continue
            if len(candidates) != 1:
                status = "needs_selection" if candidates else "missing"
            elif candidates[0].path in used_paths:
                status = "conflict"
            else:
                status = "auto_linked"
                used_paths.add(candidates[0].path)
            matches.append(ResourceMatch(share_id, status, candidates))
        by_entry[entry["share_id"]] = matches
    return by_entry


def preview_import(
    repository: ShareImportRepository, data: bytes, assignments: list[str], choices: list[str] | None = None,
) -> dict:
    package = preview_share_package(data)
    entries = package.manifest["entries"]
    categories = _resolved_tag_categories(repository, entries, assignments)
    selected_files = _resource_choices(entries, choices or [])
    default = repository.categories.find_by_system_key("uncategorized")
    matches = _resource_matches(repository, entries, selected_files)
    return {
        "package_sha256": sha256(data).hexdigest(),
        "manifest": package.manifest,
        "warnings": package.warnings,
        "tag_color_groups": preview_tag_color_groups(package.manifest),
        "entries": [
            {
                "share_id": entry["share_id"],
                "status": "conflict" if repository.has_entry(entry["share_id"]) else "new",
                "cover_status": package.cover_status(entry),
                "tag_conflicts": _ratings(entry, categories, default.id if default else None)[1],
                "share_note": entry.get("share_note"),
                "resources": [item.to_response() for item in matches[entry["share_id"]]],
            }
            for entry in entries
        ],
    }


def _write_resources(
    repository: ShareImportRepository, entry_id: int, matches: list[ResourceMatch], now: datetime,
) -> list[dict]:
    results = []
    for match in matches:
        if match.status in ("auto_linked", "selected"):
            file = match.candidates[0]
            if repository.has_resource(match.share_id):
                match = ResourceMatch(match.share_id, "conflict")
            else:
                try:
                    info = file.path.stat()
                    unchanged = stat.S_ISREG(info.st_mode) and (
                        info.st_size, info.st_mtime_ns
                    ) == (file.size, file.mtime_ns)
                except OSError:
                    unchanged = False
                if unchanged:
                    repository.create_resource(
                        entry_id, match.share_id, path=str(file.path), file_name=file.path.name,
                        extension=file.path.suffix.lower(), size=file.size,
                        mtime_ns=file.mtime_ns, digest=file.digest, now=now,
                    )
                else:
                    match = ResourceMatch(match.share_id, "missing")
        results.append(match.to_response())
    return results


def _save_cover(directory: Path, archive_path: str, content: bytes, written: list[Path]) -> Path:
    """按摘要命名保存封面；同一封面已存在且内容一致时直接复用。"""
    target = directory / archive_path.split("/")[-1]
    try:
        if target.is_file() and sha256(target.read_bytes()).digest() == sha256(content).digest():
            return target
    except OSError:
        pass
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".{target.name}.{uuid4().hex}.tmp"
    try:
        with open(temporary, "xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    written.append(target)
    return target


def _cleanup_covers(written: list[Path]) -> None:
    for path in written:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def import_package(
    repository: ShareImportRepository,
    data: bytes,
    preview_sha256: str,
    selected: list[UUID],
    assignments: list[str],
    choices: list[str] | None = None,
    covers_dir: Path | None = None,
    *,
    partial: bool = False,
    include_fields: list[str] | None = None,
    include_tags: list[str] | None = None,
    merge_notes: list[UUID] | None = None,
) -> dict:
    """执行导入。

    ``partial=False``（默认）时整条导入，保持原有行为。
    ``partial=True`` 时按选择导入：
    - ``include_fields``：``<entry_share_id>:description`` / ``:review``，未列出则不导入该字段；
    - ``include_tags``：``<entry_share_id>:<tag_ref>``，只导入列出的标签及其评分；
    - ``merge_notes``：列出的条目把分享包里的 ``share_note``（寄语）合并进评价。
    """
    if sha256(data).hexdigest() != preview_sha256:
        raise ShareImportConflictError("分享包在预览后发生变化，请重新预览")
    package = preview_share_package(data)
    entries = package.manifest["entries"]
    selected_ids = {str(item) for item in selected}
    if len(selected_ids) != len(selected) or selected_ids - {entry["share_id"] for entry in entries}:
        raise ShareImportSelectionError("所选条目重复或不属于当前分享包")

    field_map = _entry_scoped(entries, include_fields or [], kind="field") if partial else {}
    tag_map = _entry_scoped(entries, include_tags or [], kind="tag") if partial else {}
    merge_ids = {str(item) for item in (merge_notes or [])}
    if merge_ids - {entry["share_id"] for entry in entries}:
        raise ShareImportSelectionError("合并寄语的条目不属于当前分享包")

    selected_entries = [entry for entry in entries if not selected_ids or entry["share_id"] in selected_ids]
    selected_files = _resource_choices(entries, choices or [])
    pending = [entry for entry in selected_entries if not repository.has_entry(entry["share_id"])]
    matches = _resource_matches(repository, pending, selected_files)

    now = datetime.now(timezone.utc)
    imported, skipped = [], []
    written_covers: list[Path] = []
    cover_root = covers_dir
    try:
        with repository.transaction():
            categories = _resolved_tag_categories(repository, entries, assignments)
            default = repository.categories.find_by_system_key("uncategorized")
            for entry in selected_entries:
                share_id = entry["share_id"]
                if repository.has_entry(share_id):
                    skipped.append(share_id)
                    continue
                ratings, conflicts = _ratings(
                    entry,
                    categories,
                    default.id if default else None,
                    allowed_refs=tag_map.get(share_id, set()) if partial else None,
                )
                if conflicts:
                    raise ShareImportConflictError("同一条目存在指向同一分类且评分不同的同名标签，请重新选择分类")
                if partial:
                    allowed = field_map.get(share_id, set())
                    description = entry["description"] if "description" in allowed else None
                    review: str | None = (
                        (entry["share_review"] or entry["source_review"]) if "review" in allowed else None
                    )
                else:
                    description = entry["description"]
                    review = entry["share_review"] or entry["source_review"]
                if share_id in merge_ids:
                    review = _combine_review(review, entry.get("share_note"))
                cover_status, cover_path = package.cover_status(entry), None
                if cover_status == "valid":
                    archive_path = entry["cover"]["archive_path"]
                    try:
                        cover_root = cover_root if cover_root is not None else covers_directory()
                        cover_path = str(_save_cover(
                            cover_root, archive_path, package.covers[archive_path], written_covers,
                        ))
                        cover_status = "saved"
                    except OSError:
                        # 封面保存失败不影响其余元数据导入。
                        cover_status = "save_failed"
                entry_id = repository.create_entry(
                    entry, now, cover_path, description=description, review=review,
                )
                for (category_id, _), (name, rating) in ratings.items():
                    if category_id is None:
                        if default is None:
                            default = repository.categories.create(
                                name="未分类标签", system_key="uncategorized", now=now,
                            )
                        category_id = default.id
                    repository.add_rating(entry_id, category_id, name, rating, now)
                resources = matches.get(share_id)
                if resources is None:
                    raise ShareImportConflictError("本地条目状态发生变化，请重新预览")
                imported.append({
                    "share_id": share_id,
                    "entry_id": entry_id,
                    "cover_status": cover_status,
                    "resources": _write_resources(repository, entry_id, resources, now),
                })
    except BaseException:
        # 数据库已回滚，删除本次新写入的封面，避免留下无人引用的文件。
        _cleanup_covers(written_covers)
        raise
    return {"imported": imported, "skipped_share_ids": skipped, "warnings": package.warnings}
