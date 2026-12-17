"""外部插件加载与体检。

约定：插件是 ``plugins/<名称>/`` 下的文件夹，必须带 ``manifest.json``，
清单指向入口文件与适配器类。任何一步失败只影响这一个插件，
失败原因以 ``Problem(code, detail)`` 返回，不再只 print 一句话。
"""

import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .interface import FileAdapter

REQUIRED_FIELDS = ("name", "entry_point", "adapter_class")
ADAPTER_MEMBERS = ("extensions", "detect_type", "read_metadata", "supports_preview")
_IGNORED_DIRS = {"__pycache__", ".git", ".idea"}


@dataclass(frozen=True) # 不可变值对象，适合做错误记录
class Problem:
    code: str # 机器可读错误码（如 "MISSING_MANIFEST"），调用方可以按码分支处理
    detail: str # 人类可读说明，可能包含异常类型和消息


@dataclass(frozen=True)
class PluginInspection:
    folder: Path
    manifest: dict | None
    adapter: FileAdapter | None
    problems: tuple[Problem, ...]

    @property
    def ok(self) -> bool:
        return self.adapter is not None and not self.problems


def inspect_plugin(folder: Path) -> PluginInspection:
    """只检查 + 实例化，不注册、不改全局状态。"""
    # 1.manifest 存在
    manifest_path = folder / "manifest.json"
    if not manifest_path.exists():# manifest 和 adapter 都是 None
        return PluginInspection(folder, None, None, (Problem("MISSING_MANIFEST", "找不到 manifest.json"),))

    # 2.manifest 可读且是 dict
    try:
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json 顶层必须是对象")
    except Exception as exc:  # noqa: BLE001 - 清单坏了只影响这一个插件
        return PluginInspection(folder, None, None, (Problem("MANIFEST_UNREADABLE", str(exc)),))

    # 3.必需字段齐全
    missing = [field for field in REQUIRED_FIELDS if not str(manifest.get(field) or "").strip()]
    # str(manifest.get(field) or "").strip()：统一处理 None、非字符串、空白字符串
    # 一次报告所有缺失字段，而不是遇到第一个就返回
    if missing:
        return PluginInspection(
            folder, manifest, None,
            (Problem("MANIFEST_FIELD_MISSING", "缺少字段: " + ", ".join(missing)),),
        )

    # 4.确定入口文件存在
    entry_file = folder / str(manifest["entry_point"])
    # 用 is_file() 而非 exists()，确保是普通文件而不是目录
    if not entry_file.is_file():
        return PluginInspection(
            folder, manifest, None,
            (Problem("ENTRY_POINT_MISSING", f"找不到入口文件 {entry_file.name}"),),
        )

    # 5.动态加载模块
    module = None
    try:
        module_name = f"plugin_{folder.name}_{entry_file.stem}"
        spec = importlib.util.spec_from_file_location(module_name, entry_file)# 按文件路径加载，不依赖包结构
        if spec is None or spec.loader is None:
            return PluginInspection(
                folder, manifest, None,
                (Problem("INSTANTIATE_FAILED", "无法为入口文件创建模块规范"),),
            )
        module = importlib.util.module_from_spec(spec)
        # 插件目录临时进 sys.path，允许插件内部互相 import
        sys.path.insert(0, str(folder))
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001 - 插件代码任何异常都不能往外抛
        return PluginInspection(
            folder, manifest, None,
            (Problem("INSTANTIATE_FAILED", f"{type(exc).__name__}: {exc}"),),
        )
    finally:
        if str(folder) in sys.path:
            sys.path.remove(str(folder))
    # 移除 sys.path，即使 exec_module 抛异常也能恢复。if str(folder) in sys.path 防止重复插入时误删

    # 6.查找类
    class_name = str(manifest["adapter_class"])
    try:
        adapter_class = getattr(module, class_name)
    except AttributeError:
        return PluginInspection(
            folder, manifest, None,
            (Problem("CLASS_NOT_FOUND", f"入口文件里找不到类 {class_name}"),),
        )

    # 7.实例化
    try:
        adapter = adapter_class()
    except Exception as exc:  # noqa: BLE001
        return PluginInspection(
            folder, manifest, None,
            (Problem("INSTANTIATE_FAILED", f"{type(exc).__name__}: {exc}"),),
        )

    # 8.协议成员检查
    missing_members = [member for member in ADAPTER_MEMBERS if not hasattr(adapter, member)]
    if missing_members:
        return PluginInspection(
            folder, manifest, None,
            (Problem("PROTOCOL_INVALID", "缺少接口成员: " + ", ".join(missing_members)),),
        )

    # 9.extensions 非空
    # 防止插件注册了但永远不匹配任何文
    if not getattr(adapter, "extensions", None):
        return PluginInspection(
            folder, manifest, None,
            (Problem("PROTOCOL_INVALID", "extensions 为空，不会认领任何文件"),),
        )

    return PluginInspection(folder, manifest, adapter, ())


def inspect_plugins(directory: Path) -> list[PluginInspection]:
    """扫描目录下的插件文件夹；目录不存在或不是目录时返回空列表。"""
    if not directory.is_dir():
        return []

    results: list[PluginInspection] = []
    # 跳过规则：
    # 非目录（文件）跳过；
    # 隐藏目录（. 开头）跳过
    for folder in sorted(directory.iterdir(), key=lambda item: item.name.lower()):
        if not folder.is_dir() or folder.name.startswith(".") or folder.name in _IGNORED_DIRS:
            continue
        results.append(inspect_plugin(folder))
    return results


def load_external_plugins(plugins_dir: Path) -> list[FileAdapter]:
    """兼容旧接口：扫描插件目录并返回可用适配器。"""
    # 内部用 inspect_plugins 实现，只返回成功的 adapter 列表
    adapters: list[FileAdapter] = []
    for inspection in inspect_plugins(plugins_dir):
        if inspection.ok:
            adapters.append(inspection.adapter)
            print(f"[Plugin] 成功加载插件: {inspection.folder.name}")
        elif inspection.manifest is not None:
            reason = "; ".join(f"{problem.code}({problem.detail})" for problem in inspection.problems)
            print(f"[Plugin Warning] 插件 {inspection.folder.name} 加载失败: {reason}")
    return adapters
