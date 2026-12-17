"""统计看板接口测试。"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_stats_service
from app.application.stats_service import StatsService
from app.db.base import Base
from app.db.models import (
    EntryModel,
    EntryTagModel,
    ResourceModel,
    TagCategoryModel,
    TagModel,
)
from app.db.stats_repository import SqliteStatsRepository
from app.main import app

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def reset_overrides():
    yield
    app.dependency_overrides.clear()


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    session = sessionmaker(bind=engine, expire_on_commit=False)()
    app.dependency_overrides[get_stats_service] = lambda: StatsService(
        SqliteStatsRepository(session)
    )
    return TestClient(app), session


def add_entry(session: Session, title: str, entry_type: str, state: str = "library") -> EntryModel:
    entry = EntryModel(
        share_id=f"share-{title}",
        title=title,
        type=entry_type,
        description=None,
        lifecycle_state=state,
        cover_path=None,
        created_at=NOW,
        updated_at=NOW,
    )
    session.add(entry)
    session.flush()
    return entry


def add_resource(
    session: Session,
    entry: EntryModel,
    size_bytes: int,
    availability: str = "present",
    name: str = "file.bin",
) -> None:
    session.add(
        ResourceModel(
            share_id=f"share-{entry.id}-{name}",
            entry_id=entry.id,
            path=f"D:\\Media\\{entry.id}\\{name}",
            file_name=name,
            extension="bin",
            size_bytes=size_bytes,
            mtime_ns=None,
            sha256=None,
            availability=availability,
            created_at=NOW,
        )
    )


def seed(session: Session) -> dict[str, int]:
    category = TagCategoryModel(name="类型", created_at=NOW, updated_at=NOW)
    session.add(category)
    session.flush()

    action = TagModel(
        category_id=category.id, name="动作", normalized_name="动作",
        created_at=NOW, updated_at=NOW,
    )
    story = TagModel(
        category_id=category.id, name="剧情", normalized_name="剧情",
        created_at=NOW, updated_at=NOW,
    )
    session.add_all([action, story])
    session.flush()

    zelda = add_entry(session, "塞尔达传说", "game")
    book = add_entry(session, "三体", "book")
    add_entry(session, "临时条目", "other", state="temporary")

    add_resource(session, zelda, 1000, name="a.bin")
    add_resource(session, zelda, 500, name="b.bin")
    add_resource(session, book, 800, name="c.bin")
    add_resource(session, book, 300, availability="missing", name="d.bin")

    session.add_all([
        EntryTagModel(entry_id=zelda.id, tag_id=action.id, rating=9, created_at=NOW, updated_at=NOW),
        EntryTagModel(entry_id=book.id, tag_id=action.id, rating=None, created_at=NOW, updated_at=NOW),
        EntryTagModel(entry_id=zelda.id, tag_id=story.id, rating=4, created_at=NOW, updated_at=NOW),
    ])
    session.commit()

    return {"zelda": zelda.id, "book": book.id, "action": action.id, "story": story.id}


def test_empty_library_returns_zero_structure() -> None:
    client, _ = make_client()

    response = client.get("/api/stats")

    assert response.status_code == 200
    assert response.json() == {
        "total_entries": 0,
        "total_resources": 0,
        "total_size_bytes": 0,
        "missing_resources": 0,
        "by_type": [],
        "by_tag": [],
    }


def test_overview_counts_entries_types_and_tags() -> None:
    client, session = make_client()
    ids = seed(session)

    body = client.get("/api/stats").json()

    assert body["total_entries"] == 2
    by_type = {item["type"]: item for item in body["by_type"]}
    assert by_type["game"]["count"] == 1
    assert by_type["game"]["size_bytes"] == 1500
    assert by_type["book"]["count"] == 1
    assert by_type["book"]["size_bytes"] == 800

    by_tag = {item["tag_id"]: item for item in body["by_tag"]}
    assert by_tag[ids["action"]]["count"] == 2
    assert by_tag[ids["story"]]["count"] == 1
    assert body["by_tag"][0]["count"] == 2


def test_missing_resources_are_counted_but_not_sized() -> None:
    client, session = make_client()
    seed(session)

    body = client.get("/api/stats").json()

    assert body["total_resources"] == 4
    assert body["missing_resources"] == 1
    assert body["total_size_bytes"] == 2300


def test_temporary_entries_are_excluded() -> None:
    client, session = make_client()
    seed(session)

    body = client.get("/api/stats").json()

    assert all(item["type"] != "other" for item in body["by_type"])
