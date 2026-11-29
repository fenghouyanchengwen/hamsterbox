"""搜索历史接口测试。"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_search_history_service
from app.application.search_history_service import SearchHistoryService
from app.db.app_setting_repository import SqliteAppSettingRepository
from app.db.base import Base
from app.main import app


@pytest.fixture(autouse=True)
def reset_overrides():
    yield
    app.dependency_overrides.clear()


def make_client() -> TestClient:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    session = sessionmaker(bind=engine, expire_on_commit=False)()
    app.dependency_overrides[get_search_history_service] = lambda: SearchHistoryService(
        SqliteAppSettingRepository(session)
    )
    return TestClient(app)


def test_empty_history_returns_empty_list() -> None:
    client = make_client()

    response = client.get("/api/search-history")

    assert response.status_code == 200
    assert response.json() == {"items": []}


def test_record_moves_existing_query_to_front() -> None:
    client = make_client()
    client.post("/api/search-history", json={"q": "塞尔达"})
    client.post("/api/search-history", json={"q": "Hades"})

    response = client.post("/api/search-history", json={"q": "塞尔达"})

    assert response.status_code == 201
    assert response.json()["items"] == ["塞尔达", "Hades"]


def test_history_keeps_only_latest_ten() -> None:
    client = make_client()
    for index in range(12):
        client.post("/api/search-history", json={"q": f"关键词{index}"})

    items = client.get("/api/search-history").json()["items"]

    assert len(items) == 10
    assert items[0] == "关键词11"
    assert "关键词0" not in items


def test_clear_history_empties_list() -> None:
    client = make_client()
    client.post("/api/search-history", json={"q": "塞尔达"})

    assert client.delete("/api/search-history").status_code == 204
    assert client.get("/api/search-history").json()["items"] == []


def test_blank_query_is_rejected() -> None:
    client = make_client()

    assert client.post("/api/search-history", json={"q": "   "}).status_code == 422
