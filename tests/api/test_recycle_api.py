"""回收站接口（移出库软删除、恢复、彻底删除、清空）与设置接口测试。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_entry_service, get_search_service
from app.application.entry_service import EntryService
from app.application.search_service import SearchService
from app.db.base import Base
from app.db.entry_query_repository import SqliteEntryQueryRepository
from app.db.entry_repository import SqliteEntryRepository
from app.db.resource_repository import SqliteResourceRepository
from app.db.session import database_path
from app.main import app


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    app.dependency_overrides.clear()


def make_client() -> tuple[TestClient, EntryService, Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    repository = SqliteEntryRepository(session)
    entry_service = EntryService(repository, SqliteResourceRepository(session))
    search_service = SearchService(SqliteEntryQueryRepository(session))

    app.dependency_overrides[get_entry_service] = lambda: entry_service
    app.dependency_overrides[get_search_service] = lambda: search_service
    return TestClient(app), entry_service, session


def _create(client: TestClient, title: str) -> dict:
    response = client.post("/api/entries", json={"title": title, "type": "book"})
    assert response.status_code == 201
    return response.json()


def test_removed_entry_goes_to_recycle_bin_and_can_be_restored() -> None:
    client, _, session = make_client()
    try:
        entry = _create(client, "待移出条目")
        other = _create(client, "保留条目")

        assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
        # 普通列表/检索/详情都看不到回收站里的条目
        listed = client.get("/api/entries").json()
        assert [item["id"] for item in listed["items"]] == [other["id"]]
        assert client.get("/api/entries", params={"q": "待移出"}).json()["total"] == 0
        assert client.get(f"/api/entries/{entry['id']}").status_code == 404

        recycle = client.get("/api/recycle").json()
        assert recycle["total"] == 1
        assert recycle["items"][0]["id"] == entry["id"]
        assert recycle["items"][0]["lifecycle_state"] == "removed"

        restored = client.post(f"/api/recycle/{entry['id']}/restore")
        assert restored.status_code == 200
        assert restored.json()["lifecycle_state"] == "library"
        assert client.get("/api/entries").json()["total"] == 2
        assert client.get("/api/recycle").json()["total"] == 0
    finally:
        session.close()


def test_purge_and_empty_only_touch_removed_entries() -> None:
    client, _, session = make_client()
    try:
        first = _create(client, "回收站一")
        second = _create(client, "回收站二")
        kept = _create(client, "正式条目")

        assert client.delete(f"/api/entries/{first['id']}").status_code == 204
        assert client.delete(f"/api/entries/{second['id']}").status_code == 204

        # 不在回收站的条目不能被恢复/彻底删除
        assert client.post(f"/api/recycle/{kept['id']}/restore").status_code == 400
        assert client.delete(f"/api/recycle/{kept['id']}").status_code == 400
        assert client.post("/api/recycle/99999/restore").status_code == 404
        assert client.delete("/api/recycle/99999").status_code == 404

        assert client.delete(f"/api/recycle/{first['id']}").status_code == 204
        assert client.get(f"/api/entries/{first['id']}").status_code == 404
        assert client.get("/api/recycle").json()["total"] == 1

        assert client.delete("/api/recycle").status_code == 204
        assert client.get("/api/recycle").json()["total"] == 0
        assert [item["id"] for item in client.get("/api/entries").json()["items"]] == [kept["id"]]
    finally:
        session.close()


def test_removing_twice_returns_not_found() -> None:
    client, _, session = make_client()
    try:
        entry = _create(client, "重复移出")
        assert client.delete(f"/api/entries/{entry['id']}").status_code == 204
        assert client.delete(f"/api/entries/{entry['id']}").status_code == 404
    finally:
        session.close()


def test_settings_reports_library_file_path() -> None:
    client = TestClient(app)
    response = client.get("/api/settings")
    assert response.status_code == 200
    library_path = response.json()["library_path"]
    assert Path(library_path) == database_path()
