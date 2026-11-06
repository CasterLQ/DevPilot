# P2.0 执行记录：原生契约与迁移预检

日期：2026-11-04。状态：**P2.0 原生契约与迁移机制预检通过**。范围：P2 设计 Task 1；不执行 P2.1、真实模型或 GitHub 写入；不代表 P2 业务治理已通过。

计划：[P2.0 实施清单](superpowers/plans/2026-11-04-p20.md)。设计：[P2 设计](superpowers/specs/2026-11-04-p2-design.md)。

- Ruling: 用户“开始 P2.0”视为对该设计与本批范围的执行确认；只做 Task 1，不自动执行其余 P2 任务。
- Ruling: 仓库仍无初始提交，不能建立有效 worktree/BASE；沿用当前功能分支和源码/SQLite 备份，不自动提交所有未跟踪文件。代价是本批无提交范围 diff，靠明确文件清单与备份审查。
- Pre-flight: 原生暂停 run/requirement 输出由后续 Task 5 消费；Task 4 必须先定义 task/run/attempt 与状态映射；Task 9 适配查询与流。当前批次不把这些未来接口伪装成已实现。
- Pre-flight: 原生 approval CAS 仅保证单行状态竞争；不能代替 Task 3 鉴权或 Task 6 writer 一次性许可。
- 备份：`artifacts/p20-backup/source-before-p20.zip`、`state-before-p20.db`；前者不含 `.env`，后者仅用于隔离副本诊断。
- 最终验证：136 passed、1 skipped、1 warning；详见末尾门禁。生产源码和锁定依赖保持不变。

## 已核对的原生契约与采用决定

| 项目 | 实测事实 | 后续采用方式 |
|---|---|---|
| 原生暂停/继续 | 三步函数 Workflow 在 Protected 前 PAUSED；独立进程按原 run/session 加载 requirement 并确认继续，Prepare 不重做，Execute/Finalize 各一次 | 原生保存执行位置；Task 5 适配安全业务入口，不让客户端提交任意 requirement |
| 继续重放 | 完成后按数据库 IDs 再 continue 被拒绝；但保存的旧 paused 对象在首次完成后仍可再次 continue，合成 Execute 会计数两次 | 不能用原生状态检查代替 Task 6 writer 一次性许可；恢复每次读当前状态且需要应用 claim/hash/授权检查 |
| 流式暂停 | 当前版本产生 StepPaused，无 WorkflowCompleted；原生存储状态为 PAUSED | Task 5/9 处理真实事件类型，不只等待 WorkflowPaused |
| 拒绝/过期 | on_reject=cancel、on_timeout=cancel 都不执行 Protected；timeout=0 仍先存成 PAUSED，下一进程 continue 才应用超时取消 | 不能假定框架自带后台超时调度；Task 8 负责扫描和派发前截止检查，禁止 timeout=approve |
| 原生业务审批记录 | 单纯步骤 HumanReview 确认暂停没有自动创建 agno_approvals 记录；手动 create_approval 的 context 可持久化 | Task 5 显式适配原生 approval CRUD 与 requirement，不假定二者自动绑定 |
| 审批 CAS | 两个独立进程在屏障后竞争 pending→approved/rejected，只有一个更新成功，旧 expected_status 再更新返回 None | 可复用单行 CAS；不能代替项目权限、跨表事务或副作用幂等 |
| 取消 | 同进程 acancel_run 对进行中的异步读取有效，释放读取后下一个 Protected 不执行；另一进程默认管理器找不到该运行 | Task 8 必须先持久 cancel_requested，由有效 worker 在边界检查；不能承诺中断任意进行中的请求 |
| P1 封装兼容 | 临时 UserScopedWorkflow 原生 PAUSED，但业务 dp_tasks 被标 COMPLETED 并产生 task_completed 终止事件；task_completed 布尔仍为 false，Protected 为零次 | 当前 P1 三路径没有 HITL，保持已有行为；Task 4/5/9 在公开接入暂停前必须完成生命周期与查询/流适配，当前封装不得直接接入写审批 |
| 旧库增量机制 | 备份副本中 10 个会话、15 次运行可读；重复创建应用和示例加表两次，原 15 张数据表的 25 行 hash 完全不变 | 仅证明当前备份与机制；Task 4 才实施正式 dp_task_runs/治理 schema 与回填 |

### 初始失败与修正

- 原生首轮 6 passed、1 failed：预期 WorkflowPaused，与实际 StepPaused 不符。对照流事件及持久 PAUSED 后校正事件契约，保留“不得出现完成事件”的关键断言；不是把暂停当成功。
- 初版探针在子进程失败时丢失错误诊断；新增失败保留测试先 RED，再保存脱敏 diagnostic 文件后 GREEN。诊断揭示数据库读回的 status 可能是字符串，而非枚举；按两种原生表示读取，未修改框架或用户数据。
- 新增旧对象重放和“步骤暂停不自动创建审批”的负向能力测试；这些绿色测试代表限制被准确复现，不代表系统已经防住这些行为。
- Ruling: 本批为原生能力预检，新增契约测试已有行为可直接通过，不伪造 RED；未写生产治理功能。探针错误保留的实现变更由真实失败测试约束。
- Ruling: 不在 P2.0 给 P1 硬加 PAUSED 状态或 task/run 映射，因为它们属于 Task 4/5/9 的关联接口；代价是现有 P1 封装暂时不能安全承载 HITL，记录明确禁止提前接入。

## 当前证据

- 基线：122 passed、1 skipped、1 warning（134.35 秒），`artifacts/p20-baseline-tests.log`。
- 中间定向：10 passed（9.38 秒），`artifacts/p20-contract-final.log`；审查修复后的最终定向计数见下文。
- 隔离副本、包装层诊断与跨进程批准/拒绝/过期/重放：`artifacts/p20-preflight.json`；测试计数全为本地 SQLite marker，不是真实外部写入。

## 独立审查与一次修复批次

- 独立静态只读审查：0 Critical、1 Important、2 Minor；没有运行测试或读取实际数据库。核心暂停/继续、拒绝/超时计数、CAS 与取消范围未发现实质性反证。
- Important：初次兼容子进程以外的 native 非零退出和两条 timeout 路径仍丢诊断。补三个反例为 3 failed、1 passed（`p20-review-red.log`），统一启动器保存阶段名、脱敏输出并抛出错误后为 13 项定向通过。
- Final: Ruling: 将“失败重跑遗留旧成功 JSON”从 Minor 升为 Important——独立读取产物会误判当前结果，属于证据有效性，不是排版完善；代价是失败输出契约从不产出 JSON 改为明确 status=failed。新增预置旧成功文件的反例及失败状态断言共 5 failed（`p20-stale-evidence-red.log`），失败现写入带阶段/原因/诊断引用的清单。
- Final: minor (deferred): 取消测试的外部 Python 子进程在 20 秒 communicate 超时路径尚无显式 kill；正常定向和全套均未发生该超时。本批不声称此测试挂起清理已完善，不影响已验证的进程内/外取消语义；后续测试维护补充清理回归。
- Declined-to-judge 的决定：真实权限/writer/跨表事务/恢复 worker 留在 Task 3–8；P1 暂停封装改造留 Task 4/5/9 且接入前必做；正式治理 schema 和任意历史版本兼容不由示例迁移证明；真实用户数据、最终回归由主执行者的隔离备份/命令验证；真实模型/GitHub 写入不在 P2.0。代价是这些后续能力仍不能被标记为通过。
- 同一次修复批次处理上述 Important，靠失败反例和全套复验关闭，不请求第二位 reviewer 重读测试已覆盖的修改。

## 最终门禁与交接

| 项目 | 结果 | 证据 |
|---|---|---|
| 原生契约＋探针故障回归 | 14 passed，9.07 秒 | `artifacts/p20-final-contract-tests.log` |
| 完整 P1＋P2.0 回归 | 136 passed、1 skipped、1 warning，140.76 秒 | `artifacts/p20-final-tests.log` |
| ruff、格式、uv 锁文件 | 全部通过，未增加依赖 | 最终命令输出、`uv.lock` |
| 隔离兼容与新进程场景 | 旧数据保留，批准/拒绝/过期/数据库重放结果与计数核对通过 | `artifacts/p20-preflight.json` |
| 源码边界 | 备份内 28 个生产源码/依赖文件逐字节不变；P1 验收记录与长期基准也未改 | 源码 ZIP 对照与 `artifacts/p20-gates.json` |

仍跳过 Windows 符号链接测试，仍保留上游重复 OpenAPI operation ID 警告。本批没有重跑独立虚拟环境全套或真实供应商验收，不将 P1 的历史 live 证据当作 P2 真实写入证据。

命令：

```powershell
uv run --locked pytest tests/test_p2_native_contracts.py tests/test_p20_probe.py -q
uv run --locked python scripts/probe_p20.py --output artifacts/p20-preflight.json
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
```

探针默认读取本批在线备份，需要本地已有 `artifacts/p20-backup/state-before-p20.db`；可用 `--backup <sqlite-backup>` 指定另一个备份，仅在副本上诊断，不能当作任意旧版本迁移保证。结果 status=diagnosed 表示记录了能力与限制；正式 P2 门禁尚未实现。

本批完成 Task 1；P2.1 的认证/授权、Task 4/5 的暂停状态适配、Task 6 写入防重及后续恢复均未实施。README、设计状态、实施清单与 SESSION_HANDOFF 已同步。没有提交/推送、常驻服务或真实外部写入；源码 ZIP/数据库备份与本批证据保留。
