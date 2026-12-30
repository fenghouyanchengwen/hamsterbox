from datetime import datetime, timezone
from uuid import uuid4

from app.adapters.cover_store import LocalCoverStore, StoredCover
from app.application.errors import (
    EntryCoverNotFoundError,
    EntryNotFoundError,
    EntryReviewTooLongError,
    InvalidEntryLifecycleError,
    ResourceNotFoundError,
)
from app.application.ports import EntryRepository, ResourceRepository
from app.domain.entry import (
    EntryCreate,
    EntryDetail,
    EntryRead,
    EntryUpdate,
    LifecycleState,
)

MAX_REVIEW_LENGTH = 10_000
_UNSET = object()


class EntryService:
    def __init__(
        self,
        repository: EntryRepository,
        resource_repository: ResourceRepository | None = None,
        cover_store: LocalCoverStore | None = None,
    ) -> None:
        self.repository = repository
        self.resource_repository = resource_repository
        self.cover_store = cover_store or LocalCoverStore()

    def create_entry(self, payload: EntryCreate) -> EntryRead:
        return self._create_with_state(payload, LifecycleState.LIBRARY)

    def create_temporary_entry(
        self,
        payload: EntryCreate,
        *,
        source_resource_ids: list[int] | None = None,
    ) -> EntryRead | EntryDetail:
        """为部分资源分享流程创建隐藏的 temporary 派生条目，不修改原条目。"""
        source_resources = []
        if source_resource_ids:
            if self.resource_repository is None:
                raise InvalidEntryLifecycleError("当前条目服务未配置资源仓储")
            seen: set[int] = set()
            for rid in source_resource_ids:
                if rid in seen:
                    continue
                seen.add(rid)
                stored = self.resource_repository.get(rid)
                if stored is None:
                    raise ResourceNotFoundError(
                        f"资源 {rid} 不存在",
                        details={"resource_id": rid},
                    )
                source_resources.append(stored)

        created = self._create_with_state(payload, LifecycleState.TEMPORARY)

        if source_resources and self.resource_repository is not None:
            now = datetime.now(timezone.utc)
            copied = []
            for stored in source_resources:
                item = self.resource_repository.create(
                    share_id=str(uuid4()),
                    entry_id=created.id,
                    path=stored.path,
                    file_name=stored.data.file_name,
                    extension=stored.data.extension,
                    size_bytes=stored.data.size_bytes or 0,
                    mtime_ns=stored.data.mtime_ns or 0,
                    sha256=stored.data.sha256 or "",
                    availability=stored.data.availability,
                    created_at=now,
                )
                copied.append(item.data)
            return EntryDetail(**created.model_dump(), resources=copied)

        if self.resource_repository is not None:
            return EntryDetail(**created.model_dump(), resources=[])
        return created

    def promote_temporary_entry(
        self,
        entry_id: int,
        *,
        review: str | None | object = _UNSET,
    ) -> EntryRead:
        """分享成功后将 temporary 派生条目保存为正式 library 条目。"""
        entry = self._require_entry(entry_id)
        if entry.lifecycle_state != LifecycleState.TEMPORARY:
            raise InvalidEntryLifecycleError(
                f"条目 {entry_id} 不是临时派生条目，不能执行转正",
                details={"entry_id": entry_id, "lifecycle_state": entry.lifecycle_state.value},
            )

        values: dict[str, object] = {
            "lifecycle_state": LifecycleState.LIBRARY,
            "updated_at": datetime.now(timezone.utc),
        }
        if review is not _UNSET:
            assert review is None or isinstance(review, str)
            self._validate_review(review)
            values["review"] = review

        updated = self.repository.update(entry_id, values)
        if updated is None:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        return updated

    def discard_temporary_entry(self, entry_id: int) -> None:
        """分享取消、失败或选择删除时清理 temporary 派生条目，保护正式条目。"""
        entry = self._require_entry(entry_id)
        if entry.lifecycle_state != LifecycleState.TEMPORARY:
            raise InvalidEntryLifecycleError(
                f"条目 {entry_id} 是正式库条目，不能作为临时条目清理",
                details={"entry_id": entry_id, "lifecycle_state": entry.lifecycle_state.value},
            )
        old_cover_path = self.repository.get_cover_path(entry_id)
        if not self.repository.delete(entry_id):
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        self._cleanup_orphan_cover(old_cover_path)

    def get_entry(self, entry_id: int) -> EntryRead | EntryDetail:
        entry = self._require_entry(entry_id)

        if self.resource_repository is None:
            return entry

        resources = self.resource_repository.list_by_entry(entry_id)
        return EntryDetail(**entry.model_dump(), resources=resources)

    def update_entry(
        self,
        entry_id: int,
        payload: EntryUpdate,
    ) -> EntryRead:
        self._require_entry(entry_id)

        values = payload.model_dump(exclude_unset=True)
        if "review" in values:
            self._validate_review(values["review"])
        if "types" in values and values["types"]:
            values["type"] = values["types"][0]
        elif "type" in values and values["type"] is not None:
            values["types"] = [values["type"]]

        old_cover_path: str | None = None
        new_cover_path: str | None = None
        cover_changed = "cover_path" in values
        if cover_changed:
            old_cover_path = self.repository.get_cover_path(entry_id)
            new_cover_path = self._import_cover_path(values["cover_path"])
            values["cover_path"] = new_cover_path

        values["updated_at"] = datetime.now(timezone.utc)

        try:
            updated = self.repository.update(entry_id, values)
        except Exception:
            if cover_changed and new_cover_path and new_cover_path != old_cover_path:
                self._cleanup_orphan_cover(new_cover_path)
            raise

        if updated is None:
            if cover_changed and new_cover_path and new_cover_path != old_cover_path:
                self._cleanup_orphan_cover(new_cover_path)
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )

        if cover_changed and old_cover_path and old_cover_path != new_cover_path:
            self._cleanup_orphan_cover(old_cover_path)

        return updated

    def set_entry_cover(self, entry_id: int, content: bytes) -> EntryRead:
        """直接上传封面图片字节并托管存储，自动清理无引用的旧托管封面。"""
        self._require_entry(entry_id)
        old_cover_path = self.repository.get_cover_path(entry_id)
        new_cover_path = str(self.cover_store.store_bytes(content))

        try:
            updated = self.repository.update(
                entry_id,
                {
                    "cover_path": new_cover_path,
                    "updated_at": datetime.now(timezone.utc),
                },
            )
        except Exception:
            if new_cover_path != old_cover_path:
                self._cleanup_orphan_cover(new_cover_path)
            raise

        if updated is None:
            if new_cover_path != old_cover_path:
                self._cleanup_orphan_cover(new_cover_path)
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )

        if old_cover_path and old_cover_path != new_cover_path:
            self._cleanup_orphan_cover(old_cover_path)

        return updated

    def get_entry_cover(self, entry_id: int) -> StoredCover:
        """读取条目托管封面的二进制内容与媒体类型。"""
        self._require_entry(entry_id)
        cover_path = self.repository.get_cover_path(entry_id)
        if not cover_path:
            raise EntryCoverNotFoundError(
                f"条目 {entry_id} 未设置封面",
                details={"entry_id": entry_id},
            )
        return self.cover_store.read(cover_path)

    def delete_entry_cover(self, entry_id: int) -> None:
        """移除条目封面并在无其他引用时清理托管文件。"""
        self._require_entry(entry_id)
        old_cover_path = self.repository.get_cover_path(entry_id)
        if not old_cover_path:
            return

        updated = self.repository.update(
            entry_id,
            {
                "cover_path": None,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        if updated is None:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        self._cleanup_orphan_cover(old_cover_path)

    def remove_entry(self, entry_id: int) -> None:
        """移出库：软删除进入回收站（lifecycle_state=removed），磁盘文件与记录保留。"""
        entry = self._require_entry(entry_id)
        if entry.lifecycle_state == LifecycleState.REMOVED:
            raise InvalidEntryLifecycleError(
                f"条目 {entry_id} 已在回收站中",
                details={"entry_id": entry_id, "lifecycle_state": entry.lifecycle_state.value},
            )
        updated = self.repository.update(
            entry_id,
            {
                "lifecycle_state": LifecycleState.REMOVED,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        if updated is None:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )

    def restore_entry(self, entry_id: int) -> EntryRead:
        """从回收站恢复条目为正式库条目。"""
        entry = self._find_entry(entry_id)
        if entry.lifecycle_state != LifecycleState.REMOVED:
            raise InvalidEntryLifecycleError(
                f"条目 {entry_id} 不在回收站中，不能恢复",
                details={"entry_id": entry_id, "lifecycle_state": entry.lifecycle_state.value},
            )
        updated = self.repository.update(
            entry_id,
            {
                "lifecycle_state": LifecycleState.LIBRARY,
                "updated_at": datetime.now(timezone.utc),
            },
        )
        if updated is None:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        return updated

    def purge_entry(self, entry_id: int) -> None:
        """彻底删除回收站中的条目（连同资源记录与托管封面）。"""
        entry = self._find_entry(entry_id)
        if entry.lifecycle_state != LifecycleState.REMOVED:
            raise InvalidEntryLifecycleError(
                f"条目 {entry_id} 不在回收站中，不能彻底删除",
                details={"entry_id": entry_id, "lifecycle_state": entry.lifecycle_state.value},
            )
        old_cover_path = self.repository.get_cover_path(entry_id)
        if not self.repository.delete(entry_id):
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        self._cleanup_orphan_cover(old_cover_path)

    def list_removed_entries(self) -> list[EntryRead]:
        """回收站列表：最近移出的排在前面。"""
        return self.repository.list_removed()

    def empty_recycle_bin(self) -> int:
        """清空回收站，返回彻底删除的条目数。"""
        removed = self.repository.list_removed()
        for entry in removed:
            self.purge_entry(entry.id)
        return len(removed)

    def _create_with_state(
        self,
        payload: EntryCreate,
        lifecycle_state: LifecycleState,
    ) -> EntryRead:
        self._validate_review(payload.review)
        cover_path = self._import_cover_path(payload.cover_path)
        now = datetime.now(timezone.utc)

        try:
            assert payload.type is not None
            return self.repository.create(
                share_id=str(uuid4()),
                title=payload.title,
                entry_type=payload.type,
                entry_types=payload.types,
                description=payload.description,
                cover_path=cover_path,
                review=payload.review,
                lifecycle_state=lifecycle_state,
                created_at=now,
                updated_at=now,
            )
        except Exception:
            if cover_path:
                self._cleanup_orphan_cover(cover_path)
            raise

    def _find_entry(self, entry_id: int) -> EntryRead:
        """按主键取条目，不筛生命周期（回收站里的也要能取到）。"""
        entry = self.repository.get(entry_id)
        if entry is None:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        return entry

    def _require_entry(self, entry_id: int) -> EntryRead:
        """普通接口用的查询：已被移入回收站的条目视为不存在。"""
        entry = self._find_entry(entry_id)
        if entry.lifecycle_state == LifecycleState.REMOVED:
            raise EntryNotFoundError(
                f"条目 {entry_id} 不存在",
                details={"entry_id": entry_id},
            )
        return entry

    @staticmethod
    def _validate_review(review: str | None) -> None:
        if review is not None and len(review) > MAX_REVIEW_LENGTH:
            raise EntryReviewTooLongError(
                f"整体评价最多 {MAX_REVIEW_LENGTH} 个字符",
                details={"field": "review", "max_length": MAX_REVIEW_LENGTH},
            )

    def _import_cover_path(self, raw_path: str | None) -> str | None:
        if raw_path is None:
            return None
        cleaned = raw_path.strip()
        if not cleaned:
            return None
        return str(self.cover_store.store_from_path(cleaned))

    def _cleanup_orphan_cover(self, cover_path: str | None) -> None:
        if not cover_path:
            return
        if self.repository.count_by_cover_path(cover_path) == 0:
            self.cover_store.delete_if_managed(cover_path)
