# 插件调试手册（plugin_doctor）

外部插件和主程序跑在同一个 Python 进程里，写错时用户看到的是"这个格式点不开"或"软件起不来"，
很难判断是不是插件的锅。`plugin_doctor` 把这件事变成一条可复现的命令：它读取插件目录，
逐个检查清单与接口，报出稳定的错误码，还能用示例文件真的跑一次 `read_metadata`。

它**只读**：除 `--init` 生成骨架外，不写文件、不改注册表、不加载插件以外的代码。

## 0. 插件放在哪

`bootstrap.plugin_dir()` 按优先级解析：

| 优先级 | 来源 |
|---|---|
| 1 | 环境变量 `HAMSTERBOX_PLUGINS_DIR` |
| 2 | `HAMSTERBOX_DB_PATH` 所在目录下的 `plugins/` |
| 3 | 仓库根目录的 `data/plugins/` |

目录不存在时 `inspect_plugins()` 返回空列表、不抛异常；但 CLI 会把它当参数问题返回退出码 `2`。
`data/` 不进仓库，示例插件放在 `external_plugins/`，运行前拷进 `data/plugins/`。

## 1. 快速开始

```powershell
# 在 backend 目录下执行（这样 app 包才在 sys.path 里）
cd backend

# 1) 体检示例插件目录
python -m app.adapters.plugin_doctor ..\external_plugins

# 2) 体检 + 与内置注册表做后缀冲突预检
python -m app.adapters.plugin_doctor ..\external_plugins --registry

# 3) 体检 + 用真实文件试跑解析
python -m app.adapters.plugin_doctor ..\external_plugins --file D:\music\demo.mp3

# 4) 生成一个新插件骨架
python -m app.adapters.plugin_doctor ..\external_plugins --init my_format
```

> 用虚拟环境时把 `python` 换成 `..\.venv\Scripts\python.exe`。
> 在仓库根目录执行则需先 `$env:PYTHONPATH = "backend"`，否则会报
> `ModuleNotFoundError: No module named 'app'`。

## 2. 参数与退出码

| 参数 | 说明 |
|---|---|
| `[目录]` | 插件目录，缺省为 `plugin_dir()` |
| `--registry` | 先装配一张**内置**注册表（不含用户插件），逐个检查插件后缀是否被占用 |
| `--file PATH` | 对**认领了该后缀**的插件调用 `read_metadata`，输出元数据与耗时 |
| `--json` | 输出 JSON（数组），便于 CI 或以后的设置页消费 |
| `--init NAME` | 在目标目录生成插件骨架（manifest + 适配器 + README） |

| 退出码 | 含义 |
|---|---|
| `0` | 全部通过（可能为空目录） |
| `1` | 至少一个插件 `ok=false`（含后缀冲突） |
| `2` | 参数/目录/示例文件有问题，或 `--init` 目标已存在、内置注册表装配失败 |

## 3. 人类可读输出

```
[OK] audio_support
   -> Parsed in 0.8ms  {"artist": "测试歌手", "duration_ms": 251200, "format": "MP3", ...}
[ERROR] broken
   - MANIFEST_UNREADABLE: manifest.json 顶层必须是对象
[ERROR] steal_mp4
   - CONFLICT: .mp4 已被 VideoAdapter 占用
```

- 第一行是插件目录名 + 是否通过；
- `CODE: detail` 是失败原因（错误码见第 5 节）；
- `-> Parsed in …ms` 只在给了 `--file` 且该插件认领了这个后缀时出现；
- 解析抛异常时显示 `-> 解析失败: <异常类型>: <信息>`。

## 4. `--json` 输出结构

输出是一个数组，每个插件一项：

```json
[
  {
    "folder": "audio_support",
    "name": "Audio Support",
    "ok": true,
    "problems": [],
    "sample": {
      "file": "D:\\music\\demo.mp3",
      "metadata": {"file_size": 4940544, "format": "MP3", "duration_ms": 251200},
      "parse_time_ms": 0.81,
      "error": null
    }
  },
  {
    "folder": "steal_mp4",
    "name": "Steal MP4",
    "ok": false,
    "problems": [{"code": "CONFLICT", "detail": ".mp4 已被 VideoAdapter 占用"}]
  }
]
```

`sample` 只在"给了 `--file` 且该插件认领该后缀"时出现；`error` 非空表示插件解析时抛了异常。

CI 里可以直接判退出码，不必解析 JSON：

```powershell
python -m app.adapters.plugin_doctor ..\external_plugins --registry
if ($LASTEXITCODE -ne 0) { throw "插件体检未通过" }
```

## 5. 错误码

| 错误码 | 含义 | 怎么修 |
|---|---|---|
| `MISSING_MANIFEST` | 插件文件夹里没有 `manifest.json` | 补清单；没有清单的文件夹会被跳过 |
| `MANIFEST_UNREADABLE` | 清单不是合法 JSON，或顶层不是对象 | 检查逗号引号；必须是 `{...}` |
| `MANIFEST_FIELD_MISSING` | 缺 `name` / `entry_point` / `adapter_class` | 三个字段都必须是非空字符串 |
| `ENTRY_POINT_MISSING` | `entry_point` 指向的文件不存在 | 文件名要与实际一致（含 `.py`） |
| `CLASS_NOT_FOUND` | 入口文件里没有 `adapter_class` 指名的类 | 类名大小写与拼写 |
| `INSTANTIATE_FAILED` | 导入插件代码或实例化时抛异常 | 修语法、补依赖；插件目录会被临时加进 `sys.path` |
| `PROTOCOL_INVALID` | 缺 `extensions` / `detect_type` / `read_metadata` / `supports_preview`，或 `extensions` 为空 | 四个成员都实现，且至少声明一个后缀 |
| `CONFLICT` | （体检工具追加）后缀已被内置适配器占用 | 换后缀，或确认是否真要覆盖内置能力 |

`version` / `description` / `author` 缺失不影响加载，但建议补齐，`--json` 里能直接看到。

## 6. 冲突规则

- 判重**只看后缀**，与适配器类名无关；
- 内置先注册，**先注册者赢**：插件撞内置后缀会被跳过，不会覆盖；
- 插件之间撞后缀：目录名字典序靠前的先注册，后面的被跳过；
- 大小写与点号会归一化：`.MP4`、`mp4`、`.mp4` 是同一个键。

内置已占用的后缀：`.png .jpg .jpeg .webp`、`.mp4 .mkv .avi`、`.epub .pdf .mobi`、
`.exe .lnk`、`.glb .gltf .obj`，其余走全局兜底。

## 7. `--init` 生成的骨架

```
my_format/
├── manifest.json          # 六个字段已填好，class 名按目录名生成
├── my_format_adapter.py   # 四个接口成员的可运行模板
└── README.md              # 后缀、自检命令、安装方式
```

生成后：

```powershell
# 先自检
python -m app.adapters.plugin_doctor ..\external_plugins --registry

# 再装到运行期目录
copy -Recurse ..\external_plugins\my_format ..\data\plugins\
```

重复对同名目录执行 `--init` 会返回退出码 2，不会覆盖已有文件。

## 8. 与运行时的关系

- `bootstrap.build_registry(plugins_dir=None)` 用同一个 `plugin_dir()` 和同一套
  `inspect_plugins()`，冲突时打印 `[Plugin Skip] …` 并跳过该插件，不影响主程序启动；
- 体检工具**不注册**任何东西，所以"工具通过"与"运行时加载"用的是同一套判据，
  不会出现"工具说没事、启动却被拒"；
- `data/plugins` 放进去重启后端即生效（`get_type_detector()` 走 `build_registry()`）；
- 元数据目前只解析、未落库，详情页还看不到（属于后续 issue）。

## 9. 常见问题

**`ImportError: cannot import name 'inspect_plugins' from 'app.adapters.plugin_loader'`**
改动没成套：`plugin_loader.py` 还是 Beta 1 的黑盒版。先把它换成带
`Problem` / `PluginInspection` / `inspect_plugin` / `inspect_plugins` 的版本。

**PyCharm 报"未解析的引用"**
先在 `backend` 下跑 `python -c "import app.adapters.bootstrap"`：能 import 成功就是 IDE 索引旧了
（`File → Invalidate Caches / Restart`）；报 `ImportError` 则是真的缺函数。

**`ModuleNotFoundError: No module named 'app'`**
在 `backend` 目录下执行，或设置 `PYTHONPATH=backend`。

**体检输出 `[]`、退出码 0**
目录存在但里面没有插件子目录。确认 `plugin_dir()` 指向的位置，或显式传目录。
如果目录本身不存在，CLI 会返回 `2` 并提示路径。

**插件看起来没问题但没生效**
用 `--registry` 看是否 `CONFLICT`；再用 `--file` 确认它认领的后缀能被真正解析。
运行时看后端控制台的 `[Plugin] 成功加载插件: …` / `[Plugin Skip] …`。

**插件里 import 自己的模块失败**
加载器会在导入期间把插件目录临时加入 `sys.path`，导入完立即移除；
插件内部请用同目录模块，不要依赖"主程序已经 import 过某模块"的副作用。

## 10. 一页速查

```powershell
cd backend
python -m app.adapters.plugin_doctor ..\external_plugins --registry   # 体检 + 冲突
python -m app.adapters.plugin_doctor ..\external_plugins --file x.mp3 # 试解析
python -m app.adapters.plugin_doctor ..\external_plugins --json       # 给机器读
python -m app.adapters.plugin_doctor ..\external_plugins --init my_fmt # 造骨架
```

退出码 `0` 通过 / `1` 有失败 / `2` 用法或环境问题。
