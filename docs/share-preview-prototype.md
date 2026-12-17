# 分享包导入和预览接口

| 项目 | 内容 |
|---|---|
| 负责人 | 成员五 |
| 关联 Issue | #38、#68 |
| 更新日期 | 2026-12-10 |

## 请求与响应

两个接口均使用 `Content-Type: application/octet-stream` 发送原始 `.hbox` 字节。

| 方法与路径 | 请求参数 | 成功响应 |
|---|---|---|
| `POST /api/share/import/preview` | 可选且可重复的 `tag_category=<tag_ref>:<category_id>` 与 `resource_choice=<资源 share_id>:<候选 resource_id>` | `200`，返回 `package_sha256`、`manifest`、封面 `warnings`、`tag_color_groups` 和各条目的 `entries` 状态（含 `cover_status`）。 |
| `POST /api/share/import` | 必填的 `preview_sha256`。可重复传 `entry_share_id` 选择部分条目，省略则导入全部。可传同样的 `tag_category` 和 `resource_choice`。 | `200`，返回成功创建的 `imported` 条目（含 `entry_id`、`cover_status`）和资源结果、跳过的 `skipped_share_ids` 和封面 `warnings`。 |

前端应在用户确认后再调用提交接口，并传入预览返回的 SHA-256。预览可能以本机状态变化为准更新。提交时再次校验包、复核 SHA-256 候选和冲突，在一个事务中写入条目、标签评分和匹配资源。资源的返回项有 `share_id`、`status`、`candidate_count` 和 `candidates`。每个候选只含本机 `resource_id`、`file_name` 和所属条目 `entry_title`，不含本机路径。预览状态还包含标签冲突的名称 `tag_conflicts`。预览阶段只读，所有阶段均不解压到磁盘。

## 匹配与冲突

- 导入为条目生成接收端的主键，保留条目 `share_id`。同一 `share_id` 已存在时，在预览中显示 `conflict`，提交时跳过并保留本地数据。
- 对已登记资源，先按 SHA-256 查找，再对实际本地文件重新计算摘要，仅在恰有一个候选时自动关联。多个候选提示 `needs_selection`，无匹配提示 `missing`，重复资源标识或同条目重复路径提示 `conflict`。
- 多个候选时，用户可以传 `resource_choice` 手动挑选其一，预览和结果显示为 `selected`。资源标识不在包内、格式错误或重复选择返回 `422 SHARE_IMPORT_SELECTION_INVALID`。所选候选已不存在、内容或大小已变化时返回 `409 SHARE_IMPORT_CONFLICT`，需要重新预览。未选择的资源保持 `needs_selection`，导入后不关联，用户可通过条目资源功能添加。
- 标签按目标分类的规范化名称复用。未指定时使用系统“未分类标签”。不同包内标签映射到同一分类中的同名标签时，相同评分可复用，不同评分需改选分类，提交返回冲突并回滚。`category_ref` 只用于预览分组，不在接收方新建分类。
- `tag_color_groups` 不含色值。有 `category_ref` 的标签按 Unicode 码点序分组，同组同色；没有该字段的标签各自成组，并排在分类组之后。同一包再次预览时分组不变。展示层按这个顺序取调色板，保存后丢弃预览色，颜色跟随接收方本地分类。
- 预览同时提供原评价和分享评价。导入为本地条目保存非空分享评价，否则保存原评价。
- 封面会校验归档路径、类型、大小、文件头与 SHA-256。预览报告缺失和损坏，每个条目的 `cover_status` 为 `none`（无封面）、`valid`（校验通过，导入时保存）或 `invalid`（缺失或校验失败）。预览阶段不写封面。
- 确认导入时，`valid` 封面写入封面目录，文件名为 `<SHA-256>.<扩展名>`，同一内容已存在时直接复用，并把绝对路径写入条目 `cover_path`。封面目录默认是数据库同级的 `covers/`，可用环境变量 `HAMSTERBOX_COVERS_DIR` 覆盖。导入结果的 `cover_status` 为 `saved`、`save_failed`（写入失败，条目照常导入，不带封面）、`invalid` 或 `none`。事务回滚时删除本次新写入的封面文件。响应不返回本机封面路径。
- 导入对话框已提供候选下拉框，并显示封面状态。

## 错误

| 状态 | 错误码 | 场景 |
|---|---|---|
| 422 | `SHARE_PACKAGE_INVALID` | 大小超限、ZIP 路径或成员无效、格式版本不兼容、JSON 或字段不合法。 |
| 422 | `SHARE_IMPORT_SELECTION_INVALID` | 选择了包外的条目、重复条目、重复的标签分类映射、无效分类，或资源候选选择格式错误、资源不在包内、重复选择。 |
| 409 | `SHARE_IMPORT_CONFLICT` | 提交字节与预览摘要不同，所选条目的标签评分冲突，或所选候选文件已失效。 |

## 验证

分别使用两个临时资料库模拟发送端与接收端。上传导出的测试包进行预览，并从响应复制 `package_sha256`。

```sh
curl --fail-with-body http://127.0.0.1:8000/api/share/import/preview \
  -H 'Content-Type: application/octet-stream' --data-binary '@hamsterbox.hbox'
curl --fail-with-body 'http://127.0.0.1:8000/api/share/import?preview_sha256=<预览返回的摘要>' \
  -H 'Content-Type: application/octet-stream' --data-binary '@hamsterbox.hbox'
python -m pytest -q tests/api/test_share_import_api.py tests/application/test_share_preview.py
```
