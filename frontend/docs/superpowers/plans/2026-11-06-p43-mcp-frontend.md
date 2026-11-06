# P4.3 MCP 前端接入计划

> 使用 superpowers:executing-plans 执行本批，按下列复选框记录验收。

**Goal** 将受信任MCP清单、显式发现/检查、本人调用历史接入真实后端。

**Architecture** 复用同源BFF、TanStack Query、Zod和身份/项目作用域。页面为服务器概要、工具卡片与历史表格。清单/历史自动读取，发现/检查用显式操作请求，离页和作用域变化中止请求并清理当前MCP缓存。状态来自后端。

**Tech Stack** 现有Next.js、React、TypeScript、Tailwind样式、Zustand、Vitest、Playwright。

**Spec** [MCP契约](../../../../docs/P43_MCP_API_CONTRACT.md) 与 [后端执行记录](../../../../backend/docs/P43_MCP_EXECUTION.md)。用户已授权执行本次交接中可同步的前端项。

## Global Constraints

- 产品代码仅在frontend修改，跨端需求写共享docs。当前无HEAD，先保存目标文件快照/hash。
- 固定project-readonly服务器与六个只读工具，API不包含通用配置和执行入口。
- viewer/developer可读，developer可check。接口授权以服务端为准。
- 检查协议、配置可用、终态调用结果各自展示。本人终态事件总数不作实时运行数。
- GET tools和POST check均由用户显式触发，关闭自动重试、轮询和焦点重新发现。

## Review Focus

1. 401/403/404或作用域错配隐藏旧内容、停止读取，晚到回调不得恢复旧数据。
2. HTTP200 timeout/unavailable显示失败，GET tools503刷新清单读取检查记录。
3. 切主体/项目、降权、离页时取消连接读取并清理工具、检查和历史。
4. 筛选和分页不把空页伪装为无历史，legacy_tool_name明确显示来源推断。
5. 工具schema、历史和检查解析兼容实际字段，凭据只由BFF携带。

## Task 1　服务与BFF

文件为src/types/mcp.ts、src/services/mcp.ts、src/lib/server/proxy-policy.ts，测试为tests/mcp.test.ts与tests/proxy-policy.test.ts。

接口为listMcpServers(projectId,signal)、discoverMcpTools(projectId,signal)、checkMcpServer(projectId,signal)、listMcpCalls(projectId,filters,signal)，类型从schema推导。响应检查项目、固定服务器及调用筛选绑定，所有请求使用现有apiJson。

- [x] 先写参数/状态/作用域/白名单回归，观察失败后实现并跑定向测试。

## Task 2　MCP页面

文件为src/features/mcp/mcp-center.tsx、mcp-inventory.tsx、mcp-call-history.tsx、src/app/(protected)/mcp/page.tsx与src/styles/globals.css。服务消费Task 1，页面参数由当前身份项目提供。

- [x] 实现概要、显式操作、完整参数schema、配置不足提示、三个检查状态和错误恢复。
- [x] 实现本人历史筛选、分页、任务跳转、来源推断、空页与权限清理。
- [x] 组件回归验证显式请求次数、失败状态、缓存清理、晚到响应和移动布局。

## Task 3　联调与交接

文件为e2e/mcp.spec.ts、e2e/support/backend.py和本批前端/跨端文档。测试host复用真实后端app、独立临时数据库与真实本地stdio。异常仅在测试host定向注入，测试账号权限与夹具明确标注。

- [x] 浏览器覆盖发现、检查与刷新持久化、viewer拒绝check、主体/项目隔离、终态历史、筛选分页、失败与撤权。
- [x] pnpm test/lint/build/typecheck与Playwright，记录准确范围与日志。
- [x] 独立审查一次，修复具体问题并复跑受影响门禁，更新共享同步。

2026-11-06本批完成。结果和限制见 [MCP前端执行记录](../../P43_MCP_EXECUTION.md)。
