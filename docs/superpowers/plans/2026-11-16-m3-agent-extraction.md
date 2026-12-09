# M3 真实Agent抽取计划

M2退出后接续，旧源码路径以backend/src/devpilot为根，新引擎路径以devpilot-agent-engine/src/devpilot_engine为根。目标为真实Agno接入现有execution/lease/Outbox边界。

## 第一批运行边界

- [x] 阅读workflow.py、config.py、models.py和scope.py的构造点，冻结`AnalysisRuntime.execute(command, lease, dependencies)`入口。
- [x] 将执行、命令接管、事件发布和LOST监测作为独立运行角色部署，验证阻塞执行期间started/heartbeat可见，保留M2替身作为离线fixture。
- [x] 复用M0固定的Python3.13与Agno3.1.12，定向增加必需依赖并核对锁文件差异。
- [x] 将execution.py/worker.py按职责抽取storage/runtime/messaging，保持任务、消息和lease接口兼容。execution.py保留兼容导出，worker.py保留CLI及既有角色入口；数据库/执行仓储/Outbox存储、授权/执行器/离线替身、消费/发布/事件组装已独立。

## 第二批持久化与上下文

- [x] 旧MemoryStore、MemoryService、History和ContextManager改为依赖注入，owner包含tenant/user/project，MySQL仅使用引擎账号。
- [x] Agno原生session/run先持久化并读回，再提交应用终态与Outbox。覆盖原生run已写入但应用结果未提交的核对窗口。
- [x] Context快照SQL移入引擎仓储，保留保护块、预算、压缩和memory fingerprint失效规则。
- [x] 以跨进程记忆/快照读取、删除失效和旧lease拒绝提交组成定向离线验证。

## 第三批Workflow与只读工具

- [x] 按迁移映射提取workflow.py、agents.py、planning.py、review_guard.py、structured_output.py，保留Router/Parallel/Loop和有界复核。
- [x] 保留MCP schema、工具必须执行、来源合并、文件边界、固定GitHub GET主机和模型边界预算，每次调用前在线复核执行授权。
- [x] 知识索引固定到已发布不可变generation，继承文件hash与删除失效检查，Java仍负责配置/发布权威。
- [x] 真实报告与usage接入现有artifact和事件投影，补齐长历史分页追赶、16MiB边界的数据库容量与读写验证。

## 退出条件

- [x] 离线真实Agno编排、核心路由/并行/预算/作用域和引用回归通过，保留未采集usage状态。
- [x] 真实模型只读联调形成具体配置、调用预算与证据记录，经用户明确授权后执行。
- [x] M3验收完成后细化M4前端/资源适配。P3冻结语义验收结论继续按原记录维护。

M3实施项已全部完成，实际结果及阶段边界见 [M3验收](../../architecture/execution/M3_ACCEPTANCE.md)。下一批 [M4计划](2026-11-16-m4-product-resources.md) 已细化，本轮不启动。
