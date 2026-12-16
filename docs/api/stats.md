# 统计看板接口契约

| 项目 | 内容 |
|---|---|
| 用途 | 定义 `GET /api/stats` 的响应结构与统计口径 |
| 负责人 | 成员四：覃博林 |
| 状态 | 已实现 |
| 最后更新 | 2026-12-16 |
| 关联 Issue | #77 |

## 1. 接口

```http
GET /api/stats
```

无请求参数。返回：

```json
{
  "total_entries": 2,
  "total_resources": 4,
  "total_size_bytes": 2300,
  "missing_resources": 1,
  "by_type": [
    { "type": "game", "count": 1, "size_bytes": 1500 },
    { "type": "book", "count": 1, "size_bytes": 800 }
  ],
  "by_tag": [
    { "tag_id": 1, "name": "动作", "count": 2 },
    { "tag_id": 2, "name": "剧情", "count": 1 }
  ]
}
```

## 2. 字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `total_entries` | int | 库内条目数 |
| `total_resources` | int | 库内条目关联的资源数（含已失效） |
| `total_size_bytes` | int | 有效资源的字节数之和 |
| `missing_resources` | int | 已失效（`availability = missing`）的资源数 |
| `by_type` | array | 按类型分组的条目数与该类型有效资源字节数，按条目数降序 |
| `by_tag` | array | 标签及使用该标签的条目数，按条目数降序，最多 20 项 |

## 3. 统计口径

1. **只统计 `lifecycle_state = library` 的条目**，分享导出的临时条目不计入任何数字。
2. **空间占用只计 `availability = present` 的资源**，缺失文件单独计入 `missing_resources`，不进入 `total_size_bytes` 与 `by_type[].size_bytes`。
3. **同一文件被多个条目引用时，按关联记录分别计入**（按资源行求和，不做路径或哈希去重）。若后续需要「实际磁盘占用」，需改为按 `sha256` 去重。
4. `size_bytes` 为空的资源按 0 计。
5. 空库返回零值与空数组，状态码 200，不报错。

## 4. 错误码

接口为只读聚合，无业务错误码；数据库异常时返回 500。
