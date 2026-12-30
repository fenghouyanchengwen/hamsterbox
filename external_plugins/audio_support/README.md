# Audio Support 音频实例插件

| 项目 | 内容 |
| --- | --- |
| **插件版本** | `1.0.0` |
| **维护者** | 成员七 |
| **清单入口** | `audio_adapter.py` / `AudioAdapter` |
| **依赖** | 仅 Python 标准库 `struct`、`pathlib` |

## 用途

为仓鼠盒补充 `.mp3` 与 `.flac` 两种音频格式的识别与基础元数据解析，演示标准库实现的二进制格式解析、状态分级和异常兜底。不依赖第三方音频库。

## 认领的后缀与返回类型

| 后缀 | `detect_type` 返回值 | `format` |
| --- | --- | --- |
| `.mp3` | `EntryType.AUDIO` | `MP3` |
| `.flac` | `EntryType.AUDIO` | `FLAC` |

`read_metadata` 返回字典包含这些固定字段，未解析到时值为 `null`：

```text
file_size, format, duration_ms, title, artist, album,
sample_rate, channels, bitrate_kbps, parse_status, parse_note
```

## 解析范围

### MP3

- 读取 ID3v2 的 `TIT2`（标题）、`TPE1`（歌手）、`TALB`（专辑）与 `TLEN`（时长）。
- 有有效 `TLEN` 时直接使用该时长；没有 `TLEN` 时，在音频数据中寻找第一个 MPEG Layer III 帧头，根据码率和采样率估算时长。
- 估算出的时长会把 `parse_status` 设为 `partial`，并在 `parse_note` 中说明 VBR 文件可能有偏差。

### FLAC

- 读取 `STREAMINFO` 中的采样率、声道数和总样本数，据此计算时长。
- 读取 `VORBIS_COMMENT` 中的 `TITLE`、`ARTIST`、`ALBUM`。
- 文件头不是有效的 `fLaC`，或关键结构长度不足时，按解析失败处理。

## 状态与边界

| 情况 | `parse_status` | 说明 |
| --- | --- | --- |
| 关键字段和时长读取成功 | `success` 或 `partial` | 例如 MP3 只能取得标签但缺少时长信息时可为 `partial` |
| MP3 没有 `TLEN`，使用帧头估算 | `partial` | `parse_note` 提示估算误差 |
| 文件大于 512 MiB | `partial` | 只返回文件大小，不读取深层内容 |
| 文件不存在、不是普通文件、后缀不支持 | `failed` 或 `partial` | 返回字典，不抛异常 |
| 任何解析异常 | `failed` | 在 `parse_note` 中记录 `异常类型: 信息` |

## 安装与验证

在仓库根目录执行：

```powershell
copy -Recurse external_plugins\audio_support data\plugins\
```

重启后端或桌面程序，成功日志应为：

```text
[Plugin] 成功加载插件: audio_support
```

也可以不安装，直接体检和试解析：

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --registry
..\.venv\Scripts\python.exe -m app.adapters.plugin_doctor ..\external_plugins --file D:\music\sample.mp3
```

对应的回归测试位于 `tests/adapters/test_audio_plugin.py`。

## 发布说明与限制

- 该插件是标准库实现的轻量解析器，不是完整的音频标签库。只覆盖常见 ID3v2 文本帧与 FLAC 的 `STREAMINFO`、`VORBIS_COMMENT`；ID3v1、嵌入封面等字段不在当前范围。
- 没有 `TLEN` 的 MP3 时长是估算值，以 `parse_status="partial"` 明示，原始采集应优先使用 `TLEN`。
- 当前元数据只由插件解析，尚未持久化到数据库，也未接入资源详情页；元数据落库属于后续需求。
