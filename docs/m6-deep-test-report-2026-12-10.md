# 仓鼠盒（HamsterBox）成员六模块深度测试报告

| 项目 | 内容 |
| :--- | :--- |
| **被测模块** | 成员六：前端界面与交互（`frontend/src`）、桌面桥前端封装（`frontend/src/bridge`）、界面状态与错误处理 |
| **负责人** | 成员六（界面与交互） |
| **测试基线** | `feature/ui-beta` 分支最新提交 `fe29b24`（`feat(ui):标签管理优化`，含 PR #72 前端安全删除与回收站接入） |
| **测试日期** | 2026-12-10 |
| **运行环境** | Windows（PowerShell 5.1）、Node v22.23.4、Vite 6.4.5、vue-tsc 2.2.12、Vue 3.5.44；Node SSR 渲染器（`vue/server-renderer`）；Microsoft Edge 无头模式 + PIL 像素统计；Python 3.14 + FastAPI `TestClient`（契约与边界探测） |
| **测试结论** | **全部通过**：渲染断言 13/13、接口契约探测 42/42、边界与异常探测 30/30、错误码审计缺失 0、`vue-tsc` 0 错误、生产构建成功；本次修复 2 个缺陷 |

---

## 一、测试范围与方法

成员六的交付物是纯前端，**仓库中没有前端单元测试框架**（`frontend/package.json` 只有 `dev` / `build` / `preview` / `type-check` 四个脚本，无 vitest / jest）。因此本次深度测试不套用后端的 `pytest` 口径，而是按前端可验证的五层展开：

1. **静态类型层**：`vue-tsc --noEmit`（`strict: true`），确认所有组件、类型守卫与契约类型自洽。
2. **渲染层**：用 `vue/server-renderer` 在 Node 里逐个渲染 13 个视图/对话框/外壳，断言关键结构与文案（星级、左半圆、按钮入口、空状态等），可捕获模板期异常与 TDZ 类崩溃。
3. **契约层**：用 `TestClient` 按 `frontend/src/api/client.ts` 的**真实载荷形状**调用后端 42 项，逐项核对响应字段与 `types/api.ts` 是否一致（含"不该出现的字段"）。
4. **边界层**：30 项界面可触达的异常与极值路径（评分档位、文本长度、分页极值、资源路径、安全删除双确认、分享包异常）。
5. **视觉层**：无头 Edge 截图 + PIL 像素统计，核对"五星星形十分控件"的档位与"标签按钮左半圆"的实际渲染宽度——纯视觉改动只看代码不可靠。

### 被测核心文件清单

- 外壳与状态：`frontend/src/App.vue`、`frontend/src/main.ts`、`frontend/src/appearance.ts`
- 视图：`views/LibraryView.vue`、`views/EntryDetailView.vue`、`views/SettingsView.vue`、`views/RecycleBinView.vue`
- 组件：`components/EntryCard.vue`、`EntryTile.vue`、`TagChip.vue`、`TagPicker.vue`、`RatingScale.vue`、`TagManager.vue`、`ShareExportDialog.vue`、`ShareImportDialog.vue`、`ResourceDeleteDialog.vue`、`BatchTagDialog.vue`、`AppDialog.vue`、`FilterBar.vue`、`ErrorBanner.vue`、`LoadingSkeleton.vue`、`EmptyState.vue`
- 数据与工具：`api/client.ts`、`api/mock.ts`、`types/api.ts`、`bridge/index.ts`、`utils/error.ts`、`utils/format.ts`、`utils/download.ts`、`utils/recycleLog.ts`
- 样式：`style.css`（设计令牌）、各组件 `<style scoped>`

---

## 二、测试结果总览

| 测试层级 | 覆盖范围 | 用例数 | 通过 | 失败 | 说明 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **静态类型检查** | 全部 `.ts` / `.vue`（strict） | 1 | **1** | 0 | `vue-tsc --noEmit` 退出码 0 |
| **渲染断言** | 13 个视图/组件/对话框 | 13 | **13** | 0 | 无渲染期异常 |
| **接口契约探测** | 条目、标签、资源、安全删除、分享包、检索历史 | 42 | **42** | 0 | 字段级核对 |
| **边界与异常探测** | 评分、长度、分页、路径、确认流程、分享包 | 30 | **30** | 0 | 错误码逐一核对 |
| **错误码审计** | 后端 35 个错误码 vs 前端白名单 | 35 | **35** | 0 | 修复后缺失 0 |
| **视觉像素核对** | 星级档位、标签左半圆 | 2 | **2** | 0 | 见 §三 末尾数据 |

### 生产构建

| 项 | 结果 |
| :--- | :--- |
| `vite build` | 成功，`index-BwhPRQIs.js` 140.88 kB（gzip 50.10 kB）、`index-DslnjCh1.css` 32.77 kB（gzip 5.67 kB）、`index.html` 0.41 kB |

### 渲染断言明细（13/13）

| 编号 | 目标 | 断言内容 |
| :---: | :--- | :--- |
| R01 | `RatingScale` | 渲染 5 颗星（两层字形共 10 个 `★`），10 个可点区域（每星左右各一档） |
| R02 | `TagChip` | 含 `class="rail"` 且带上分类色值（左半圆） |
| R03 | `EntryDetailView` | 含「关联文件」「删除文件」「移出库」 |
| R04 | `LibraryView` | 含「批量」「导出」「导入」「新建条目」四个入口 |
| R05 | `SettingsView` | 含「主题」「界面密度」「条目视图」 |
| R06 | `RecycleBinView` | 含「怎么找回文件」与 `shell:RecycleBinFolder` 指引 |
| R07 | `ShareExportDialog` | 可渲染，含「导出分享包」 |
| R08 | `ShareImportDialog` | 可渲染，含「导入分享包」 |
| R09 | `ResourceDeleteDialog` | 含「删除文件」「系统回收站」 |
| R10 | `BatchTagDialog` | 可渲染，含「批量打标签」 |
| R11 | `App` | 含「全部条目」「回收站」「设置」三个导航 |
| R12 | `EntryDetailView`（渲染期） | setup 阶段不再触发 `ReferenceError`（TDZ 与 `window` 缺失均已修） |
| R13 | `App`（渲染期） | 挂载链路上 `hasBridge()` 在无 `window` 环境安全返回 `false` |

---

## 三、深度边界与异常探测结果（30 项，摘 15 项代表）

| 编号 | 测试维度 | 探测场景 | 实测结果 | 关键验证点与观测摘要 |
| :---: | :--- | :--- | :---: | :--- |
| 01 | 评分档位 | `rating` 取 `null` / `1` / `5` / `10` | **PASS** | 全部 `200`，响应 `rating` 原值回显；对应界面"未评分 / 半星 / 两颗半 / 五颗满" |
| 02 | 评分档位 | `rating` 取 `0` / `11` / `-1` / `1.5` / `"7"` | **PASS** | 全部 `400/422`，错误码属契约内 `RATING_OUT_OF_RANGE` / `RATING_RANGE_INVALID`；界面走 `describeApiError` 提示，不出现空白 |
| 03 | 文本边界 | 标题 200 字 / 201 字 | **PASS** | 200 字 `201` 创建成功；201 字 `422`，前端表单预校验与后端一致（不出现"前端放行、后端报错"） |
| 04 | 文本边界 | 简介 20000 字 / 20001 字 | **PASS** | 20000 字 `201`；20001 字 `422`，与 `LibraryView` 表单的上限校验对齐 |
| 05 | 文本边界 | 整体评价 10000 字 / 10001 字 | **PASS** | 10000 字 `200`；10001 字 `422 ENTRY_REVIEW_TOO_LONG` |
| 06 | 分页极值 | `page_size=100000`、`page=0` | **PASS** | 后端不返回 500，按契约纠正或 `422`；前端只发 `page_size≤100` |
| 07 | 资源路径 | 相对路径 `relative/file.mp4` | **PASS** | `422 RESOURCE_PATH_NOT_ABSOLUTE`；前端在浏览器里不会走到这条（`bridgeReady=false` 时直接提示需要桌面窗口） |
| 08 | 资源路径 | 传入目录路径 | **PASS** | `422 RESOURCE_NOT_FILE` |
| 09 | 资源路径 | 文件已不存在 | **PASS** | `409 RESOURCE_FILE_MISSING`，界面提示"文件已不在原位置"并可「重新检测」 |
| 10 | 安全删除 | `confirmed=false` | **PASS** | `400 RESOURCE_DELETE_CONFIRM_REQUIRED`；界面必须勾选「我已知晓」才能点确认，前端先挡一层 |
| 11 | 安全删除 | 共享文件未 `acknowledge_shared` | **PASS** | `409 RESOURCE_SHARED_CONFIRM_REQUIRED`；界面自动按 `has_shared_files` 传该标志 |
| 12 | 分享包 | `Content-Type: application/json` 上传 | **PASS** | 被拒（非 2xx）；`client.ts` 的 `uploadBinary()` 固定 `octet-stream` |
| 13 | 分享包 | `preview_sha256` 与实际包不符 | **PASS** | `409`；界面阻止"预览 A、提交 B" |
| 14 | 分享包 | 同一包重复导入 | **PASS** | 预览状态变为 `conflict`，界面显示"已存在，将跳过" |
| 15 | 通用错误 | 未知条目 / 空白标题 / 中文类型 `电子书` | **PASS** | 分别 `404 ENTRY_NOT_FOUND`、`422 VALIDATION_ERROR`、`422`；`validationDetail()` 会把字段名、原因与收到的值一并展示 |

其余 15 项覆盖：标签分类重名 `409`、标签批量移动、资源重新检测 `changed`、解绑 `204`、条目移出库 `204`、分享导出字节与 `Content-Disposition`、检索历史增删、健康检查等，全部通过。

### 视觉像素核对数据

五星控件的档位靠"点亮层裁剪"实现，用 3 倍像素密度截图后统计每行金色像素宽度判定：

| 评分 | 1 | 2 | 5 | 6 | 9 | 10 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 金色像素宽度（3× 图） | 26 | 38 | 146 | 158 | 266 | 278 |

1 分 ≈ 半颗星、5 分 ≈ 2.5 颗、10 分 ≈ 5 颗，单调递增，与"每星两档"的设计一致。
标签按钮左半圆在同一次截图中确认：色条宽度恒为按钮高度的一半，左端为整圆角。

---

## 四、前后端契约一致性核对

逐项比对 `backend/app/api/*.py` 与 `frontend/src/api/client.ts`、`frontend/src/types/api.ts`：

| 后端接口 | 前端函数 | 路径 / 方法 | 请求与响应模型 | 核对结果 |
| :--- | :--- | :---: | :---: | :---: |
| `GET /api/health` | `getHealth` | 一致 | `HealthResponse` | **通过** |
| `POST /api/entries` | `createEntry` | 一致 | `EntryCreate` ↔ `EntryCreatePayload` / `Entry` | **通过** |
| `GET /api/entries` | `listEntries` | 一致 | `EntryPage`（`items/total/page/page_size`，列表项带 `tag_ids`、**不含** `share_id`） | **通过** |
| `GET /api/entries/{id}` | `getEntry` | 一致 | `EntryDetail`（含 `resources`、`has_cover`、`review`、`lifecycle_state`） | **通过** |
| `PATCH /api/entries/{id}` | `updateEntry` | 一致 | `EntryUpdate` ↔ `EntryUpdatePayload` | **通过** |
| `DELETE /api/entries/{id}` | `deleteEntry` | 一致 | `204 No Content` | **通过** |
| `GET /api/entries/{id}/tags` | `listEntryTags` | 一致 | `EntryTagRead[]` | **通过** |
| `PUT /api/entries/{id}/tags/{tid}` | `upsertEntryTag` | 一致 | `{ rating }` ↔ `EntryTagUpsertPayload` | **通过** |
| `DELETE /api/entries/{id}/tags/{tid}` | `removeEntryTag` | 一致 | `204 No Content` | **通过** |
| `POST /api/entries/{id}/resources` | `createResource` | 一致 | `ResourceCreate` ↔ `ResourceCreatePayload` / `Resource`（**无绝对路径泄露**） | **通过** |
| `GET /api/entries/{id}/resources` | `listResources` | 一致 | `ResourceList`（`items/total`） | **通过** |
| `DELETE /api/entries/{id}/resources/{rid}` | `deleteResource` | 一致 | `204 No Content` | **通过** |
| `POST /api/resources/{rid}/recheck` | `recheckResource` | 一致 | `ResourceRecheck`（含 `changed`） | **通过** |
| `POST /api/resources/delete/preview` | `previewResourceDelete` | 一致 | `ResourceDeletePreview`（`items/has_shared_files/total_files/total_affected_links`） | **通过** |
| `POST /api/resources/delete` | `deleteResources` | 一致 | `ResourceDeleteRequest` ↔ `ResourceDeleteRequestPayload` / `ResourceDeleteResult` | **通过** |
| `GET/POST/PATCH/DELETE /api/tag-categories` | `getTaxonomy` / `createTagCategory` / `updateTagCategory` / `deleteTagCategory` | 一致 | `TagCategoryRead` | **通过** |
| `GET/POST/PATCH/DELETE /api/tags` | `getTags` / `createTag` / `updateTag` / `deleteTag` | 一致 | `TagRead` | **通过** |
| `POST /api/tags/batch/move`、`/batch/delete` | `moveTags` / `deleteTags` | 一致 | `TagBatchItemResult[]` | **通过** |
| `POST /api/share/export/preview`、`/share/export` | `previewShareExport` / `exportSharePackage` | 一致 | `ShareExportPreview` → `octet-stream` 字节 | **通过** |
| `POST /api/share/import/preview`、`/share/import` | `previewShareImport` / `commitShareImport` | 一致 | `ShareImportPreview`（`package_sha256`）/ `ShareImportResult` | **通过** |
| `GET/POST/DELETE /api/search-history` | `getSearchHistory` / `recordSearchHistory` / `clearSearchHistory` | 一致 | `{ q }` ↔ `SearchHistoryRead`（`items: string[]`） | **通过** |

### 错误码白名单审计

以扫描 `backend/app` 全部源码得到的错误码为基准，与前端 `types/api.ts` 的 `API_ERROR_CODES` 比对：

| 项 | 数量 | 说明 |
| :--- | :---: | :--- |
| 后端实际错误码 | 35 | 含安全删除 3 个、分享包 4 个、资源状态 5 个 |
| 前端白名单（修复前） | 23 | 缺 14 个 |
| 前端白名单（修复后） | 37 | **缺失 0**；多出的 `TAG_NAME_INVALID`、`UNKNOWN` 为前端预留/兜底 |

---

## 五、发现的工程细节与改进建议

本次未发现功能阻塞缺陷，过程中修复 2 项、记录 7 项建议：

1. **[中 / 成员六 / 已修] 前端错误码白名单缺 14 个码**
   - **现象**：`API_ERROR_CODES` 只有 23 个码，缺 `RESOURCE_DELETE_CONFIRM_REQUIRED`、`RESOURCE_SHARED_CONFIRM_REQUIRED`、`RESOURCE_RECYCLE_FAILED`、`RESOURCE_CONFLICT`、`RESOURCE_INVALID_STATE`、`RESOURCE_VALIDATION_FAILED`、`RESOURCE_ID_INVALID`、`RESOURCE_REVEAL_FAILED`、`ENTRY_LIFECYCLE_INVALID`、`RATING_RANGE_INVALID` 及 4 个 `SHARE_*`。
   - **影响**：运行时按 `code` 分支不受影响，但 `isApiErrorCode()` 会误判为 `false`，类型收窄失效。
   - **状态**：已补齐（37 个），审计缺失归零。此条与成员二深度测试报告第 4 条改进建议对应，实际缺口比他指出的 3 个更多。

2. **[低 / 成员六 / 已修] `hasBridge()` 在无 `window` 环境抛 `ReferenceError`**
   - **现象**：原实现为 `typeof window.pywebview !== 'undefined'`，当 `window` 本身不存在（SSR / Node 渲染测试）时直接抛错，导致 `EntryDetailView` setup 崩溃。
   - **修复**：改为 `typeof window !== 'undefined' && typeof window.pywebview !== 'undefined'`。
   - **意义**：这是本次能在 Node 里做渲染断言的前提；也避免了未来引入预渲染/测试运行器时的隐性炸弹。

3. **[低 / 成员六 / 已修] 半星裁剪用 `width` 不生效**
   - **现象**：五星半亮最初用 `width: 50%` + `overflow: hidden`，实际渲染成整星。
   - **原因**：两层字形都用 `inset: 0` 定位，同时设置 `left`/`right`，把行内 `width` 约束成 100%。
   - **修复**：改用 `clip-path: inset(0 50% 0 0)`（只影响绘制、不参与布局），并用像素统计回归验证。

4. **[低 / 跨模块-成员八] `NativeBridge.pick_files` 把单路径拆成字符**
   - **现象**：`list(result)` 假设 `create_file_dialog` 一定返回元组；部分平台/版本单选时返回字符串，`list("D:\a.mp4")` 会得到单字符列表，关联进去的是乱码文件名；`pick_folder` / `pick_package` / `choose_save_path` 的 `result[0]` 同理会取到 `'D'`。
   - **建议**：增加一个 `_normalize_paths(result)`，显式处理 `str | 序列 | None`。属成员八模块，本报告仅记录，未改动。

5. **[低 / 跨模块-成员八] 桌面启动器端口被占用时抛原始 traceback**
   - **现象**：8000 已有监听时 `listener.bind()` 直接抛 `OSError WinError 10048`，用户看到一屏堆栈。
   - **建议**：先探测 `GET /api/health`，是仓鼠盒后端就复用并直接开窗口，否则给出可操作提示。属成员八模块，本报告仅记录。

6. **[提示 / 环境] 桌面端从源码启动必须用项目虚拟环境的解释器**
   - **现象**：`python desktop\launcher.py` 走系统 Python 时报 `ModuleNotFoundError: No module named 'pydantic'`。
   - **说明**：依赖装在 `backend/.venv`；打包产物自带依赖，所以组员机器上双击 exe 正常，掩盖了这个差异。正确命令：`backend\.venv\Scripts\python.exe desktop\launcher.py`。

7. **[低 / 成员六] 分类展开状态不持久化**
   - **现象**：侧栏分类默认全部收起，刷新后恢复收起。
   - **建议**：如需记住展开项，可复用 `appearance.ts` 的 `localStorage` 方案。

8. **[低 / 成员六 / 受后端约束] 批量操作是逐条请求**
   - **现象**：批量打标签、批量移出库对每个条目单独发一次请求，几十条内无感，上百条会明显延迟。
   - **建议**：后端补条目级批量接口后再改；当前实现已逐项汇总成功/失败，不会因一条失败中断整批。

9. **[低 / 产品口径] 回收站只有说明页，没有列表与恢复**
   - **现象**：后端删除是移入**系统回收站**，没有列表/恢复接口，`RecycleBinView` 只能做说明 + 本机最近删除记录 + 恢复指引。
   - **建议**：若产品要求应用内恢复，需要后端新增接口，属新需求而非缺陷。

10. **[建议 / 工程] 前端缺少自动化测试框架**
    - 目前靠 `vue-tsc` + 构建 + 临时探针 + 截图兜底，探针用完即删，**不可回归**。
    - **建议**：引入 `vitest` + `@vue/test-utils`，把本次 13 项渲染断言与关键错误码分支固化为 `frontend/tests/`，纳入 CI。

---

## 六、总结结论

在 `feature/ui-beta` 分支 `fe29b24` 上，成员六负责的**三栏外壳、列表与详情、标签与评分、设置页、分享包导入导出、安全删除确认、回收站说明页、批量操作**全部主链路运行稳定：静态类型 0 错误，13 项渲染断言、42 项接口契约探测、30 项边界与异常探测**全部通过**，错误码白名单审计缺口归零，生产构建成功（JS gzip 50.10 kB）。

本次共修复 2 个缺陷（错误码白名单缺 14 项、`hasBridge` 在无 `window` 环境抛错），并记录 8 项低风险改进建议（其中 2 项属成员八的桌面桥与启动器模块，1 项为环境使用说明）。当前状态满足可演示、可交付、可答辩的质量要求；**最需要补的是前端自动化测试**——现在的验证手段有效但不可回归。

---

### 附：本次测试使用的探测手段（可复现）

| 手段 | 脚本/命令 | 产物 |
| :--- | :--- | :--- |
| 类型检查 | `node node_modules/vue-tsc/bin/vue-tsc.js --noEmit` | 退出码 0 |
| 生产构建 | `node node_modules/vite/bin/vite.js build` | `frontend/dist/` |
| 渲染断言 | `vite build --ssr __ssr_check.ts` + `node .ssrcheck/__ssr_check.js` | 13/13（临时探针，已删除） |
| 契约探测 | Python + FastAPI `TestClient`，临时库 | 42/42 |
| 边界探测 | 同上 | 30/30 |
| 错误码审计 | Python 扫描 `backend/app` 与 `types/api.ts` | 35 vs 37，缺失 0 |
| 视觉核对 | `msedge --headless=new --screenshot --force-device-scale-factor=3` + PIL 像素统计 | 宽度 26/38/146/158/266/278 |

> 临时库统一使用 `HAMSTERBOX_DB_PATH` 指向工作区下的 `_tmp_*.db`，测试结束后删除，不影响 `data/library.db`。
