# 总览与观测后端适配实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 交付两个经过主体与项目授权的只读聚合接口，供前端替换多次独立统计读取。

**Architecture:** 沿用 SQLite、Policy、任务最新 attempt 绑定、task_lifecycle 与现有安全 TaskSummary。所有统计与近期任务在同一 SQLite 读事务计算，返回前以新事务检查身份、角色集合和项目授权版本。新增查询与聚合模块，不调用模型或外部工具。

**Tech Stack:** FastAPI、Pydantic、SQLite、pytest，沿用现有锁文件。

**Spec:** 根目录 docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md。

## 口径与工程决定

- GET /devpilot/dashboard，project_id 必填，started_from/started_before 为有限非负 Unix 秒半开区间。task_counts.total/by_lifecycle 和最多 8 项 recent_tasks 使用本人逻辑任务最新 attempt。仅审批人任务区为 null。生命周期计数单独定义，本批不增加 business_success 指标。
- pending_approvals 采用当前项目 approvals.read 的既有可见范围，guard=pending，全部时间，返回明确 scope 与 time_basis。viewer 为 null。仅读取，无过期状态写回。
- GET /devpilot/observability/summary，同一时间参数，可选 workflow_id，仅 tasks.read。所有事件须匹配 user/project/task/latest run/session/workflow/attempt，忽略旧 attempt 和无效绑定。
- 工具和角色以终态事件计数，状态矛盾列 unclassified。MCP 明确记录、旧六工具名称推断和其他来源分别计数。
- 只累加角色终态事件 usage.total_tokens 的非负整数，包含真实 0。未知为 null，sample_count/eligible_count 明确，估算和 manifest 不参与。角色执行可能含多次 provider 请求，provider_request_count 与 provider 耗时、成本为 null。
- 时长分别统计角色执行（仅有 agent_run_including_tools 标记）、工具调用和逻辑任务从创建到匹配终态事件的墙钟时间。缺失、非有限、负值与倒序时间排除并显示覆盖。
- 趋势使用任务创建时间归桶。短于 48 小时用 UTC 整小时，否则按 UTC 整日倍数选择桶宽，约最多 121 桶，回显秒数和边界。各桶沿用总体聚合口径。
- Git 无 HEAD，沿用现有工作区和文件快照。前端由独立对话负责。本批只写 backend、共享契约与测试证据，P3 冻结状态仍未通过。

## Review Focus

- 仅审批人不能从快照获得他人私有任务或事件统计。
- 组装期间角色降级、令牌撤销和授权版本改变必须安全拒绝。
- 多 attempt、并行角色、Reviewer 重试及重复 manifest 不得重复计数。
- native PAUSED 时账本业务已完成，生命周期仍取业务任务状态。
- 未知 usage 与真实 0、坏耗时、半开区间边界需要直接反例。

## Task 1 — 授权 Dashboard 快照

Files 为 src/devpilot/insights.py、insights_api.py、main.py 与 tests/test_insights.py。

- [x] 写正常计数、近期任务、空数据、角色范围、时间校验、快照期间状态变化与撤权测试。
- [x] 运行并确认接口缺失的 RED。
- [x] 实现单读事务任务/审批投影和新事务授权复核，DTO 注册。
- [x] 定向 GREEN，确认原任务查询兼容。

## Task 2 — 跨任务观测汇总

Files 增加 src/devpilot/insight_metrics.py，复用 Task 1 的授权快照。

- [x] 增加绑定隔离、usage 空/0/坏值、并行角色与重试、MCP 来源、耗时覆盖和趋势桶测试。
- [x] 先运行缺失能力 RED，再实现最小纯数据聚合。
- [x] 实际隔离 Mock 工作流验证两接口、OpenAPI 与安全响应，不使用付费模型或真实外部写入。
- [x] 运行相关产品/观测/治理/认证定向回归与 Ruff、格式、锁文件检查。

## Task 3 — 契约与交接

- [x] 交付 docs/INSIGHTS_API_CONTRACT.md、脱敏实际响应与 backend/docs/INSIGHTS_EXECUTION.md。
- [x] 在前端请求文档追加交付状态与接入入口，标明采集和性能限制。
- [x] 核对冻结材料与 P3 保护文件，保存本批源文件 hash。

## 退出记录

104 passed、2 个既有 warning，37 项新增、67 项既有相关回归。Ruff、118 文件格式与 125 包锁文件检查通过。独立审查发现的极大时间上界和均值溢出问题已修复并补反例。实际隔离应用、向量检索和 stdio MCP 参与，付费模型和外部写入为 0。详情见 [执行记录](../../INSIGHTS_EXECUTION.md)。
