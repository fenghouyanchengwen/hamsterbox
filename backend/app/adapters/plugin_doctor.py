"""插件体检命令行工具。

    python -m app.adapters.plugin_doctor                      # 体检默认插件目录
    python -m app.adapters.plugin_doctor external_plugins     # 体检指定目录
    python -m app.adapters.plugin_doctor . --registry         # 与内置注册表做冲突预检
    python -m app.adapters.plugin_doctor . --file demo.mp3    # 试跑 read_metadata
    python -m app.adapters.plugin_doctor . --json             # 机器可读
    python -m app.adapters.plugin_doctor . --init my_fmt      # 生成插件骨架

只读：除 ``--init`` 外不写文件、不改注册表。
退出码：0 通过；1 有失败/冲突；2 参数或目录有问题。
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from .bootstrap import build_builtin_registry, plugin_dir
from .plugin_loader import inspect_plugins

MANIFEST_VERSION = "1.0.0"

# 试跑单个插件的 read_metadata
def _sample(adapter, file_path: Path) -> dict:
    started = time.perf_counter()
    try:
        metadata, error = adapter.read_metadata(file_path), None
    except Exception as exc:  # noqa: BLE001 - 插件抛错只报告，工具本身不能崩
        metadata, error = None, f"{type(exc).__name__}: {exc}"
    return {
        "file": str(file_path),
        "metadata": metadata,
        "parse_time_ms": round((time.perf_counter() - started) * 1000, 2),
        "error": error,
    }

# 从目录名生成适配器类名
def _class_name(folder_name: str) -> str:
    """audio_support → AudioSupportAdapter。"""
    words = [word for word in re.split(r"[^0-9A-Za-z]+", folder_name) if word]
    stem = "".join(word[:1].upper() + word[1:] for word in words) or "My"
    if not stem[0].isalpha():
        stem = "My" + stem
    return f"{stem}Adapter"

'''
生成三个文件：
manifest.json：包含 name、version、description、author、entry_point、adapter_class。
<folder_name>_adapter.py：实现 extensions、detect_type、read_metadata、supports_preview 四个成员的模板类。
README.md：说明认领后缀、自检命令、安装方式
'''
def scaffold_plugin(directory: Path, folder_name: str) -> list[Path]:
    """生成一个能直接加载的插件骨架。"""
    folder = directory / folder_name
    if folder.exists():
        raise FileExistsError(f"{folder} 已存在")

    class_name = _class_name(folder_name)
    entry_file = f"{folder_name}_adapter.py"
    folder.mkdir(parents=True) # 允许目标父目录不存在时一起创建

    manifest = {
        "name": folder_name.replace("_", " ").title(),
        "version": MANIFEST_VERSION,
        "description": "在这里写明插件支持什么格式、能读出哪些字段",
        "author": "YourName",
        "entry_point": entry_file,
        "adapter_class": class_name,
    }
    manifest_path = folder / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")

    adapter_path = folder / entry_file
    adapter_path.write_text(
        f'''"""插件入口：实现 FileAdapter 的四个成员即可。"""

from pathlib import Path

from app.adapters.enums import EntryType


class {class_name}:
    # 必须小写带点号；不要抢内置已占用的后缀（可用 --registry 预检）
    extensions = (".example",)

    def detect_type(self, path: Path) -> EntryType:
        return EntryType.OTHER

    def read_metadata(self, path: Path) -> dict[str, object]:
        meta: dict[str, object] = {{"file_size": path.stat().st_size if path.exists() else 0}}
        try:
            # TODO: 解析逻辑，只用标准库或已安装的依赖
            pass
        except Exception:
            # 插件解析失败绝不能抛给主程序
            meta["parse_status"] = "failed"
        return meta

    def supports_preview(self) -> bool:
        return False
''',
        encoding="utf-8",
    )

    readme_path = folder / "README.md"
    readme_path.write_text(
        f"# {manifest['name']}\n\n"
        f"- 认领后缀：`.example`（改成真实后缀）\n"
        f"- 自检：`python -m app.adapters.plugin_doctor {directory} --registry`\n"
        f"- 安装：把本文件夹拷到 `data/plugins/`\n",
        encoding="utf-8",
    )
    return [manifest_path, adapter_path, readme_path]


def inspect_all(target_dir: Path, registry=None, file_path: Path | None = None) -> list[dict]:
    """体检目录，返回可直接 json 序列化的结果列表。"""
    results: list[dict] = []

    for inspection in inspect_plugins(target_dir):
        row = {
            "folder": inspection.folder.name,
            "name": (inspection.manifest or {}).get("name"),
            "ok": inspection.ok,
            "problems": [{"code": p.code, "detail": p.detail} for p in inspection.problems],
        }

        # 冲突检测：冲突时把 row["ok"] 设为 False，并追加 CONFLICT problem
        if registry is not None and inspection.adapter is not None:
            conflicts = registry.conflicts(inspection.adapter)
            if conflicts:
                row["ok"] = False
                for extension, owner in conflicts:
                    row["problems"].append({"code": "CONFLICT", "detail": f".{extension} 已被 {owner} 占用"})

        # 只有认领了该后缀的插件才去解析，避免每个插件都试一遍造成的噪声
        if file_path is not None and inspection.adapter is not None:
            claimed = {ext.lower() for ext in inspection.adapter.extensions}
            if file_path.suffix.lower() in claimed:
                row["sample"] = _sample(inspection.adapter, file_path)

        results.append(row)

    return results


# 人类可读输出
def _print_human(results: list[dict]) -> None:
    for row in results:
        print(f"[{'OK' if row['ok'] else 'ERROR'}] {row['folder']}")
        for problem in row["problems"]:
            print(f"   - {problem['code']}: {problem['detail']}")
        sample = row.get("sample")
        if sample:
            if sample["error"]:
                print(f"   -> 解析失败: {sample['error']}")
            else:
                payload = json.dumps(sample["metadata"], ensure_ascii=False, sort_keys=True)
                print(f"   -> Parsed in {sample['parse_time_ms']}ms  {payload}")


# 命令行入口
def main(argv: list[str] | None = None, registry_factory=None) -> int:
    # registry_factory 可注入：测试时可以传一个假注册表工厂，避免依赖真实内置适配器和解析依赖

    parser = argparse.ArgumentParser(prog="python -m app.adapters.plugin_doctor", description="仓鼠盒插件诊断工具")
    parser.add_argument("directory", nargs="?", default=None, help="插件目录，缺省为 data/plugins")
    parser.add_argument("--registry", action="store_true", help="与内置注册表校验冲突")
    parser.add_argument("--file", type=str, help="测试解析文件")
    parser.add_argument("--json", action="store_true", help="机器可读输出")
    parser.add_argument("--init", metavar="NAME", help="在目标目录生成插件骨架")
    args = parser.parse_args(argv)

    target_dir = Path(args.directory).expanduser().resolve() if args.directory else plugin_dir()
    # 显式目录做 expanduser().resolve()，支持 ~，返回绝对路径。
    # 缺省用 plugin_dir()

    if args.init:
        try:
            created = scaffold_plugin(target_dir, args.init)
            # 先处理 --init，在目录存在性检查之前，所以可以在不存在的父目录下生成骨架
        except FileExistsError as exc:
            print(f"[错误] {exc}", file=sys.stderr)
            return 2
        for path in created:
            print(f"已生成 {path}")
        print(f"下一步：python -m app.adapters.plugin_doctor {target_dir} --registry")
        return 0

    if not target_dir.is_dir():
        print(f"[错误] 插件目录不存在: {target_dir}", file=sys.stderr)
        return 2

    file_path = None
    if args.file:
        file_path = Path(args.file).expanduser().resolve()
        if not file_path.is_file():
            print(f"[错误] 示例文件不存在: {file_path}", file=sys.stderr)
            return 2

    # 用 registry_factory or build_builtin_registry 支持测试注入
    registry = None
    if args.registry:
        try:
            registry = (registry_factory or build_builtin_registry)()
        except Exception as exc:  # noqa: BLE001 - 缺解析依赖时给出明确原因
            print(f"[错误] 无法装配内置注册表: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    # 执行与输出
    results = inspect_all(target_dir, registry=registry, file_path=file_path)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        _print_human(results)

    failed = [row for row in results if not row["ok"]]
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover - 命令行入口
    raise SystemExit(main())
