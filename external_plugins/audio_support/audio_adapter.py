"""音频适配器插件：用标准库解析 MP3 / FLAC 的基础信息。

三条硬要求：
1. 时长允许估算，估算时标 ``partial``；
2. 超过 512 MiB 不做深度解析；
3. 任何异常都转成 ``parse_status="failed"``，绝不往上抛。

解析范围（刻意收窄）：
- MP3：ID3v2 的 TIT2 / TPE1 / TALB / TLEN；没有 TLEN 时用 MPEG 帧头码率估算时长；
- FLAC：STREAMINFO（采样率、声道、总样本数）与 VORBIS_COMMENT（标题/歌手/专辑）。
"""

import struct
from pathlib import Path

from app.adapters.enums import EntryType

MAX_DEEP_PARSE_BYTES = 512 * 1024 * 1024  # 超过只返回大小
FRAME_SCAN_BYTES = 4096                   # 找 MPEG 帧头时最多看这么多字节

# MPEG Layer III：码率表与采样率表
_MPEG1_L3 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MPEG2_L3 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_SAMPLE_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}

# ID3v2 文本帧 → 输出字段
_ID3_TEXT_FIELDS = {b"TIT2": "title", b"TPE1": "artist", b"TALB": "album"}


class AudioAdapter:
    extensions = (".mp3", ".flac")

    def detect_type(self, path: Path) -> EntryType:
        return EntryType.AUDIO

    def supports_preview(self) -> bool:
        return False

    def read_metadata(self, path: Path) -> dict[str, object]:
        meta: dict[str, object] = {
            "file_size": 0,
            "format": "UNKNOWN",
            "duration_ms": None,
            "title": None,
            "artist": None,
            "album": None,
            "sample_rate": None,
            "channels": None,
            "bitrate_kbps": None,
            "parse_status": "failed",
            "parse_note": None,
        }

        try:
            if not path.is_file():
                meta["parse_note"] = "文件不存在或不是普通文件"
                return meta

            meta["file_size"] = path.stat().st_size
            if meta["file_size"] > MAX_DEEP_PARSE_BYTES:
                meta["parse_status"] = "partial"
                meta["parse_note"] = "文件大于 512 MiB，只返回大小"
                return meta

            suffix = path.suffix.lower()
            if suffix == ".flac":
                self._parse_flac(path, meta)
            elif suffix == ".mp3":
                self._parse_mp3(path, meta)
            else:
                meta["parse_status"] = "partial"
                meta["parse_note"] = f"不支持的音频后缀 {suffix}"
        except Exception as exc:  # noqa: BLE001 - 插件解析失败绝不能抛给主程序
            meta["parse_status"] = "failed"
            meta["parse_note"] = f"{type(exc).__name__}: {exc}"

        return meta

    # ------------------------------------------------------------------ MP3
    def _parse_mp3(self, path: Path, meta: dict) -> None:
        meta["format"] = "MP3"

        with open(path, "rb") as handle:
            header = handle.read(10)
            audio_start = 0

            if header.startswith(b"ID3") and len(header) == 10:
                size = _syncsafe(header[6:10])
                audio_start = 10 + size
                _read_id3v2(handle.read(size), header[3], meta)

            # 1) 标签里写了 TLEN 就直接用
            if meta["duration_ms"]:
                meta["parse_status"] = "success" if (meta["title"] or meta["artist"]) else "partial"
                return

            # 2) 否则用第一个 MPEG 帧头的码率估算
            handle.seek(audio_start)
            frame_info = _first_mpeg_frame(handle.read(FRAME_SCAN_BYTES))

        if frame_info is None:
            meta["parse_status"] = "partial"
            meta["parse_note"] = "找不到 MPEG 帧，无法估算时长"
            return

        bitrate, sample_rate = frame_info
        meta["bitrate_kbps"] = bitrate
        meta["sample_rate"] = sample_rate

        audio_bytes = max(0, int(meta["file_size"]) - audio_start)
        meta["duration_ms"] = int(audio_bytes * 8 / (bitrate * 1000) * 1000)
        meta["parse_status"] = "partial"
        meta["parse_note"] = "时长按恒定码率估算，VBR 文件可能有偏差"

    # ----------------------------------------------------------------- FLAC
    def _parse_flac(self, path: Path, meta: dict) -> None:
        meta["format"] = "FLAC"

        with open(path, "rb") as handle:
            if handle.read(4) != b"fLaC":
                raise ValueError("不是有效的 FLAC 文件头")

            while True:
                header = handle.read(4)
                if len(header) < 4:
                    break

                is_last = bool(header[0] & 0x80)
                block_type = header[0] & 0x7F
                length = int.from_bytes(header[1:4], "big")
                data = handle.read(length)
                if len(data) < length:
                    break

                if block_type == 0:  # STREAMINFO
                    if len(data) < 34:
                        raise ValueError("STREAMINFO 长度不足 34 字节")
                    packed = int.from_bytes(data[10:18], "big")
                    sample_rate = (packed >> 44) & 0xFFFFF
                    meta["sample_rate"] = sample_rate
                    meta["channels"] = ((packed >> 41) & 0x07) + 1
                    total_samples = packed & ((1 << 36) - 1)
                    if sample_rate > 0:
                        meta["duration_ms"] = int(total_samples / sample_rate * 1000)
                        meta["parse_status"] = "success"
                    else:
                        meta["parse_status"] = "partial"
                        meta["parse_note"] = "STREAMINFO 缺少采样率"
                elif block_type == 4:  # VORBIS_COMMENT
                    _read_vorbis_comment(data, meta)

                if is_last:
                    break


# ---------------------------------------------------------------- ID3v2
def _syncsafe(raw: bytes) -> int:
    """ID3 的 syncsafe 整数：每字节只用低 7 位。"""
    return (raw[0] & 0x7F) << 21 | (raw[1] & 0x7F) << 14 | (raw[2] & 0x7F) << 7 | (raw[3] & 0x7F)


def _read_id3v2(data: bytes, version: int, meta: dict) -> None:
    """按帧遍历 ID3v2 区，取标题/歌手/专辑与 TLEN。"""
    position = 0
    is_v4 = version >= 4

    while position + 10 <= len(data):
        frame_id = data[position:position + 4]
        if not frame_id.strip(b"\x00") or not frame_id.isalnum():
            break

        raw_size = data[position + 4:position + 8]
        frame_size = _syncsafe(raw_size) if is_v4 else int.from_bytes(raw_size, "big")
        if frame_size <= 0 or position + 10 + frame_size > len(data):
            break

        body = data[position + 10:position + 10 + frame_size]
        _apply_id3_frame(frame_id, body, meta)
        position += 10 + frame_size


def _apply_id3_frame(frame_id: bytes, body: bytes, meta: dict) -> None:
    if not body:
        return

    # body[0] 是编码标识：0=latin-1，1=UTF-16(带 BOM)，2=UTF-16BE，3=UTF-8
    encoding, payload = body[0], body[1:]
    codec = {0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(encoding, "utf-8")
    text = payload.decode(codec, "replace").replace("\x00", "").strip()
    if not text:
        return

    field = _ID3_TEXT_FIELDS.get(frame_id)
    if field:
        meta[field] = text
    elif frame_id == b"TLEN" and text.isdigit():
        meta["duration_ms"] = int(text)


def _first_mpeg_frame(data: bytes) -> tuple[int, int] | None:
    """找第一个合法的 MPEG Layer III 帧头，返回 (码率 kbps, 采样率)。"""
    for index in range(0, max(0, len(data) - 4)):
        if data[index] != 0xFF or (data[index + 1] & 0xE0) != 0xE0:
            continue

        word = struct.unpack(">I", data[index:index + 4])[0]
        version = (word >> 19) & 0x03   # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
        layer = (word >> 17) & 0x03     # 1=Layer III
        bitrate_index = (word >> 12) & 0x0F
        rate_index = (word >> 10) & 0x03

        if version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
            continue

        table = _MPEG1_L3 if version == 3 else _MPEG2_L3
        return table[bitrate_index], _SAMPLE_RATES[version][rate_index]

    return None


# ---------------------------------------------------------------- FLAC 注释
def _read_vorbis_comment(data: bytes, meta: dict) -> None:
    """VORBIS_COMMENT：小端长度前缀的 key=value 列表。"""
    mapping = {"TITLE": "title", "ARTIST": "artist", "ALBUM": "album"}
    try:
        position = 0
        vendor_length = int.from_bytes(data[0:4], "little")
        position = 4 + vendor_length
        if position + 4 > len(data):
            return

        count = int.from_bytes(data[position:position + 4], "little")
        position += 4

        for _ in range(min(count, 256)):
            length = int.from_bytes(data[position:position + 4], "little")
            position += 4
            entry = data[position:position + length].decode("utf-8", "replace")
            position += length
            if "=" not in entry:
                continue
            key, value = entry.split("=", 1)
            field = mapping.get(key.strip().upper())
            if field and value.strip():
                meta[field] = value.strip()
    except Exception:  # noqa: BLE001 - 注释坏了不影响时长等主字段
        return
