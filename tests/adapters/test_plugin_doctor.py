"""插件体检工具（plugin_doctor）的行为测试。"""

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

from app.adapters.builtin.fallback import FallbackAdapter
from app.adapters.enums import EntryType
from app.adapters.plugin_doctor import inspect_all, main, scaffold_plugin
from app.adapters.plugin_loader import inspect_plugin, inspect_plugins
from app.adapters.registry import TypeRegistry


@pytest.fixture
def workdir(request) -> Path:
    """每个用例一个独立目录；受限文件系统可用 HAMSTERBOX_TEST_TMP 指定根目录。"""
    root = Path(os.environ.get("HAMSTERBOX_TEST_TMP") or tempfile.gettempdir())
    name = request.node.name.replace("[", "_").replace("]", "")
    base = root / f"hbx-doctor-{name}-{os.getpid()}"
    base.mkdir(parents=True, exist_ok=True)
    yield base
    shutil.rmtree(base, ignore_errors=True)


GOOD_CODE = """
from pathlib import Path
from app.adapters.enums import EntryType


class DemoAdapter:
    extensions = (".demo",)

    def detect_type(self, path: Path) -> EntryType:
        return EntryType.OTHER

    def read_metadata(self, path: Path) -> dict[str, object]:
        return {"file_size": path.stat().st_size if path.exists() else 0}

    def supports_preview(self) -> bool:
        return False
"""

GOOD_MANIFEST = {
    "name": "Demo Support",
    "version": "1.0.0",
    "description": "测试用示例插件",
    "author": "tester",
    "entry_point": "demo_adapter.py",
    "adapter_class": "DemoAdapter",
}


def _write(root: Path, folder: str, manifest, code: str | None = None) -> Path:
    plugin = root / folder
    plugin.mkdir(parents=True, exist_ok=True)
    (plugin / "manifest.json").write_text(
        manifest if isinstance(manifest, str) else json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    if code is not None:
        (plugin / "demo_adapter.py").write_text(code, encoding="utf-8")
    return plugin


def _codes(inspection) -> set[str]:
    return {problem.code for problem in inspection.problems}


# ---------------------------------------------------------------- 体检结论
def test_good_plugin_passes(workdir: Path):
    _write(workdir, "demo", GOOD_MANIFEST, GOOD_CODE)

    inspection = inspect_plugin(workdir / "demo")

    assert inspection.ok
    assert [{"folder": r["folder"], "ok": r["ok"]} for r in inspect_all(workdir)] == [{"folder": "demo", "ok": True}]


def test_missing_manifest(workdir: Path):
    (workdir / "empty_plugin").mkdir()

    assert _codes(inspect_plugin(workdir / "empty_plugin")) == {"MISSING_MANIFEST"}


def test_manifest_top_level_is_not_object(workdir: Path):
    """一个畸形 manifest 不能把整次扫描带崩（Beta 2 回归点）。"""
    _write(workdir, "bad", "[1, 2, 3]")
    _write(workdir, "demo", GOOD_MANIFEST, GOOD_CODE)

    inspections = {item.folder.name: item for item in inspect_plugins(workdir)}

    assert _codes(inspections["bad"]) == {"MANIFEST_UNREADABLE"}
    assert inspections["demo"].ok  # 好插件不受坏插件影响


def test_manifest_field_missing(workdir: Path):
    manifest = dict(GOOD_MANIFEST)
    manifest.pop("name")
    _write(workdir, "no_name", manifest, GOOD_CODE)

    inspection = inspect_plugin(workdir / "no_name")

    assert "MANIFEST_FIELD_MISSING" in _codes(inspection)
    assert any("name" in problem.detail for problem in inspection.problems)


def test_entry_point_missing(workdir: Path):
    _write(workdir, "no_entry", GOOD_MANIFEST)

    assert _codes(inspect_plugin(workdir / "no_entry")) == {"ENTRY_POINT_MISSING"}


def test_class_not_found(workdir: Path):
    _write(workdir, "no_class", GOOD_MANIFEST, "class SomethingElse:\n    pass\n")

    assert _codes(inspect_plugin(workdir / "no_class")) == {"CLASS_NOT_FOUND"}


def test_protocol_invalid_when_member_missing(workdir: Path):
    code = """
class DemoAdapter:
    extensions = (".demo",)

    def detect_type(self, path):
        return None
"""
    _write(workdir, "bad_protocol", GOOD_MANIFEST, code)

    inspection = inspect_plugin(workdir / "bad_protocol")

    assert "PROTOCOL_INVALID" in _codes(inspection)
    assert any("read_metadata" in problem.detail for problem in inspection.problems)


def test_empty_extensions_is_rejected(workdir: Path):
    _write(workdir, "empty_ext", GOOD_MANIFEST, GOOD_CODE.replace('extensions = (".demo",)', "extensions = ()"))

    inspection = inspect_plugin(workdir / "empty_ext")

    assert not inspection.ok
    assert "PROTOCOL_INVALID" in _codes(inspection)


# ---------------------------------------------------------------- 冲突与退出码
def _registry_with_mp4() -> TypeRegistry:
    registry = TypeRegistry()
    registry.register(FallbackAdapter(EntryType.VIDEO, extensions=(".mp4",)))
    return registry


def test_conflict_reported_and_exit_nonzero(workdir: Path, capsys):
    code = GOOD_CODE.replace('extensions = (".demo",)', 'extensions = (".mp4",)')
    _write(workdir, "steal_mp4", GOOD_MANIFEST, code)

    rows = inspect_all(workdir, registry=_registry_with_mp4())
    assert {"code": "CONFLICT", "detail": ".mp4 已被 FallbackAdapter 占用"} in rows[0]["problems"]

    capsys.readouterr()
    assert main([str(workdir), "--registry"], registry_factory=_registry_with_mp4) == 1
    assert "CONFLICT" in capsys.readouterr().out


def test_main_success_and_json(workdir: Path, capsys):
    _write(workdir, "demo", GOOD_MANIFEST, GOOD_CODE)

    assert main([str(workdir)]) == 0
    assert "[OK] demo" in capsys.readouterr().out

    assert main([str(workdir), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["folder"] == "demo"
    assert rows[0]["ok"] is True


def test_main_returns_nonzero_on_broken_plugin(workdir: Path, capsys):
    (workdir / "empty_plugin").mkdir()

    assert main([str(workdir), "--json"]) == 1
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["problems"][0]["code"] == "MISSING_MANIFEST"


def test_main_rejects_missing_directory(workdir: Path):
    assert main([str(workdir / "does_not_exist")]) == 2


def test_main_rejects_missing_sample_file(workdir: Path):
    _write(workdir, "demo", GOOD_MANIFEST, GOOD_CODE)

    assert main([str(workdir), "--file", str(workdir / "nope.demo")]) == 2


def test_sample_parsed_only_by_claiming_plugin(workdir: Path, capsys):
    _write(workdir, "demo", GOOD_MANIFEST, GOOD_CODE)
    sample = workdir / "sample.demo"
    sample.write_bytes(b"12345")

    assert main([str(workdir), "--file", str(sample), "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["sample"]["metadata"]["file_size"] == 5


# ---------------------------------------------------------------- 骨架生成
def test_scaffold_generates_loadable_plugin(workdir: Path):
    created = scaffold_plugin(workdir, "demo_format")

    assert len(created) == 3
    inspection = inspect_plugin(workdir / "demo_format")
    assert inspection.ok, [(p.code, p.detail) for p in inspection.problems]
    assert inspection.adapter.extensions == (".example",)


def test_main_init_and_refuse_overwrite(workdir: Path, capsys):
    assert main([str(workdir), "--init", "my_fmt"]) == 0
    assert "已生成" in capsys.readouterr().out
    assert inspect_plugin(workdir / "my_fmt").ok

    assert main([str(workdir), "--init", "my_fmt"]) == 2
