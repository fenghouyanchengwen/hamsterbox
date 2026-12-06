"""音频插件（MP3 / FLAC）的行为测试。样本全部用最小合法字节流现场合成。"""

import os
import shutil
import tempfile
from pathlib import Path

import pytest

from app.adapters.enums import EntryType
from app.adapters.plugin_loader import inspect_plugin
from app.adapters.registry import TypeRegistry

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "external_plugins" / "audio_support"


@pytest.fixture
def workdir(request) -> Path:
    """每个用例一个独立目录；受限文件系统可用 HAMSTERBOX_TEST_TMP 指定根目录。"""
    root = Path(os.environ.get("HAMSTERBOX_TEST_TMP") or tempfile.gettempdir())
    name = request.node.name.replace("[", "_").replace("]", "")
    base = root / f"hbx-audio-{name}-{os.getpid()}"
    base.mkdir(parents=True, exist_ok=True)
    yield base
    shutil.rmtree(base, ignore_errors=True)


@pytest.fixture(scope="module")
def adapter():
    inspection = inspect_plugin(PLUGIN_DIR)
    assert inspection.ok, [(p.code, p.detail) for p in inspection.problems]
    return inspection.adapter


# ---------------------------------------------------------------- 字节构造器
def _syncsafe(value: int) -> bytes:
    return bytes([(value >> 21) & 0x7F, (value >> 14) & 0x7F, (value >> 7) & 0x7F, value & 0x7F])


def _id3_frame(frame_id: str, text: str) -> bytes:
    payload = b"\x03" + text.encode("utf-8")  # 编码字节 3 = UTF-8
    return frame_id.encode("latin-1") + len(payload).to_bytes(4, "big") + b"\x00\x00" + payload


def _write_mp3(path: Path, *, with_tlen: bool = False, title="夜航西飞", artist="测试歌手") -> Path:
    body = _id3_frame("TIT2", title) + _id3_frame("TPE1", artist)
    if with_tlen:
        body += _id3_frame("TLEN", "251200")
    header = b"ID3" + b"\x03\x00\x00" + _syncsafe(len(body))
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413  # MPEG1 Layer III / 128 kbps / 44.1 kHz
    path.write_bytes(header + body + frame)
    return path


def _write_flac(path: Path, *, sample_rate=44100, channels=2, total_samples=441000,
                title="测试曲目", artist="测试歌手") -> Path:
    packed = (sample_rate << 44) | ((channels - 1) << 41) | ((16 - 1) << 36) | total_samples
    streaminfo = (
        (4096).to_bytes(2, "big") + (4096).to_bytes(2, "big")
        + b"\x00" * 3 + b"\x00" * 3
        + packed.to_bytes(8, "big") + b"\x00" * 16
    )
    assert len(streaminfo) == 34
    block_info = b"\x00" + len(streaminfo).to_bytes(3, "big") + streaminfo

    comments = [f"TITLE={title}", f"ARTIST={artist}"]
    body = (0).to_bytes(4, "little") + len(comments).to_bytes(4, "little")
    for item in comments:
        raw = item.encode("utf-8")
        body += len(raw).to_bytes(4, "little") + raw
    block_comment = bytes([0x80 | 4]) + len(body).to_bytes(3, "big") + body

    path.write_bytes(b"fLaC" + block_info + block_comment)
    return path


# ---------------------------------------------------------------- 用例
def test_plugin_claims_audio_extensions(adapter):
    assert adapter.extensions == (".mp3", ".flac")
    assert adapter.detect_type(Path("song.mp3")) == EntryType.AUDIO
    assert adapter.supports_preview() is False


def test_mp3_tags_are_not_truncated_and_not_garbled(adapter, workdir: Path):
    meta = adapter.read_metadata(_write_mp3(workdir / "song.mp3"))

    # 四个字要一个不少，也不能带编码控制字符
    assert meta["title"] == "夜航西飞"
    assert meta["artist"] == "测试歌手"
    assert "\x03" not in meta["title"]


def test_mp3_uses_tlen_for_duration(adapter, workdir: Path):
    meta = adapter.read_metadata(_write_mp3(workdir / "song.mp3", with_tlen=True))

    assert meta["duration_ms"] == 251200
    assert meta["parse_status"] == "success"


def test_mp3_estimates_duration_when_tlen_missing(adapter, workdir: Path):
    meta = adapter.read_metadata(_write_mp3(workdir / "song.mp3"))

    assert meta["parse_status"] == "partial"
    assert meta["duration_ms"] > 0
    assert meta["bitrate_kbps"] == 128
    assert meta["sample_rate"] == 44100
    assert "估算" in meta["parse_note"]


def test_flac_reads_streaminfo_and_tags(adapter, workdir: Path):
    meta = adapter.read_metadata(_write_flac(workdir / "song.flac"))

    assert meta["format"] == "FLAC"
    assert meta["sample_rate"] == 44100
    assert meta["channels"] == 2
    assert meta["duration_ms"] == 10000           # 441000 / 44100 秒
    assert meta["title"] == "测试曲目"
    assert meta["artist"] == "测试歌手"
    assert meta["parse_status"] == "success"


def test_missing_file_is_failed_not_partial(adapter, workdir: Path):
    meta = adapter.read_metadata(workdir / "nope.mp3")

    assert meta["parse_status"] == "failed"
    assert meta["file_size"] == 0


def test_garbage_bytes_never_raise(adapter, workdir: Path):
    sample = workdir / "garbage.flac"
    sample.write_bytes(b"not a real flac file")

    meta = adapter.read_metadata(sample)

    assert meta["parse_status"] in {"partial", "failed"}
    assert meta["file_size"] == sample.stat().st_size


def test_registry_routes_audio_without_conflict(adapter):
    registry = TypeRegistry()
    assert registry.conflicts(adapter) == []

    registry.register(adapter)

    assert registry.for_extension(".mp3") is adapter
    assert registry.detect(Path("track.FLAC")) == EntryType.AUDIO


def test_conflict_reported_when_suffix_taken(adapter):
    class BuiltinAudioStub:
        extensions = (".mp3",)

        def detect_type(self, path): ...

        def read_metadata(self, path): ...

        def supports_preview(self): ...

    registry = TypeRegistry()
    registry.register(BuiltinAudioStub())

    assert registry.conflicts(adapter) == [("mp3", "BuiltinAudioStub")]
    with pytest.raises(ValueError, match="扩展名冲突: .mp3"):
        registry.register(adapter)
