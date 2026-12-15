# 成员六任务清单（按当前接口）

| 项目 | 内容 |
|---|---|
| 用途 | 把成员六的前端任务对齐到仓库当前已实现/已冻结的接口，可直接拆成 Issue |
| 负责人 | 成员六：界面与交互 |
| 状态 | 依据 `main` 分支 f1af8a3，待成员五评审 |
| 最后更新 | 2026-11-07 |
| 依据契约 | `docs/api/entries-resources.md`、`docs/tag-rating-contract.md`、`backend/app/api/README.md` |

---

## 0　现状：前端骨架落后接口两个版本

`frontend/src/` 还停在 10 月 31 日的骨架，后端在 11 月 2 日和 11 月 7 日各冻结了一次契约。**当前前端代码调用的路径、字段名、评分范围全部对不上**，所以第一优先级不是加功能，是把契约对齐。

主要差异：

| 前端现在以为 | 实际约定 |
|---|---|
| `Entry.summary` / `Entry.cover` | `description` / `cover_path` |
| 无 | `share_id`、`review`、`lifecycle_state` |
| `type` 是中文（电子书、影视…） | 英文枚举 `game`/`book`/`video`/`audio`/`image`/`model`/`other` |
| `Tag{color, rating_enabled}` 一层 | `TagCategory{color, sort_order, system_key}` → `Tag{category_id, name}` 两层 |
| 评分 1–5，五颗星 | 评分 `null` 或 **1–10** |
| `/api/entries/{id}/ratings/{tag_id}` | `/api/entries/{id}/tags/{tag_id}` |
| `Resource.exists: boolean` | `availability: "present"` / `"missing"`，另有 `extension`、`mtime_ns`、`share_id` |
| `getEntryResources()` 返回 `Resource[]` | 返回 `{items, total}` |
| `Entry.tag_ids` | 没有这个字段，标签要单独调 `/api/entries/{id}/tags` |

### 三个硬阻塞

| 阻塞 | 卡住什么 | 找谁 |
|---|---|---|
| `GET /api/entries` 不存在 | 列表页、关键词搜索、标签筛选全部无法接真数据 | 成员四（该接口归他） |
| `review` 字段没进 Pydantic 模型 | 整体评价能显示不能保存 | 成员二 |
| `launcher.py` 没挂 `js_api` | 选文件、打开文件在桌面窗口里全都不工作 | 成员八 |

---

## 1　任务总表

估点单位为「天」，一个 Issue 不超过 2 天。**状态**：⬜ 可开工 / 🟡 部分完成 / ⛔ 被阻塞 / ✅ 已完成。

### Alpha 一阶段（0.1.0）

| 编号 | 标题 | 对应接口 | 估点 | 状态 |
|---|---|---|---|---|
| T6-01 | `[ui] 按冻结契约重写类型与 API 客户端` | 全部已实现接口 | 2 | ✅ 2026-11-07 |
| T6-02 | `[ui] 评分控件改为五星半星（10 档，对应 1–10）` | `PUT /api/entries/{id}/tags/{tag_id}` | 0.5 | ✅ 2026-11-26 |
| T6-03 | `[ui] 条目标签与评分面板` | `GET` / `PUT` / `DELETE /api/entries/{id}/tags` | 2 | ✅ 2026-11-26 |
| T6-04 | `[ui] 条目表单与类型中文映射` | `POST` / `PATCH /api/entries` | 1 | ✅ 2026-11-26 |
| T6-05 | `[ui] 资源面板接 availability 与重新检测` | `GET /resources`、`POST /resources/{rid}/recheck`、`DELETE` | 1.5 | ✅ 2026-11-26 |
| T6-06 | `[ui] 条目整体评价输入框` | `PATCH /api/entries/{id}` 的 `review` | 1 | ⛔ 等成员二（后端模型仍无该字段） |
| T6-07 | `[ui] 列表页接真实接口` | `GET /api/entries` | 1.5 | ✅ 2026-11-26 |
| T6-08 | `[ui] 桥接层对齐真实返回值` | JS 桥 | 1 | ✅ 2026-11-26 |

> T6-01 完成情况（2026-11-07）：`types/api.ts`、`api/client.ts`、`api/mock.ts`、`bridge/index.ts`
> 已按冻结契约重写，`components/`、`views/`、`App.vue` 同步改完，构建与 `vue-tsc` 均通过。
> 认证方式：`vite build` 51 模块通过，`vue-tsc --noEmit` 退出码 0。
> 顺带完成的部分：`RatingStars.vue` 已由 `RatingScale.vue` 取代（1–10 分）；
> 类型中文映射抽到 `constants/labels.ts`；错误码文案抽到 `utils/error.ts`。

> **Alpha 收口（2026-11-26）**：T6-02～T6-05、T6-07、T6-08 已完成。
>
> - **T6-03**：新增 `components/TagPicker.vue`（按分类分组、支持名字搜索、已添加的不再出现）；
>   详情页「添加标签」走 `PUT .../tags/{tag_id}` 且 `rating=null`（只分类不评分），
>   每个标签后有「移出」，走 `DELETE .../tags/{tag_id}`，只删关系不动标签定义。
> - **T6-04**：详情页加「编辑」，可就地改标题/类型/简介，`PATCH /api/entries/{id}` 保存后
>   通过 `updated` 事件回传给 App，详情标题与列表同步刷新。
> - **T6-05**：资源行加「重新检测」（`POST /api/resources/{rid}/recheck`，按 `changed` 给出
>   「状态已更新 / 没有变化」提示）与「解除关联」（`DELETE .../resources/{rid}`，二次确认，
>   文案写明不删磁盘文件）。
> - **T6-07**：`USE_MOCK` 已置为 `false`，列表页走真实 `GET /api/entries`；参数核对一致
>   （`type` 可重复、`tag_id` 可重复、`tag_mode`、`rating_min/max`、`sort`、`page/page_size`）。
> - **T6-08**：`desktop/launcher.py` 已挂 `js_api`（PR #49），前端桥按后端真实的 6 个方法收敛，
>   删除了已不存在的 `confirmOpenExecutable`（可执行文件确认改由后端原生对话框完成）。
>
> 认证方式：`vue-tsc --noEmit` 退出码 0；`vite build` 54 模块通过；另用后端 `.venv` 跑了一轮
> 18 项接口串联验证（建分类→建标签→建条目→列表检索筛选排序→标签评分→资源关联/检测/解绑
> →编辑→移出库），全部通过。
>
> **唯一未完成**：T6-06 整体评价输入框。`domain/entry.py` 的 `EntryCreate`/`EntryUpdate`/
> `EntryRead` 至今没有 `review` 字段，`tag-rating-contract.md` §8 也把「在 Entry 模型、创建/修改
> 请求和响应中加入 review」列为成员二的事项。前端已把该字段留成可选，等后端补齐即可接上。

### Alpha 二阶段（0.2.0）

| 编号 | 标题 | 对应接口 | 估点 | 状态 |
|---|---|---|---|---|
| T6-09 | `[ui] 标签分类与标签管理界面` | `GET`/`POST`/`PATCH`/`DELETE /api/tag-categories`、`/api/tags` | 2 | ✅ 2026-11-29 |
| T6-10 | `[ui] 分享包导出界面` | `POST /api/share/export/preview`、`POST /api/share/export` | 2 | ✅ 2026-12-01 |
| T6-11 | `[ui] 分享包导入预览页` | `POST /api/share/import/preview`、`POST /api/share/import` | 2 | ✅ 2026-12-01 |
| T6-12 | `[ui] 设置页` | 外观/视图：无接口；库位置/索引：接口尚未定义 | 1.5 | 🟡 外观与条目视图已完成，库位置/索引待接口 |
| T6-13 | `[ui] 统一控件样式` | 无 | 1 | ✅ 2026-11-29 |

> **分享包与条目视图（2026-12-01）**
>
> - **条目视图（T6-12 追加项）**：外观设置新增「条目视图：列表 / 图标」，
>   与主题、密度一起存进 `localStorage`。图标视图新增 `components/EntryTile.vue`
>   （封面网格 + 两行标题），列表视图仍是 `EntryCard`，两者共用同一份数据与选中状态。
> - **T6-10 导出**：列表页头部「导出」→ 勾选当前列表里的条目 →（可选）调
>   `POST /share/export/preview` 先看包里有什么 → `POST /share/export` 拿 `.hbox` 字节并保存。
> - **T6-11 导入**：头部「导入」→ 选 `.hbox` 文件（`<input type=file>`，浏览器与 WebView2 都可用）
>   → `POST /share/import/preview` 预览（新增/已存在、资源匹配统计、包内警告）
>   → 确认后 `POST /share/import` 并回传预览的 `package_sha256`。
>   导入完成后刷新列表与侧栏标签。
>
> 两个上传/下载细节：
> 1. 导入接口要 `Content-Type: application/octet-stream` + 原始字节，不能用 JSON 客户端，
>    已在 `client.ts` 里单独写了 `uploadBinary()`。
> 2. 导出保存用的是 `<a download>` + Blob URL。桥目前没有"把字节写到指定路径"的方法，
>    所以桌面版会把文件放到系统下载目录，**不能由用户精确选路径**。要改成"选路径再写盘"
>    需要成员八在 `NativeBridge` 加一个 `save_bytes(path, bytes)`。
>
> 标签分类映射暂未做交互：不传 `tag_category`，后端按契约默认放进系统「未分类标签」。
>
> 验证：`vue-tsc` 0 错误；`vite build` 通过；SSR 渲染四个组件无异常；
> 另用两个独立临时库做了**跨机往返**（发送端导出 11 项 + 接收端导入 13 项，24/24 通过），
> 覆盖：导出快照字段、ZIP 字节与文件名、`package_sha256`、状态 `new`/`conflict`、
> 导入后评价与标签评分保留、非 octet-stream 被拒、摘要不匹配 409。

> **Alpha 二收口（2026-11-29）**
>
> - **T6-12（先做外观）**：新增 `src/appearance.ts` 管理主题与密度，
>   在 `<html>` 上设置 `data-theme` / `data-density`，颜色全部走 CSS 变量；
>   `main.ts` 在挂载前 `initAppearance()`，避免首屏闪浅色。
>   设置页提供：主题（浅色 / 深色 / 跟随系统，system 时监听 `prefers-color-scheme`）、
>   界面密度（舒适 / 紧凑）、实时预览、版本号。设置持久化在 `localStorage`
>   （key: `hamsterbox.appearance`），不依赖后端。
> - **T6-09**：新增 `components/TagManager.vue`，左分类右标签；
>   分类支持新建（含颜色）、改名改色、删除；标签支持新建、改名、**跨分类移动**、删除；
>   系统「未分类标签」分类的改名/删除按钮禁用；三类 409（分类非空、标签被引用、系统分类）
>   都按 `code` 映射成中文提示。
> - **T6-13**：把散落的硬编码色值（`#a5282c`、`#f3c2c4`、`#fff4d6`、骨架屏渐变等）
>   全部换成 `--danger-ink` / `--danger-border` / `--warn-soft` / `--panel-alt` 等变量，
>   深色模式下不再出现"浅色底深色字"的错位；新增 `.panel`、`.segmented`、`.badge` 三个通用类。
> - **布局调整**：设置页原本挤在 380px 的列表栏里，现改为占满「列表 + 详情」两栏
>   （`App.vue` 的 `.settings-pane`），标签管理的双栏才有空间。
>
> 验证：`vue-tsc --noEmit` 退出码 0；`vite build` 58 模块通过；
> 用 SSR 在 Node 里分别渲染 `SettingsView`、`EntryDetailView`、`App` 三个组件，均无渲染期异常；
> 另用后端 `.venv` 跑了 12 项标签接口校验（改名改色、跨分类移动、系统分类 409、
> 分类非空 409、标签被引用 409、解除引用后可删），全部通过。
>
> **仍未做**：T6-10、T6-11 分享包界面——后端 `app/api/` 下没有任何 `share` 路由，
> `POST /api/share/export`、`/preview`、`/import` 全部不存在，前端无从对接。
> T6-12 的「库文件位置」「重建索引」同样缺 `/api/settings` 与重建路由，界面已占位并标注「待接口」。

**Alpha 一最小路径**：T6-01 → T6-02 → T6-03 → T6-04 → T6-05 → T6-07。T6-06 和 T6-08 解冻后插入。T6-09 不在 Alpha 一必需范围内——系统"未分类标签"分类和种子分类由后端预置，没有管理界面也能打标签。

---

## 2　任务详细卡

### T6-01　按冻结契约重写类型与 API 客户端

**目标**：让 `frontend/src/types/api.ts` 和 `api/client.ts` 与后端 domain 模型逐字段一致，后续所有界面工作都建立在正确的类型上。

**要改的文件**：`types/api.ts`、`api/client.ts`、`api/mock.ts`、`bridge/index.ts`、`views/EntryDetailView.vue`、`views/LibraryView.vue`、`components/EntryCard.vue`、`components/TagChip.vue`

**验收标准**：

- [ ] `Entry`：`id`、`share_id`、`title`、`type: EntryType`、`description: string | null`、`cover_path: string | null`、`created_at`、`updated_at`
- [ ] `EntryType` 为联合类型 `'game' | 'book' | 'video' | 'audio' | 'image' | 'model' | 'other'`
- [ ] `Resource`：`id`、`share_id`、`entry_id`、`file_name`、`extension`、`size_bytes`、`mtime_ns`、`sha256`、`availability: 'present' | 'missing'`（**不含 `path`**，契约明令不返回绝对路径）
- [ ] `ResourceList` 为 `{ items: Resource[]; total: number }`
- [ ] `TagCategory`：`id`、`name`、`color: string | null`、`sort_order`、`system_key: string | null`、`created_at`、`updated_at`
- [ ] `Tag`：`id`、`category_id`、`name`、`created_at`、`updated_at`（**没有 color，没有 rating_enabled**）
- [ ] `EntryTag`：`entry_id`、`tag_id`、`tag_name`、`category_id`、`rating: number | null`、`created_at`、`updated_at`
- [ ] 评分范围常量集中定义，取值 1–10
- [ ] 错误码写成常量联合类型，覆盖 `ENTRY_NOT_FOUND`、`TAG_CATEGORY_NOT_FOUND`、`TAG_NOT_FOUND`、`ENTRY_TAG_NOT_FOUND`、`TAG_CATEGORY_NAME_DUPLICATED`、`TAG_NAME_DUPLICATED`、`TAG_IN_USE`、`TAG_CATEGORY_NOT_EMPTY`、`SYSTEM_CATEGORY_PROTECTED`、`TAG_NAME_INVALID`、`TAG_CATEGORY_COLOR_INVALID`、`RATING_OUT_OF_RANGE`、`ENTRY_REVIEW_TOO_LONG`、`RESOURCE_*` 系列
- [ ] 每个已实现接口都有对应函数，路径与 `backend/app/api/README.md` 一致
- [ ] `npm run type-check` 无输出

**注意**：错误码是稳定标识，**判断分支一律用 `code`，不要用 `message`**（契约第 3.2 节明确要求）。

---

### T6-02　评分控件改为五星半星（10 档）

**目标**：`RatingStars.vue` 改为五星半星控件：每颗整星 2 分、半星 1 分，共 10 档，与 1–10 契约一致；提交值仍为整数。

**验收标准**：

- [ ] 组件重命名为 `RatingScale.vue`（原名会误导后来的人）
- [ ] 能选 1–10（五颗星，每颗左右各半），选中的档位高亮
- [ ] 点当前分数取消评分，提交 `null`
- [ ] `rating === null` 时显示"未评分"
- [ ] 界面可以显示半星，但提交值必须是整数（半星对应 1 分）
- [ ] 组件不自己发请求，只通过 `change` 事件向上报值（保持现有受控模式）
- [ ] 详情页里评分越界时，把后端 `RATING_OUT_OF_RANGE` 显示成提示

---

### T6-03　条目标签与评分面板

**目标**：详情页能添加标签、移除标签、给每个标签打 1–10 分。

**对应接口**：

| 操作 | 接口 |
|---|---|
| 读取条目已有关联 | `GET /api/entries/{id}/tags` |
| 添加标签 / 改评分 | `PUT /api/entries/{id}/tags/{tag_id}`，请求体 `{"rating": 9}` 或 `{"rating": null}` |
| 移除标签 | `DELETE /api/entries/{id}/tags/{tag_id}` |

**验收标准**：

- [ ] 详情页列出该条目所有标签，按分类分组显示，分组用分类的本地颜色
- [ ] "添加标签"从现有标签里挑，可跨分类搜索
- [ ] 添加标签允许只关联不评分（提交 `{"rating": null}`）
- [ ] `PUT` 是幂等更新：已有关系再次 `PUT` 只改评分，不报错
- [ ] 移除标签只删关系，标签定义仍在（`DELETE` 返回 204）
- [ ] 每个标签只有一个评分控件，**没有**每标签独立评价框（契约 2.6：标签不保存评价文字）
- [ ] 标签被别处引用时删除标签定义返回 409，界面提示而不是静默失败

**依赖**：T6-01、T6-02。标签列表可先用 T6-09 之前的种子数据（后端已预置"未分类标签"分类）。

---

### T6-04　条目表单与类型中文映射

**目标**：新建和编辑条目都用英文枚举提交、中文显示。

**对应接口**：`POST /api/entries`、`PATCH /api/entries/{id}`

**验收标准**：

- [ ] 类型下拉显示中文（游戏、书籍、影视、音频、图片、模型、其他），提交英文值
- [ ] 映射集中在一处常量表，不要散在组件里
- [ ] `title` 去空格后 1–200 字符，超长或为空时前端先拦
- [ ] `description` 最多 20000 字符，超长时提示
- [ ] 编辑时 `PATCH` 只发送改过的字段（契约：至少提供一个字段）
- [ ] 卡片、详情页、筛选器三处的类型文案共用同一张映射表

---

### T6-05　资源面板接 availability 与重新检测

**目标**：详情页资源列表改用 `availability` 判断状态，并支持重新检测和解除关联。

**对应接口**：

| 操作 | 接口 |
|---|---|
| 读取资源 | `GET /api/entries/{id}/resources` → `{items, total}` |
| 重新检测 | `POST /api/resources/{rid}/recheck` → 带 `changed` 标记 |
| 解除关联 | `DELETE /api/entries/{id}/resources/{rid}` → 204 |
| 关联新文件 | `POST /api/entries/{id}/resources`，body `{path, file_name?}` |

**验收标准**：

- [ ] `availability === 'present'` 正常显示，`'missing'` 显示"文件已失效"标记
- [ ] 失效资源旁有"重新检测"按钮，检测后 `changed === true` 时提示"状态已更新"
- [ ] 资源列表只显示 `file_name`、`extension`、`size_bytes`、`sha256`，**不显示也不拼接任何路径**
- [ ] `size_bytes` 为 null 显示 `—`，`sha256` 为 null 显示"未计算"
- [ ] 解除关联前二次确认，文案写清"只解除关联，不删除磁盘文件"
- [ ] `RESOURCE_ALREADY_LINKED`（409）显示"该文件已关联到此条目"
- [ ] `RESOURCE_FILE_MISSING`、`RESOURCE_PATH_NOT_ABSOLUTE`、`RESOURCE_NOT_FILE` 分别有可读提示

---

### T6-06　条目整体评价输入框（⛔ 等成员二）

**目标**：详情页提供一个整体评价输入框，写进 `entries.review`。

**对应接口**：`PATCH /api/entries/{id}`，body `{"review": "..."}`

**为什么被阻塞**：数据库有 `review` 列、契约第 3.1 节也定义了，但 `backend/app/domain/entry.py` 的 `EntryCreate`/`EntryUpdate`/`EntryRead` 都没这个字段，FastAPI 会把 `review` 直接丢掉，响应也不返回。

**先做的事**：给成员二开 Issue，要求三个模型各补 `review`（最多 10000 字符）和 `lifecycle_state`。界面可以先按契约写，等模型补上立刻能通。

**验收标准**：

- [ ] 一个条目只有一个评价输入框（契约 §8 对成员六的第一条）
- [ ] 最多 10000 字符，超出时前端拦住并提示
- [ ] 能清空评价，提交 `{"review": null}`
- [ ] 保存后不刷新整页，本地状态同步更新
- [ ] `ENTRY_REVIEW_TOO_LONG` 有对应提示

---

### T6-07　列表页接真实接口（⛔ 等成员四）

**目标**：`LibraryView.vue` 从 `GET /api/entries` 取真实数据，替换掉 mock。

**对应接口**：`GET /api/entries`

**查询参数**（`backend/app/api/README.md` 已冻结）：

| 参数 | 值 |
|---|---|
| `q` | 标题与简介关键词 |
| `type` | 可重复，英文枚举 |
| `tag_id` | 可重复 |
| `tag_mode` | `and` / `or`，默认 `and` |
| `rating_min` / `rating_max` | **1–10** |
| `sort` | `updated_desc`、`title_asc`、`rating_desc` |
| `page` / `page_size` | 默认 1 与 50 |

**要跟成员四确认的两件事**：

1. 列表项是否携带标签摘要（否则卡片上显示标签就得每条一次 `GET /entries/{id}/tags`，20 条就是 20 个请求）
2. `lifecycle_state=temporary` 的条目是否已在 SQL 层排除（契约 §4 第 14 条要求不出现在列表里）

**验收标准**：

- [ ] 关键词、单标签、多标签（与/或）、评分区间、排序、分页全部走真实查询参数
- [ ] 搜索保持 250ms 防抖
- [ ] 四种状态齐全：加载中、空、错误、有数据
- [ ] 分页能翻页，`total` 显示正确
- [ ] `USE_MOCK` 改为 `false`，并删除 `api/mock.ts`

---

### T6-08　桥接层对齐真实返回值（⛔ 等成员八）

**目标**：让 `bridge/index.ts` 与 `adapters/bridge.py` 的实际行为一致。

**已存在的差异**：

| 前端以为 | 桥实际返回 |
|---|---|
| `open_resource(id): Promise<void>` | `{ok: true}` 或 `{ok: false, error: "RESOURCE_NOT_FOUND"}` |
| 只有 `pick_files` / `open_resource` / `pick_package` | 还有 `pick_folder`、`choose_save_path`、`confirm_open_executable`、`reveal_resource` |
| `pick_package(): Promise<string \| null>` | Python 侧标注 `list[str]` 但取消时返回 `None` |

**另外**：`launcher.py` 创建窗口时没有传 `js_api=NativeBridge(...)`，必须由成员八补上，否则桌面窗口里所有桥方法都是 `undefined`。

**验收标准**：

- [ ] 桥返回结果为 `{ok, error?}` 时，前端把 `error` 按错误码转成提示
- [ ] 可执行文件（`.exe`/`.bat`/`.cmd`/`.lnk`）返回 `EXECUTABLE_CONFIRM_REQUIRED` 时弹二次确认，确认后调 `confirm_open_executable`
- [ ] 无桥环境（5173 浏览器）继续走退化分支，不崩
- [ ] 桌面窗口里 `npm run build` 后实机验证一次打开文件

---

### T6-09　标签分类与标签管理界面

**目标**：侧栏或独立页面能管理分类和标签（Alpha 二）。

**对应接口**：`/api/tag-categories` 四个 + `/api/tags` 四个，全部已实现。

**验收标准**：

- [ ] 分类可建、可改名、可改色、可调 `sort_order`
- [ ] `system_key === 'uncategorized'` 的分类不显示删除按钮，改名也禁用（`SYSTEM_CATEGORY_PROTECTED`）
- [ ] 删除仍有标签的分类返回 409，提示"该分类下还有标签"
- [ ] 标签按分类分组显示，可在分类内新建、改名、移到别的分类
- [ ] 分类内重名返回 `TAG_NAME_DUPLICATED`，提示明确
- [ ] 删除被条目使用的标签返回 `TAG_IN_USE`，提示"该标签仍被 N 个条目使用"
- [ ] 颜色只在本机使用，界面上注明"分类颜色不会出现在分享包中"

---

### T6-10　分享包导出界面（⛔ 等成员五）

**对应接口**：`POST /api/share/export`，body `{entry_ids, include_covers}`

**契约对成员六的要求**（tag-rating-contract §8）：

- [ ] 导出前可重新勾选要包含的标签
- [ ] 评价模式三选一：只带原评价（`original`）、只带新评价（`new`）、两者都带（`both`）
- [ ] 部分资源导出时可拆成单文件条目或一组文件
- [ ] 分享完成后询问"删除临时条目"还是"保存为本地条目"
- [ ] 保存路径通过桥的 `choose_save_path()` 取

---

### T6-11　分享包导入预览页（⛔ 等成员五）

**对应接口**：`POST /api/share/preview` → `POST /api/share/import`

**验收标准**：

- [ ] 选包走桥 `pick_package()`，不用 `<input type="file">`
- [ ] 预览页列出：将导入的条目、冲突项、缺失资源
- [ ] 每个导入标签可选择放入哪个本地分类，未选择默认"未分类标签"
- [ ] 冲突项可逐条选择跳过或覆盖
- [ ] **用户确认前不写库**（契约：导入分两步）
- [ ] 导入失败时不留下半截数据

---

### T6-12　设置页：库文件位置与重建索引（⛔ 等接口）

**对应接口**：**尚未定义**

数据层已就绪（`db/app_setting_repository.py`、`db/backup.py`），但一个路由都没有。需要先和成员一、成员二定：

- `GET /api/settings` 返回库文件位置、版本
- `PATCH /api/settings` 修改库文件位置
- `POST /api/library/rebuild-index` 重建标题与标签索引

**验收标准**（接口定下来后）：

- [ ] 显示当前 `library.db` 绝对路径（这个路径可以显示，和资源路径不同）
- [ ] 修改库位置前二次确认，提示会重启生效
- [ ] 重建索引显示进度或至少显示进行中状态
- [ ] 提供备份导出入口（`db/backup.py` 已支持）

---

### T6-13　统一控件样式

**目标**：把散落的手写 CSS 收进一套控件里，为后面所有页面打底。

**验收标准**：

- [ ] 按钮、输入框、下拉、弹窗、标签、卡片各有统一 class，写在 `style.css`
- [ ] 颜色全部取自 `:root` 变量，组件里不出现硬编码色值
- [ ] 焦点态、禁用态、错误态三种状态都有样式
- [ ] 组件库选型定下来后，用一次 `chore: 引入 xx 组件库` 提交切换

---

## 3　需要协调的事项

| 找谁 | 要什么 | 影响的任务 |
|---|---|---|
| 成员四 | `GET /api/entries` 的实现时间；列表项是否带标签摘要 | T6-07 |
| 成员二 | `EntryCreate`/`EntryUpdate`/`EntryRead` 补 `review` 和 `lifecycle_state` | T6-06 |
| 成员八 | `launcher.py` 挂 `js_api=NativeBridge(window)`；修 `pick_package` 返回类型 | T6-08 |
| 成员一 | 设置相关接口（库位置、重建索引）定义 | T6-12 |
| 成员五 | 分享包三个接口 + `docs/share-package-spec.md`；条目类型用英文枚举 | T6-10、T6-11 |

---

## 4　建议排期

| 时间 | 做什么 | 里程碑 |
|---|---|---|
| 第 1–2 天 | T6-01 重写类型与客户端（不做它后面全是返工） | Alpha 一 |
| 第 3 天 | T6-02 评分控件 + T6-04 类型映射 | Alpha 一 |
| 第 4–5 天 | T6-03 条目标签评分面板 | Alpha 一 |
| 第 6 天 | T6-05 资源面板 | Alpha 一 |
| 第 7 天 | T6-07 列表页（前提：成员四接口已上） | Alpha 一 |
| 第 2 周 | T6-09 标签管理、T6-13 控件样式、T6-06/T6-08 解冻后插入 | Alpha 二 |
| 第 3–4 周 | T6-10、T6-11 分享包界面、T6-12 设置页 | Alpha 二 |

**关键路径**：T6-01 是所有任务的前置，一天都不能拖。T6-07 被成员四卡着，建议第一天就在群里催，并且先按契约把界面写好、用 mock 跑通。

---

## 5　Beta 一阶段完成记录（2026-12-04）

计划文档表 6 给成员六的三项：删除确认流程、回收站界面、批量选择交互。

| 项 | 交付物 | 状态 |
|---|---|---|
| 删除确认流程 | `components/ResourceDeleteDialog.vue` + 详情页删除模式（逐文件勾选、全选、二次确认） | ✅ |
| 回收站界面 | `views/RecycleBinView.vue`（侧栏新增「回收站」） | ✅ |
| 批量选择交互 | 列表「批量」模式 + `components/BatchTagDialog.vue`（批量打标签、批量移出库） | ✅ |
| 最近删除记录 | `utils/recycleLog.ts`（本机日志，20 批上限） | ✅ |

对接的接口：`POST /api/resources/delete/preview`、`POST /api/resources/delete`；
错误码 `RESOURCE_DELETE_CONFIRM_REQUIRED`(400)、`RESOURCE_SHARED_CONFIRM_REQUIRED`(409) 都有针对性提示。

后端**没有**回收站列表/恢复接口，所以「回收站界面」是说明 + 最近删除记录 + 系统回收站恢复指引，
页面上明确写了"回收站由 Windows 管理，仓鼠盒不维护列表"。

验证：`vue-tsc` 0 错误；`vite build` JS 139.07 kB（gzip 49.54 kB）；
四个新组件 SSR 渲染无异常；安全删除链路 **17 项全通过**（含共享文件检测与两种确认错误码）。

**未做**（超出 Beta 一范围或依赖他人）：回收站恢复、条目级批量接口、缩略图。

**跨模块问题**（记录给对应负责人，我没有改动）：`backend/app/adapters/bridge.py` 的
`list(result)` 会把单路径拆成字符；`desktop/launcher.py` 端口被占用时抛原始 traceback。
详见 `docs/m6-test-report.md` 第八节。

### 界面调整（同日）

| 项 | 改动 | 文件 |
|---|---|---|
| 侧栏 | 只列分类，点击展开标签；分类与标签都按拼音首字母排序；选中标签自动展开所在分类 | `App.vue` |
| 标签按钮 | 分类颜色从"小圆点"改为**整个按钮的左半圆** | `TagChip.vue`、`TagPicker.vue` |
| 评分 | 10 个数字方块 → **五颗星形的十分控件**（每颗左右各一档） | `RatingScale.vue` |

半星最初用 `width: 50%` 裁剪不生效（`inset: 0` 的 left/right 把宽度约束死），
改用 `clip-path: inset(0 50% 0 0)` 后正确。验证方式为无头 Edge 截图 + 像素统计。
