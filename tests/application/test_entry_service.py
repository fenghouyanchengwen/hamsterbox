from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app.adapters.cover_store import LocalCoverStore, MAX_COVER_BYTES
from app.application.entry_service import EntryService
from app.application.errors import (
    EntryCoverInvalidError,
    EntryCoverNotFoundError,
    EntryCoverTooLargeError,
    InvalidEntryLifecycleError,
    NotFoundError,
    ResourceFileMissingError,
    ResourceNotFileError,
    ResourcePathNotAbsoluteError,
)
from app.domain.entry import (
    EntryCreate,
    EntryRead,
    EntryType,
    EntryUpdate,
    LifecycleState,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
WEBP_BYTES = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 8


class InMemoryEntryRepository:
    def __init__(self) -> None:
        self.items: dict[int, EntryRead] = {}
        self.cover_paths: dict[int, str | None] = {}
        self.next_id = 1

    def create(
        self,
        *,
        share_id: str,
        title: str,
        entry_type: EntryType,
        description: str | None,
        cover_path: str | None,
        created_at: datetime,
        updated_at: datetime,
        review: str | None = None,
        lifecycle_state: LifecycleState = LifecycleState.LIBRARY,
        entry_types: list[EntryType] | None = None,
    ) -> EntryRead:
        entry_id = self.next_id
        self.cover_paths[entry_id] = cover_path
        resolved_types = entry_types if entry_types else [entry_type]
        item = EntryRead(
            id=entry_id,
            share_id=share_id,
            title=title,
            type=resolved_types[0],
            types=resolved_types,
            description=description,
            review=review,
            lifecycle_state=lifecycle_state,
            has_cover=bool(cover_path),
            created_at=created_at,
            updated_at=updated_at,
        )
        self.items[entry_id] = item
        self.next_id += 1
        return item

    def get(self, entry_id: int) -> EntryRead | None:
        return self.items.get(entry_id)

    def get_cover_path(self, entry_id: int) -> str | None:
        return self.cover_paths.get(entry_id)

    def count_by_cover_path(self, cover_path: str) -> int:
        return sum(1 for value in self.cover_paths.values() if value == cover_path)

    def update(
        self,
        entry_id: int,
        values: dict[str, Any],
    ) -> EntryRead | None:
        current = self.items.get(entry_id)

        if current is None:
            return None

        data = current.model_dump()
        if "cover_path" in values:
            cover_path = values.pop("cover_path")
            self.cover_paths[entry_id] = cover_path
            data["has_cover"] = bool(cover_path)
        data.update(values)
        updated = EntryRead.model_validate(data)
        self.items[entry_id] = updated
        return updated

    def delete(self, entry_id: int) -> bool:
        if entry_id not in self.items:
            return False

        del self.items[entry_id]
        self.cover_paths.pop(entry_id, None)
        return True


def test_create_entry() -> None:
    repository = InMemoryEntryRepository()
    service = EntryService(repository)

    entry = service.create_entry(
        EntryCreate(title="示例游戏", type=EntryType.GAME, review="通关评价")
    )

    assert entry.id == 1
    assert entry.title == "示例游戏"
    assert entry.type == EntryType.GAME
    assert entry.review == "通关评价"
    assert entry.lifecycle_state == LifecycleState.LIBRARY
    assert entry.has_cover is False


def test_get_missing_entry_raises_not_found() -> None:
    repository = InMemoryEntryRepository()
    service = EntryService(repository)

    with pytest.raises(NotFoundError):
        service.get_entry(999)


def test_update_entry_and_clear_review() -> None:
    repository = InMemoryEntryRepository()
    service = EntryService(repository)

    entry = service.create_entry(
        EntryCreate(title="旧标题", type=EntryType.GAME, review="初版评价")
    )

    updated = service.update_entry(
        entry.id,
        EntryUpdate(title="新标题", review=None),
    )

    assert updated.title == "新标题"
    assert updated.review is None


def test_cover_path_validation_and_redaction(tmp_path: Path) -> None:
    repository = InMemoryEntryRepository()
    covers_dir = tmp_path / "managed_covers"
    service = EntryService(repository, cover_store=LocalCoverStore(covers_dir))

    with pytest.raises(ResourcePathNotAbsoluteError):
        service.create_entry(
            EntryCreate(title="相对路径封面", type=EntryType.IMAGE, cover_path="cover.png")
        )

    with pytest.raises(ResourceFileMissingError):
        service.create_entry(
            EntryCreate(
                title="缺失封面",
                type=EntryType.IMAGE,
                cover_path=str(tmp_path / "missing.png"),
            )
        )

    folder = tmp_path / "dir"
    folder.mkdir()
    with pytest.raises(ResourceNotFileError):
        service.create_entry(
            EntryCreate(title="目录封面", type=EntryType.IMAGE, cover_path=str(folder))
        )

    invalid_cover = tmp_path / "fake.png"
    invalid_cover.write_bytes(b"not-a-real-image")
    with pytest.raises(EntryCoverInvalidError):
        service.create_entry(
            EntryCreate(title="非法封面", type=EntryType.IMAGE, cover_path=str(invalid_cover))
        )

    cover = tmp_path / "poster.png"
    cover.write_bytes(PNG_BYTES)
    created = service.create_entry(
        EntryCreate(title="合法封面", type=EntryType.IMAGE, cover_path=str(cover))
    )
    assert created.has_cover is True
    assert str(cover) not in created.model_dump_json()

    managed_path = Path(repository.cover_paths[created.id] or "")
    assert managed_path.parent == covers_dir.resolve()
    assert managed_path.is_file()
    assert managed_path != cover.resolve()

    # 原图删除后，软件内托管封面仍可正常读取。
    cover.unlink()
    stored = service.get_entry_cover(created.id)
    assert stored.content == PNG_BYTES
    assert stored.media_type == "image/png"


def test_managed_cover_deduplication_cleanup_and_external_protection(tmp_path: Path) -> None:
    repository = InMemoryEntryRepository()
    covers_dir = tmp_path / "managed_covers"
    service = EntryService(repository, cover_store=LocalCoverStore(covers_dir))

    entry_a = service.create_entry(EntryCreate(title="条目A", type=EntryType.GAME))
    entry_b = service.create_entry(EntryCreate(title="条目B", type=EntryType.GAME))

    # 同一张图片只存一份托管文件（按 SHA-256 去重）。
    service.set_entry_cover(entry_a.id, JPEG_BYTES)
    service.set_entry_cover(entry_b.id, JPEG_BYTES)
    path_a = repository.cover_paths[entry_a.id]
    path_b = repository.cover_paths[entry_b.id]
    assert path_a is not None and path_a == path_b
    managed_jpeg = Path(path_a)
    assert managed_jpeg.is_file()

    # 移出条目 A 时条目 B 仍在引用，托管文件必须保留；A 在回收站里也还引用它。
    service.remove_entry(entry_a.id)
    assert managed_jpeg.is_file()

    # 彻底删除条目 A 后 B 仍在引用，托管文件继续保留。
    service.purge_entry(entry_a.id)
    assert managed_jpeg.is_file()

    # 条目 B 更换为 WebP 后，旧 JPEG 无引用自动清理。
    service.set_entry_cover(entry_b.id, WEBP_BYTES)
    assert not managed_jpeg.exists()
    managed_webp = Path(repository.cover_paths[entry_b.id] or "")
    assert managed_webp.is_file()

    # 清空封面后 WebP 自动清理，再次读取报 ENTRY_COVER_NOT_FOUND。
    service.delete_entry_cover(entry_b.id)
    assert not managed_webp.exists()
    with pytest.raises(EntryCoverNotFoundError):
        service.get_entry_cover(entry_b.id)

    # 大小超过 5 MiB 拒绝落盘。
    with pytest.raises(EntryCoverTooLargeError):
        service.set_entry_cover(entry_b.id, PNG_BYTES + b"\x00" * MAX_COVER_BYTES)

    # 历史遗留在托管目录外的外部路径，移出/彻底删除条目时绝不删除原文件。
    external_file = tmp_path / "legacy_external.png"
    external_file.write_bytes(PNG_BYTES)
    legacy_entry = service.create_entry(EntryCreate(title="历史条目", type=EntryType.BOOK))
    repository.cover_paths[legacy_entry.id] = str(external_file)
    service.remove_entry(legacy_entry.id)
    assert external_file.is_file()
    service.purge_entry(legacy_entry.id)
    assert external_file.is_file()


def test_temporary_entry_lifecycle_protects_library_entries() -> None:
    repository = InMemoryEntryRepository()
    service = EntryService(repository)

    library_entry = service.create_entry(EntryCreate(title="正式作品", type=EntryType.BOOK))
    temp_entry = service.create_temporary_entry(
        EntryCreate(title="派生临时条目", type=EntryType.BOOK, review="原评价")
    )
    assert temp_entry.lifecycle_state == LifecycleState.TEMPORARY

    # 正式条目不能被当作临时条目误删，也不能重复执行转正。
    with pytest.raises(InvalidEntryLifecycleError):
        service.discard_temporary_entry(library_entry.id)
    with pytest.raises(InvalidEntryLifecycleError):
        service.promote_temporary_entry(library_entry.id)

    promoted = service.promote_temporary_entry(temp_entry.id, review="分享新评价")
    assert promoted.lifecycle_state == LifecycleState.LIBRARY
    assert promoted.review == "分享新评价"

    temp_to_discard = service.create_temporary_entry(
        EntryCreate(title="取消分享的临时条目", type=EntryType.BOOK)
    )
    service.discard_temporary_entry(temp_to_discard.id)
    with pytest.raises(NotFoundError):
        service.get_entry(temp_to_discard.id)
    assert service.get_entry(library_entry.id).title == "正式作品"


def test_remove_entry_only_removes_from_repository() -> None:
    repository = InMemoryEntryRepository()
    service = EntryService(repository)

    entry = service.create_entry(
        EntryCreate(title="待移出", type=EntryType.GAME)
    )

    service.remove_entry(entry.id)

    with pytest.raises(NotFoundError):
        service.get_entry(entry.id)
