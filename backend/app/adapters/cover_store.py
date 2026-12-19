"""软件托管封面存储适配器：校验魔数与大小，按 SHA-256 去重存入软件数据目录。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
from uuid import uuid4

from app.application.errors import (
    EntryCoverInvalidError,
    EntryCoverNotFoundError,
    EntryCoverTooLargeError,
    ResourceAccessDeniedError,
    ResourceFileMissingError,
    ResourceNotFileError,
    ResourcePathNotAbsoluteError,
)
from app.db.session import covers_directory

MAX_COVER_BYTES = 5 * 1024 * 1024
COVER_MEDIA_TYPES: dict[str, str] = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
}


def detect_cover_format(content: bytes) -> tuple[str, str] | None:
    """按文件头魔数识别 PNG / JPEG / WebP，不信任文件扩展名。"""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", COVER_MEDIA_TYPES["png"]
    if content.startswith(b"\xff\xd8\xff"):
        return "jpg", COVER_MEDIA_TYPES["jpg"]
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp", COVER_MEDIA_TYPES["webp"]
    return None


@dataclass(frozen=True)
class StoredCover:
    """读取出的封面二进制内容与元信息。"""

    path: Path
    content: bytes
    media_type: str
    sha256: str


class LocalCoverStore:
    """将条目封面托管在软件数据目录（默认 ``data/covers/<sha256>.<ext>``）。"""

    def __init__(self, root: Path | Callable[[], Path] | None = None) -> None:
        self._root = root

    @property
    def root_dir(self) -> Path:
        if self._root is None:
            return covers_directory()
        resolved = self._root() if callable(self._root) else self._root
        return Path(resolved).resolve()

    def store_bytes(self, content: bytes) -> Path:
        """校验图片字节并写入托管目录，返回托管后的绝对路径。"""
        if not content:
            raise EntryCoverInvalidError("封面图片内容不能为空")
        if len(content) > MAX_COVER_BYTES:
            raise EntryCoverTooLargeError(
                f"封面图片不能超过 {MAX_COVER_BYTES // (1024 * 1024)} MiB",
                details={"max_bytes": MAX_COVER_BYTES},
            )

        detected = detect_cover_format(content)
        if detected is None:
            raise EntryCoverInvalidError(
                "仅支持 PNG、JPEG 或 WebP 格式的封面图片",
                details={"allowed_formats": ["png", "jpg", "webp"]},
            )

        extension, _ = detected
        digest = sha256(content).hexdigest()
        target_dir = self.root_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = (target_dir / f"{digest}.{extension}").resolve()

        if target_path.is_file():
            return target_path

        temp_path = target_dir / f".{digest}.{uuid4().hex}.tmp"
        try:
            temp_path.write_bytes(content)
            os.replace(temp_path, target_path)
        except OSError as exc:
            temp_path.unlink(missing_ok=True)
            raise ResourceAccessDeniedError("无法保存托管封面文件") from exc

        return target_path

    def store_from_path(self, raw_path: str) -> Path:
        """校验本地图片绝对路径并将其内容复制到托管目录。"""
        path = Path(raw_path)
        if not path.is_absolute():
            raise ResourcePathNotAbsoluteError("封面路径必须是绝对路径")

        try:
            resolved = path.resolve(strict=False)
            resolved.stat()
        except FileNotFoundError as exc:
            raise ResourceFileMissingError("封面文件不存在") from exc
        except PermissionError as exc:
            raise ResourceAccessDeniedError("无法访问封面文件") from exc
        except OSError as exc:
            raise ResourceAccessDeniedError("无法读取封面文件信息") from exc

        if not resolved.is_file():
            raise ResourceNotFileError("封面路径不是普通文件")

        try:
            with resolved.open("rb") as stream:
                content = stream.read(MAX_COVER_BYTES + 1)
        except PermissionError as exc:
            raise ResourceAccessDeniedError("无法读取封面文件") from exc
        except OSError as exc:
            raise ResourceAccessDeniedError("无法读取封面文件内容") from exc

        return self.store_bytes(content)

    def read(self, cover_path: str) -> StoredCover:
        """读取封面文件内容及媒体类型。"""
        path = Path(cover_path)
        try:
            resolved = path.resolve(strict=False)
            if not resolved.is_file():
                raise EntryCoverNotFoundError("封面文件不存在")
            with resolved.open("rb") as stream:
                content = stream.read(MAX_COVER_BYTES + 1)
        except EntryCoverNotFoundError:
            raise
        except FileNotFoundError as exc:
            raise EntryCoverNotFoundError("封面文件不存在") from exc
        except OSError as exc:
            raise ResourceAccessDeniedError("无法读取封面文件") from exc

        if not content or len(content) > MAX_COVER_BYTES:
            raise EntryCoverNotFoundError("封面文件已损坏或无效")

        detected = detect_cover_format(content)
        if detected is None:
            raise EntryCoverNotFoundError("封面文件格式不受支持")

        _, media_type = detected
        return StoredCover(
            path=resolved,
            content=content,
            media_type=media_type,
            sha256=sha256(content).hexdigest(),
        )

    def is_managed(self, cover_path: str | Path) -> bool:
        """判断给定路径是否位于软件托管封面目录内。"""
        try:
            resolved = Path(cover_path).resolve(strict=False)
            return resolved.is_relative_to(self.root_dir)
        except (OSError, ValueError):
            return False

    def delete_if_managed(self, cover_path: str | Path) -> bool:
        """仅删除位于托管目录内的封面文件，绝不触碰外部用户路径。"""
        if not self.is_managed(cover_path):
            return False
        try:
            resolved = Path(cover_path).resolve(strict=False)
            if resolved.is_file():
                resolved.unlink(missing_ok=True)
                return True
        except OSError:
            return False
        return False
