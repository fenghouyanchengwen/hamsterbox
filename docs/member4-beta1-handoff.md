# 成员四 Beta 一阶段交接：类型筛选、高级排序与搜索历史

| 项目 | 内容 |
|---|---|
| 用途 | 记录 Beta 一阶段检索与展示的交付内容、验证方式与联调约定 |
| 负责人 | 成员四：覃博林 |
| 状态 | 已完成，待评审 |
| 最后更新 | 2026-11-29 |
| 关联 Issue | #61 |

## 1. 已完成

**后端**

- 排序白名单增加 `created_desc`，按创建时间倒序，`id` 兜底。
- 新增搜索历史服务：读写应用设置键 `search.history`，JSON 数组，去重置顶，最多 10 条，损坏数据自动降级为空列表。
- 新增接口：
  - `GET /api/search-history`
  - `POST /api/search-history`（201，返回更新后的历史）
  - `DELETE /api/search-history`（204）
- 新增协议 `AppSettingRepository`，复用成员一已有的设置表。

**前端**

- 筛选栏增加类型多选（七个类型 chips）与评分下限下拉（不限 / ≥6 / ≥8 / ≥9）。
- 排序下拉增加「最近创建」。
- 搜索框聚焦且为空时显示最近 10 条历史，点击回填，可一键清空。
- 列表视图把 `type`、`rating_min` 接入 `GET /api/entries`，筛选状态参与空状态判断。
- `client.ts` 增加历史读写三个函数，Mock 模式下返回空列表。

## 2. 测试结果

```powershell
.venv\Scripts\python.exe -m pytest -q
```

结果：`256 passed, 1 xfailed`，其中新增 6 个用例（搜索历史 5 个、`created_desc` 排序 1 个）。

前端：

```powershell
npm run type-check   # 0 错误
npm run build        # 51 个模块，构建成功
```

## 3. 关键接口约定

记录一次搜索：

```http
POST /api/search-history
Content-Type: application/json

{"q": "塞尔达"}
```

```json
{"items": ["塞尔达", "Hades"]}
```

读取与清空：

```http
GET    /api/search-history      → 200 {"items": [...]}
DELETE /api/search-history      → 204
```

规则：

- 去空白后为空返回 422；
- 重复关键词移到最前，不产生重复项；
- 上限 10 条，超出丢弃最旧；
- 存储在 `app_settings` 的 `search.history` 键，随库文件迁移。

## 4. 排序白名单变化

| `sort` | 语义 |
|---|---|
| `updated_desc` | 最近更新 |
| `created_desc` | 最近创建（本次新增） |
| `title_asc` | 标题升序 |
| `rating_desc` | 已评分标签平均分降序，无评分排最后 |

## 5. 后续依赖

- 成员六：筛选栏结构有调整（新增两行控件），若后续改版需要保留 `types`、`ratingMin`、`history` 三个 props 与对应事件。
- 成员八：回归用例可加一条「搜索后历史出现在下拉里」。
- 成员二：`type` 参数在前端已接入，无需额外改动。

## 6. Beta 一阶段博客可引用内容

检索在 Beta 阶段补的不是新查询能力，而是把已有参数接到界面上，再加上使用痕迹。

这一轮解决三件事：

1. 后端早已支持类型筛选与评分区间，但前端只传了关键词和排序，能力存在却用不上。补齐的方式是把参数接线，不改查询逻辑。
2. 排序从三种扩到四种，新增「最近创建」。新排序同样以 `id` 作为最终比较键，避免创建时间相同的记录翻页跳行。
3. 搜索历史存进本地数据库而不是浏览器缓存，重装应用后仍在，且不需要新增表，直接复用应用设置表。历史去重置顶、上限十条，损坏的 JSON 降级为空列表而不是报错。
