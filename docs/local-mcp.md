# 仓鼠盒本地只读 MCP 服务

| 项目 | 内容 |
| --- | --- |
| **用途** | 说明如何启动、配置和使用仓鼠盒的本地只读 MCP 接口 |
| **负责人** | 成员七（扩展与适配） |
| **对应 Issue** | [#85 设计并实现本地 MCP 接口](https://github.com/fenghouyanchengwen/hamsterbox/issues/85) |
| **最后更新** | 2026-12-21 |

本文档中的路径均为示例，请替换成自己的实际路径。不要把个人数据库路径、账号或密钥提交到仓库。

## 1. 功能与边界

仓鼠盒提供一个独立的本地 **stdio MCP Server**，外部 AI 助手通过 MCP 客户端受控地读取收藏库。MCP 进程直接复用现有应用服务和 SQLite 数据，不需要先启动 FastAPI 或桌面窗口，也不会监听网络端口。

首版只有以下四个工具：

| 工具 | 用途 |
| --- | --- |
| `search_entries` | 按关键词、类型、标签、评分、排序和分页检索正式条目 |
| `get_entry` | 读取一个正式条目的详情、标签评分和资源基础元数据 |
| `list_tags` | 列出标签，可按分类过滤 |
| `list_categories` | 列出标签分类及标签数量 |

首版**不提供**：

- 创建、修改、删除条目，或给条目打标签、评分、移入回收站；
- 任意 SQL、任意 HTTP 接口转发、shell 命令；
- 按路径读取任意文件、返回原文件内容、封面内容、资源绝对路径或本地文件名；
- MCP `resources`、`prompts`、统计工具，以及把外部文件适配器插件自动暴露成 MCP 工具。

返回的文字简介、个人评价、标签名称等都会发送给 MCP 客户端。若客户端使用云端模型，这些内容可能随对话发送到模型服务商；需要完全离线时请使用本地模型客户端。

## 2. 环境与依赖

- Windows + PowerShell（其他支持 Python 3.11+ 的系统不是首版验收环境）；
- Python 3.11 或更高版本；
- 官方 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) `mcp==2.4.0`，MIT License；
- `sqlalchemy>=2.0,<3`、`pydantic>=2.9,<3`（已包含在后端依赖中）；
- 一个已经由桌面端创建并完成迁移的仓鼠盒 SQLite 数据库。

MCP 依赖已列入 `backend/requirements.txt`。在仓库虚拟环境中可单独补装运行 MCP 所需的最小依赖：

```powershell
cd C:\path\to\hamsterbox
.\.venv\Scripts\python.exe -m pip install "sqlalchemy>=2.0,<3" "mcp==2.4.0"
```

运行时不需要联网。离线部署时，应事先在可联网机器下载所选版本及全部依赖的 wheel 到内网缓存，再由 `pip install --no-index --find-links <wheel目录> "mcp==2.4.0" "sqlalchemy>=2.0,<3"` 安装；同时记录所选版本的许可证。

## 3. 数据库配置

服务复用 `backend/app/db/session.py` 的配置规则，不另设一套数据库配置：

| 环境变量 | 说明 |
| --- | --- |
| `HAMSTERBOX_DB_PATH` | 已有 SQLite 数据库文件的路径；推荐在客户端配置里显式设置 |
| `HAMSTERBOX_DB_URL` | 可选的 SQLAlchemy 数据库 URL；MCP 首版只接受本地 SQLite 文件 |

两个变量都没有设置时，默认指向仓库下的 `data/library.db`。客户端启动子进程时环境通常与当前终端不同，因此建议把实际数据库路径明确写入客户端的 `env`。`HAMSTERBOX_DB_PATH` 和 `HAMSTERBOX_DB_URL` 不要同时指向不同数据库。

服务只读边界如下：

- 启动时不调用 `init_db()`，不建库、不执行 Alembic 迁移；
- 每个连接设置 `PRAGMA query_only = ON` 和 `busy_timeout = 5000`；
- 数据库不存在时返回 `DB_UNAVAILABLE`，不会创建空数据库；
- 数据库文件存在但结构不是当前版本时返回 `DB_SCHEMA_OUT_OF_DATE`，请先用桌面端启动并完成升级；
- 推荐先备份数据库。虽然 MCP 使用只读连接，也不应把实验环境指向唯一的生产副本。

## 4. 手动启动

在仓库根目录执行：

```powershell
cd C:\path\to\hamsterbox\backend
..\.venv\Scripts\python.exe -m app.mcp_server
```

也可以先设置：

```powershell
$env:HAMSTERBOX_DB_PATH = "C:\path\to\hamsterbox\data\library.db"
```

启动后终端没有输出、光标停住是正常的：它在通过标准输入等待 MCP 初始化请求。手动运行时按 `Ctrl+C` 停止，结束时会看到 `CancelledError` 与 `KeyboardInterrupt` 的异步关闭堆栈，属于正常中断。正常使用时不需要一直开着这个终端，由 MCP 客户端自动启动和关闭子进程即可。

标准输出只承载 MCP 协议消息，日志输出到标准错误。不要在这个模块中导入会向标准输出 `print` 的模块，例如 `app.main` 或插件加载引导代码。

## 5. 客户端配置

### 5.1 Claude Desktop

Windows 配置文件通常位于：

```text
%APPDATA%\Claude\claude_desktop_config.json
```

该客户端使用顶层 `mcpServers`：

```json
{
  "mcpServers": {
    "hamsterbox": {
      "command": "C:\\path\\to\\hamsterbox\\.venv\\Scripts\\python.exe",
      "args": ["-m", "app.mcp_server"],
      "env": {
        "PYTHONPATH": "C:\\path\\to\\hamsterbox\\backend",
        "HAMSTERBOX_DB_PATH": "C:\\path\\to\\hamsterbox\\data\\library.db"
      }
    }
  }
}
```

保存后完全退出并重新打开客户端。

### 5.2 VS Code

在命令面板执行 `MCP: Open User Configuration`，编辑用户级 `mcp.json`；也可在仓库根目录创建 `.vscode/mcp.json`，但不要提交包含个人数据库绝对路径的配置。

VS Code 使用 `servers`，并需要 `"type": "stdio"`：

```json
{
  "servers": {
    "hamsterbox": {
      "type": "stdio",
      "command": "C:\\path\\to\\hamsterbox\\.venv\\Scripts\\python.exe",
      "args": ["-m", "app.mcp_server"],
      "env": {
        "PYTHONPATH": "C:\\path\\to\\hamsterbox\\backend",
        "HAMSTERBOX_DB_PATH": "C:\\path\\to\\hamsterbox\\data\\library.db"
      }
    }
  }
}
```

配置要点：

- `command` 指向项目虚拟环境的 `python.exe`，不要用系统任意 Python；
- `args` 必须能导入 `app.mcp_server`；
- 客户端不会继承你终端当前的工作目录，因此用绝对路径的 `PYTHONPATH` 指向 `backend` 最可靠；
- GUI、桌面端和 MCP 子进程必须使用同一个数据库路径。

## 6. 工具参考

所有工具均只读。成功时 MCP 结果同时包含供模型阅读的 JSON 文本和 `structuredContent` 对象；业务失败时 `isError` 为 `true`，错误正文包含 `code`、`message`、`details`。SDK 还会在错误文本前加上 `Error executing tool ...`，因此错误正文不是纯 JSON。

### 6.1 `search_entries`

检索仓鼠盒的正式收藏条目，只包含 `library` 条目，不包含 `temporary` 派生条目。

| 参数 | 类型与默认值 | 说明 |
| --- | --- | --- |
| `q` | 字符串，可选，最长 200 | 关键词；首尾空白会被忽略，只匹配标题和简介，不含个人评价、标签名或文件名 |
| `types` | 类型数组，可选 | 可多选：`game/book/video/audio/image/model/other`；组合方式由 `type_mode` 决定 |
| `type_mode` | `"or"` 或 `"and"`，默认 `"or"` | 多种体裁的组合方式；`and` 要求条目同时具备全部所选体裁 |
| `tag_ids` | 整数数组，可选，最多 50 个 | 标签 ID；先调用 `list_tags` 获取 |
| `tag_mode` | `"and"` 或 `"or"`，默认 `"and"` | 多个标签全部具备或至少具备一个 |
| `rating_min` | 整数 1～10，可选 | 标签评分下界；表示至少有一个标签评分落在区间内，不是条目平均分 |
| `rating_max` | 整数 1～10，可选 | 标签评分上界；不得小于 `rating_min` |
| `sort` | 默认 `"updated_desc"` | `updated_desc`、`created_desc`、`title_asc`、`rating_desc`；`rating_desc` 按已评分标签的平均分降序，无评分条目排最后 |
| `page` | 整数，默认 `1`，最小 1 | 页码；超出末页时 `items` 为空，`total` 仍为总数 |
| `page_size` | 整数，默认 `50`，范围 1～200 | 每页条数，与现有 `/api/entries` 一致 |

返回结构：

```json
{
  "items": [
    {
      "id": 1,
      "title": "示例作品",
      "type": "game",
      "types": ["game", "book"],
      "tag_ids": [1, 3]
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 50,
  "has_more": false
}
```

`type` 是旧版兼容的主要体裁，`types` 是完整体裁集合，可能包含多个值。搜索列表不返回简介、时间戳、本地路径、文件名或分享标识；需要完整简介和个人评价时调用 `get_entry`。

### 6.2 `get_entry`

参数：

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `entry_id` | 正整数，必填 | 仓鼠盒条目 ID |

返回该正式条目的：

```json
{
  "id": 1,
  "title": "示例作品",
  "type": "game",
  "types": ["game", "book"],
  "description": "条目的简介",
  "review": "用户的个人评价",
  "created_at": "2026-12-21T12:00:00Z",
  "updated_at": "2026-12-21T12:00:00Z",
  "tags": [
    {
      "tag_id": 1,
      "tag_name": "示例标签",
      "category_id": 1,
      "category_name": "示例分类",
      "rating": 9
    }
  ],
  "resources": [
    {
      "resource_id": 1,
      "extension": ".mp4",
      "size_bytes": 1024,
      "availability": "present"
    }
  ]
}
```

约定：

- 标签的 `rating` 可为 `1～10` 或 `null`，是“条目的某个标签评分”，不是单一总体评分；
- `resources[].extension` 以数据库保存的后缀为准；
- `availability` 为 `present` 或 `missing`；
- 不返回资源本地路径、文件名、封面、`share_id`、文件哈希、原始文件内容；
- 当前资源表没有持久化宽高、时长、编码等适配器解析结果，所以这里只返回基础资源元数据；
- 不存在的条目以及 `temporary` 内部条目统一返回 `ENTRY_NOT_FOUND`。

### 6.3 `list_tags`

参数：

| 参数 | 类型与默认值 | 说明 |
| --- | --- | --- |
| `category_id` | 正整数，可选 | 只返回该分类下的标签；分类不存在时返回 `TAG_CATEGORY_NOT_FOUND` |

返回：

```json
{
  "items": [
    {"id": 1, "category_id": 1, "name": "示例标签"}
  ]
}
```

### 6.4 `list_categories`

无参数。返回：

```json
{
  "items": [
    {
      "id": 1,
      "name": "示例分类",
      "color": "#336699",
      "sort_order": 0,
      "is_system": false,
      "tag_count": 3
    }
  ]
}
```

## 7. 错误与只读约束

| `code` | 含义 | 处理建议 |
| --- | --- | --- |
| `INVALID_ARGUMENT` | 领域校验失败或工具内部参数模型校验失败 | 按错误中的字段位置修正调用参数 |
| `RATING_RANGE_INVALID` | `rating_min > rating_max` | 调整评分区间 |
| `ENTRY_NOT_FOUND` | 条目不存在或属于 `temporary` | 先用 `search_entries` 获取可见 ID |
| `TAG_CATEGORY_NOT_FOUND` | `list_tags` 指定的分类不存在 | 先调用 `list_categories` |
| `DB_UNAVAILABLE` | 数据库缺失、无法读取、非本地 SQLite 或配置错误 | 检查客户端 `env` 中的数据库路径和文件权限 |
| `DB_SCHEMA_OUT_OF_DATE` | 数据库缺少当前版本所需的表或列 | 通过桌面端启动升级数据库，MCP 不执行迁移 |
| `INTERNAL_ERROR` | 未预期的服务内部错误 | 查看 MCP 服务端标准错误日志，不要把堆栈回传给模型 |

MCP SDK 会在进入工具函数前校验 JSON 参数（例如 `page_size=201`、`rating_min=0` 或未知枚举值），此时同样返回 `isError=true` 和可读的校验说明，错误文本由 SDK 生成。

只读由两层共同保证：

1. 只注册上述四个读取工具，不提供写工具、原始 SQL、路径打开、删除或 shell 工具；
2. 数据库连接设置为 `PRAGMA query_only = ON`，即使写入语句到达 SQLite 也会失败。

`ToolAnnotations(read_only_hint=True, open_world_hint=False)` 只是给客户端的提示，不是安全边界。

## 8. 日志与审计

日志只写到标准错误。一次调用记录工具名、状态、耗时和结果数量或稳定错误码；默认不记录关键词、标题、个人评价、文件名或其他用户数据。业务错误不打印完整堆栈；未预期异常仅在服务端记录堆栈，模型只收到通用错误。

如需收集审计信息，可把客户端启动的 MCP 子进程标准错误重定向到本地日志文件。不要把标准输出重定向到记录文件，否则会破坏协议。

## 9. 测试与验收

当前仓库的 MCP 冒烟测试：

```powershell
cd C:\path\to\hamsterbox
$env:PYTHONPATH = "C:\path\to\hamsterbox\backend"
.\.venv\Scripts\python.exe -m pytest tests\mcp -q
```

该用例在临时数据库上实际启动 stdio 子进程，验证 `initialize`、`tools/list` 与一次 `tools/call`。完整验收还应覆盖多体裁 AND/OR、字数分页边界、只读拦截、旧库提示、隐私字段、中文和空格路径等，详见 `docs/member8-mcp-review.md`。

手动验收建议：

1. 用真实客户端按第 5 节配置，从非仓库目录启动；
2. 确认工具列表中只有四个约定工具，且每个工具都有可读描述与参数说明；
3. 调用 `list_categories` → `list_tags` → `search_entries`，其中一次使用 `type_mode="and"`；
4. 对搜索结果调用 `get_entry`，确认有 `types`、标签评分和资源基础元数据，且没有 `file_name`、路径、`share_id` 或哈希；
5. 检查服务端日志没有异常堆栈，也没有用户文本或受限字段；
6. 用不存在的数据库路径确认返回 `DB_UNAVAILABLE` 且不会新建文件。

## 10. 常见问题

**终端一直空白**：stdio 服务正在等待客户端输入，属正常现象；配置到客户端后由客户端启动，不必手工保持终端。

**`No module named app`**：客户端环境缺少 `PYTHONPATH`，设置为 `<仓库>\backend` 的绝对路径。

**`DB_UNAVAILABLE`**：`HAMSTERBOX_DB_PATH` 指向的文件不存在或不是有效的本地 SQLite；先启动桌面端创建数据库，再确保两边路径一致。

**`DB_SCHEMA_OUT_OF_DATE`**：客户端指向了旧副本或旧备份；用桌面端完成迁移，不要手工复制数据库或让 MCP 自动迁移。

**客户端看到的是空工具描述或日志出现 `Logging error`**：说明运行的服务端版本与文档不一致，或二次修改时破坏了函数文档字符串、日志格式占位符；应恢复正确代码并重跑本节测试。

**为什么没有写入工具**：首版验收只包含只读查询。写入、确认、权限与审计另开后续 issue，不应在 MVP 默认启用。
