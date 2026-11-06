> 2026-11-06后端当前P4.3三个资源子批次均已交付，MCP结果见 [执行记录](P43_MCP_EXECUTION.md)，83项相关回归及静态检查通过。前端另对话按 [MCP共同契约](../../docs/P43_MCP_API_CONTRACT.md) 及Memory/Knowledge契约接续浏览器验收。后端可承接具体联调并细化P4.4单机Compose复现/恢复。P3冻结质量状态为未通过，清理被拒记录按用户安排保留。下文为历史交接。

> 2026-11-06当前后端接续为P4.3受信任MCP只读管理。Memory与Knowledge后端范围已完成，Knowledge结果见 [执行记录](P43_KNOWLEDGE_EXECUTION.md)，前端接 [共同契约](../../docs/P43_KNOWLEDGE_API_CONTRACT.md)。Knowledge相关88项测试通过，本次恢复核对源码hash并补4项复验通过。P4.3整体待MCP和资源浏览器证据，P3冻结质量状态为未通过。清理被拒记录由用户后续处理，下文为历史交接。

> 2026-11-05当前后端进度为P4.2查询适配交付，121项相关回归及静态检查通过。用户指定后续前端由独立对话负责，当前对话维护backend/及共享契约。后端结果见 [P42_EXECUTION](P42_EXECUTION.md)，跨端接续见 [P4.2交接](../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)。P4.2浏览器整体验收待前端，P3冻结质量状态为未通过。下文保留历史记录。

# DevPilot 项目交接

## 当前进度追加：P3.1（2026-11-04）

P3.1 当前约定范围验收完成：完整328 passed、1 skipped、1 warning，44项定向通过，36/36 Mock槽位执行（1项预设失败保留）。评估运行器、原始证据、人工评分 revision 和独立 cohort 报告已实现；最终验收以 [执行记录](P31_EXECUTION.md)和 `artifacts/p31-gates.json` 为准。使用入口：[运行与人工评分](P31_EVALUATION_RUNNER.md)。P3.0 的数据/协议/发布锚点未改；P3 整体未验收，真实质量仍 not_evaluated。

下一阶段 **P3.2：真实模型固定基线与人工语义复核**。先核对供应商配置、实际返回 model、当日价格和用户费用约束；完整36×3、新输出目录、保留所有失败。SDK retries 在实验中为0，未知 usage 停批；本地价格授权记录不代表供应商硬扣费限额。不要把 Mock 或固定仓库 fixture 写成真实 GitHub/真实模型质量。

当前评估批次不自动恢复/重跑；超时 worker 整树停止，已发送调用和停止信号从 journal 恢复，剩余槽位 not_run。人工评分必须引用确切原始 artifact/hash，空项 pending，不自动用 LLM judge 填满。前端和业务 API 没有本批变更，前端继续按共享 B1/B2 交接推进。

## 当前进度追加：P3.0（2026-11-04）

P3.0 评估输入/评分协议已冻结，详见 [执行记录](P30_EXECUTION.md)、[评估协议](P3_EVALUATION_PROTOCOL.md)和 [样本目录](P30_CASE_CATALOG.md)。`backend/evals/p3_v1/` 含 36 个合成 case、18 份固定来源和 26 条人工 gold claim，24 development＋12 reserved；27 个工作流/序列 case 与 9 个组件 probe 分开。真实质量状态为 **not_evaluated**，没有模型基线成绩。

下一批 **P3.1：运行器、逐条证据/评分和失败保留**。先消费冻结 manifest，用 Mock 冒烟验证工程；P3.2 才显式跑真实供应商。不得给被测模型传 gold/expected/相关性标签；缺失 usage 或人工语义分不能填零或通过。静态验证命令从 backend 执行 `uv run --locked python scripts/validate_p3_dataset.py`。

用户将前端交给另一个对话。其工作入口为 [前端 B1/B2 交接](../../docs/FRONTEND_NEXT_HANDOFF.md)：先 B1 契约/身份/状态/BFF，再 B2 工作台/历史/自动补流。拟新增产品查询 API 需共享 docs 协调；不要同时改 P3 数据、生产 Agent 或后端 API。P3.0 本身没有 API 变更。

## 文档位置更新（2026-11-04）

后端开发文档已从项目根 `docs/` 迁至本目录 `backend/docs/`，保留原文件名和内部层级。前端设计/实施计划已归入 `frontend/docs/`；跨端同步入口为 [项目共享文档](../../docs/README.md)。本节之后的旧布局叙述保留为历史快照，当前引用路径已适配。验收产物仍在项目根 `artifacts/`，历史清单及 hash 不回写。

## 当前进度追加：P2.6 与第二阶段验收（2026-11-04）

**P2.0–P2.6 当前约定范围整体验收通过。** 主环境和独立 venv 完整回归均为 273 passed、1 skipped、1 warning；双环境 P2 各 13 场景通过（成功 operation 单 POST，六类禁止写入为 0）、双环境 P1 offline 和旧库副本兼容通过。真实闭环为私有仓库 [Issue #1](https://github.com/CasterLQ/devpilot-p2-acceptance/issues/1)：用户确认完整动作/hash 后，审批 API＋真实 writer MCP 创建，GET 核对并在新进程重复同键/恢复后仍只有同一个对象。

继续先读 [P2 整体验收](P2_ACCEPTANCE.md)、[P2.6 记录](P26_EXECUTION.md)、`artifacts/p26-gates.json`。本轮真实 GitHub 源报告是明确标记的治理夹具、模型未调用；共享既有 PAT 是用户明确允许的验收例外，不是最小权限或企业双人登录验收。生产 backend/src 未变、.env 未编辑、原库只在线备份，前端工作保留。无提交/推送或常驻验收进程。

**下一阶段：P3 系统性任务质量评估规划。** PDF/私有知识、记忆冲突/过期、通用分析恢复、生产 IAM/部署等缺口继续以长期目标为准。下方所有 P2.5 及更早“下一批 P2.6”“真实写入未执行”段落均为历史快照，由本节覆盖，不重写其原文。

## 当前进度追加：P2.5（2026-11-04）

Task 9 已完成当前范围：治理结果 JSON/GET/审批预览与 SSE final result 共用同一状态映射；持久 Last-Event-ID 重连只接受当前任务已有 event ID；等待审批、取消请求、恢复中和待核对都不是业务成功；流中持续复核权限；审批人只见必要预览；审批、授权、claim、恢复、取消、dispatch 和核对均记录 actor/run/attempt。详情见 [P2.5 执行记录](P25_EXECUTION.md)。下一步为 **P2.6 / Task 10–11：故障矩阵、独立验收及用户指定测试仓库的场景 C**。

本节覆盖下方 P2.3/P2.4 阶段快照中“下一批 P2.5”和“SSE 待后续”的状态；为保留交接历史而未改写下文原文。

继续时检查本批记录和 `artifacts/p25-gates.json`。真实 GitHub 写入仍待 P2.6，需可写测试仓库及最小权限独立令牌；unknown 不重发，游标只能在同一任务重连。保持 `.env` 和运行数据库原件不动；无提交、推送或常驻 worker。

## 当前进度追加：P2.3/P2.4（2026-11-04）

本节覆盖下文历史快照中的“P2.3 未开始”。Task 6–8 已实现受控 Issue writer MCP、单次发送许可/操作账本、原生 run 恢复 worker、持久取消、期限和角色失效终止、未知结果只读核对；验证结果和限制见 [P2.3/P2.4 执行记录](P23_P24_EXECUTION.md)。下一批为 **P2.5 / Task 9：API、SSE 与审计整合**；P2 整体未完成。

继续工作先读本批记录及 `backend/src/devpilot/governance/recovery.py/execution.py`。不得将 dispatching/unknown 重置为 prepared，也不能因 worker 租约到期重新 POST；核对无唯一匹配要等待人工。真实 GitHub 写入仍待 P2.6，须有明确的可写测试仓库和独立写令牌。`.env` 未修改，无真实写入或付费模型调用。

本批原生暂停以同一 run/session/attempt 继续，不重跑源分析；拒绝/撤销/到期由扫描安全停止原生暂停。取消被占用的任务先返回 cancel_requested，派发后为 action_in_flight，核对成功保留 Issue 及 late_cancel。人工核对可能先完成业务状态而原生仍 PAUSED，P2.5 要保留二者的真实区别。

共享工作区在验收期间另有 `/devpilot/me` 与前端改动；本轮保留这些改动，只修复其测试中缺少的 headers 定义。当前 Git 仍未进行提交/推送。最终测试记录以本批执行记录文末为准，下文数字属于历史快照。

更新：2026-11-04。P0 与 P1.1–P1.6 已交付；P1 当前约定范围整体验收通过，P2.0 原生契约预检已通过。**P2.1/P2.2 当前约定范围联合验收通过；P2.3 及以后未开始，P2 整体未完成。** 长期方向以 [长期目标和验收基准](LONG_TERM_GOALS_AND_ACCEPTANCE.md) 为准。

## P1 最终验收快照

- 主环境和独立虚拟环境完整回归均为 **122 passed、1 skipped、1 warning**；uv 锁文件、ruff 与格式检查通过。跳过 Windows 符号链接测试，保留上游 OpenAPI operation ID 警告。
- `artifacts/p1-offline.json`、`p1-offline-clean.json`、`p1-live.json` 均 passed，四组件证据及各 41 个源码/锁文件/长期基准 hash 已重新核对；汇总 `artifacts/p16-gates.json`。
- live 使用 DeepSeek / deepseek-flash 和真实 GitHub agno-agi/agno。强制有限反馈仍标记 controlled_mock；简单格式/框架声明规则捕获，已支持格式确定性应用。不能称为全流程纯模型抽取、模型稳定成功率或生产验收。
- SQLite 备份副本中的 10 个旧会话、15 次运行可读，25 行原数据校验未变，新 Mock 任务写入/查询一致；用户原库未写入。
- 源码及数据库备份：`artifacts/p1-backup/`。四次失败 live 清单与诊断保留，最终成功 execution_id=`72842c24-17bf-42d8-ae36-3d83adc1a8ef`。临时验收库已清理，产物里的 task_id 仅供关联。

## 当前目录与启动位置

本轮已完成后端目录迁移：Python 工程位于 `backend/`，包名仍为 `devpilot`；进入 backend 后运行 uv/test/scripts，或从根目录用 `uv run --locked --directory backend ...`。配置和 data 位于 backend，docs/artifacts 保留根目录。历史文档中的 src/tests/scripts/data/uv.lock 在当前工作区需加 backend 前缀；历史证据不回写。

入口见 [后端 README](../README.md)、[迁移记录](BACKEND_LAYOUT_MIGRATION.md) 和 `artifacts/layout-gates.json`。新的虚拟环境为 `backend/.venv`；旧根环境已归档，仅作回退。P2.1/P2.2 功能未改，前端及部署只保留目录边界。迁移后新环境完整回归 209 passed、1 skipped、1 warning；P1 offline、P2.2 进程交接、旧库副本、静态检查与 Python 包构建通过，结果见迁移记录。

## 下一次从哪里开始

**下一批：P2.3 / Task 6，受控 writer MCP 与操作账本。** 先读 [P2.1/P2.2 联合执行记录](P21_P22_EXECUTION.md) 文末最终验收、[P2 设计](superpowers/specs/2026-11-04-p2-design.md) Task 6；本轮只完成 Task 2–5，不自动继续写入阶段。

当前本地 Bearer/项目角色、不可变动作、原生暂停和持久审批已实现；批准仅为 guard ready / 业务 PENDING，native PAUSED、task_completed=false。拒绝/过期/撤销和初始化失败不能报成功。恢复时要保留认证/参数 hash/审批版本/撤销优先级及受保护 executor 的 fail closed 边界，不能直接调用原生 continue 绕过未来 writer 权限消费。

主环境与独立虚拟环境完整回归均 **206 passed、1 skipped、1 warning**；静态/格式/锁检查通过。`p2122-p1-offline.json` 四组件总验收通过；`p2122-offline-resumed.json` 真实退出后修复批准/拒绝/撤销三个交接窗口。源报告为受控持久化 fixture，零 GitHub 写入，未调用付费模型。旧库副本 16 表/40 行未变，10 会话/15 运行可读；备份没有旧任务行，旧绑定由合成测试覆盖。汇总见 `artifacts/p2122-gates.json`。

P2.0 最终结果：主环境完整回归 **136 passed、1 skipped、1 warning**（140.76 秒），定向 14 passed；ruff、格式与锁文件检查通过，未改生产源码或依赖。当前只证明原生能力和增量机制，不是审批/恢复产品验收；未重跑独立环境或真实模型/GitHub。汇总为 `artifacts/p20-gates.json`，记录保留一项取消测试挂起路径的子进程清理 Minor。

P2 最新入口为 [P2 设计](superpowers/specs/2026-11-04-p2-design.md)、[P2.0 清单](superpowers/plans/2026-11-04-p20.md) 和 [P2.0 执行记录](P20_EXECUTION.md)。P2.0 当时预检暴露了四项必须保留的边界：旧 paused 对象可重放；步骤暂停不自动写业务 approval；默认取消仅本进程有效；P1 包装层将原生 PAUSED 标成业务 COMPLETED。P2.1/P2.2 已完成 Task 4/5 映射与审批适配并修复暂停状态；生产三条分析路径仍未增加 HITL，发布使用独立 Workflow。Task 6/8/9 的一次性写许可、持久取消及完整查询/SSE 改造仍待后续，不能把一个 requires_confirmation 配置当作治理完成。

先阅读 [P1 验收记录](P1_ACCEPTANCE.md) 最后的 P1.6、[执行记录](P16_EXECUTION.md)、[面试说明](../../INTERVIEW_NOTES.md)；运行方式及独立环境复现见 [README](../../README.md)。重新开发前检查 Git 状态、当前源码与服务状态，不把历史日志当作新代码的通过证明。

P2.1/Task 2–3 和 P2.2/Task 4–5 已完成当前范围；接下来按 P2.3 接入受控写入，之后推进恢复。当前只读工具、原生运行存储、新进程续聊、上下文重建和 SSE 断连继续，均不能代替上述能力。P3 的系统性语义质量评估、P4 的界面/Docker 仍待实施。

## 工作区注意事项

仍在 `feature/p1-memory`，Git 无初始提交、项目文件未跟踪；没有自动提交/推送或创建 PR。用户 `.env` 保持原状，不展示密钥或原始用户数据库。验收脚本使用独立临时数据，禁止清空共享数据目录。独立依赖环境位于忽略的 `artifacts/p1-clean-venv`；没有留下本次验收常驻服务。

当前工作区已接入本地 Bearer、项目角色和持久审批，联合离线验收通过；P1 历史快照中的“调用方声明身份”不再描述当前代码。尚无外部 IAM、生产部署或真实写入验收；受限路由与合法引用不等于通用语义正确性。完整边界见最新联合执行记录，简历和面试仅使用已有证据支持的表述。


治理审查边界：原独立审查在暂停时中断；本轮由主执行者完成已报告问题与剩余范围复核，没有声称完整独立 verdict。初始化自动修复、批量期限扫描、写入/取消/未知结果和 P2.5 SSE 尚待后续；完整 P2 的真实仓库写入仍需用户指定测试仓库及最小权限配置。


## 当前后端资源接续（2026-11-06）

P4.3 Memory后端子批次完成，81项相关回归及静态检查通过，当前对话接续下一资源MD/TXT Knowledge。先读 [Memory执行记录](P43_MEMORY_EXECUTION.md) 与 [P4.3共同契约](../../docs/P43_MEMORY_API_CONTRACT.md)，再按共享P4计划细化Knowledge。前端由独立对话负责，P4.3整体待全部资源与浏览器验收，P3冻结质量状态为未通过。
