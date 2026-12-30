# Steam Game Importer（Steam 清单）实例插件

| 项目 | 内容 |
| --- | --- |
| **插件版本** | `1.0.0` |
| **维护者** | 成员七 |
| **清单入口** | `steam_adapter.py` / `SteamAdapter` |
| **依赖** | 仅 Python 标准库 `re`、`pathlib` |

## 用途

这是一个用于演示游戏类文件元数据读取的轻量示例。它会识别 Steam 客户端生成的 `appmanifest_*.acf` 清单文件，并尝试从文本中提取游戏名称与占用空间。它**不是**自动扫描 Steam 库或导入游戏的完整导入器，只处理用户明确交给它的 `.acf` 文件。

## 识别的文件与返回类型

| 后缀 | `detect_type` 返回值 |
| --- | --- |
| `.acf` | `EntryType.GAME` |

`read_metadata` 返回的字段示例：

```json
{
  "file_size": 2345,
  "game_title": "Example Game",
  "install_size_gb": 12.34,
  "platform": "Steam",
  "parse_status": "failed"
}
```

正常读取时 `parse_status` 不一定会出现在字典里；只有文本读取或解析发生异常时才会加入 `"parse_status": "failed"`。`game_title` 与 `install_size_gb` 只在对应字段被正则匹配到时出现；`install_size_gb` 是将 `SizeOnDisk` 字节数换算为 GiB 后保留两位小数。

## 安装与验证

在仓库根目录执行：

```powershell
copy -Recurse external_plugins\steam_importer data\plugins\
```

重启后端或桌面程序，成功日志应为：

```text
[Plugin] 成功加载插件: steam_importer
```

也可以不安装，直接体检并给出一个真实的 `.acf` 样本文件：

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --registry
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --file "C:\Program Files (x86)\Steam\steamapps\appmanifest_12345.acf"
```

## 发布说明与限制

- 该示例演示“外部插件可以认领未被内置占用的后缀，并返回 `GAME` 类型及自定义字段”。
- 解析方式是正则读取文本中的 `name` 与 `SizeOnDisk`，不是完整的 VDF 解析；字段顺序、编码或复杂嵌套内容可能影响结果。
- 当前没有专门的损坏样本/缺失文件回归测试，健壮性以 `audio_support` 为更完整的参考；生产使用前应按自己的样本补充测试。
- 当前返回的字段只在 `plugin_doctor --file` 中可见，尚未保存到数据库或展示在详情页。
