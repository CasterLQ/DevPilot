# M3 真实Agent抽取计划

M2退出后接续，旧源码路径以backend/src/devpilot为根，新引擎路径以devpilot-agent-engine/src/devpilot_engine为根。目标为真实Agno接入现有execution/lease/Outbox边界。

## 第一批运行边界

- [ ] 阅读workflow.py、config.py、models.py和scope.py的构造点，冻结`AnalysisRuntime.execute(command, lease, dependencies)`入口。
- [ ] 将执行、命令接管、事件发布和LOST监测作为独立运行角色部署，验证阻塞执行期间started/heartbeat可见，保留M2替身作为离线fixture。
- [ ] 复用M0固定的Python3.13与Agno3.1.12，定向增加必需依赖并核对锁文件差异。
- [ ] 将当前execution.py/worker.py按职责抽取storage/runtime/messaging，保持任务、消息和lease接口兼容。

## 第二批持久化与上下文

- [ ] 旧MemoryStore、MemoryService、History和ContextManager改为依赖注入，owner包含tenant/user/project，MySQL仅使用引擎账号。
- [ ] Agno原生session/run先持久化并读回，再提交应用终态与Outbox。覆盖原生run已写入但应用结果未提交的核对窗口。
- [ ] Context快照SQL移入引擎仓储，保留保护块、预算、压缩和memory fingerprint失效规则。
- [ ] 以跨进程记忆/快照读取、删除失效和旧lease拒绝提交组成定向离线验证。

## 第三批Workflow与只读工具

- [ ] 按迁移映射提取workflow.py、agents.py、planning.py、review_guard.py、structured_output.py，保留Router/Parallel/Loop和有界复核。
- [ ] 保留MCP schema、工具必须执行、来源合并、文件边界、固定GitHub GET主机和模型边界预算，每次调用前在线复核执行授权。
- [ ] 知识索引固定到已发布不可变generation，继承文件hash与删除失效检查，Java仍负责配置/发布权威。
- [ ] 真实报告与usage接入现有artifact和事件投影，补齐长历史分页追赶、16MiB边界的数据库容量与读写验证。

## 退出条件

- [ ] 离线真实Agno编排、核心路由/并行/预算/作用域和引用回归通过，保留未采集usage状态。
- [ ] 真实模型只读联调形成具体配置、调用预算与证据记录，经用户明确授权后执行。
- [ ] M3验收完成后细化M4前端/资源适配。P3冻结语义验收结论继续按原记录维护。
