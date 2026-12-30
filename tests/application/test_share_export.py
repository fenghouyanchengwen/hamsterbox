import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.application.share_export import ShareExportError, export_share_package, snapshot_share_entries
from app.db.base import Base
from app.db.models import EntryModel, EntryTagModel, ResourceModel, TagCategoryModel, TagModel
from app.db.share_export_repository import ExportEntry, ExportTag, ShareExportRepository


@pytest.fixture
def sample(tmp_path):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = Session(engine)
    now = datetime.now(timezone.utc)
    file = tmp_path / "资源.txt"
    file.write_bytes(b"private media bytes")
    category = TagCategoryModel(name="分类", color="#123456", sort_order=0, created_at=now, updated_at=now)
    session.add(category)
    session.flush()
    tag = TagModel(category_id=category.id, name="剧情", normalized_name="剧情", created_at=now, updated_at=now)
    first = EntryModel(share_id=str(uuid4()), title="作品一", type="game", description=None,
                       review="整体评价", lifecycle_state="library", cover_path="/private/cover.png",
                       created_at=now, updated_at=now)
    second = EntryModel(share_id=str(uuid4()), title="作品二", type="book", description="简介",
                        review=None, lifecycle_state="library", created_at=now, updated_at=now)
    session.add_all([tag, first, second])
    session.flush()
    resource = ResourceModel(share_id=str(uuid4()), entry_id=first.id, path=str(file), file_name=file.name,
                             extension=".txt", size_bytes=1, sha256="0" * 64,
                             availability="present", created_at=now)
    session.add_all([
        resource,
        EntryTagModel(entry_id=first.id, tag_id=tag.id, rating=10, created_at=now, updated_at=now),
        EntryTagModel(entry_id=second.id, tag_id=tag.id, rating=None, created_at=now, updated_at=now),
    ])
    session.commit()
    yield session, first, second, resource, file
    session.close()
    engine.dispose()


def unpack(data):
    with ZipFile(BytesIO(data)) as archive:
        assert archive.namelist() == ["manifest.json"]
        return json.loads(archive.read("manifest.json"))


def test_exports_two_entries_with_fresh_hash_and_without_private_data(sample):
    session, first, second, resource, file = sample
    library_id = str(uuid4())
    result = export_share_package(ShareExportRepository(session), [first.id, second.id], library_id)
    manifest = unpack(result)
    a, b = manifest["entries"]
    assert manifest["source_library_id"] == library_id
    assert a["source_review"] == "整体评价" and a["share_review"] is None
    assert a["entry_tags"][0]["rating"] == 10 and b["entry_tags"][0]["rating"] is None
    assert a["tags"][0]["tag_ref"] == b["tags"][0]["tag_ref"]
    assert a["tags"][0]["category_ref"] == b["tags"][0]["category_ref"] == "分类"
    assert a["resources"][0]["sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
    assert a["resources"][0]["size_bytes"] == file.stat().st_size
    text = json.dumps(manifest, ensure_ascii=False)
    assert str(file) not in text and "/private/cover.png" not in text
    assert "#123456" not in text and "category_id" not in text
    assert b"private media bytes" not in result
    assert file.read_bytes() == b"private media bytes"
    assert session.get(ResourceModel, resource.id).sha256 == "0" * 64


def test_missing_resource_is_recorded_without_path(sample):
    session, first, _, _, file = sample
    file.unlink()
    entry = unpack(export_share_package(ShareExportRepository(session), [first.id], str(uuid4())))["entries"][0]
    assert entry["resources"][0]["availability_at_export"] == "missing"
    assert entry["resources"][0]["sha256"] == "0" * 64
    assert entry["resources"][0]["size_bytes"] == 1


@pytest.mark.parametrize("ids", [[], [0], [True], [999], [1, 1]])
def test_invalid_entry_selection_is_rejected(sample, ids):
    session, *_ = sample
    with pytest.raises(ShareExportError):
        export_share_package(ShareExportRepository(session), ids, str(uuid4()))


def test_invalid_source_library_id_is_rejected(sample):
    session, first, *_ = sample
    with pytest.raises(ShareExportError, match="UUID"):
        export_share_package(ShareExportRepository(session), [first.id], "invalid")


def test_temporary_entries_are_exportable(sample):
    """仅用于分享的临时条目必须能导出（它们不出现在列表，但分享时要用）。"""
    session, first, *_ = sample
    first.lifecycle_state = "temporary"
    session.commit()
    data = export_share_package(ShareExportRepository(session), [first.id], str(uuid4()))
    assert b"manifest.json" in data
    entries = snapshot_share_entries(ShareExportRepository(session), [first.id])
    assert entries[0]["title"] == first.title


def test_invalid_resource_name_does_not_leak_path(sample):
    session, first, _, resource, _ = sample
    resource.file_name = "../secret.txt"
    session.commit()
    with pytest.raises(ShareExportError, match="文件名不安全"):
        export_share_package(ShareExportRepository(session), [first.id], str(uuid4()))


def test_non_regular_file_is_rejected(sample):
    session, first, _, resource, file = sample
    resource.path = str(file.parent)
    session.commit()
    with pytest.raises(ShareExportError, match="资源不是普通文件|无法读取资源文件"):
        export_share_package(ShareExportRepository(session), [first.id], str(uuid4()))


def test_invalid_app_version_fails_schema_validation(sample):
    session, first, *_ = sample
    with pytest.raises(ShareExportError, match="不符合格式规范"):
        export_share_package(ShareExportRepository(session), [first.id], str(uuid4()), "")


def test_each_export_generates_fresh_package_and_tag_refs(sample):
    session, first, *_ = sample
    repo, library_id = ShareExportRepository(session), str(uuid4())
    a = unpack(export_share_package(repo, [first.id], library_id))
    b = unpack(export_share_package(repo, [first.id], library_id))
    assert a["package_id"] != b["package_id"]
    assert a["entries"][0]["tags"][0]["tag_ref"] != b["entries"][0]["tags"][0]["tag_ref"]
    assert a["entries"][0]["tags"][0]["category_ref"] == b["entries"][0]["tags"][0]["category_ref"]
    assert a["entries"][0]["share_id"] == b["entries"][0]["share_id"]


def test_same_category_shares_category_ref_and_color_stays_out(sample):
    session, first, *_ = sample
    now = datetime.now(timezone.utc)
    other = TagCategoryModel(name="另一分类", color="#abcdef", sort_order=1, created_at=now, updated_at=now)
    session.add(other)
    session.flush()
    other_tag = TagModel(
        category_id=other.id, name="音乐", normalized_name="音乐", created_at=now, updated_at=now,
    )
    session.add(other_tag)
    session.flush()
    session.add(EntryTagModel(entry_id=first.id, tag_id=other_tag.id, rating=2, created_at=now, updated_at=now))
    session.commit()
    entry = unpack(export_share_package(ShareExportRepository(session), [first.id], str(uuid4())))["entries"][0]
    by_name = {tag["name"]: tag for tag in entry["tags"]}
    assert by_name["剧情"]["category_ref"] == "分类"
    assert by_name["音乐"]["category_ref"] == "另一分类"
    assert by_name["剧情"]["tag_ref"] != by_name["音乐"]["tag_ref"]
    text = json.dumps(entry, ensure_ascii=False)
    assert "#123456" not in text and "#abcdef" not in text
    assert "category_id" not in text and "system_key" not in text


def test_tag_without_category_omits_category_ref():
    now = datetime.now(timezone.utc)
    entry = ExportEntry(
        str(uuid4()), "无分类条目", "other", None, None, now, now, (),
        (ExportTag(1, "散标签", None, None), ExportTag(2, "空白分类", 3, "  ")),
    )

    class Repository:
        def get(self, entry_id):
            return entry if entry_id == 1 else None

    tags = snapshot_share_entries(Repository(), [1])[0]["tags"]
    assert tags == [
        {"tag_ref": tags[0]["tag_ref"], "name": "散标签"},
        {"tag_ref": tags[1]["tag_ref"], "name": "空白分类"},
    ]
    assert "category_ref" not in tags[0] and "category_ref" not in tags[1]


PNG = b"\x89PNG\r\n\x1a\n" + b"cover pixels"


def test_cover_is_packed_by_content_hash_without_local_path(sample, tmp_path):
    from app.application.share_preview import preview_share_package

    session, first, second, _, _ = sample
    cover = tmp_path / "封面.jpg"  # 扩展名写错也按文件头识别为 PNG
    cover.write_bytes(PNG)
    first.cover_path = str(cover)
    second.cover_path = str(cover)
    session.commit()

    data = export_share_package(ShareExportRepository(session), [first.id, second.id], str(uuid4()))
    digest = hashlib.sha256(PNG).hexdigest()
    expected = {"archive_path": f"covers/{digest}.png", "media_type": "image/png",
                "sha256": digest, "size_bytes": len(PNG)}
    with ZipFile(BytesIO(data)) as archive:
        # 两个条目共用同一张封面，包内只存一份。
        assert archive.namelist() == ["manifest.json", expected["archive_path"]]
        assert archive.read(expected["archive_path"]) == PNG
        raw = archive.read("manifest.json").decode("utf-8")
    manifest = json.loads(raw)
    assert [entry["cover"] for entry in manifest["entries"]] == [expected, expected]
    assert str(cover) not in raw and "封面" not in raw

    preview = preview_share_package(data)
    assert preview.warnings == ()
    assert preview.covers == {expected["archive_path"]: PNG}
    assert preview.cover_status(preview.manifest["entries"][0]) == "valid"


# 用简短的 id 生成内容：直接把 5 MiB 字节放进参数会让测试 id 过长，
# Windows 上设置 PYTEST_CURRENT_TEST 环境变量会失败。
UNUSABLE_COVERS = {
    "not_image": lambda: b"not an image",
    "empty": lambda: b"",
    "too_large": lambda: PNG + b"x" * (5 * 1024 * 1024),
}


@pytest.mark.parametrize("kind", sorted(UNUSABLE_COVERS))
def test_unusable_cover_is_skipped_without_blocking_export(sample, tmp_path, kind):
    session, first, _, _, _ = sample
    cover = tmp_path / "cover.png"
    cover.write_bytes(UNUSABLE_COVERS[kind]())
    first.cover_path = str(cover)
    session.commit()
    data = export_share_package(ShareExportRepository(session), [first.id], str(uuid4()))
    assert unpack(data)["entries"][0]["cover"] is None


def test_include_covers_false_leaves_cover_out(sample, tmp_path):
    session, first, _, _, _ = sample
    cover = tmp_path / "cover.png"
    cover.write_bytes(PNG)
    first.cover_path = str(cover)
    session.commit()
    data = export_share_package(ShareExportRepository(session), [first.id], str(uuid4()), include_covers=False)
    assert unpack(data)["entries"][0]["cover"] is None
    entries = snapshot_share_entries(ShareExportRepository(session), [first.id])
    assert entries[0]["cover"]["media_type"] == "image/png"
