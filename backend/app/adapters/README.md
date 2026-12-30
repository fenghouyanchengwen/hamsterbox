# 适配器与扩展机制

| 项目 | 内容 |
| --- | --- |
| **负责人** | 成员七（扩展与适配） |
| **最后更新** | 2026-12-25 |
| **相关文档** | [外部插件开发指南](../../../external_plugins/README.md)、[插件调试手册](adapter-plugin-debugging.md) |

本目录把文件类型识别、元数据读取和系统打开能力封装为统一接口，供应用服务调用。它分为三层：

1. **内置适配器**：随主程序提供，直接注册到注册表；
2. **外部插件**：独立文件夹加 `manifest.json`，在运行时通过 `build_registry()` 检查并注册；
3. **系统能力**：桌面桥使用的文件对话框、安全打开和回收站能力。

## 1. 文件适配器接口

接口定义位于 `interface.py`，是仅供类型检查使用的 `Protocol`：

```python
class FileAdapter(Protocol):
    extensions: tuple[str, ...]

    def detect_type(self, path: Path) -> EntryType: ...
    def read_metadata(self, path: Path) -> dict[str, object]: ...
    def supports_preview(self) -> bool: ...
```

`EntryType` 定义在 `enums.py`，可选值为：

```text
book / image / video / audio / game / model / other
```

插件不需要继承基类，只要提供 `extensions`、`detect_type`、`read_metadata`、`supports_preview` 四个成员。加载器的入口检查与 `plugin_doctor` 体检共用这一约定。

## 2. 类型注册表

`registry.py` 中的 `TypeRegistry` 维护“归一化后缀 → 适配器实例”的字典，以及可选的全局兜底适配器。

| 方法 | 作用 |
| --- | --- |
| `register(adapter, is_default=False)` | 原子注册适配器；后缀冲突或声明非法时抛出 `ValueError` |
| `for_extension(extension)` | 按后缀查找适配器；未命中时返回全局兜底或 `None` |
| `detect(path)` | 按 `Path.suffix` 查找并调用适配器的 `detect_type(path)` |
| `adapters()` | 返回所有已注册适配器的只读快照 |
| `supported_extensions()` | 返回归一化后的已占用后缀 |
| `conflicts(adapter)` | 只读预检外部插件的后缀是否与当前注册表冲突，不修改状态 |

注册规则：

- 后缀统一转为小写并去掉前导点，`.MP4`、`mp4` 和 `.mp4` 等价；
- 不同适配器声明同一后缀时冲突，后注册者失败；
- 不同实例即使是同一个类，只要后缀不重叠也允许同时注册；
- 一个插件声明多个后缀时，只要其中一个冲突，整个注册失败，不会只写一半；
- 全局兜底只能注册一个，未知后缀最终识别为 `other`。

## 3. 内置适配器

`bootstrap.build_builtin_registry()` 装配以下内置能力：

| 适配器 | 认领后缀 | 返回类型与行为 |
| --- | --- | --- |
| `ImageAdapter` | `.png`、`.jpg`、`.jpeg`、`.webp` | `image`；使用 Pillow 读取基础图像信息 |
| `VideoAdapter` | `.mp4`、`.mkv`、`.avi` | `video`；使用 pymediainfo 读取容器/视频轨道信息并与失败/不完整状态区分 |
| `EbookAdapter` | `.epub`、`.pdf`、`.mobi` | `book`；尝试读取书名、作者等基础信息 |
| 游戏占位适配器 | `.exe`、`.lnk` | `game`；只提供基础文件信息 |
| 模型占位适配器 | `.glb`、`.gltf`、`.obj` | `model`；只提供基础文件信息 |
| 全局兜底 | 其余后缀及无后缀文件 | `other`；只返回基础文件大小 |

`.mp3`、`.flac` 等音频能力由外部实例插件 [`audio_support`](../../../external_plugins/audio_support/README.md) 提供，不属于内置适配器。不要把外部插件的认领后缀当成内置能力。

## 4. 外部插件机制

`plugin_loader.py` 负责检查与实例化，`bootstrap.py` 负责插件目录解析和最终注册：

- 插件根目录优先级：`HAMSTERBOX_PLUGINS_DIR` → `HAMSTERBOX_DB_PATH` 所在目录的 `plugins/` → 仓库 `data/plugins/`；
- `inspect_plugin()` 返回 `PluginInspection`，失败原因以稳定的 `Problem(code, detail)` 表示；一个插件失败不会中断其余插件扫描；
- `build_registry()` 先注册内置适配器，再对每个合法插件做只读冲突预检，冲突者整体跳过；
- 兼容旧入口 `load_external_plugins()` 仍在，但新代码和诊断应优先使用 `inspect_plugins()` / `build_registry()`；
- 插件与主程序运行在同一个 Python 进程中，是**受信任扩展而非安全沙箱**。

开发、安装、冲突规则和三个仓库实例的说明见 [外部插件开发指南](../../../external_plugins/README.md)。使用 `python -m app.adapters.plugin_doctor` 可以检查清单、协议、后缀冲突并用样本文件试跑解析，完整用法见 [插件调试手册](adapter-plugin-debugging.md)。

当前元数据解析结果尚未保存到数据库或显示在详情页；主程序目前使用注册表完成文件类型识别，`read_metadata` 主要在 `plugin_doctor --file` 与适配器测试中消费。

## 5. 系统能力与安全规则

系统能力由 PyWebView 的 JS 桥按 `resource_id` 触发，后端负责查库、确认和调用：

| 能力 | 入口 | 说明 |
| --- | --- | --- |
| 选择文件 | `pick_files()` | 原生文件对话框 |
| 选择文件夹 | `pick_folder()` | 原生目录对话框 |
| 选择分享包 | `pick_package()` | 仅选择 `.zip` 等分享包文件 |
| 选择保存位置 | `choose_save_path()` | 保存对话框 |
| 打开资源 | `open_resource(resource_id)` | 查库解析路径；危险后缀需原生确认 |
| 定位资源 | `reveal_resource(resource_id)` | 在系统文件管理器中定位 |
| 回收站 | `SystemRecycleBin.move(path)` | 由资源删除服务在完成确认后调用 |

通用安全规则：

- 桥接与公开接口不接收前端传入的任意路径，只接收 `resource_id`；
- 系统打开和定位统一经 `SystemDefaultOpener` 适配，不拼接 `shell=True` 命令；
- 可执行文件打开前必须经过原生确认；
- 文件适配器只能读取文件，不应修改、删除、移动用户原始文件，也不应执行外部程序。
