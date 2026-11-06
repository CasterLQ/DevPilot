# P4.3 Memory 与 Knowledge 前端实施

> 使用 executing-plans 依次完成两个资源子批次。用户已授权“推进4”，沿用上一批精简测试要求。

**Goal** 将既有记忆与知识接口接入独立产品前端，完成真实持久资源管理。

**Architecture** 复用 Next.js BFF、统一请求、Zod、TanStack Query、身份和项目状态。公共资源请求边界负责中止与拒权清理，Memory 和 Knowledge 分开服务、页面和验收。

**Spec** [Memory契约](../../../../docs/P43_MEMORY_API_CONTRACT.md)、[Knowledge契约](../../../../docs/P43_KNOWLEDGE_API_CONTRACT.md)、[阶段计划](../../../../docs/P4_PHASE_PLAN.md)。

## 约束与决定

- 业务改动限frontend与共享docs，保持已有后端接口所有权。
- 当前编号4按P4.2完成后的资源管理接续执行，先Memory再Knowledge。保留现有UI风格和受信任MCP成果。
- Memory捕获1–8000字符，编辑1–2000字符。搜索≤200字符，明确limit20分页。版本仅展示修订号，操作确认说明以当前提交值保存。
- Knowledge只接受严格UTF-8 MD/TXT≤65536字节。上传、整体重建和检索分别显式触发，超时先GET index核对持久状态。索引请求及indexing/running状态轮询，拒权/离页停止。
- 任一读写均消费中止信号，旧身份/项目的响应不更新当前UI。写操作同步锁定且无自动重试，错误后重读实际状态。
- 复用现有Dialog，编辑/删除确认显示具体对象与内容。文件内容、检索内容使用安全纯文本。
- 新增检查聚焦运行时契约、大小/UTF-8、拒权与晚到响应，浏览器每资源2个场景。共享变动复用既有回归。
- 无HEAD工作区按修改前快照与最终hash核对，不建立全仓提交。

## Memory子批次

- [x] 新增types/memory.ts及services/memories.ts，校验响应、查询和对象标识。
- [x] 资源边界统一中止写入、拒权隐藏和缓存清理。页面按身份/项目/角色重建。
- [x] Memory接捕获、搜索、scope/kind、分页、来源/期限/版本及编辑/删除确认。空提取与不确定写入说明实际结果需重读。
- [x] 少量关键检查红绿验证，真实隔离后端+BFF验证持久CRUD、角色与项目隔离。

## Knowledge子批次

- [x] 精确BFF路由、types/knowledge.ts及services/knowledge.ts，严格UTF-8文件解码和字节限制。
- [x] Knowledge接文档列表/搜索/分页、上传、整体索引与持久job、检索证据和删除确认。
- [x] 超时/409后查询index状态，禁止自动重发重建。切项目隐藏旧文档/检索/作业和操作提示。
- [x] 少量关键检查及真实上传→索引→检索→删除浏览器验证，viewer和跨项目边界复验。

## 收尾

- [x] 一次有界独立审查，修复确切问题。
- [x] pnpm test/lint/build/typecheck及资源定向浏览器门禁。更新实施状态、API、执行记录和共享接口同步。
