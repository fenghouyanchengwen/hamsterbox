from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.adapters.cover_store import LocalCoverStore, MAX_COVER_BYTES
from app.api.dependencies import get_entry_service, get_search_service
from app.application.entry_service import EntryService
from app.application.search_service import SearchService
from app.db.base import Base
from app.db.entry_query_repository import SqliteEntryQueryRepository
from app.db.entry_repository import SqliteEntryRepository
from app.db.resource_repository import SqliteResourceRepository
from app.domain.entry import EntryCreate, EntryType
from app.main import app

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
WEBP_BYTES = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 8


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def make_client(
    covers_dir: Path | None = None,
) -> tuple[TestClient, EntryService, Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    session_factory = sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )
    session = session_factory()
    repository = SqliteEntryRepository(session)
    resource_repository = SqliteResourceRepository(session)
    cover_store = LocalCoverStore(covers_dir) if covers_dir is not None else None
    entry_service = EntryService(repository, resource_repository, cover_store=cover_store)
    search_service = SearchService(SqliteEntryQueryRepository(session))

    app.dependency_overrides[get_entry_service] = lambda: entry_service
    app.dependency_overrides[get_search_service] = lambda: search_service

    return TestClient(app), entry_service, session


def test_create_get_update_delete_entry() -> None:
    client, _, session = make_client()
    try:
        created = client.post(
            "/api/entries",
            json={
                "title": "示例游戏",
                "type": "game",
                "description": "测试条目",
                "review": "一周目通关评价",
            },
        )

        assert created.status_code == 201
        entry = created.json()
        assert entry["id"] == 1
        assert entry["share_id"]
        assert entry["title"] == "示例游戏"
        assert entry["review"] == "一周目通关评价"
        assert entry["lifecycle_state"] == "library"
        assert entry["has_cover"] is False
        assert "cover_path" not in entry
        assert entry["created_at"].endswith("Z")
        assert entry["updated_at"].endswith("Z")

        entry_id = entry["id"]

        fetched = client.get(f"/api/entries/{entry_id}")
        assert fetched.status_code == 200
        assert fetched.json()["title"] == "示例游戏"
        assert fetched.json()["review"] == "一周目通关评价"
        assert "cover_path" not in fetched.json()

        updated = client.patch(
            f"/api/entries/{entry_id}",
            json={"title": "修改后的标题", "review": None},
        )
        assert updated.status_code == 200
        assert updated.json()["title"] == "修改后的标题"
        assert updated.json()["review"] is None

        deleted = client.delete(f"/api/entries/{entry_id}")
        assert deleted.status_code == 204
        assert deleted.content == b""

        missing = client.get(f"/api/entries/{entry_id}")
        assert missing.status_code == 404
        assert missing.json()["code"] == "ENTRY_NOT_FOUND"
    finally:
        session.close()


def test_entry_review_too_long_and_patch_boundary_errors() -> None:
    client, _, session = make_client()
    try:
        too_long = client.post(
            "/api/entries",
            json={
                "title": "超长评价测试",
                "type": "book",
                "review": "字" * 10_001,
            },
        )
        assert too_long.status_code == 422
        assert too_long.json()["code"] == "ENTRY_REVIEW_TOO_LONG"

        created = client.post(
            "/api/entries",
            json={"title": "边界测试", "type": "book"},
        )
        entry_id = created.json()["id"]

        empty_patch = client.patch(f"/api/entries/{entry_id}", json={})
        assert empty_patch.status_code == 422
        assert empty_patch.json()["code"] == "VALIDATION_ERROR"

        null_title = client.patch(f"/api/entries/{entry_id}", json={"title": None})
        assert null_title.status_code == 422
        assert null_title.json()["code"] == "VALIDATION_ERROR"

        null_type = client.patch(f"/api/entries/{entry_id}", json={"type": None})
        assert null_type.status_code == 422
        assert null_type.json()["code"] == "VALIDATION_ERROR"

        too_long_patch = client.patch(
            f"/api/entries/{entry_id}",
            json={"review": "评" * 10_001},
        )
        assert too_long_patch.status_code == 422
        assert too_long_patch.json()["code"] == "ENTRY_REVIEW_TOO_LONG"
    finally:
        session.close()


def test_entry_cover_path_validation_and_temporary_visibility(tmp_path: Path) -> None:
    covers_dir = tmp_path / "covers"
    client, entry_service, session = make_client(covers_dir=covers_dir)
    try:
        rel_cover = client.post(
            "/api/entries",
            json={"title": "相对封面", "type": "image", "cover_path": "rel.png"},
        )
        assert rel_cover.status_code == 422
        assert rel_cover.json()["code"] == "RESOURCE_PATH_NOT_ABSOLUTE"

        missing_cover = client.post(
            "/api/entries",
            json={
                "title": "缺失封面",
                "type": "image",
                "cover_path": str(tmp_path / "missing.png"),
            },
        )
        assert missing_cover.status_code == 409
        assert missing_cover.json()["code"] == "RESOURCE_FILE_MISSING"

        cover_file = tmp_path / "cover.png"
        cover_file.write_bytes(PNG_BYTES)
        with_cover = client.post(
            "/api/entries",
            json={
                "title": "正式条目",
                "type": "image",
                "cover_path": str(cover_file),
            },
        )
        assert with_cover.status_code == 201
        assert with_cover.json()["has_cover"] is True
        assert str(cover_file) not in with_cover.text

        # 删除原始封面文件后，软件内托管副本仍可通过 HTTP 读取。
        cover_file.unlink()
        fetched_cover = client.get(f"/api/entries/{with_cover.json()['id']}/cover")
        assert fetched_cover.status_code == 200
        assert fetched_cover.content == PNG_BYTES
        assert fetched_cover.headers["content-type"] == "image/png"

        # 临时条目不得出现在 GET /api/entries 列表中；转正后才进入列表。
        temp = entry_service.create_temporary_entry(
            EntryCreate(title="隐藏临时条目", type=EntryType.BOOK)
        )
        listed_before = client.get("/api/entries").json()
        assert [item["title"] for item in listed_before["items"]] == ["正式条目"]

        entry_service.promote_temporary_entry(temp.id)
        listed_after = client.get("/api/entries").json()
        assert {item["title"] for item in listed_after["items"]} == {
            "正式条目",
            "隐藏临时条目",
        }
    finally:
        session.close()


def test_entry_managed_cover_http_flow(tmp_path: Path) -> None:
    covers_dir = tmp_path / "covers"
    client, _, session = make_client(covers_dir=covers_dir)
    try:
        created = client.post(
            "/api/entries",
            json={"title": "托管封面测试", "type": "game"},
        )
        assert created.status_code == 201
        entry_id = created.json()["id"]

        # 未设置封面时返回 404 ENTRY_COVER_NOT_FOUND
        no_cover = client.get(f"/api/entries/{entry_id}/cover")
        assert no_cover.status_code == 404
        assert no_cover.json()["code"] == "ENTRY_COVER_NOT_FOUND"

        # 非法字节与超限大小拦截
        invalid_upload = client.put(
            f"/api/entries/{entry_id}/cover",
            content=b"plain-text",
            headers={"Content-Type": "application/octet-stream"},
        )
        assert invalid_upload.status_code == 422
        assert invalid_upload.json()["code"] == "ENTRY_COVER_INVALID"

        too_large = client.put(
            f"/api/entries/{entry_id}/cover",
            content=PNG_BYTES + b"\x00" * MAX_COVER_BYTES,
            headers={"Content-Type": "image/png"},
        )
        assert too_large.status_code == 413
        assert too_large.json()["code"] == "ENTRY_COVER_TOO_LARGE"

        # 上传 JPEG 封面并验证 ETag / 304
        uploaded = client.put(
            f"/api/entries/{entry_id}/cover",
            content=JPEG_BYTES,
            headers={"Content-Type": "image/jpeg"},
        )
        assert uploaded.status_code == 200
        assert uploaded.json()["has_cover"] is True

        got = client.get(f"/api/entries/{entry_id}/cover")
        assert got.status_code == 200
        assert got.content == JPEG_BYTES
        assert got.headers["content-type"] == "image/jpeg"
        etag = got.headers["etag"]
        assert etag

        not_modified = client.get(
            f"/api/entries/{entry_id}/cover",
            headers={"If-None-Match": etag},
        )
        assert not_modified.status_code == 304

        # 更换为 WebP 后旧托管文件自动清理
        assert len(list(covers_dir.iterdir())) == 1
        replaced = client.put(
            f"/api/entries/{entry_id}/cover",
            content=WEBP_BYTES,
            headers={"Content-Type": "image/webp"},
        )
        assert replaced.status_code == 200
        assert len(list(covers_dir.iterdir())) == 1
        got_webp = client.get(f"/api/entries/{entry_id}/cover")
        assert got_webp.status_code == 200
        assert got_webp.content == WEBP_BYTES
        assert got_webp.headers["content-type"] == "image/webp"

        # 删除封面后托管文件清空且 has_cover 为 False，重复删除幂等
        removed = client.delete(f"/api/entries/{entry_id}/cover")
        assert removed.status_code == 204
        assert list(covers_dir.iterdir()) == []
        assert client.get(f"/api/entries/{entry_id}").json()["has_cover"] is False
        assert client.delete(f"/api/entries/{entry_id}/cover").status_code == 204
    finally:
        session.close()


def test_entry_multi_types_create_update_and_search_flow() -> None:
    client, _, session = make_client()
    try:
        # 仅传 types 创建多体裁条目（自动去重保序，主 type 取首项）
        created = client.post(
            "/api/entries",
            json={
                "title": "沙丘 影书合集",
                "types": ["video", "book", "video"],
            },
        )
        assert created.status_code == 201
        data = created.json()
        assert data["type"] == "video"
        assert data["types"] == ["video", "book"]
        entry_id = data["id"]

        # 仅传单个 type 创建兼容旧客户端
        legacy = client.post(
            "/api/entries",
            json={"title": "纯游戏条目", "type": "game"},
        )
        assert legacy.status_code == 201
        assert legacy.json()["type"] == "game"
        assert legacy.json()["types"] == ["game"]

        # 非法空 types / null types 被 422 拦截
        assert (
            client.post("/api/entries", json={"title": "空体裁", "types": []}).status_code
            == 422
        )
        assert (
            client.patch(f"/api/entries/{entry_id}", json={"types": []}).status_code
            == 422
        )
        assert (
            client.patch(f"/api/entries/{entry_id}", json={"types": None}).status_code
            == 422
        )

        # 通过 PATCH 更新多体裁列表
        updated = client.patch(
            f"/api/entries/{entry_id}",
            json={"types": ["book", "video", "audio"]},
        )
        assert updated.status_code == 200
        assert updated.json()["type"] == "book"
        assert updated.json()["types"] == ["book", "video", "audio"]

        # 详情与检索接口一致返回多体裁，且 AND/OR 筛选准确
        detail = client.get(f"/api/entries/{entry_id}").json()
        assert detail["types"] == ["book", "video", "audio"]

        and_list = client.get(
            "/api/entries",
            params={"type": ["book", "audio"], "type_mode": "and"},
        ).json()
        assert and_list["total"] == 1
        assert and_list["items"][0]["id"] == entry_id
        assert and_list["items"][0]["types"] == ["book", "video", "audio"]

        or_list = client.get(
            "/api/entries",
            params={"type": ["game", "audio"], "type_mode": "or"},
        ).json()
        assert or_list["total"] == 2
    finally:
        session.close()
