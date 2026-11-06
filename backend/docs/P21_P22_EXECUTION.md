# P2.1 / P2.2 联合执行记录

2026-11-04。状态：**用户恢复后，P2.1/P2.2 当前约定范围联合验收通过**。用户授权同步推进 Task 2–5；不执行 P2.3 的真实写入。

计划：[联合实施清单](superpowers/plans/2026-11-04-p2122.md)。基准：[P2 设计](superpowers/specs/2026-11-04-p2-design.md)。

- 备份：`artifacts/p2122-backup/source-before-p2122.zip`、`state-before-p2122.db`；不含 `.env`，数据库仅用副本验证。
- Ruling: 无初始提交，沿用功能分支＋明确文件归属与备份，不自动提交全库；代价是没有提交级 diff。
- Pre-flight: AuthService/Policy 事务接口供 guard 转换使用；动作存储与认证模块分开并行，HTTP 与原生运行的整合顺序执行。
- Ruling: 批准后只进入 pending/ready，保留原生暂停，不执行受保护步骤；写入/一次性许可/恢复 worker 属于后续阶段，代价是批准后本批不会自动创建 Issue。
- Ruling: 保持原生分析端点兼容，但必须套相同认证与默认项目授权；不提供匿名开关。旧测试/脚本使用隔离合成凭据，安全反例不用自动挑身份的 helper。
- 最终结果：主环境和独立环境均 206 passed、1 skipped、1 warning；P1 offline 与三类跨进程审批交接验收通过。具体证据和限制见文末最终记录。

## 暂停交接（2026-11-04）

用户提示额度即将耗尽并允许暂停，本批停止继续开发，独立 Task 5 审阅已中断。当前工作已保存，但 **P2.1/P2.2 不标记完成**。

### 已实现与实际证据

- 域 A：本地高熵令牌摘要存储、用户启停/撤销、项目角色、共享事务支持；main/api 默认 Bearer、认证主体派生身份、原生入口认证及 ContextVar；CLI 与旧 HTTP 测试/脚本适配。代理定向 49 passed（`artifacts/p21-final-targeted.log`），后续连接关闭/共享事务回归 4 passed。
- 域 B：`governance/contracts.py/store.py`，动作不可变快照、同键幂等/冲突、修订新版本/撤销旧资格、初始化 CAS、增量 task/run/attempt 映射；24 passed（`artifacts/p22-store-green.log`）。
- 主集成：`governance/approvals.py/workflow.py/api.py`、TraceSink run/attempt 映射与暂停、Workflow 工具边界重新授权。原生发布 Workflow 停在 PAUSED；批准只产生 guard ready/业务 PENDING，writer 仍未实现。最近服务/API/trace 定向 16 passed（`artifacts/p22-integration-green.log`）。
- 基础独立审查发现 JSON 媒体类型绕过重复身份检查，已 3 failed→3 passed 修复；支持规范化 application/json 和 application/*+json（`p2122-review-auth-{red,green}.log`）。
- 真正跨进程退出验收通过：`scripts/accept_p2122.py` → `artifacts/p2122-offline.json`，原生批准落库后 os._exit(31)、guard 撤销后 os._exit(32)，新进程分别修复到 ready/撤销；源分析为显式受控持久化 fixture，不是真实模型或 GitHub 报告，无 GitHub 写入。
- 并行集成中域 B 误启动过全套，日志 `artifacts/p22-store-full.log` 有未完成集成导致的失败；不能当最终基线。主执行者尚未运行稳定后的联合全套、P1 offline 总验收或独立环境复验。

### 恢复时优先处理（未关闭）

1. 独立 Task 5 审查确认：同键第二个 propose 在首请求 claim 初始化但尚未 sink.bind 的窗口，`view()` 调 `store.current_run()` 抛 NotFoundError，合法并发请求会返回 404。需用确定性屏障冻结该窗口写 RED 测试，再让 initializing 预览允许缺失 run binding，返回同一 action 的未完成状态。
2. 独立 Task 5 审查确认：native rejected 已提交、guard 仍 pending 的故障交接，`repair()` 只处理 approved，无法修复拒绝。需先补 RED，再补拒绝方向的保守同步；不得复活 revoked/expired/consumed，不因当前审批人被撤权而重新授予权限。
3. 主执行者发现但尚未补测试：`ActionService.view()` 对 rejected/revoked/expired 仍统一 outcome=null，应与任务终态 failed/false 一致；补三种终态反例后修复。
4. 继续检查 expected_version 与重复决定语义、工具调用前角色撤销、初始化失败展示、快照完整性与跨用户预览；Task 5 独立审查尚未给最终报告，不宣称审查通过。
5. `accept_p2122.py` 已有非零退出诊断，但 timeout/断言异常等失败清单的覆盖需要在后续评审完善；不要把当前通过当成完整 P2 故障矩阵。

### 继续顺序

先读本记录、联合计划及具体代码；现有文件都在同一工作区，勿重新派发已完成域 A/B。先关闭上述实质性缺口，再跑 Task 2–5 定向、完整 pytest、ruff/format/lock、已认证的 P1 offline 总验收、旧库副本迁移兼容与联合产物核对。然后完成独立审查剩余范围、文档和长期基准追加，才考虑本批关闭。

没有创建真实用户凭据、没有操作用户原库（只做在线备份）、没有修改 `.env`、没有提交/推送或真实远端写入。真实 Issue 写入仍属于 P2.3 及后续验收。暂停前没有留下常驻服务。

审阅者的一次隔离临时库位于 `C:/Users/31212/AppData/Local/Temp/tmpk84zih05`，不含用户数据；Windows 框架连接曾阻止清理，审阅者报告自动审批拒绝其后续清理。不要在恢复时跨目录批量清理；如需清理，仅核对该精确目录后处理。


## 恢复执行与最终验收（2026-11-04）

用户“继续执行任务”后恢复。上面的暂停交接保留为历史快照；本节覆盖其未关闭事项。**Task 2–5 当前约定范围完成，下一批为 P2.3 / Task 6；没有提前执行真实 GitHub 写入。**

### 修复与复核

1. 用线程事件固定首请求 claim 后、bind 前窗口，复现重复 propose 的 404；未完成初始化允许无 run binding 的同一动作预览，不重复启动原生 run。
2. 拒绝落库/guard 未变窗口可以幂等修复，失败事件仅一次。拒绝修复不授予权限；即使审批人随后撤权仍可安全同步拒绝。revoked/expired/consumed 不复活。
3. rejected/revoked/expired 的动作预览与任务查询统一 failed/false，带明确 reason_code；原生 PAUSED 独立展示。新增 GovernedTaskResult，防止本批没有 writer 却报告外部操作完成。
4. 初始化失败后同步关闭 guard、将已绑定任务标记失败；重复同键返回失败预览，不自动重试未知的原生初始化。尚未建立 binding 时只有动作预览可用，自动修复/扫描留给 P2.4。
5. 验证首次决定版本冲突、同决定重试、相反决定竞争、来源报告改变不影响旧快照且同键冲突、快照篡改、自批、最小跨用户预览、审批人角色/令牌/账号失效后修复拒绝、工作流运行中撤权后下一工具不派发。
6. 进程脚本新增真实拒绝窗口 os._exit(33)，与批准 os._exit(31)、撤销 os._exit(32) 分别在新进程修复；超时、异常退出和损坏子清单均保存失败清单，默认不运行在线模型。

原三类问题先 5 failed，再治理/API/trace 21 passed；附加初始化失败先失败后修复。附加撤权用例最初误用了 PermissionError，已按实际认证/授权异常类型纠正，不将该测试错误冒充产品漏洞。第一轮全套 205 passed、1 failed、1 skipped（测试替身缺少新读取的原生 status）；补齐符合真实对象的替身并定向 5 passed，之后两环境完整通过。上述失败日志均保留。

### 最终门禁

| 门禁 | 实测结论 | 产物 |
|---|---|---|
| 主环境全套 | 206 passed、1 skipped、1 warning；202.53 秒 | `artifacts/p2122-final-tests.log` |
| 独立虚拟环境 | 同为 206 passed、1 skipped、1 warning；202.15 秒；uv sync --locked 通过 | `artifacts/p2122-clean-tests.log` |
| 静态/格式/锁文件 | ruff check、103 文件格式、uv lock --check 通过 | `p2122-lint.log`、`p2122-format.log`、`p2122-lock.log` |
| 真实进程交接 | 批准→ready、拒绝→rejected、guard 撤销→native 镜像修复；operation 均 prepared、task_completed=false | `artifacts/p2122-offline-resumed.json` |
| 认证后的 P1 总验收 | memory/context/http/feedback 四组件全部通过；localhost HTTP/SSE、stdio MCP、SQLite 与 embedding 真实执行 | `artifacts/p2122-p1-offline.json` |
| 旧库副本兼容 | 16 个旧表 40 行不变；10 会话/15 运行可读；两次迁移；备份文件不变 | `artifacts/p2122-migration.json` |
| 已知密钥扫描 | 配置中的实际模型/GitHub 密钥值未在本批受检源码/测试/脚本/文档/文本证据出现；合成原始用户 token 不落库有测试 | `artifacts/p2122-secret-scan.json` |
| 长期基准 | 仅追加第 12 节，原文前缀字节不变 | `artifacts/p2122-long-term-append.json` |
| 汇总与 hash 核对 | 当前源码/长期基准与场景清单、组件证据核对 | `artifacts/p2122-gates.json` |

旧库备份无 dp_tasks 行（tasks/bindings 均 0）；真实旧任务回填不能由该副本证明，映射兼容与多 attempt 已由合成存储/追踪测试覆盖。独立环境复用宿主 Python 与本地 embedding 缓存，不是新操作系统部署。保留 Windows symlink 跳过及上游 OpenAPI operation ID 警告。

### 审查与范围说明

前轮独立基础审查已经完成，JSON 媒体类型问题已关闭；治理独立审查因用户暂停中断，未产生最终 verdict。本轮按当前不主动启用子代理的执行约束，由主执行者完成剩余范围复核及反例测试；联合计划相应注明这一审查方式调整。不能声称完整独立审查通过，也不以此阻塞已完成的工程验收。

P2.1/P2.2 的保证是可信入口、项目角色、不可变预览、持久暂停/审批及存储交接安全。ready 不是外部发送许可；写端一次性消费、网络防重、unknown 核对、恢复 worker、取消与通用事件重连分别属于 P2.3–P2.5。期限在决定/修复时检查，尚无后台扫描。源报告使用确定性第一项建议，不将这一选择描述为自主模型规划或语义质量验证。

本批未修改 `.env`，未创建真实用户令牌，未写用户原库，未提交/推送；无付费模型或远端写入。新增迁移脚本首次清理遇到 SQLite 连接未关闭，改为显式关闭后复验通过；本次遗留的精确临时副本已按文件单独清理。暂停时旧审阅者报告的 tmpk84zih05 未在本轮操作，不将其状态猜作已清理。
