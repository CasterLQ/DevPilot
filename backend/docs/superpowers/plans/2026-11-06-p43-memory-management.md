# P4.3 Memory 后端实施计划

> 执行采用 superpowers:executing-plans，按任务记录验证，结束时一次独立审查。

2026-11-06。依据共享P4阶段计划，每次处理一个资源子批次。本次为Memory，后续依次Knowledge与受信任MCP只读管理。当前对话负责backend/和共享契约，前端由另一对话接续。

## 目标和现有设计

复用当前Agno记忆存储、显式捕获及CRUD。GET /devpilot/memories增加q、kind、limit、offset，保留scope筛选。q最多200字符，key/value字面搜索。limit显式指定时范围1–100，未指定时保留原完整列表行为，响应补total/limit/offset。updated_at DESC/id DESC稳定排序。用户级偏好跨授权项目，项目事实按用户/项目隔离，任务episode和过期记录继续排除。

MemoryService.capture_explicit增加可选authorize回调，在提取结束后、每条记录写入前及返回前复核。该回调下沉至MemoryStore，在内部lookup和数据准备后、SDK调用紧前执行。HTTP传入现有subject权限检查，工作流旧调用保持兼容。读取、编辑和删除返回前也复核主体，捕获等待期间撤权时写入前拒绝。

编辑仍沿用value字段与2000字符限制，存储版本和来源字段沿用当前MemoryRecord。并发编辑仍是原有后写覆盖行为，版本冲突和批量事务作为后续差距记录。

## Task 1 列表搜索和分页

- [x] 先补受控失败测试，覆盖AND条件、key/value字面搜索、空页/total、并列时间稳定排序及非法参数。
- [x] 在MemoryService增加list_page，以已限定所有者的现有store.list为来源，API只负责参数和授权。
- [x] 验证未传limit的旧调用行为和user/project作用域，隐藏task_episode与过期记忆。

## Task 2 捕获授权与持久CRUD

- [x] 先复现提取等待期间令牌撤销/账号停用/角色撤权仍写入的行为。
- [x] 在MemoryService与HTTP接入授权回调，读取和修改返回前复核。
- [x] 真实隔离app验证捕获→搜索→编辑版本/来源→重启后读取→删除→重启确认，以及跨主体/项目和敏感输入拒绝。
- [x] 验证修改/删除后recall不会复活旧偏好，使用显式JSON/Markdown输入及Mock设置。

## Task 3 验证与交接

- [x] 运行Memory管理、既有Memory/P1记忆、认证/授权及相关API定向回归，Ruff/格式/锁文件检查。
- [x] 一次独立后端审查，重要问题补反例集中修复。
- [x] 保存隔离HTTP证据，更新后端执行记录、共享Memory契约与长期进度。
- [x] 保留前端对话的并行成果，P4.3整体状态继续等待Knowledge、MCP和各资源浏览器验收。

本批验证采用临时SQLite/项目/合成账号，付费模型和真实GitHub动作按相应批次授权处理。P3冻结质量状态为未通过。

## 实际退出

Memory后端范围完成。81项相关回归、Ruff、107文件格式和锁文件检查通过。独立审查Important已补反例修复，Minor与非事务限制记录在[P43_MEMORY_EXECUTION](../../P43_MEMORY_EXECUTION.md)。前端另对话接续，下一后端资源子批次为Knowledge。
