# Archive Support 压缩包实例插件

| 项目 | 内容 |
| --- | --- |
| **插件版本** | `1.0.0` |
| **维护者** | 成员七 |
| **清单入口** | `archive_adapter.py` / `ArchiveAdapter` |
| **依赖** | 仅 Python 标准库 `zipfile`、`tarfile`、`pathlib` |

## 用途

这是一个用于演示外部插件接入流程的压缩包适配器。它把所有支持的压缩包统一识别为仓鼠盒已有的 `other` 类型，并尝试读取压缩包的基本信息。它不负责解压文件，也不会修改压缩包内容。

## 认领的后缀与行为

| 后缀 | 返回的 `archive_format` | 能否统计内部文件数 |
| --- | --- | --- |
| `.zip` | `ZIP` | 可以，使用 `zipfile` 读取目录 |
| `.tar`、`.gz`、`.bz2`、`.xz` | `TAR` | 可以统计 tar 结构内的文件名；不是 tar 结构的单独压缩流会解析失败 |
| `.rar`、`.7z` | `RAR`、`7Z` | 当前只返回基础信息，不统计内部文件数 |

`read_metadata` 始终返回字典，基础字段为：

```json
{
  "file_size": 12345,
  "is_archive": true
}
```

能够读取压缩包目录时，会额外返回 `archive_format` 与 `file_count`。`.rar` 和 `.7z` 会附带 `note`，说明当前仅提供基础信息。解析过程中遇到损坏文件或异常时，会加入 `"parse_status": "failed"`，不会向外抛出异常。当前示例没有细分 `parse_error`。

## 安装与验证

在仓库根目录执行：

```powershell
copy -Recurse external_plugins\archive_support data\plugins\
```

然后重启后端或桌面程序，成功时后端日志出现：

```text
[Plugin] 成功加载插件: archive_support
```

不安装到运行时目录也可以先体检：

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --registry
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --file D:\files\sample.zip
```

## 发布说明与限制

- 作为 Beta 1 起的参考示例，展示“目录 + manifest + 适配器类”的最小完整结构。
- 支持读取 ZIP 和 tar 系列的文件数量；RAR/7Z 只做识别和占位说明，不包含第三方解压能力。
- 解析出的 `file_count` 等字段目前只在 `plugin_doctor --file` 中可查看，尚未保存到数据库或显示在详情页。
- 本示例只读取文件目录信息，不解压、不写入、不执行压缩包中的任何内容。
