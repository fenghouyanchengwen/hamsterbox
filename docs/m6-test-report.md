# 成员六 Alpha 阶段测试报告

| 项目 | 内容 |
|---|---|
| 范围 | 界面与交互：三栏布局、条目卡片、详情、标签评分、资源列表、空态与错误态、桌面桥调用 |
| 负责人 | 成员六 |
| 版本 | v0.2.0（Alpha 第二阶段） |
| 最后更新 | 2026-12-19 |
| 关联 Issue | 待补（任务卡见 `docs/member6-tasklist.md` 的 T6-01） |

## 一、测试环境与方法

| 项目 | 内容 |
|---|---|
| 操作系统 | Windows 11 |
| 运行时 | Node.js 22.23.4 |
| 框架 | Vue 3.5.44 + TypeScript 5.9.3 + Vite 6.4.5 |
| 容器 | 浏览器（Chrome/Edge）开发；PyWebView + WebView2 发布 |
| 构建 | `vite build`（只编译）+ `vue-tsc --noEmit`（类型检查） |
| 执行命令 | `npm run type-check`、`npm run build`、`npm run dev` |

测试分三层：

1. **静态检查**：`vue-tsc --noEmit` 全量类型检查，`tsconfig` 开启 `strict: true`。
2. **构建验证**：`vite build` 产物与包体体积。
3. **约定符合性检查**：用文本检索核对协作约定里"组件不许直接写 fetch""不写绝对地址"等硬规则。

当前结果：类型检查 **0 错误**；构建 **51 模块通过**；约定检查 4 项全部为 0 违规。

**方法局限（必须说明）**：前端没有自动化测试框架（见 B7），本报告中的交互场景**未经浏览器手工实测**，只有代码走查与静态验证作为依据。列表页依赖的 `GET /api/entries` 尚未实现（见 B6），四种状态目前只能在演示数据下呈现，真实链路的场景要等接口上线后复测。

### 约定符合性检查

| 检查项 | 期望 | 实测 |
|---|---|---|
| 组件内直接写 `fetch` | 只允许 `api/client.ts` | ✅ 仅 `client.ts` 一处 |
| 源码内硬编码后端绝对地址 | 0 处 | ✅ 0 处（仅注释提到开发地址） |
| 类型逃逸 `: any` | 0 处 | ✅ 0 处 |
| 遗留 `console.log` | 0 处 | ✅ 0 处 |

## 二、Bug List（v0.2.0）

### B1　开发服务器只绑 IPv6，按文档访问 `127.0.0.1` 打不开

- **现象**：`npm run dev` 后 Vite 打印 `Local: http://localhost:5173/`，按其提示访问正常；但项目文档、代理和桌面窗口用的都是 `127.0.0.1`，打开 `http://127.0.0.1:5173` 报"无法连接到远程服务器"。
- **验证方式**：分别用旧写法与新配置启动开发服务器，查实际监听地址并对两个主机名各发一次请求。

  | 配置 | 实际监听 | `localhost:5173` | `127.0.0.1:5173` |
  |---|---|---|---|
  | 默认不写 `host`（原状） | `::1` | HTTP 200 | **连接失败** |
  | `host: '127.0.0.1'`（现配置） | `127.0.0.1` | HTTP 200 | HTTP 200 |

- **影响**：高。照着文档操作必失败，且现象是浏览器级"连不上"，新手很难联想到 IPv6。
- **原因**：本机 `localhost` 解析顺序为 `::1` → `127.0.0.1`；Vite 默认 `host: 'localhost'`，Node 监听时只取解析结果的第一个地址，于是只绑 IPv6 回环。
- **附带风险**：`localhost:5173` 与 `127.0.0.1:5173` 属于两个不同 origin，`localStorage`、缓存互不相通；桌面版 `127.0.0.1:8000` 又是第三个。当前未使用存储所以无感，接设置页后会表现为"设置丢失"。
- **状态**：已修复。`vite.config.ts` 显式 `host: '127.0.0.1'`，并开启 `strictPort: true`（端口占用时直接报错，不再静默换 5174）。已在 `docs/frontend-guide.md` 补"统一用 127.0.0.1"一节，防止后人删掉该行。
- **归属**：成员六。

### B2　前端类型与后端契约整体不一致

- **现象**：前端使用 `cover`、`summary`、`exists`，后端返回 `cover_path`、`description`、`availability`；评分路径用 `/entries/{id}/ratings/{tag_id}`，实际为 `/entries/{id}/tags/{tag_id}`；标签是单层 `Tag{color, rating_enabled}`，后端是「分类 → 标签」两级；评分范围前端 1–5，后端 1–10。
- **依据**：`docs/api/entries-resources.md`、`docs/tag-rating-contract.md`（2026-11-01 冻结）。
- **影响**：高。关闭 Mock 后卡片无封面无简介、缺失标记失效、评分写入 404，属联调阻塞项。成员四的测试报告已作为 B3 记录同一问题。
- **原因**：前端骨架写于 10 月 31 日，后端在 11 月 2 日与 11 月 7 日两次冻结契约，未同步。
- **状态**：已修复（T6-01，2026-11-09）。类型、客户端、演示数据、桥封装、组件与视图全部按新契约重写，`vue-tsc` 与 `vite build` 均通过。**代码仍在 `feature/ui-whole-interact` 分支未提交**。
- **归属**：成员六；`EntryRead` 的对外字段需成员二确认。

### B3　评分口径 1 至 5 与 1 至 10 并存

- **现象**：契约、数据库约束、接口校验均为 1 至 10，前端源码已改为 1 至 10（`RATING_MIN` / `RATING_MAX` 常量、`RatingScale` 十档控件）。
- **验证方式**：全仓检索"1 至 5""1-5 分""五颗星"。
- **结果**：源码 0 处。残留仅出现在迁移脚本的降级注释（`0002_tag_category_review.py`）和"已从 1 至 5 改为 1 至 10"的说明性文字中，属历史说明，不影响行为。
- **影响**：低。前端已无实际冲突，风险在文档口径。
- **状态**：前端已修复；文档口径统一仍待处理（对应成员四报告的 B4）。
- **归属**：成员六已改代码，文档由成员三、成员四收口。

### B4　桌面版加载的是陈旧构建产物

- **现象**：`frontend/dist` 为 2026-11-02 生成，而源码在 2026-11-09 之后又有多轮改动。旧包内的条目类型仍是中文（`电子书` 等），字段仍是 `summary`，且不含 `availability`、`cover_path`。
- **实际后果（2026-11-25 实测）**：在桌面版新建条目返回 `422 VALIDATION_ERROR`。后端 `details.errors` 指明 `loc: ["body","type"]`、`input: "电子书"`，而契约只接受 `game`/`book`/`video`/`audio`/`image`/`model`/`other`。**后端行为正确，是旧构建产物在发过期载荷。**
- **影响**：中高。`python desktop/launcher.py` 打开的是六天前的界面，演示或验收会看到与源码完全不符的页面，并伴随接口 422。
- **原因**：`dist` 不进版本库，也没有任何机制提示它已过期。
- **状态**：已缓解（2026-11-25 重新构建，新产物 `index-BYR6vCei.js`，包内已无中文类型与 `summary`）。**流程风险仍在**：没有机制阻止下次再犯。
- **归属**：成员六（重新构建）+ 成员八（在启动脚本或 README 里加产物过期提示）。

### B5　桌面桥未挂载，原生能力在桌面版全部不可用

- **现象**：`desktop/launcher.py` 创建窗口时未传 `js_api=NativeBridge(...)`，`window.pywebview` 为 `undefined`；`adapters/bridge.py` 的 `_resolve_path` 仍是占位实现（`...`）。
- **影响**：高。选文件、打开资源、定位文件、另存为全部不工作，"关联本地文件"这条主链在桌面版断开。
- **状态**：已修复（2026-11-26）。`launcher.py` 已通过 `js_api=bridge` 挂载
  `NativeBridge`（PR #49），`_resolve_path` 改为调用 `ResourceService.resolve_path`。
  前端桥按后端真实的 6 个方法收敛，并删除了后端已不存在的 `confirm_open_executable`
  （可执行文件确认改由后端原生对话框完成）。
- **归属**：成员八（挂载）+ 成员七/二（路径解析）。

### B6　列表接口缺失，列表页只能跑演示数据

- **现象**：`GET /api/entries` 未实现，`LibraryView` 的搜索、标签筛选、排序、分页只能作用于 `api/mock.ts` 的演示数据。
- **影响**：高。Alpha 一"关键词与单标签都能搜到目标条目"这条验收在当前代码下无法真实复现。
- **状态**：已修复（2026-11-26）。`GET /api/entries` 已由成员四实现（`entry_search.py`），
  `USE_MOCK` 置为 `false`，列表页走真实查询；参数与后端一致，18 项串联验证中列表/关键词/
  类型筛选/标签+评分筛选/排序/分页全部通过。
- **归属**：成员四；列表项是否携带标签摘要仍待确认（见 B8）。

### B7　前端没有任何自动化测试

- **现象**：`package.json` 无 vitest / playwright / jest / cypress，回归全靠手工点击。
- **影响**：中。本轮契约对齐涉及 15 个文件，只能靠类型检查兜底，行为回归无法自动发现。
- **状态**：未修复。已把 `vue-tsc` 接入为 `npm run type-check`，属最低限度的自动检查。
- **归属**：成员六（组件单测）+ 成员八（e2e 框架选型）。

### B8　列表卡片不显示标签，存在 N+1 隐患

- **现象**：条目卡片只有标题、类型、简介、更新时间，没有标签。
- **原因**：列表接口未定义是否返回标签摘要；若逐条请求 `/entries/{id}/tags`，20 张卡片会产生 20 个请求。
- **影响**：低（信息缺失），但决策错误会带来性能问题。
- **状态**：已记录，待成员四确认后决定是"接口带摘要"还是"卡片不显示标签"。
- **归属**：成员六 + 成员四。

### B9　响应中的 `cover_path` 泄露本地绝对路径

- **现象**：`EntryRead` 返回 `cover_path`，值为用户磁盘完整路径。
- **依据**：`docs/tag-rating-contract.md` §3.1 要求该字段仅后端使用，不在响应中泄露。
- **影响**：中（隐私）。与成员四报告的 B1 为同一问题。
- **前端处置**：已不使用该字段渲染封面（本地路径在 http 页面里本就加载不了），卡片改用首字渐变占位，未扩大暴露面。
- **状态**：后端未修复。前端已规避。
- **归属**：成员二、成员四。

### B10　422 只显示"请求字段校验失败"，看不到具体字段

- **现象**：新建条目校验失败时，界面只有一句「请求字段校验失败（VALIDATION_ERROR）」，用户与开发者都无法判断是哪个字段错了。
- **依据**：后端 `validation_error_handler` 已把 Pydantic 的原始错误放进 `details.errors`（形如 `[{loc: ["body","type"], msg: "...", input: "..."}]`），信息是有的，前端没展示。
- **影响**：中。这正是 B4 被误判成"后端有问题"的直接原因——提示里看不出是 `type` 收到中文值。
- **状态**：已修复（2026-11-25）。`utils/error.ts` 新增 `validationDetail()`，422 时把字段名、原因与收到的值一并显示，例如「字段 type：Input should be 'game', 'book'…，收到 "电子书"」。
- **归属**：成员六。

## 三、场景测试

以下为按当前代码写就的验收用例。**"实际结果"一栏区分"静态通过"与"未实测"**，未实测项依赖 `GET /api/entries` 或桌面桥。

### 场景一：新建条目后立刻在列表与详情中看到它

| 项目 | 内容 |
|---|---|
| 典型用户 | 刚整理完一部作品，想马上录入的仓鼠型用户 |
| 用户需求 | 填标题和类型就够了，不想被强制填一堆字段 |
| 前置条件 | 后端已启动，库内已有若干条目 |
| 操作步骤 | 1. 点「新建条目」；2. 输入标题、选择类型「书籍」；3. 点「创建」 |
| 预期结果 | 表单收起；列表刷新并多出该条目；详情栏自动打开该条目；类型显示为中文「书籍」 |
| 实际结果 | 静态通过（`createEntry` → 重新 `load` → `emit('select')` 链路完整），浏览器未实测 |
| 备注 | 标题为空或超过 200 字时前端先拦下；提交的是英文枚举 `book` |

### 场景二：给条目打 1 至 10 分并观察控件回显

| 项目 | 内容 |
|---|---|
| 典型用户 | 想按自己的维度给作品打分的用户 |
| 用户需求 | 一个标签一个分数，能改能取消，不想填评价文字 |
| 前置条件 | 条目已关联至少一个标签 |
| 操作步骤 | 1. 打开条目详情；2. 在某个标签后点刻度「7」；3. 再点一次「7」 |
| 预期结果 | 第一次点后 1–7 档全部高亮；第二次点后全部熄灭并显示「未评分」；后端分别收到 `{rating: 7}` 与 `{rating: null}` 的 PUT |
| 实际结果 | 静态通过（`upsertEntryTag` 幂等更新），浏览器未实测 |
| 备注 | `PUT` 是幂等语义，重复点击不会产生重复关系 |

### 场景三：用标签筛选后清空搜索

| 项目 | 内容 |
|---|---|
| 典型用户 | 想看某一类作品，再回到全部 |
| 用户需求 | 筛选要即时生效，取消要一步到位 |
| 前置条件 | 侧栏已有「科幻」标签且若干条目带它 |
| 操作步骤 | 1. 点侧栏「科幻」；2. 在搜索框输入「三体」；3. 清空搜索框 |
| 预期结果 | 第 1 步列表收窄；第 2 步在筛选基础上再按关键词收窄；第 3 步恢复为该标签下的全部条目 |
| 实际结果 | 静态通过（`tag_id` 可重复传参 + 250ms 防抖），浏览器未实测 |
| 备注 | 输入停顿 250 毫秒才请求，避免每敲一个字打一次接口 |

### 场景四：把条目移出库

| 项目 | 内容 |
|---|---|
| 典型用户 | 作品已在硬盘上删了，想从库里清掉记录 |
| 用户需求 | 确认这一步不会动我的文件 |
| 前置条件 | 详情栏已打开某条目 |
| 操作步骤 | 1. 点「移出库」；2. 观察确认区文案；3. 点「确认移出」 |
| 预期结果 | 第 1 步不直接执行，先展开确认区；文案明确写出"磁盘上的文件不会被删除"；确认后详情关闭、列表刷新 |
| 实际结果 | 静态通过（二次确认 + 文案 + `DELETE` + 刷新令牌），浏览器未实测 |
| 备注 | Alpha 阶段只做移出库，不提供删除磁盘文件的操作 |

### 场景五：资源文件失效时的提示

| 项目 | 内容 |
|---|---|
| 典型用户 | 整理硬盘时挪动了文件 |
| 用户需求 | 明确知道哪个文件不见了，而不是点开才报错 |
| 前置条件 | 条目下有一个 `availability = missing` 的资源 |
| 操作步骤 | 1. 打开该条目详情；2. 查看资源行；3. 尝试点「打开」 |
| 预期结果 | 资源行显示红色「文件已失效」；「打开」按钮为禁用态 |
| 实际结果 | 静态通过（`availability` 直接驱动样式与 `disabled`），浏览器未实测 |
| 备注 | 演示数据里「银翼杀手 2049」预置了一条 missing 资源 |

### 场景六：搜索一个不存在的词

| 项目 | 内容 |
|---|---|
| 操作步骤 | 在搜索框输入「不存在的关键词」 |
| 预期结果 | 不报错；列表区显示空态，文案提示"换个关键词或清掉标签筛选"；顶部计数为 0 |
| 实际结果 | 静态通过（空态与"筛选无结果"是两种不同文案），浏览器未实测 |
| 备注 | 空结果是正常业务状态，不应落到错误态 |

## 四、性能基线

| 指标 | 实测 |
|---|---|
| 构建模块数 | 54 |
| 产物 JS | 98.60 kB（gzip 37.84 kB） |
| 产物 CSS | 13.89 kB（gzip 2.95 kB） |
| 构建耗时 | 1.46 s |
| 开发服务器冷启动 | 579 ms（`ready in`） |
| 类型检查 | 0 错误 |

结论：包体对本地桌面应用不构成压力，gzip 后不足 40 kB。真正的性能风险在**列表渲染**——目前没有虚拟滚动、没有分页缓存，`page_size=50` 一次全渲染；`GET /api/entries` 上线后可以用真实数据测量，届时若掉帧再引入虚拟滚动。

## 五、Alpha 出口条件

从前端模块出发，本阶段的最低出口是：

1. 三栏界面在浏览器（5173）与桌面窗口两处都能正常加载；
2. 列表、详情、资源三处的四种状态（加载中、空、错误、有数据）齐全，错误态有可执行的重试；
3. 移出库文案明确"不删除磁盘文件"，且需二次确认；
4. 评分可写 1 至 10 分，`null` 表示未评分；
5. 条目类型以中文展示，提交英文枚举；
6. 关闭 `USE_MOCK` 后主链路可用：建条目 → 挂文件 → 打标签评分 → 检索。

**2026-11-26 收口状态**：第 2～6 条已满足。第 1 条的阻塞项（B4 产物陈旧、B5 桥未挂载）都已解除，
桌面窗口仍需人工点一遍确认，因此记为「具备条件、待实测」。

### 收口验证（2026-11-26）

用后端 `.venv` 起 `TestClient`，按 UI 的实际调用顺序串联验证 18 项，全部通过（临时库，不触碰
`data/library.db`）：

| 环节 | 覆盖内容 |
|---|---|
| 标签基础 | 建分类、建两个标签（201） |
| 条目 | 新建（201） |
| 列表检索 | 无参列表、`q=三体`、`type=book&sort=title_asc&page_size=10` 全部 200 且计数正确 |
| 标签评分 | `PUT .../tags/{id}` 先 `rating=null`（只分类）再 `rating=9`；`GET .../tags` 回读为 9 |
| 组合筛选 | `tag_id + tag_mode=or + rating_min=5` 命中 1 条 |
| 标签移除 | `DELETE .../tags/{id}` 204 |
| 资源 | 关联真实文件（201）、`recheck` 返回 `availability=present` 与 `changed=false`、解除关联（204） |
| 条目编辑 | `PATCH` 改标题/类型/简介（200） |
| 移出库 | `DELETE /entries/{id}` 204，列表 `total` 归零 |

前端侧对应验证：`vue-tsc --noEmit` 退出码 0；`vite build` 54 模块通过，产物
`index-B7BI6tic.js`（98.60 kB / gzip 37.84 kB），已确认「重新检测」「解除关联」「添加标签」
等新文案进入包内，且 `dist` 已刷新。

**仍未做**：T6-06 整体评价输入框——`domain/entry.py` 的 `EntryCreate`/`EntryUpdate`/`EntryRead`
至今没有 `review` 字段，契约 §8 也把它列为成员二的事项。前端类型已保留可选字段，后端补齐即可接。

## 六、遗留与下阶段

| 事项 | 归属 | 阶段 |
|---|---|---|
| 条目整体评价输入框（等 `review` 进模型） | 成员六 | 待解冻 |
| 组件单测（vitest）与 e2e（playwright） | 成员六 + 成员八 | Beta 一阶段 |
| 引入组件库替换手写控件 | 成员六 | Beta 一阶段 |
| 分享包导出与导入预览界面（后端无路由） | 成员六 + 成员五 | 待接口 |
| 设置页「库文件位置」「重建索引」（后端无路由） | 成员六 + 成员一/二 | 待接口 |

已知限制：

- 无自动化测试，行为回归只能手工覆盖。已用 SSR 渲染做过三个组件的冒烟验证，但不是常驻测试。
- 封面不显示：`cover_path` 是本地绝对路径，在 http 页面里无法作为图片来源，且契约要求不外泄；卡片暂用首字渐变占位。
- 桌面能力（选文件、打开资源）只能在 `npm run build` 后用桌面窗口验证，浏览器里始终走退化分支。
- 未引入组件库，控件仍是手写 CSS；外观设置只能调主题与密度，不能调字号与配色方案。
- 外观设置存在 `localStorage`，按 origin 隔离：`127.0.0.1` 与 `localhost` 是两份不同的存储。

## 七、Alpha 二阶段进展（2026-12-01）

后端补齐分享包接口后，本阶段六项全部完成。

### 已完成

| 任务 | 内容 | 验证 |
|---|---|---|
| T6-12（外观） | 主题（浅色 / 深色 / 跟随系统）、界面密度（舒适 / 紧凑）、**条目视图（列表 / 图标）**、实时预览；`appearance.ts` 在 `<html>` 上设置 `data-theme`/`data-density`，`main.ts` 挂载前应用以避免闪白；持久化到 `localStorage` | SSR 渲染通过；`vue-tsc` 0 错误 |
| T6-09 | `TagManager.vue`：分类新建/改名/改色/删除；标签新建/改名/**跨分类移动**/删除；系统分类禁改禁删；三类 409 按 `code` 映射中文提示 | 12 项接口校验全通过 |
| T6-13 | 硬编码色值全部换成 CSS 变量；新增 `.panel`/`.segmented`/`.badge`/`.badge.warn` 通用类；深色模式下不再出现浅底深字 | 构建 + 目视检查 |
| T6-10 | `ShareExportDialog.vue`：勾选条目 →（可选）`/share/export/preview` 查看包内容 → `/share/export` 取字节并保存为 `.hbox` | 24 项跨机往返校验 |
| T6-11 | `ShareImportDialog.vue`：选文件 → `/share/import/preview` 预览（新增/已存在、资源匹配统计、包内警告）→ 确认后 `/share/import` 回传 `package_sha256` | 同上 |

布局调整：设置页从 380px 的列表栏改为占满「列表 + 详情」两栏（`.settings-pane`）。

### 已知限制

| 项 | 说明 |
|---|---|
| 导出保存位置 | 用 `<a download>` + Blob URL，桌面版会落到系统下载目录，**不能精确选路径**。要改需成员八在桥上加 `save_bytes(path, bytes)`。 |
| 标签分类映射 | 导入时未做"为每个标签选目标分类"的交互，按契约默认进入系统「未分类标签」。 |
| 库位置 / 重建索引 | `/api/settings` 与重建索引路由仍不存在，设置页已占位并标注「待接口」。 |

### 本阶段验证数据

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 122.56 kB（gzip 44.42 kB），CSS 25.50 kB（gzip 4.68 kB），产物 `index-DSYoU3ZO.js` |
| SSR 冒烟 | `SettingsView` / `LibraryView` / `ShareExportDialog` / `ShareImportDialog` 四个组件渲染均无异常 |
| 标签接口校验 | 12 项全通过：改名改色、跨分类移动、系统分类 409、分类非空 409、标签被引用 409、解除引用后可删 |
| 分享包跨机往返 | 发送端 11 项 + 接收端 13 项，**24/24 通过**（两个独立临时库）：导出快照字段、ZIP 字节与文件名、`package_sha256`、状态 `new`/`conflict`、导入后评价与标签评分保留、非 octet-stream 被拒、摘要不匹配 409 |

### 顺带发现的环境问题

`backend/.venv` 是 Python 3.14 建的，早于 `requirements.txt` 里新增的 `jsonschema[format]` 一行。
现在直接启动后端会 `ModuleNotFoundError: No module named 'jsonschema'`。

而 `pip install -r requirements.txt` 在该 venv 下**整体失败**：`Pillow>=10.0,<11` 没有 Python 3.14
的预编译轮子。团队 CI 与成员四的报告用的是 3.12，因此只影响本地 3.14 环境。

建议：本地重建 venv 用 Python 3.12，或把 Pillow 上界放开到 `>=11`。目前我是单独
`pip install "jsonschema[format]>=4.23,<5"` 才跑通验证的。

## 八、Beta 一阶段进展（2026-12-04）

计划文档给成员六的三项是：**删除确认流程、回收站界面、批量选择交互**。

### 后端已有的能力（决定了界面怎么做）

| 接口 | 用途 |
|---|---|
| `POST /api/resources/delete/preview` | 只读预览：文件名、大小、可用性、是否被其他条目共享、受影响条目 |
| `POST /api/resources/delete` | 把文件移入**系统回收站**；`confirmed` 必须为 true，有共享文件时 `acknowledge_shared` 也必须为 true |

对应错误码：`RESOURCE_DELETE_CONFIRM_REQUIRED`（400）、`RESOURCE_SHARED_CONFIRM_REQUIRED`（409）、
`RESOURCE_RECYCLE_FAILED`（409）。**没有**"回收站列表 / 恢复"接口——回收站就是 Windows 自己的。

### 已完成

| 项 | 实现 |
|---|---|
| 删除确认流程 | 详情页「删除文件」进入删除模式 → 每个资源行出现勾选框、支持全选 → 「删除所选」打开 `ResourceDeleteDialog`：先预览（含共享文件与受影响条目高亮）→ 必须勾选「我已知晓」才能点「确认删除」→ 结果显示移入回收站的数量 |
| 回收站界面 | 侧栏新增「回收站」页：说明删除去向、`shell:RecycleBinFolder` 恢复步骤、本机最近删除记录（`localStorage`，最多 20 批，可清空）。页面明确标注"系统回收站由 Windows 管理，本软件不维护列表" |
| 批量选择交互 | 列表头部「批量」切换选择模式（列表/图标两种视图都支持，图标视图用右上角勾选角标避免按钮套按钮）→ 底部操作条：已选 N、全选、批量打标签、批量移出库（二次确认，文案写明不删文件） |

批量打标签复用 `TagPicker`，对每个条目调用幂等的 `PUT /api/entries/{id}/tags/{tag_id}`；
批量移出库逐条 `DELETE`。两者都**逐项汇总成功/失败**，一条失败不影响整批。

### 验证

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 139.07 kB（gzip 49.54 kB），CSS 31.64 kB（gzip 5.47 kB） |
| SSR 冒烟 | `RecycleBinView` / `ResourceDeleteDialog` / `BatchTagDialog` / `App` 四个组件渲染无异常 |
| 安全删除链路 | **17 项全通过**：预览字段、单文件删除后磁盘上确实不存在、条目下资源清空；共享文件被正确标记、`affected_entries` 列出另一条目、`total_affected_links > 0`；未确认时 400/409 且错误码正确；确认后 200 |

### 已知限制

- **没有"从回收站恢复"的入口**。恢复要走系统回收站；若产品后续要内置恢复，需要后端提供列表/恢复接口，属于新需求。
- 批量操作是**逐条请求**（后端没有条目级批量接口）。几十条以内没问题，上百条会有明显延迟。
- 最近删除记录只在前端，按 origin 隔离，换地址看不到。

### 跨模块发现（未改动，建议对应负责人处理）

按分工，以下都在其他成员的模块里，我只记录：

1. **`backend/app/adapters/bridge.py` 把单路径拆成字符**：`pick_files` 用 `list(result)` 处理
   `create_file_dialog` 的返回值。pywebview 在部分平台/版本上单选返回**字符串**，
   `list("D:\a.mp4")` 会变成 `['D',':','\\',...]`，关联进去是一堆单字符文件名；
   `pick_folder` / `pick_package` / `choose_save_path` 的 `result[0]` 同理会取到 `'D'`。
   建议加一个把 `str | 序列 | None` 归一化的小函数。（归属：成员八）
2. **`desktop/launcher.py` 端口被占用时抛原始 traceback**：8000 上已有进程时
   `listener.bind()` 直接 `OSError WinError 10048`，用户看到的是一屏堆栈。
   建议先探测 `GET /api/health`，是仓鼠盒后端就复用并直接开窗口，否则给出可操作提示。（归属：成员八）

### 环境说明：桌面端的报错多数是"用错解释器"

截图里的

```
ModuleNotFoundError: No module named 'pydantic'
```

是因为用**系统 Python** 运行 `python desktop/launcher.py`，而依赖装在项目的 `.venv` 里。
在本机实测：

| 解释器 | 结果 |
|---|---|
| `C:\...\Python314\python.exe`（系统） | 无 pydantic，报错 |
| `backend\.venv\Scripts\python.exe` | 依赖齐全，服务与窗口正常启动 |

正确用法：

```powershell
cd E:\计科\软工\hamsterbox
backend\.venv\Scripts\python.exe desktop\launcher.py
```

或先 `.venv\Scripts\Activate.ps1` 再 `python desktop\launcher.py`。
打包产物把依赖一起打进去了，所以在组员机器上"直接双击能跑"，掩盖了这个差异。

## 九、界面调整：侧栏折叠、标签左半圆、五星评分（2026-12-04）

### 改了什么

| 项 | 之前 | 现在 |
|---|---|---|
| 侧栏 | 所有分类的标题 + 全部标签平铺，列表很长 | **只列分类**，点击分类才展开该分类下的标签（默认全部收起），分类行显示颜色导轨、标签数、▸/▾ |
| 排序 | 按接口返回顺序 | 分类与标签都按**拼音首字母**排序（`Intl.Collator('zh-Hans-CN')`），同名字符串在中文与英文间也能排对 |
| 标签按钮颜色 | 左边一个小圆点 | 分类颜色改为**整个按钮的左半圆**（`width: 10px` + `border-radius: 999px 0 0 999px`），按钮本身是整圆角，左端即半圆 |
| 标签评分 | 10 个数字方块（1–10） | **五颗五角星**，每颗分左右两半 = 10 档；左半点 `2i-1` 分、右半点 `2i` 分；1 分=第一颗半亮，10 分=五颗全亮 |

两处顺带处理：

- 选中某个标签时，**自动展开它所在的分类**，否则用户看不到自己刚点的标签。
- 列表头部加了「批量」按钮后标题被挤成两行（"全部条/目"），给 `.header` 加了 `flex-wrap: wrap`，窄窗口时按钮整行下移。

### 一个值得记下来的坑

五星的半亮最开始用 `width: 50%` + `overflow: hidden` 裁剪，结果**半星永远显示成整星**。
原因：两层字形都用 `inset: 0` 定位，它同时设置了 `left` 与 `right`，与行内的 `width`
冲突，宽度被约束成 100%。

改成 `clip-path: inset(0 50% 0 0)` 后正确 —— `clip-path` 只影响绘制、不参与布局，
不受定位约束。**这类"看起来没生效"的样式问题，先怀疑布局约束而不是选择器。**

### 怎么验证的

这三处都是纯视觉改动，光看代码不可靠，所以用**无头 Edge 截图 + 像素统计**：

1. 临时 `__preview.html` + `__preview.ts` 挂载 `RatingScale`（null/1/2/5/6/9/10/禁用）与 `TagChip`；
2. `msedge --headless=new --screenshot --force-device-scale-factor=3` 出图；
3. 用 PIL 按行统计金色像素宽度，判断半星是否真的只亮一半。

实测宽度（3 倍图，单位像素）：

| 评分 | 1 | 2 | 5 | 6 | 9 | 10 |
|---|---|---|---|---|---|---|
| 金色宽度 | 26 | 38 | 146 | 158 | 266 | 278 |

1 分 ≈ 半颗星的宽度，5 分 ≈ 2.5 颗，10 分 ≈ 5 颗，单调递增，说明档位正确。
侧栏则用真实应用截图验证：分类按 `进度与状态 / 内容题材 / 平台 / 未分类标签` 拼音序排列，
颜色导轨与计数正常，默认折叠。

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 140.49 kB（gzip 49.98 kB），CSS 32.77 kB（gzip 5.67 kB） |
| 组件级截图 | 五星 10 档、半星裁剪、左半圆标签按钮均正确 |
| 应用级截图 | 侧栏折叠与拼音排序正确，标题不再换行 |

## 十、条目总览与封面的交互调整（2026-12-17，2026-12-19 更新副本式封面与半星居中）

| 项 | 实现 |
|---|---|
| 视图切换移到主界面 | 设置页的外观只保留主题与密度；「列表 / 图标」分段按钮放进「全部条目」页头部，与批量、导出、导入、新建并排。仍由 `appearance.ts` 持久化到 `localStorage` |
| 图标视图扩大总览 | `App.vue` 的 `gridExpanded`：`pane === 'library' && entryLayout === 'grid' && 未选中条目 && 非星图模式` 时给 `.list-pane` 加 `.expanded`（`flex: 1`、去掉右边框），并暂停渲染 `.detail-pane`；选中条目后收缩回 `--list-width` 并显示详情。**合并 main 后星图模式覆盖了这段逻辑，已恢复并与 `star-expanded` 并存** |
| 滚动条空间 | `.body` 使用 `overflow-y: auto` + `scrollbar-gutter: stable`：始终预留滚动条宽度，内容满屏时布局不跳动；未满一屏时不会出现滑块 |
| 封面上传（已改为副本式） | 详情页「封面」区：`设置封面 / 更换封面 / 清除封面`。后端改为**副本式托管**后，前端改用 `PUT /api/entries/{id}/cover` 上传原始图片字节、`DELETE` 清除，图片由 `GET /api/entries/{id}/cover` 提供；浏览器与桌面窗口都能用（不再依赖桥） |

### 副本式封面接口对接（后端已提供）

| 接口 | 语义 | 前端处理 |
|---|---|---|
| `PUT /api/entries/{id}/cover` | 请求体为原始图片字节；后端按**文件头魔数**校验 PNG / JPEG / WebP，限制 5 MiB，副本存入 `covers/<sha256>.<ext>`；返回最新 `EntryRead`（`updated_at` 刷新） | 用隐藏 `<input type="file">` 选文件，先在前端挡 MIME 与大小，再 `arrayBuffer()` 上传；成功后把返回的条目写回详情 |
| `GET /api/entries/{id}/cover` | 返回图片字节 + `ETag` + `Cache-Control: no-cache`；`If-None-Match` 命中返回 304 | `entryCoverUrl()` 用 `?v=<updated_at>` 做换图后的缓存击穿；`@error` 兜底回退到首字渐变 |
| `DELETE /api/entries/{id}/cover` | 204，同时清理托管副本 | 清除后重新拉取详情同步 `has_cover` |

**一个口径差异**：列表接口的 `EntryListItem` 不含 `has_cover`（只有详情与写入响应有）。
前端因此把"缺失"当作未知：先尝试加载，404 后回退并记入内存的已知缺失集合，
同一会话内不再重复探测。等后端给列表项补上该字段后，已知为 false 的条目就不会再发探测请求。

### 半星居中的修正

评分控件半星此前略有偏差：字形在 19px 星格里是左对齐的，`clip-path: inset(0 50% 0 0)`
按格子中线裁，实际落点比字形中心偏右。改为让字形在格子里 flex 居中
（`display:flex; align-items:center; justify-content:center; line-height:1`），
裁切线才正好穿过字形中心。

像素核对（3× 截图的金色墨迹宽度）：

| 评分 | 1 | 2 | 5 | 6 | 9 | 10 |
|---|---|---|---|---|---|---|
| 修复前 | 26 | 38 | 146 | 158 | 266 | 278 |
| 修复后 | 18 | 38 | 138 | 158 | 258 | 278 |

半星从 26 回到 18（全星 38），5 分与 9 分各减去一整颗星宽度的偏差。

### 验证

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 175.62 kB（gzip 62.32 kB），CSS 39.57 kB（gzip 6.85 kB） |
| 封面接口探测 | 25 项中 24 项通过：PUT/GET/ETag 304/DELETE/魔数校验/5 MiB 上限/JPEG 读回；唯一"失败"是列表项**没有** `has_cover`（预期），前端已按未知处理 |
| 应用级截图 | 列表视图：切换按钮在头部；图标未选中：总览铺满两栏，瓦片显示上传的封面图；选中：收缩回默认宽度，详情显示封面与「更换封面 / 清除封面」 |
| 半星像素 | 半星 18px、全星 38px（修复前 26px / 38px） |

## 十一、已选标签的评分范围筛选（2026-12-19）

需求：对**已选标签**按评分范围筛选——可展开该标签占满整行，标签名后显示当前范围文本，
下方用双滑块确定上下界，滑块之间的轨道用标签颜色加粗。

### 实现

| 项 | 说明 |
|---|---|
| 展开/收起 | `FilterBar.vue` 把每个已选标签包成 `.tag-filter`：收起时与普通筛选胶囊同一行，展开时 `.tag-filter.expanded { flex: 1 1 100% }` 占满整行；点标签胶囊或范围文本都能切换，同一时间只展开一个 |
| 范围文本 | 标签名后紧跟文本：不限时「评分不限」，单边时「评分 ≥ 5」/「评分 ≤ 7」，双边时「评分 4–8」。收窄后文本变为强调色加粗，一眼能看出这条筛选在生效 |
| 双滑块 | 新增 `TagRangeSlider.vue`：两个叠放的 `<input type="range">`（1–10，步长 1），输入框不接指针事件、只有滑块接事件，两个滑块可独立拖动；下界推过上界时会把上界一起顶过去 |
| 轨道着色 | 滑块之间的填充段使用标签所属分类的颜色，高度 8px（底轨 4px）——即"加粗"；两侧轨道保持中性灰 |
| 状态归属 | `LibraryView` 持有 `tagRatingRanges: Record<tagId, {min, max}>`；标签被取消选中（或标签筛选被清空）时同步丢弃它的范围 |

### 筛选是怎么生效的（后端接口限制）

后端 `GET /api/entries` 只有全局 `rating_min` / `rating_max`，语义是
"**任意一个**标签的评分落在范围内"，**没有"某标签的评分在 [min,max]"的参数**。
因此前端现阶段的做法是：

1. 先按当前的 q / 类型 / 标签筛选（`page_size=200`，最多 5 页）取候选集；
2. 并发（6 路）取每个条目的 `GET /api/entries/{id}/tags`；
3. 本地按"每个有范围的标签：存在评分且 min ≤ 评分 ≤ max"过滤，`total` 改用过滤后的数量；
4. 候选集被 5 页上限截断时，标题下会提示"评分范围仅在前 N / M 个候选中筛选"。

**这是一段临时前端实现**，代价是 N+1 请求与上限之后的截断。建议成员四在检索接口增加
按标签的评分参数（例如 `tag_rating=<tagId>:<min>-<max>`，可重复），后端实现后把
`load()` 里这段换回一次请求即可，界面部分不用动。

### 验证

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 179.07 kB（gzip 63.59 kB），CSS 41.59 kB（gzip 7.18 kB） |
| 应用级截图（临时库 4 条：科幻 9 / 3 / 7 / 未评） | 展开后：标签行占满整行、显示「评分不限」、双滑块在两端；拖动下限到 5 后：文本变「评分 ≥ 5」，列表从 3 条（已按标签筛过）减为 2 条（空洞骑士 7、星际穿越 9），`total` 同步为 2 |

## 十二、多体裁、异步搜索、导入多粒度与导出预览（2026-12-22）

### 已完成（对应接口已就绪）

| 项 | 实现 |
|---|---|
| 新建/编辑条目类型多选 | 后端 `EntryCreate` / `EntryUpdate` / `EntryRead` 已支持 `types` 数组。前端 `EntryCreatePayload` / `EntryUpdatePayload` 增加 `types`；`constants/labels.ts` 新增 `entryTypesOf()` / `entryTypesLabel()`；新建表单与详情编辑表单把单选 `<select>` 换成复选胶囊（至少保留一个，首个勾选为主类型 `type`）；列表卡片、瓦片、详情头部显示全部类型（「书籍 / 影视」） |
| 搜索栏异步输入 | 去掉输入即搜索的 250ms 防抖：输入只更新 `keyword`，按 **回车** 或点新增的 **搜索** 按钮才写入 `appliedKeyword` 触发检索并记入搜索历史；`pickHistory` 仍会同步两者 |
| 导出预览展示属性 + 附带封面 | `/share/export/preview` 已返回每条快照的 `type/types/description/source_review/tags(含评分)/resources/cover`，导出框改为可展开预览这些字段（按 `docs/share-export-prototype.md` 的"保存前展示标题、简介、评价、标签与文件名"）；新增「附带封面」开关，传给后端已有的 `include_covers` |
| 导入：条目级多选 | 预览里每个可导入条目（`status === 'new'`）前加复选框，默认全选，可全不选；提交 `/share/import` 时把选中的 `entry_share_id` 传给后端（后端已支持）；未选任何条目时禁用导入按钮 |
| 导入：展开预览属性 | 点条目展开，展示 manifest 中的类型、简介、评价（按 `review_mode` 区分原评价 / 分享评价）、标签（含分类与评分）、资源与本机匹配状态、封面状态 |

### 缺少接口、按要求保持现状的部分

以下三项后端**没有对应 HTTP 接口**（已核对全部路由与 `backend/app/api/README.md`），本轮未改后端，界面也没有做假开关：

1. **导出时的"仅作分享说明的评价"**：`POST /share/export` 与 `/export/preview` 的请求体只有 `entry_ids` 与 `include_covers`；`snapshot_share_entries` 固定写 `review_mode: "original"`、`share_review: None`。分享包规范 §3.2 已定义 `review_mode`（original/new/both）与 `share_review`，导入端也按 `share_review or source_review` 取值——**只差导出端点接收这些参数**。建议后端增加例如
   `POST /share/export { entry_ids, include_covers, share_reviews: { [entry_id]: text }, review_mode }`，
   前端导出框即可加"分享评价"输入框。
2. **导出时新建临时条目 + 分享后转正**：`EntryService.create_temporary_entry / promote_temporary_entry / discard_temporary_entry` 三个方法存在，但 `backend/app/api/entries.py` 没有对应路由。需要例如 `POST /api/entries/temporary`、`POST /api/entries/{id}/promote`、`DELETE /api/entries/{id}`（仅临时条目）等；有了以后导出框可加"新建分享用条目"（标签/简介/评价可编辑、不绑文件）与导出完成后的"保存为库中条目 / 丢弃"。
3. **导入属性级多粒度**：`/share/import` 只有 `entry_share_id`、`tag_category`（标签→目标分类）、`resource_choice`（资源候选）三个参数，无法"只导入部分标签"或"跳过简介/评价"；标签按字符串与库中同名合并、复用本地分类/颜色这部分后端已实现。若要做属性级勾选，需要后端在 `/share/import` 增加类似 `include_fields` / `selected_tag_refs` 的参数；在此之前属性区是只读预览，整条导入。

### 验证

| 检查 | 结果 |
|---|---|
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 192.40 kB（gzip 67.61 kB），CSS 52.39 kB（gzip 8.88 kB） |
| SSR 断言 | 5 项全通过：列表页有「搜索」按钮、详情页显示「书籍 / 影视」、导出框有「附带封面」并按多体裁显示类型、导入框可渲染 |
| 应用截图 | 新建表单：类型变为多选胶囊（首个勾选为主类型），搜索输入框右侧为「搜索」按钮 |

## 十三、临时条目、寄语与多粒度导入（2026-12-23）

组长授权本轮可全权修改后端，之前列在第十二节"缺少接口"的三项全部补齐，并新增"寄语"能力。

### 后端改动

| 文件 | 改动 |
|---|---|
| `api/entries.py` | 新增 `POST /api/entries/temporary`（建仅分享条目）、`POST /api/entries/{id}/promote`（转正，可选带 `review`）、`DELETE /api/entries/{id}/temporary`（丢弃，正式条目会被 400 拒绝） |
| `db/share_export_repository.py` | `ExportEntry` 增加 `entry_id`；`get()` 允许导出 `temporary` 条目（此前只允许 `library`，导致仅分享条目无法导出） |
| `domain/share_package_schema.py`、`docs/share-package-v1.schema.json` | 条目新增可选字段 `share_note`（string / null，最长 2000）；发布 schema 与运行时 schema 保持逐字一致（有测试断言） |
| `application/share_export.py`、`api/share.py` | 导出/预览请求体新增 `share_notes: {entry_id: text}`；校验：条目必须在导出范围内、每条 ≤ 2000 字符；简介与评价仍按原方案导出（`review_mode: original`） |
| `api/share.py`、`application/share_import.py`、`db/share_import_repository.py` | `/share/import` 新增 `partial`、`include_field`（`<entry_share_id>:description` / `:review`）、`include_tag`（`<entry_share_id>:<tag_ref>`）、`merge_note`（合并寄语的条目 share_id）。`partial=true` 时只导入列出的字段与标签，未列出的不入库；`merge_note` 的条目把寄语并入评价（已有评价则另起一段追加）。默认 `partial=false` 保持整条导入不变 |
| 测试 | 原 `test_temporary_entries_are_not_exported_by_this_prototype` 改为 `test_temporary_entries_are_exportable`（行为已按新需求变更） |

### 前端改动

| 项 | 说明 |
|---|---|
| 导出 · 寄语 | 导出条目行新增「寄语」按钮，展开 `textarea`（≤2000 字，带计数）；预览列表显示寄语；随导出与预览请求传给后端 |
| 导出 · 新建仅分享条目 | 「＋ 新建仅分享条目」表单：标题、类型多选、简介、标签勾选、寄语；创建后加入待导出列表并打上「仅分享」标记；不绑定文件 |
| 分享后处置 | 导出成功后出现「保存到库 / 丢弃」（单个与全部）；关闭对话框时未处置的临时条目会被丢弃 |
| 导入 · 多粒度 | 条目复选框决定是否导入；展开后：`全选属性` 主开关、简介复选框、评价复选框、标签逐个点击勾选（取消后划线变灰）、寄语行与「合并寄语到评价」复选框；条目名称后显示寄语 |
| 导入 · 提交参数 | `commitShareImport` 增加 `selection` 参数，传 `partial=true` 与 `include_field` / `include_tag` / `merge_note` |
| 图标视图标题规范化 | `EntryTile` 的 `.title` 固定两行高度（`height: 2.8em` + 2 行截断 + 省略号），短标题不再让卡片变矮，网格高矮一致 |

### 验证

| 检查 | 结果 |
|---|---|
| 后端端到端探测（双临时库） | **29/29**：发送端 17 项（临时条目 201/lifecycle/列表隐藏/挂标签、预览与 manifest 带 `share_note`、多体裁导出、寄语 2000 上限与越界条目 422、转正、正式条目不可丢弃、丢弃后 404）；接收端 12 项（预览带寄语、部分导入只导勾选标签、寄语合并进评价、空属性导入、重复导入 conflict） |
| 分享/条目/应用层后端测试 | `tests/api/test_share_*`、`tests/application/test_share_*`、`tests/api/test_entries.py` 等 **90 passed** |
| 全量回归（排除本机缺 Pillow/ebooklib 无法收集的 adapters / mcp 测试） | 276 passed，1 failed（`test_resources.py::test_resource_delete_preview_and_recycle_bin_http_flow`，PDF 类型识别期望 `book` 得到 `other`，与本轮改动无关，属本机环境缺可选依赖） |
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 202.12 kB（gzip 70.39 kB），CSS 55.33 kB（gzip 9.28 kB） |
| SSR 断言 | 6/6：导出框含寄语按钮 / 新建仅分享条目 / 附带封面 / 多体裁类型，导入框与瓦片可渲染 |
| 应用截图 | 图标视图 5 个长短标题条目卡片高度一致；导出对话框显示寄语编辑、新建仅分享条目入口、附带封面 |

## 十四、导出预览修正与桌面端选择保存路径（2026-12-24）

| 项 | 改动 |
|---|---|
| 导出预览标签评分缺失 | 快照里 `tags` 只有标签定义（`tag_ref`/`name`/`category_ref`），评分在 `entry_tags`（`tag_ref`/`rating`）。原来预览直接读 `tag.rating` 得到 `undefined`，所以看不到分数。`ShareExportSnapshot` 类型补上 `entry_tags`、`tags` 去掉了不存在的 `rating`；`ShareExportDialog` 新增 `tagRatingOf(snapshot, tagRef)` 从 `entry_tags` 取分数；mock 数据同步 |
| 预览按钮改为可收起 | `runPreview()` 在已有预览时**收起**预览（清空 `preview`/`expanded`/提示），按钮文案在 `查看包内容` 与 `收起预览` 之间切换 |
| 桌面端选保存路径 | 后端 `NativeBridge` 新增 `save_bytes(path, content_base64) -> {ok, path?, error?, message?}`（校验绝对路径/目录存在/base64/64 MiB 上限，写同目录临时文件再 `os.replace` 原子落盘）；`choose_save_path` 支持透传 `save_filename` 与 `file_types`，并新增 `_normalize_paths` 修复"单选返回字符串被 `list()` 拆成字符"的问题。前端 `bridge/index.ts` 增加 `saveBytes`、`chooseSavePath` 传参；`utils/download.ts` 新增 `blobToBase64` 与 `saveBlobWithDialog`：桌面窗口先弹「另存为」再写盘，浏览器退化为 `<a download>` |

### 验证

| 检查 | 结果 |
|---|---|
| 桥桩测试 | **16/16**：save_bytes 成功/内容一致/覆盖写/相对路径与空路径被拒/非法 base64/目录不存在/无临时文件残留；choose_save_path 透传默认文件名与过滤器、取消返回 None；单字符串与元组形态的 pick_files 归一 |
| 已有桥接测试 | `tests/adapters/test_bridge.py` **19 passed** |
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 204.78 kB（gzip 71.43 kB），CSS 55.33 kB |
| 应用截图 | 导出预览展开后显示「科幻 8 分」；预览打开时按钮为「收起预览」 |

## 十五、库文件位置、回收站改造与统计页优化（2026-12-30）

| 项 | 改动 |
|---|---|
| 库文件位置（后端） | 新增 `GET /api/settings`，返回当前 `library.db` 的绝对路径 `{"library_path": ...}`（来自 `db/session.py` 的 `database_path()`，支持 `HAMSTERBOX_DB_PATH`）。需求里"如无接口则仅补后端"，因此未做修改路径的 PATCH |
| 设置页 | 「库文件位置」面板改为显示真实路径（失败时给出提示），说明由启动配置/env 决定、修改需重启；删除「重建索引」占位面板与「更换库文件位置」按钮 |
| 回收站（后端） | `LifecycleState` 新增 `removed`。`DELETE /api/entries/{id}` 改为软删除（标记 `removed`，不再物理删除）；普通接口（列表/检索/详情/资源/封面）对回收站条目一律按不存在处理（404）。新增 `/api/recycle`（列表）、`POST /api/recycle/{id}/restore`（恢复为 `library`）、`DELETE /api/recycle/{id}`（彻底删除：清记录、标签关系、托管封面；不动磁盘原始文件）、`DELETE /api/recycle`（清空） |
| 回收站（前端） | `RecycleBinView` 重写：列出移出条目（标题、类型、简介、移出时间），支持「恢复」「彻底删除」「清空回收站」，全部走 `/api/recycle` 接口；恢复/删除后通过 `changed` 事件刷新条目列表 |
| 详情页 | 取消「删除文件」功能：移除删除模式、勾选、`ResourceDeleteDialog` 与 .delete-bar 样式；删除不再使用的 `components/ResourceDeleteDialog.vue`、`utils/recycleLog.ts`；「移出库」文案改为"进入回收站可恢复" |
| 统计页 | 外框加内边距与滚动，宽度铺满列表+详情两栏（不再限宽，右侧不留空白）；三张指标卡与分布块改为统一卡片并放大字号（数值 30px、条高 12px）；类型/标签分布行栅格改为 112px / 1fr / 64px / 88px 并对齐；标签分布的标签改用左侧标签栏同款 `TagChip`（左半圆取分类颜色，颜色由 `App.vue` 传入的 `tagRefs` 查表） |
| 删除界面密度 | `appearance.ts` 去掉 `Density` 类型、`density` 字段、`setDensity` 与 `data-density`；`style.css` 删除 `:root[data-density="compact"]` 块；设置页移除「界面密度」面板与相关说明 |

### 验证

| 检查 | 结果 |
|---|---|
| 回收站/设置接口探针 | **23/23**：移出后列表与检索隐藏、回收站可见、恢复后标签评分保留、恢复/彻底删除守卫（非回收站 400、不存在 404）、重复移出 404、清空回收站、`GET /api/settings` 返回库文件路径 |
| 新增测试 `tests/api/test_recycle_api.py` | **4 passed** |
| 全量后端回归（排除本机缺 Pillow/ebooklib 的 adapters / mcp） | 276 passed，1 failed（`test_resources.py::test_resource_delete_preview_and_recycle_bin_http_flow`，本机缺少 PDF 类型识别依赖导致的旧环境差异，与本轮无关） |
| 按新语义更新的旧用例 | `test_remove_entry_only_removes_from_repository`（普通接口对回收站条目 404）、`test_remove_entry_deletes_resource_rows_but_keeps_file`（改名 `…_moves_to_recycle_bin_and_purge_deletes_rows`）、`test_manage_cover…`（彻底删除时才清封面）、`test_alpha2_resource_workflow` 移出后资源接口 404（由资源服务过滤 removed 实现） |
| `vue-tsc --noEmit` | 0 错误 |
| `vite build` | JS 199.50 kB（gzip 69.60 kB），CSS 53.63 kB（gzip 9.19 kB） |
| 应用截图 | 回收站：列出 2 条移出条目、点「恢复」后提示并剩 1 条；设置「其他」显示 `library.db` 路径且无重建索引；设置「外观」无界面密度；详情页「关联文件」无删除文件按钮、底部提示移入回收站；统计页布局铺满且标签分布显示带分类色左半圆的胶囊标签 |

