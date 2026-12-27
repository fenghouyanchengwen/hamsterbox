"""PyWebView bridge for native dialogs and registered resources."""

from collections.abc import Callable
from contextlib import AbstractContextManager
import base64
import binascii
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import webview

from app.application.errors import (
    ResourceAccessDeniedError,
    ResourceFileMissingError,
    ResourceNotFileError,
    ResourceNotFoundError,
    ResourceOpenFailedError,
    ResourcePathNotAbsoluteError,
)
from app.application.resource_service import ResourceService


EXECUTABLE_EXTENSIONS = {".exe", ".bat", ".cmd", ".lnk"}
RESOURCE_ERRORS = {
    ResourceNotFoundError: ("RESOURCE_NOT_FOUND", "资源不存在"),
    ResourceFileMissingError: ("RESOURCE_FILE_MISSING", "资源文件不存在"),
    ResourceAccessDeniedError: ("RESOURCE_ACCESS_DENIED", "无法访问资源文件"),
    ResourceNotFileError: ("RESOURCE_NOT_FILE", "资源不是普通文件"),
    ResourcePathNotAbsoluteError: ("RESOURCE_PATH_NOT_ABSOLUTE", "资源路径无效"),
    ResourceOpenFailedError: ("RESOURCE_OPEN_FAILED", "无法使用系统默认程序打开资源"),
}
RESOURCE_FAILURES = tuple(RESOURCE_ERRORS)


def _failure(error: str, message: str) -> dict:
    return {"ok": False, "error": error, "message": message}


MAX_SAVE_BYTES = 64 * 1024 * 1024


def _normalize_paths(result: object) -> list[str]:
    """把 create_file_dialog 的返回值统一成路径列表。

    pywebview 在不同平台/版本上返回值形状不一致：多选是元组，单选有时是
    单个字符串。直接 list(result) 会把 "D:\\a.mp4" 拆成 ['D', ':', ...]。
    """
    if result is None:
        return []
    if isinstance(result, str):
        return [result] if result else []
    try:
        return [str(item) for item in result]  # type: ignore[union-attr]
    except TypeError:
        return []


def _first_path(result: object) -> str | None:
    paths = _normalize_paths(result)
    return paths[0] if paths else None


class NativeBridge:
    def __init__(self, resource_service: Callable[[], AbstractContextManager[ResourceService]]):
        self._window = None
        self._resource_service = resource_service

    def _bind_window(self, window: webview.Window) -> None:
        self._window = window

    def pick_files(self) -> list[str]:
        if self._window is None:
            return []
        return _normalize_paths(
            self._window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
        )

    def pick_folder(self) -> str | None:
        if self._window is None:
            return None
        return _first_path(self._window.create_file_dialog(webview.FOLDER_DIALOG))

    def pick_package(self) -> str | None:
        if self._window is None:
            return None
        return _first_path(
            self._window.create_file_dialog(
                webview.OPEN_DIALOG, file_types=("仓鼠盒分享包 (*.hbox)",)
            )
        )

    def choose_save_path(self, save_filename: str = "", file_type: str = "") -> str | None:
        """另存为对话框；可给默认文件名与过滤器。取消返回 None。"""
        if self._window is None:
            return None
        kwargs: dict[str, object] = {}
        if isinstance(save_filename, str) and save_filename.strip():
            kwargs["save_filename"] = save_filename.strip()
        if isinstance(file_type, str) and file_type.strip():
            kwargs["file_types"] = (file_type.strip(),)
        return _first_path(self._window.create_file_dialog(webview.SAVE_DIALOG, **kwargs))

    def save_bytes(self, path: str, content_base64: str) -> dict:
        """把 base64 编码的字节写入用户选定的路径（桌面端导出分享包用）。

        先写同目录临时文件再原子替换，避免写一半留下损坏文件。
        """
        if not isinstance(path, str) or not path.strip():
            return _failure("SAVE_PATH_INVALID", "保存路径无效")
        target = Path(path)
        if not target.is_absolute():
            return _failure("SAVE_PATH_INVALID", "保存路径必须是绝对路径")
        if not isinstance(content_base64, str):
            return _failure("SAVE_CONTENT_INVALID", "内容格式无效")
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError):
            return _failure("SAVE_CONTENT_INVALID", "内容格式无效")
        if len(data) > MAX_SAVE_BYTES:
            return _failure("SAVE_CONTENT_TOO_LARGE", "文件过大，无法保存")
        if not target.parent.is_dir():
            return _failure("SAVE_PATH_INVALID", "目标目录不存在")
        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            with open(temporary, "xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            return _failure("SAVE_FAILED", "写入文件失败")
        return {"ok": True, "path": str(target)}

    def _confirm_open(self, path: Path) -> bool:
        if path.suffix.lower() not in EXECUTABLE_EXTENSIONS:
            return True
        if self._window is None:
            return False
        return self._window.create_confirmation_dialog(
            "确认运行文件", f"确定要打开「{path.name}」吗？它可能运行程序或脚本。"
        ) is True

    def open_resource(self, resource_id: int) -> dict:
        """Open a registered resource after native confirmation when required."""
        if type(resource_id) is not int or not 0 < resource_id < 2**63:
            return _failure("RESOURCE_ID_INVALID", "资源 ID 无效")
        try:
            with self._resource_service() as service:
                service.open_resource(resource_id, confirm_open=self._confirm_open)
        except RESOURCE_FAILURES as exc:
            return _failure(*RESOURCE_ERRORS[type(exc)])
        except (OSError, RuntimeError):
            return _failure(*RESOURCE_ERRORS[ResourceOpenFailedError])
        return {"ok": True}

    def reveal_resource(self, resource_id: int) -> dict:
        if type(resource_id) is not int or not 0 < resource_id < 2**63:
            return _failure("RESOURCE_ID_INVALID", "资源 ID 无效")
        try:
            with self._resource_service() as service:
                path = service.resolve_path(resource_id)
            if sys.platform == "win32":
                subprocess.run(["explorer", "/select,", str(path)], check=False)
            elif sys.platform == "darwin":
                subprocess.run(["open", "-R", str(path)], check=True)
            else:
                subprocess.run(["xdg-open", str(path.parent)], check=True)
        except RESOURCE_FAILURES as exc:
            return _failure(*RESOURCE_ERRORS[type(exc)])
        except (OSError, subprocess.SubprocessError):
            return _failure("RESOURCE_REVEAL_FAILED", "无法定位资源文件")
        return {"ok": True}
