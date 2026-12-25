# 仓鼠盒外部插件开发指南

| 项目 | 内容 |
| --- | --- |
| **适用版本** | 仓鼠盒 `0.3.x`，本文对应 `main` 中当前的插件加载器 |
| **负责人** | 成员七（扩展与适配） |
| **最后更新** | 2026-12-25 |
| **实例插件** | `archive_support`、`audio_support`、`steam_importer` |

外部插件可以让仓鼠盒在不修改主程序代码的情况下，识别新的文件后缀，并为这些文件返回元数据。主程序加载的是实现了 `FileAdapter` 协议的普通 Python 类，但**插件不是隔离沙箱**：它与主程序运行在同一个 Python 进程中，拥有读取本机文件的权限。请只安装你信任的插件代码。

配套文档：

- 插件体检命令、错误码、JSON 输出与故障排查：[插件调试手册](../backend/app/adapters/adapter-plugin-debugging.md)
- 内置适配器接口与文件类型：[适配器说明](../backend/app/adapters/README.md)

## 1. 插件能做什么、不能做什么

一个外部插件可以：

- 声明自己要认领的扩展名，例如 `.mp3`、`.zip`；
- 把文件识别为仓鼠盒已有的条目类型，或返回 `other`；
- 通过 `read_metadata(path)` 返回描述该文件的字典，例如大小、内部文件数、时长或标题；
- 在 `plugin_doctor --file` 中试解析样本文件，便于独立调试。

当前版本的外部插件**不能**：

- 新增 `EntryType`，只能使用已有的七种类型；
- 覆盖内置适配器或先注册插件已经占用的后缀；
- 依赖主程序未安装的第三方库；
- 自动把元数据写入数据库。当前主程序只使用插件的类型识别结果，解析出的字典尚未落库，也未接入详情页；
- 热加载。安装、卸载或修改插件后，需要重新启动后端或桌面程序；
- 被当作 MCP 工具暴露给 AI 助手。MCP 接口与插件体系相互独立。

## 2. 插件放在哪里

仓库中的 `external_plugins/` 是**实例与开发源目录**，不会自动生效。运行时的插件目录按以下优先级解析，只使用第一个命中的位置：

| 优先级 | 来源 | 说明 |
| --- | --- | --- |
| 1 | 环境变量 `HAMSTERBOX_PLUGINS_DIR` | 显式指定插件根目录；适合开发或测试 |
| 2 | `HAMSTERBOX_DB_PATH` 所在目录下的 `plugins/` | 数据库路径为 `D:\data\library.db` 时，目录为 `D:\data\plugins` |
| 3 | 仓库根目录下的 `data/plugins/` | 未设置上述环境变量时的默认位置 |

例如，把压缩包实例安装到默认目录：

```powershell
copy -Recurse external_plugins\archive_support data\plugins\
```

插件根目录下一级子文件夹才是插件；根目录里的普通文件、以 `.` 开头的隐藏目录、`__pycache__`、`.git`、`.idea` 会被忽略。

## 3. 快速开始

以下命令均在 `backend` 目录执行。若虚拟环境在仓库根目录，`python` 可替换为 `..\.venv\Scripts\python.exe`；若已激活虚拟环境，直接使用 `python` 即可。

```powershell
cd C:\path\to\hamsterbox\backend

# 生成一个可加载的插件骨架：external_plugins\my_format\
python -m app.adapters.plugin_doctor ..\external_plugins --init my_format
```

`--init` 会生成三个文件：

```text
external_plugins/my_format/
├── manifest.json
├── my_format_adapter.py
└── README.md
```

生成的适配器只是最小模板：只认得占位的 `.example` 后缀并返回 `other`，`read_metadata` 只返回文件大小。接下来需要按第 5 节实现自己的逻辑。`--init` 不会覆盖已有目录，对同名目录重复执行会返回退出码 `2`。

## 4. manifest.json 配置清单

`manifest.json` 必须位于插件文件夹根目录，编码为 UTF-8，顶层必须是 JSON 对象。示例：

```json
{
    "name": "My Format Support",
    "version": "1.0.0",
    "description": "识别 .myfmt 文件并读取基础信息",
    "author": "YourName",
    "entry_point": "my_format_adapter.py",
    "adapter_class": "MyFormatAdapter"
}
```

| 字段 | 是否必填 | 说明 |
| --- | --- | --- |
| `name` | **必填** | 插件显示名称，`plugin_doctor --json` 中会返回该值 |
| `entry_point` | **必填** | 入口 Python 文件名，相对插件文件夹解析，必须指向实际存在的文件 |
| `adapter_class` | **必填** | 入口文件中的适配器类名，大小写必须完全一致 |
| `version` | 推荐 | 当前仅作文档说明，不做版本比较；建议使用 `1.0.0` 这样的格式 |
| `description` | 推荐 | 插件能力简介 |
| `author` | 推荐 | 作者或团队名称 |

当前加载器只校验 `name`、`entry_point`、`adapter_class` 这三个字段非空；`version`、`description`、`author` 缺失不影响加载。不要在清单里放密钥、个人路径或真实用户数据。

## 5. 实现适配器

### 5.1 四个接口成员

插件类不需要继承基类，但必须实现 `backend/app/adapters/interface.py` 中 `FileAdapter` 协议规定的四个成员：

```python
from pathlib import Path

from app.adapters.enums import EntryType


class MyFormatAdapter:
    extensions = (".myfmt",)

    def detect_type(self, path: Path) -> EntryType:
        return EntryType.OTHER

    def read_metadata(self, path: Path) -> dict[str, object]:
        return {"file_size": path.stat().st_size if path.exists() else 0}

    def supports_preview(self) -> bool:
        return False
```

| 成员 | 要求 |
| --- | --- |
| `extensions` | 非空字符串序列，建议写成小写且带点的元组，例如 `(".mp3", ".flac")`。加载器会把后缀统一为“小写、不带点”后建立索引 |
| `detect_type(path)` | 返回 `app.adapters.enums.EntryType` 中的值：`book`、`image`、`video`、`audio`、`game`、`model`、`other` |
| `read_metadata(path)` | 返回 `dict`；无论文件是否损坏、是否缺少依赖，都不要向调用方抛异常 |
| `supports_preview()` | 返回布尔值。当前主程序尚未消费此接口渲染内嵌预览，建议先返回 `False`，不要假定返回值已经会在界面生效 |

`detect_type` 是运行时的关键路径：关联资源时，仓鼠盒会按文件后缀查注册表并调用它。`read_metadata` 目前在插件体检工具 `plugin_doctor --file` 中用于试解析；它的返回值尚未保存到数据库。

### 5.2 元数据返回约定

建议始终返回一个普通字典，并包含以下字段：

| 字段 | 约定 |
| --- | --- |
| `file_size` | 文件字节数；文件不存在或不可访问时返回 `0` |
| `parse_status` | `success`：关键字段读取成功；`partial`：只得到部分信息或时长来自估算；`failed`：解析失败 |
| `parse_note` | 可选的简短说明，例如为什么是 `partial` |
| 业务字段 | 由插件自定义，例如 `title`、`artist`、`duration_ms`、`file_count` 等 |

示例：解析失败时仍应返回字典，而不是抛异常。

```python
def read_metadata(self, path: Path) -> dict[str, object]:
    meta: dict[str, object] = {"file_size": 0, "parse_status": "failed"}
    try:
        meta["file_size"] = path.stat().st_size
        # 在这里读取并解析文件，把结果写入 meta
        # ...
        meta["parse_status"] = "success"
    except Exception as exc:
        meta["parse_status"] = "failed"
        meta["parse_error"] = str(exc)
    return meta
```

不要依赖 `supports_preview` 或 `read_metadata` 自动改变数据库内容；当前版本没有这种副作用。

## 6. 安全与行为红线

外部插件运行在**主程序同一进程**中。加载器的异常隔离只保证“一个插件的校验、导入或实例化失败不会拖垮整个扫描过程”，它不是权限沙箱，也不会禁止插件执行任意 Python 代码。

编写和安装插件时应遵守：

1. **只读用户文件**：只能打开、读取文件；不得写入、移动、重命名、删除用户的原始文件。
2. **不调用外部程序**：不要用 `os.system`、`subprocess` 等启动系统程序。
3. **解析失败必须收口**：`read_metadata` 的解析逻辑用 `try/except Exception` 包裹，返回失败状态和兜底数据；绝不能让损坏文件导致主程序崩溃。
4. **不依赖未声明的第三方库**：优先标准库；确需第三方库时，先在开发环境安装并记录版本。当前项目没有插件依赖自动安装机制。
5. **不访问网络、不读取与解析无关的文件**：只处理传入的 `path`。
6. **只安装可信代码**：不要直接把来源不明的插件放进 `plugins` 目录。

## 7. 后缀冲突规则

- 判断是否冲突只看**扩展名**，与适配器类名无关。
- 内置适配器先注册，外部插件不能覆盖内置能力。
- 多个插件声明同一后缀时，按插件文件夹名称的字典序（忽略大小写）加载，先注册者生效；后面的整个插件会被跳过。
- 大小写和前导点会归一化：`.MP4`、`mp4`、`.mp4` 指向同一个索引。
- 一个插件只要有一个后缀冲突，整个插件都会被拒绝，不会只注册其中不冲突的部分。

当前内置适配器已占用的后缀：

| 内置适配器 | 已占用后缀 |
| --- | --- |
| 图片 | `.png`、`.jpg`、`.jpeg`、`.webp` |
| 视频 | `.mp4`、`.mkv`、`.avi` |
| 电子书 | `.epub`、`.pdf`、`.mobi` |
| 游戏占位 | `.exe`、`.lnk` |
| 3D 模型占位 | `.glb`、`.gltf`、`.obj` |

其余后缀未被具体适配器认领时走全局兜底并识别为 `other`。外部插件可以认领其中尚未被占用的后缀。

## 8. 安装、加载与日志

1. 把整个插件文件夹复制到第 2 节所述的运行时插件目录，例如 `data/plugins/audio_support/`。
2. 重新启动后端或桌面程序。
3. 查看后端控制台日志。成功时输出的是**插件文件夹名**，例如：

```text
[Plugin] 成功加载插件: audio_support
```

常见失败输出：

```text
[Plugin Skip] broken 校验失败: [('MISSING_MANIFEST', '找不到 manifest.json')]
[Plugin Skip] steal_mp4 后缀冲突: .mp4 已被 VideoAdapter 占用
[Plugin Error] 注册失败: ...
```

卸载插件时删除对应运行时文件夹并重启即可；不要删除仓库中的开发源目录，除非确实要移除实例。

## 9. 测试与调试

推荐先对开发目录运行体检，不必先复制到运行时目录：

```powershell
# 在 backend 目录下执行

# 1) 体检开发目录中的全部插件
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins

# 2) 同时与内置注册表做后缀冲突预检
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --registry

# 3) 用真实文件试跑认领该后缀的插件
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --file D:\media\sample.mp3

# 4) 机器可读输出，适合 CI 或脚本
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --json
```

退出码：`0` 全部通过；`1` 有插件校验失败或后缀冲突；`2` 参数、目录、示例文件有问题，或 `--init` 目标已存在。

`--registry` 只检查外部插件与**内置**后缀是否冲突，不会在 JSON 中逐个模拟插件之间的抢先注册；插件之间的冲突按运行时实际加载日志为准。完整参数、错误码、`--json` 字段说明和排查步骤见[插件调试手册](../backend/app/adapters/adapter-plugin-debugging.md)。

## 10. 仓库实例插件

以下三个插件随仓库发布，源码位于 `external_plugins/`，均通过 `plugin_doctor --registry` 体检。它们是可加载的示例，不随桌面安装包自动安装到用户数据目录。

| 插件 | 版本 | 认领后缀 | 条目类型 | 解析方式 | 用途 |
| --- | --- | --- | --- | --- | --- |
| [`archive_support`](archive_support/README.md) | `1.0.0` | `.zip`、`.rar`、`.7z`、`.tar`、`.gz`、`.bz2`、`.xz` | `other` | 标准库 `zipfile`、`tarfile` | 演示未知格式接入、损坏压缩包降级 |
| [`audio_support`](audio_support/README.md) | `1.0.0` | `.mp3`、`.flac` | `audio` | 标准库 `struct`、二进制解析 | 解析音频标题、歌手、专辑、时长等字段 |
| [`steam_importer`](steam_importer/README.md) | `1.0.0` | `.acf` | `game` | 标准库 `re`、文本读取 | 从 Steam 清单中提取游戏名称和安装大小 |

各插件的支持范围、返回字段、安装方式与已知限制见对应 README。

当前开发机上的基线验证结果：

```text
[OK] archive_support
[OK] audio_support
[OK] steam_importer
```

## 11. 常见问题

### 模块导入时报 `ModuleNotFoundError: No module named 'app'`

请在 `backend` 目录运行，或把仓库的 `backend` 目录加入 `PYTHONPATH`。

### `plugin_doctor` 输出 `[]` 且退出码为 0

目标目录存在但没有插件子目录，或所有子目录都以 `.` 开头。检查传入的目录和目录结构。

### 插件体检通过，但主程序没有加载

先确认复制的是运行时目录（默认 `data/plugins`），再检查是否有其他环境变量覆盖了目录；然后重新启动程序并查看日志中的 `[Plugin Skip]` 或 `[Plugin Error]`。

### 改了插件代码但行为没变化

当前没有热加载，请重启后端或桌面程序；也可能是旧模块缓存，先完整退出进程。

### `read_metadata` 的字段为什么在详情页看不到

当前版本尚未把外部插件元数据落库或接入详情页，能验证的是 `plugin_doctor --file` 的输出。元数据持久化属于后续需求。

### 插件错误会影响主程序吗

校验失败、导入异常、实例化异常和注册冲突会按单个插件跳过；但插件运行在同一个进程，恶意或阻塞代码不受沙箱保护，因此只能安装可信插件。

### 多个插件抢同一个后缀会怎样

按文件夹名称字典序先注册的插件生效，后一个会被整体跳过。给插件使用稳定且不重复的后缀，并在提交前独立完成体检。
