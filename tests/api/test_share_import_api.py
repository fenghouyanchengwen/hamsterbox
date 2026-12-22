from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api import dependencies
from app.db.base import Base
from app.db.models import EntryModel, EntryTagModel, ResourceModel, TagCategoryModel, TagModel
from app.db.session import build_engine
from app.main import app


IMPORT = "/api/share/import"
PREVIEW = f"{IMPORT}/preview"
BINARY = {"Content-Type": "application/octet-stream"}


@pytest.fixture
def libraries(tmp_path, monkeypatch):
    engines = [build_engine(f"sqlite:///{(tmp_path / name).as_posix()}") for name in ("sender.db", "receiver.db")]
    for engine in engines:
        Base.metadata.create_all(engine)
    factories = [sessionmaker(bind=engine, autoflush=False) for engine in engines]
    active = factories[:1]
    monkeypatch.setattr(dependencies, "get_session", lambda: active[0]())
    client = TestClient(app)
    try:
        yield client, active, factories
    finally:
        client.close()
        for engine in engines:
            engine.dispose()


def entry_with_file(client, title, path):
    created = client.post("/api/entries", json={"title": title, "type": "book"})
    assert created.status_code == 201, created.text
    entry_id = created.json()["id"]
    attached = client.post(f"/api/entries/{entry_id}/resources", json={"path": str(path)})
    assert attached.status_code == 201, attached.text
    return entry_id


def export_single_tagged_entry(client, title, category_name, color, tag_name, rating=9):
    category = client.post("/api/tag-categories", json={"name": category_name, "color": color})
    assert category.status_code == 201, category.text
    tag = client.post("/api/tags", json={"category_id": category.json()["id"], "name": tag_name})
    assert tag.status_code == 201, tag.text
    entry = client.post("/api/entries", json={"title": title, "type": "book"})
    assert entry.status_code == 201, entry.text
    relation = client.put(f"/api/entries/{entry.json()['id']}/tags/{tag.json()['id']}", json={"rating": rating})
    assert relation.status_code < 300, relation.text
    exported = client.post("/api/share/export", json={"entry_ids": [entry.json()["id"]]})
    assert exported.status_code == 200, exported.text
    return exported.content


def test_existing_receiver_tag_is_reused_in_its_local_category(libraries):
    client, active, (_, receiver) = libraries
    package = export_single_tagged_entry(client, "已有标签的作品", "内容题材", "#123456", "科幻", 9)

    active[0] = receiver
    local_category = client.post("/api/tag-categories", json={"name": "我的题材", "color": "#22C55E"}).json()
    local_tag = client.post(
        "/api/tags", json={"category_id": local_category["id"], "name": "科幻"},
    ).json()

    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    params = {"preview_sha256": preview.json()["package_sha256"]}
    imported = client.post(IMPORT, params=params, content=package, headers=BINARY)
    assert imported.status_code == 200, imported.text
    target_id = imported.json()["imported"][0]["entry_id"]

    with receiver() as session:
        relation, stored_tag = session.execute(
            select(EntryTagModel, TagModel).join(TagModel, TagModel.id == EntryTagModel.tag_id)
            .where(EntryTagModel.entry_id == target_id)
        ).one()
        assert relation.rating == 9
        assert stored_tag.id == local_tag["id"]
        assert stored_tag.category_id == local_category["id"]
        assert stored_tag.name == "科幻"
        assert session.get(TagCategoryModel, local_category["id"]).color == "#22C55E"
        assert not session.scalars(
            select(TagCategoryModel).where(TagCategoryModel.system_key == "uncategorized")
        ).all()


def test_receiver_tag_auto_match_is_normalized_case_insensitively(libraries):
    client, active, (_, receiver) = libraries
    package = export_single_tagged_entry(client, "大小写匹配的作品", "Franchise", "#123456", "Sci-Fi", 8)

    active[0] = receiver
    local_category = client.post("/api/tag-categories", json={"name": "Local", "color": "#AABBCC"}).json()
    local_tag = client.post(
        "/api/tags", json={"category_id": local_category["id"], "name": "sci-fi"},
    ).json()

    preview = client.post(PREVIEW, content=package, headers=BINARY)
    imported = client.post(
        IMPORT, params={"preview_sha256": preview.json()["package_sha256"]}, content=package, headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    with receiver() as session:
        relation, stored_tag = session.execute(
            select(EntryTagModel, TagModel).join(TagModel, TagModel.id == EntryTagModel.tag_id)
        ).one()
        assert relation.rating == 8
        assert stored_tag.id == local_tag["id"]
        assert stored_tag.name == "sci-fi"
        assert stored_tag.category_id == local_category["id"]


def test_auto_match_uses_package_category_name_to_choose_between_local_duplicates(libraries):
    client, active, (_, receiver) = libraries
    package = export_single_tagged_entry(client, "同名标签消歧作品", "体验", "#101010", "画面", 10)

    active[0] = receiver
    first_category = client.post("/api/tag-categories", json={"name": "内容", "color": "#AA0000"}).json()
    client.post("/api/tags", json={"category_id": first_category["id"], "name": "画面"})
    second_category = client.post("/api/tag-categories", json={"name": "体验", "color": "#00AA00"}).json()
    chosen_tag = client.post(
        "/api/tags", json={"category_id": second_category["id"], "name": "画面"},
    ).json()

    preview = client.post(PREVIEW, content=package, headers=BINARY)
    imported = client.post(
        IMPORT, params={"preview_sha256": preview.json()["package_sha256"]}, content=package, headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    with receiver() as session:
        target_tag = session.scalar(
            select(TagModel).join(EntryTagModel, EntryTagModel.tag_id == TagModel.id)
        )
        assert target_tag.id == chosen_tag["id"]
        assert target_tag.category_id == second_category["id"]
        assert session.get(TagCategoryModel, second_category["id"]).color == "#00AA00"


def test_explicit_tag_category_overrides_existing_tag_auto_match(libraries):
    client, active, (_, receiver) = libraries
    package = export_single_tagged_entry(client, "手动指定分类的作品", "体验", "#101010", "画面", 10)

    active[0] = receiver
    existing_category = client.post("/api/tag-categories", json={"name": "体验", "color": "#00AA00"}).json()
    existing_tag = client.post(
        "/api/tags", json={"category_id": existing_category["id"], "name": "画面"},
    ).json()
    other_category = client.post("/api/tag-categories", json={"name": "另一类", "color": "#AA0000"}).json()

    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    tag_ref = preview.json()["manifest"]["entries"][0]["tags"][0]["tag_ref"]
    imported = client.post(
        IMPORT,
        params={
            "preview_sha256": preview.json()["package_sha256"],
            "tag_category": f"{tag_ref}:{other_category['id']}",
        },
        content=package,
        headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    with receiver() as session:
        target_tag = session.scalar(
            select(TagModel).join(EntryTagModel, EntryTagModel.tag_id == TagModel.id)
        )
        assert target_tag.category_id == other_category["id"]
        assert target_tag.id != existing_tag["id"]
        assert session.get(TagCategoryModel, existing_category["id"]).color == "#00AA00"


def test_export_import_between_libraries_matches_verified_hash_and_is_idempotent(libraries, tmp_path):
    client, active, (sender, receiver) = libraries
    source = tmp_path / "source.txt"
    source.write_bytes(b"same content")
    source_id = entry_with_file(client, "分享的作品", source)
    source_missing = tmp_path / "deleted.txt"
    source_missing.write_bytes(b"never registered at the destination")
    assert client.post(f"/api/entries/{source_id}/resources", json={"path": str(source_missing)}).status_code == 201
    source_missing.unlink()

    group = client.post("/api/tag-categories", json={"name": "科目", "color": "#123456"})
    assert group.status_code == 201, group.text
    tag = client.post("/api/tags", json={"category_id": group.json()["id"], "name": "课堂"})
    assert tag.status_code == 201, tag.text
    tag_id = tag.json()["id"]
    rating = client.put(f"/api/entries/{source_id}/tags/{tag_id}", json={"rating": 9})
    assert rating.status_code < 300, rating.text
    with sender.begin() as session:
        session.get(EntryModel, source_id).review = "条目评价"

    export = client.post("/api/share/export", json={"entry_ids": [source_id]})
    assert export.status_code == 200, export.text
    package = export.content

    active[0] = receiver
    target = tmp_path / "renamed.txt"
    target.write_bytes(source.read_bytes())
    entry_with_file(client, "本地候选", target)

    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    assert str(target) not in preview.text and str(source) not in preview.text
    preview_data = preview.json()
    planned = preview_data["entries"][0]
    assert planned["status"] == "new"
    assert [item["status"] for item in planned["resources"]] == ["auto_linked", "missing"]
    with receiver() as session:
        assert len(session.scalars(select(EntryModel)).all()) == 1
        assert not session.scalars(select(TagCategoryModel)).all()

    params = {"preview_sha256": preview_data["package_sha256"]}
    changed = client.post(IMPORT, params=params, content=package + b"changed", headers=BINARY)
    assert changed.status_code == 409

    imported = client.post(IMPORT, params=params, content=package, headers=BINARY)
    assert imported.status_code == 200, imported.text
    item = imported.json()["imported"][0]
    assert item["entry_id"] != source_id
    assert item["share_id"] == planned["share_id"]
    with receiver() as session:
        entry = session.get(EntryModel, item["entry_id"])
        assert entry.title == "分享的作品" and entry.review == "条目评价"
        attached = session.scalars(select(ResourceModel).where(ResourceModel.entry_id == entry.id)).one()
        assert attached.path == str(target) and attached.file_name == target.name
        assert session.scalar(select(EntryTagModel.rating)) == 9
        assert session.scalar(select(TagCategoryModel.color)) is None
    assert target.read_bytes() == source.read_bytes()

    duplicate_preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert duplicate_preview.json()["entries"][0]["status"] == "conflict"
    repeated = client.post(IMPORT, params=params, content=package, headers=BINARY)
    assert repeated.json()["imported"] == []
    assert repeated.json()["skipped_share_ids"] == [planned["share_id"]]


@pytest.mark.parametrize("rating", [1, 10, None])
def test_share_rating_boundaries_roundtrip_without_tag_identity_leak(libraries, rating):
    client, active, (sender, receiver) = libraries
    source_review = f"评分往返 {rating}"
    created = client.post("/api/entries", json={"title": "评分往返作品", "type": "book"})
    assert created.status_code == 201, created.text
    source_id = created.json()["id"]
    category = client.post("/api/tag-categories", json={"name": "往返分类", "color": "#123456"})
    assert category.status_code == 201, category.text
    tag = client.post(
        "/api/tags",
        json={"category_id": category.json()["id"], "name": "往返标签"},
    )
    assert tag.status_code == 201, tag.text
    source_tag_id = tag.json()["id"]
    relation = client.put(
        f"/api/entries/{source_id}/tags/{source_tag_id}",
        json={"rating": rating},
    )
    assert relation.status_code < 300, relation.text
    with sender.begin() as session:
        session.get(EntryModel, source_id).review = source_review

    exported = client.post("/api/share/export", json={"entry_ids": [source_id]})
    assert exported.status_code == 200, exported.text
    package = exported.content

    active[0] = receiver
    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    preview_entry = preview.json()["manifest"]["entries"][0]
    assert preview_entry["entry_tags"][0]["rating"] == rating
    assert preview_entry["source_review"] == source_review
    tag_ref = preview_entry["tags"][0]["tag_ref"]
    assert preview_entry["tags"][0]["category_ref"] == "往返分类"
    assert set(preview_entry["tags"][0]) == {"tag_ref", "name", "category_ref"}
    assert preview.json()["tag_color_groups"] == [{"category_ref": "往返分类", "tag_refs": [tag_ref]}]
    assert UUID(tag_ref)
    assert str(source_tag_id) != tag_ref

    imported = client.post(
        IMPORT,
        params={"preview_sha256": preview.json()["package_sha256"]},
        content=package,
        headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    target_id = imported.json()["imported"][0]["entry_id"]
    with receiver() as session:
        target = session.get(EntryModel, target_id)
        assert target.review == source_review
        target_relation, target_tag = session.execute(
            select(EntryTagModel, TagModel).join(TagModel, TagModel.id == EntryTagModel.tag_id)
        ).one()
        assert target_relation.rating == rating
        assert target_tag.name == "往返标签"
        assert tag_ref != str(target_tag.id)
        stored = session.scalars(select(TagCategoryModel)).all()
        assert [item.name for item in stored] == ["未分类标签"]
        assert stored[0].color is None and stored[0].system_key == "uncategorized"
        assert target_tag.category_id == stored[0].id


def test_package_without_category_ref_imports_and_colors_each_tag_alone(libraries):
    client, active, (_, receiver) = libraries
    created = client.post("/api/entries", json={"title": "旧包往返", "type": "other"})
    assert created.status_code == 201, created.text
    source_id = created.json()["id"]
    category = client.post("/api/tag-categories", json={"name": "旧分类", "color": "#654321"})
    tag = client.post("/api/tags", json={"category_id": category.json()["id"], "name": "旧标签"})
    assert client.put(
        f"/api/entries/{source_id}/tags/{tag.json()['id']}", json={"rating": 4},
    ).status_code < 300
    exported = client.post("/api/share/export", json={"entry_ids": [source_id]})
    assert exported.status_code == 200, exported.text
    with ZipFile(BytesIO(exported.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    manifest["entries"][0]["tags"][0].pop("category_ref")
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
    package = archive.getvalue()

    active[0] = receiver
    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    tag_ref = preview.json()["manifest"]["entries"][0]["tags"][0]["tag_ref"]
    assert "category_ref" not in preview.json()["manifest"]["entries"][0]["tags"][0]
    assert preview.json()["tag_color_groups"] == [{"category_ref": None, "tag_refs": [tag_ref]}]
    imported = client.post(
        IMPORT,
        params={"preview_sha256": preview.json()["package_sha256"]},
        content=package,
        headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    with receiver() as session:
        stored = session.scalars(select(TagCategoryModel)).all()
        assert [item.name for item in stored] == ["未分类标签"]
        assert stored[0].color is None
        assert session.scalar(select(TagModel.name)) == "旧标签"


def test_ambiguous_and_stale_fingerprints_are_reported(libraries, tmp_path):
    client, active, (_, receiver) = libraries
    original = tmp_path / "source.txt"
    original.write_bytes(b"same content")
    entry_id = entry_with_file(client, "作品", original)
    data = client.post("/api/share/export", json={"entry_ids": [entry_id]}).content

    active[0] = receiver
    first, second = tmp_path / "candidate-a.txt", tmp_path / "candidate-b.txt"
    for candidate in [first, second]:
        candidate.write_bytes(original.read_bytes())
        entry_with_file(client, candidate.name, candidate)
    response = client.post(PREVIEW, content=data, headers=BINARY)
    assert response.status_code == 200, response.text
    status = response.json()["entries"][0]["resources"][0]
    assert (status["status"], status["candidate_count"]) == ("needs_selection", 2)

    first.write_bytes(b"changed")
    second.unlink()
    response = client.post(PREVIEW, content=data, headers=BINARY)
    assert response.json()["entries"][0]["resources"][0]["status"] == "missing"


def test_user_can_choose_between_candidates_with_same_hash(libraries, tmp_path):
    client, active, (_, receiver) = libraries
    original = tmp_path / "source.txt"
    original.write_bytes(b"same content")
    entry_id = entry_with_file(client, "作品", original)
    data = client.post("/api/share/export", json={"entry_ids": [entry_id]}).content

    active[0] = receiver
    first, second = tmp_path / "candidate-a.txt", tmp_path / "candidate-b.txt"
    for candidate in [first, second]:
        candidate.write_bytes(original.read_bytes())
        entry_with_file(client, f"本地{candidate.stem}", candidate)
    preview = client.post(PREVIEW, content=data, headers=BINARY)
    assert preview.status_code == 200, preview.text
    assert str(first) not in preview.text and str(second) not in preview.text
    resource = preview.json()["entries"][0]["resources"][0]
    assert resource["status"] == "needs_selection"
    assert [(item["file_name"], item["entry_title"]) for item in resource["candidates"]] == [
        ("candidate-a.txt", "本地candidate-a"), ("candidate-b.txt", "本地candidate-b"),
    ]
    chosen = resource["candidates"][1]["resource_id"]
    choice = f"{resource['share_id']}:{chosen}"
    sha = preview.json()["package_sha256"]

    reviewed = client.post(PREVIEW, params={"resource_choice": choice}, content=data, headers=BINARY)
    assert reviewed.status_code == 200, reviewed.text
    planned = reviewed.json()["entries"][0]["resources"][0]
    assert (planned["status"], planned["candidate_count"]) == ("selected", 1)

    malformed = client.post(PREVIEW, params={"resource_choice": "bad"}, content=data, headers=BINARY)
    assert malformed.status_code == 422
    assert malformed.json()["code"] == "SHARE_IMPORT_SELECTION_INVALID"
    unknown = client.post(
        IMPORT, params={"preview_sha256": sha, "resource_choice": f"{uuid4()}:{chosen}"},
        content=data, headers=BINARY,
    )
    assert unknown.status_code == 422
    stale = client.post(
        IMPORT, params={"preview_sha256": sha, "resource_choice": f"{resource['share_id']}:999999"},
        content=data, headers=BINARY,
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "SHARE_IMPORT_CONFLICT"
    with receiver() as session:
        assert len(session.scalars(select(EntryModel)).all()) == 2

    imported = client.post(
        IMPORT, params={"preview_sha256": sha, "resource_choice": choice}, content=data, headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    item = imported.json()["imported"][0]
    assert item["resources"][0]["status"] == "selected"
    with receiver() as session:
        attached = session.scalars(select(ResourceModel).where(ResourceModel.entry_id == item["entry_id"])).one()
        assert attached.path == str(second.resolve())


def test_tag_conflict_rolls_back_batch_and_can_be_resolved_by_category(libraries):
    client, active, (_, receiver) = libraries
    active[0] = receiver
    example = Path(__file__).resolve().parents[2] / "docs/examples/share-package-v1/multi-entry.json"
    manifest = json.loads(example.read_text(encoding="utf-8"))
    second = manifest["entries"][1]
    existing = second["tags"][0]
    extra_ref = str(uuid4())
    second["tags"].append({"tag_ref": extra_ref, "name": existing["name"]})
    second["entry_tags"].append({"tag_ref": extra_ref, "rating": 10})
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("manifest.json", json.dumps(manifest))
    data = archive.getvalue()
    response = client.post(PREVIEW, content=data, headers=BINARY)
    assert response.status_code == 200, response.text
    assert response.json()["entries"][1]["tag_conflicts"] == [existing["name"]]
    params = {"preview_sha256": response.json()["package_sha256"]}
    result = client.post(IMPORT, params=params, content=data, headers=BINARY)
    assert result.status_code == 409
    with receiver() as session:
        assert not session.scalars(select(EntryModel)).all()
        assert not session.scalars(select(TagCategoryModel)).all()

    category = client.post("/api/tag-categories", json={"name": "额外分类"}).json()
    params["tag_category"] = f"{extra_ref}:{category['id']}"
    params["entry_share_id"] = second["share_id"]
    result = client.post(IMPORT, params=params, content=data, headers=BINARY)
    assert result.status_code == 200, result.text
    assert len(result.json()["imported"]) == 1
    with receiver() as session:
        assert session.scalars(select(EntryModel)).one().share_id == second["share_id"]
        assert set(session.scalars(select(EntryTagModel.rating))) == {None, 10}


def test_invalid_and_oversized_uploads_are_rejected(libraries, monkeypatch):
    client, *_ = libraries
    bad = client.post(PREVIEW, content=b"invalid", headers=BINARY)
    assert bad.status_code == 422
    assert bad.json()["code"] == "SHARE_PACKAGE_INVALID"

    monkeypatch.setattr("app.api.share.MAX_ARCHIVE_BYTES", 5)
    large = client.post(PREVIEW, content=b"too large", headers=BINARY)
    assert large.status_code == 422
    assert "大小限制" in large.json()["message"]


PNG = b"\x89PNG\r\n\x1a\n" + b"shared cover"


def test_cover_roundtrip_saves_file_and_sets_cover_path(libraries, tmp_path, monkeypatch):
    client, active, (_, receiver) = libraries
    covers_dir = tmp_path / "receiver-covers"
    # 发送方设置封面时也会复制进托管目录，两边用不同目录模拟两台电脑。
    monkeypatch.setenv("HAMSTERBOX_COVERS_DIR", str(tmp_path / "sender-covers"))
    source_cover = tmp_path / "sender" / "我的封面.png"
    source_cover.parent.mkdir()
    source_cover.write_bytes(PNG)
    ids = []
    for title in ("带封面一", "带封面二"):
        created = client.post("/api/entries", json={"title": title, "type": "game", "cover_path": str(source_cover)})
        assert created.status_code == 201, created.text
        ids.append(created.json()["id"])

    export_preview = client.post("/api/share/export/preview", json={"entry_ids": ids})
    assert export_preview.status_code == 200, export_preview.text
    assert export_preview.json()["entries"][0]["cover"]["media_type"] == "image/png"
    assert str(source_cover) not in export_preview.text
    exported = client.post("/api/share/export", json={"entry_ids": ids})
    assert exported.status_code == 200, exported.text
    package = exported.content

    active[0] = receiver
    monkeypatch.setenv("HAMSTERBOX_COVERS_DIR", str(covers_dir))
    preview = client.post(PREVIEW, content=package, headers=BINARY)
    assert preview.status_code == 200, preview.text
    assert [entry["cover_status"] for entry in preview.json()["entries"]] == ["valid", "valid"]
    assert not covers_dir.exists(), "预览阶段不能写封面"

    params = {"preview_sha256": preview.json()["package_sha256"]}
    imported = client.post(IMPORT, params=params, content=package, headers=BINARY)
    assert imported.status_code == 200, imported.text
    assert [item["cover_status"] for item in imported.json()["imported"]] == ["saved", "saved"]
    assert str(covers_dir) not in imported.text
    saved = covers_dir / f"{sha256(PNG).hexdigest()}.png"
    assert saved.read_bytes() == PNG
    assert [path.name for path in covers_dir.iterdir()] == [saved.name]
    with receiver() as session:
        paths = {entry.cover_path for entry in session.scalars(select(EntryModel))}
    assert paths == {str(saved.resolve())}

    detail = client.get(f"/api/entries/{imported.json()['imported'][0]['entry_id']}")
    assert detail.status_code == 200 and detail.json()["has_cover"] is True
    served = client.get(f"/api/entries/{imported.json()['imported'][0]['entry_id']}/cover")
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["content-type"] == "image/png"


def test_cover_files_are_removed_when_import_rolls_back(libraries, tmp_path, monkeypatch):
    client, active, (_, receiver) = libraries
    covers_dir = tmp_path / "receiver-covers"
    monkeypatch.setenv("HAMSTERBOX_COVERS_DIR", str(covers_dir))
    active[0] = receiver
    example = Path(__file__).resolve().parents[2] / "docs/examples/share-package-v1/multi-entry.json"
    manifest = json.loads(example.read_text(encoding="utf-8"))
    digest = sha256(PNG).hexdigest()
    cover_path = f"covers/{digest}.png"
    manifest["entries"][0]["cover"] = {
        "archive_path": cover_path, "media_type": "image/png", "sha256": digest, "size_bytes": len(PNG),
    }
    second = manifest["entries"][1]
    extra_ref = str(uuid4())
    second["tags"].append({"tag_ref": extra_ref, "name": second["tags"][0]["name"]})
    second["entry_tags"].append({"tag_ref": extra_ref, "rating": 10})
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("manifest.json", json.dumps(manifest))
        output.writestr(cover_path, PNG)
    data = archive.getvalue()

    preview = client.post(PREVIEW, content=data, headers=BINARY)
    assert preview.status_code == 200, preview.text
    assert [entry["cover_status"] for entry in preview.json()["entries"]] == ["valid", "none"]
    result = client.post(IMPORT, params={"preview_sha256": preview.json()["package_sha256"]},
                         content=data, headers=BINARY)
    assert result.status_code == 409
    assert not covers_dir.exists() or not any(covers_dir.iterdir())
    with receiver() as session:
        assert not session.scalars(select(EntryModel)).all()


def test_broken_cover_imports_metadata_without_cover(libraries, tmp_path, monkeypatch):
    client, active, (_, receiver) = libraries
    covers_dir = tmp_path / "receiver-covers"
    monkeypatch.setenv("HAMSTERBOX_COVERS_DIR", str(covers_dir))
    active[0] = receiver
    example = Path(__file__).resolve().parents[2] / "docs/examples/share-package-v1/single-entry.json"
    manifest = json.loads(example.read_text(encoding="utf-8"))
    digest = sha256(PNG).hexdigest()
    cover_path = f"covers/{digest}.png"
    manifest["entries"][0]["cover"] = {
        "archive_path": cover_path, "media_type": "image/png", "sha256": digest, "size_bytes": len(PNG),
    }
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("manifest.json", json.dumps(manifest))
        output.writestr(cover_path, PNG[:-1] + b"?")
    data = archive.getvalue()
    preview = client.post(PREVIEW, content=data, headers=BINARY)
    assert preview.json()["entries"][0]["cover_status"] == "invalid"
    assert preview.json()["warnings"] == ["条目封面校验失败"]
    result = client.post(IMPORT, params={"preview_sha256": preview.json()["package_sha256"]},
                         content=data, headers=BINARY)
    assert result.status_code == 200, result.text
    assert result.json()["imported"][0]["cover_status"] == "invalid"
    assert not covers_dir.exists()
    with receiver() as session:
        assert session.scalars(select(EntryModel)).one().cover_path is None


def test_multiple_types_roundtrip_and_stay_searchable(libraries):
    client, active, (_, receiver) = libraries
    created = client.post("/api/entries", json={"title": "游戏和原声", "types": ["game", "audio"]})
    assert created.status_code == 201, created.text
    exported = client.post("/api/share/export", json={"entry_ids": [created.json()["id"]]})
    assert exported.status_code == 200, exported.text
    with ZipFile(BytesIO(exported.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    assert manifest["entries"][0]["type"] == "game"
    assert manifest["entries"][0]["types"] == ["game", "audio"]

    active[0] = receiver
    preview = client.post(PREVIEW, content=exported.content, headers=BINARY)
    assert preview.status_code == 200, preview.text
    imported = client.post(
        IMPORT, params={"preview_sha256": preview.json()["package_sha256"]},
        content=exported.content, headers=BINARY,
    )
    assert imported.status_code == 200, imported.text
    entry_id = imported.json()["imported"][0]["entry_id"]
    assert client.get(f"/api/entries/{entry_id}").json()["types"] == ["game", "audio"]
    for entry_type in ("game", "audio"):
        found = client.get("/api/entries", params={"type": entry_type})
        assert found.status_code == 200, found.text
        assert [item["id"] for item in found.json()["items"]] == [entry_id]
    both = client.get("/api/entries", params={"type": ["game", "audio"], "type_mode": "and"})
    assert [item["id"] for item in both.json()["items"]] == [entry_id]


def test_package_without_types_is_searchable_by_its_type(libraries):
    client, active, (_, receiver) = libraries
    active[0] = receiver
    example = Path(__file__).resolve().parents[2] / "docs/examples/share-package-v1/single-entry.json"
    manifest = json.loads(example.read_text(encoding="utf-8"))
    assert "types" not in manifest["entries"][0]
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr("manifest.json", json.dumps(manifest))
    data = archive.getvalue()
    preview = client.post(PREVIEW, content=data, headers=BINARY)
    imported = client.post(IMPORT, params={"preview_sha256": preview.json()["package_sha256"]},
                           content=data, headers=BINARY)
    assert imported.status_code == 200, imported.text
    entry_id = imported.json()["imported"][0]["entry_id"]
    found = client.get("/api/entries", params={"type": manifest["entries"][0]["type"]})
    assert [item["id"] for item in found.json()["items"]] == [entry_id]
