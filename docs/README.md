# 文档索引

本目录保存跨模块共享的规范与过程记录。代码模块的职责说明放在各自目录的 `README.md`。

## 现有文档

| 文档 | 内容 | 负责人 |
|---|---|---|
| `architecture.md` | 技术栈、进程结构、接口边界与安全规则 | 成员八 |
| `branching.md` | 分支模型、提交格式、PR 与评审配对 | 成员八 |
| `frontend-guide.md` | 前端技术栈入门、开发环境、接口调用与 JS 桥接 | 成员六 |
| `member1-alpha2-test-report.md` | 成员一数据、迁移、仓储和备份测试报告 | 成员一 |
| `member1-coordination.md` | 数据层交付、迁移链与跨成员依赖 | 成员一 |
| `member2-coordination.md` | 条目与资源的跨成员协调事项和后续实现顺序 | 成员二 |
| `member6-tasklist.md` | 成员六按当前接口的前端任务清单与排期 | 成员六 |
| `m6-test-report.md` | 成员六 Alpha 阶段测试报告：Bug List、场景测试与出口条件 | 成员六 |
| `api/entries-resources.md` | 条目与资源接口契约（错误码、路径安全、桥边界） | 成员二 |
| `tag-rating-contract.md` | 标签分类、标签评分、条目评价与分享边界 | 成员三 |
| `member3-m3-01-handoff.md` | 成员三 M3-01 决策与后续交接 | 成员三 |
| `member3-m3-02-handoff.md` | 成员三标签评分应用层与接口交付 | 成员三 |
| `member3-alpha2-test-report.md` | 成员三 Alpha 阶段测试报告与出口判断 | 成员三 |
| `member2-alpha2-test-report.md` | 成员二条目、资源、迁移与桥接测试报告 | 成员二 |
| `member4-alpha2-test-report.md` | 成员四检索、筛选、排序与分页测试报告 | 成员四 |
| `member6-alpha2-test-report.md` | 成员六界面、构建与桌面桥接测试报告 | 成员六 |
| `m6-deep-test-report-2026-12-10.md` | 成员六深度测试报告：渲染断言、接口契约、边界探测与错误码审计 | 成员六 |
| `member7-alpha-stage-report.md` | 成员七扩展适配与桥接阶段报告 | 成员七 |
| `local-mcp.md` | 本地只读 MCP 服务的配置、工具、错误与验收说明 | 成员七 |
| [`../external_plugins/README.md`](../external_plugins/README.md) | 外部插件开发指南：目录、manifest、接口、安全、实例与发布说明 | 成员七 |
| [`../backend/app/adapters/adapter-plugin-debugging.md`](../backend/app/adapters/adapter-plugin-debugging.md) | `plugin_doctor` 参数、错误码、JSON 输出与排查步骤 | 成员七 |
| `member8-alpha-stage-test-report.md` | 成员八 CI、构建、安装与场景测试报告 | 成员八 |
| `member8-beta2-test-report.md` | 成员八 Beta 二阶段性能、安装兼容性及压缩对照 | 成员八 |
| `team-alpha-stage-test-report.md` | 团队成员测试证据归一化与 Alpha 出口判断 | 团队 |
| `share-package-spec.md` | 分享包 `.hbox` 格式与字段 | 成员五 |
| `share-package-v1.schema.json` | 分享包 JSON Schema | 成员五 |
| `meetings/README.md` | 每周 Scrum Meeting 记录模板 | 成员八 |

分享包规范目前位于成员五的分支，合并后进入本目录。

## 模块说明

| 模块 | 文档 |
|---|---|
| 后端总览 | `backend/README.md` |
| HTTP 接口 | `backend/app/api/README.md` |
| 应用服务 | `backend/app/application/README.md` |
| 数据层 | `backend/app/db/README.md` |
| 领域模型 | `backend/app/domain/README.md` |
| 文件适配器 | `backend/app/adapters/README.md` |
| 后台任务 | `backend/app/workers/README.md` |
| 前端 | `frontend/README.md` |
| 桌面容器 | `desktop/README.md` |
| 测试 | `tests/README.md` |
| 运行时数据 | `data/README.md` |

## 编写规则

- 接口变更先改文档，再改实现。
- 每个文档开头写明用途、负责人和最后更新日期。
- 文件名使用小写连字符。
- 中文正文，字段名与代码保持一致。
- 不在文档里写真实本机路径、账号或密钥。

## 更新节奏

- 每次 PR 如果改变了接口、字段或错误码，必须同步更新对应文档。
- 每周例会前检查一次文档是否落后于实现。
- 发布前由成员八统一校对文档链接是否有效。
