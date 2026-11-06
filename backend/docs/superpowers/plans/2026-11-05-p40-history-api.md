# P4.0 历史查询 API 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** 交付授权任务/会话历史的三个只读API，解除前端B2接口依赖。

**Architecture:** 新增产品查询适配层，从已授权任务和当前run绑定读取，复用现有Policy及TraceSink权威结果。前端继续使用Next.js BFF和history service。

**Tech Stack:** 现有Python/FastAPI/Agno/SQLite、Next.js/TypeScript。

**Spec:** [P4阶段计划与P4.0契约](../../../../docs/P4_PHASE_PLAN.md)、[原B2请求](../../../../docs/B2_HISTORY_API_REQUEST.md)。

## Global Constraints

- 状态为P4.0当前后端范围完成；浏览器闭环待P4.1。
- 本批只读查询不调用模型，后端执行范围为product查询、必要注册与相关测试。
- 复用Bearer Principal及tasks.read，必填project_id，只返回同用户/同项目的有效绑定记录。
- limit默认20、1–100，offset>=0，q最多200字符；摘要最多160字符；时间为Unix秒。
- P3冻结质量未通过、数据和历史报告继续保留，产品查询测试不改写其结论。
- Git当前无HEAD，不创建隐式初始提交，不自动推送；沿用当前目录并保存本批变更清单。

## Review Focus

- 会话ID与当前绑定TaskView一致，不能用客户端同名ID串联不同主体。
- total、摘要、搜索与分页必须经过同一授权过滤。
- 同一任务多个attempt只计一次；恢复后的run_id使用当前绑定。
- 详情只返回DTO，故障/缺失原生输入时user_message可为null，不能读其他run补齐。
- 审批人权限只开放必要预览，历史查询不扩大读取范围。

## 文件与接口

Create `backend/src/devpilot/product_queries.py`，产品查询及安全摘要投影。
Create `backend/src/devpilot/product_api.py`，FastAPI路由和参数验证。
Modify `backend/src/devpilot/main.py`，注册product_router。只有确有需要时最小调整observability.py中的可复用投影。
Create `backend/tests/test_product_api.py`。前端代码由另一对话维护。

产品查询类建议为`ProductQueries(settings, sink)`，只读方法统一签名。

```python
def tasks(self, principal, project_id: str, *, limit=20, offset=0, q=None) -> dict: ...
def sessions(self, principal, project_id: str, *, limit=20, offset=0, q=None) -> dict: ...
def session(self, principal, project_id: str, session_id: str, *, limit=20, offset=0) -> dict: ...
def product_router(settings) -> APIRouter: ...
```

异常和HTTP状态沿用现有AuthenticationError/AuthorizationError处理。具体TaskView复用TraceSink.result，避免在新查询层重建治理状态机。列表先读轻量摘要字段，避免无界读取所有原生session或事件后再分页。

## Task 1 查询投影与权限范围

- [x] 定向阅读api.py的subject/get_task，observability.py的lookup/current_run/result，Policy和ScopeService，以及前端history.ts实际schema。
- [x] 写隔离测试数据，绑定两个用户、两个项目、同名client session、相同started_at及一个无绑定旧run。
- [x] 测试tasks返回仅当前主体项目，limit=1逐页按started_at/task_id倒序，total正确，q按字面搜索，失败与等待审批保持原lifecycle。
- [x] 测试同一task有两个attempt仍只出现一次，run_id/session_id与当前权威结果一致。
- [x] `uv run --locked pytest tests/test_product_api.py -q`先观察新行为失败，再实现最小ProductQueries.tasks。
- [x] 验证查询参数绑定、授权后分页、count与items一致，正常可见任务及故障任务均能列表读取。

## Task 2 会话列表与详情

- [x] sessions按授权有效绑定聚合，updated_at/session_id倒序；标题安全、task_count去重、last_task_id可复查。
- [x] session详情按started_at/task_id正序，复用TaskView，返回准确user_message或null，支持全部轮次分页。
- [x] 测试伪造/未绑定/跨用户/跨项目ID统一404，approver不能读他人会话，旧无绑定session不出现在列表。
- [x] 测试按确切run解析用户输入，拿不到则null；秘密字符串在标题、摘要、输入和结果中均脱敏。
- [x] 用同一测试文件完成先失败、后通过，保留真实TaskView与来源绑定，不用静态字典冒充治理结果。

## Task 3 HTTP注册、动态撤权与交接

- [x] 实现product_router(settings)，注册三个GET路由，按当前契约验证project_id/limit/offset/q；阻止客户端覆盖主体。
- [x] 覆盖无认证401、项目无权404、仅approver无tasks.read、令牌/账号/角色撤销后的拒绝，以及limit=0/101、offset=-1、q超长边界。
- [x] 真实隔离app HTTP读取列表→会话详情，检查只包含DTO允许字段。运行产品查询及直接受影响的认证/任务查询定向测试。
- [x] 后端工作目录执行Ruff、格式检查及uv lock --check；如修改已有投影逻辑，增加相关现有任务/SSE回归。出现新失败时先定位再决定扩大范围。
- [x] 新增backend/docs/P40_EXECUTION.md记录实际结果，更新根docs契约与同步状态，明确后端接口可用和前端待联调分别处于什么状态。
- [x] 将实际OpenAPI、响应样例及本批测试结果交前端执行P4.1；此时不修改其B2完成标记。

## 完成本批的判断

三个真实HTTP接口及权限/分页/脱敏测试齐备、文档相符，才能标记P4.0通过。P4.1的浏览器历史闭环由前端完成后再验收。P3未通过状态继续保留。

## 实际交付（2026-11-05）

71项相关回归、Ruff/格式/锁文件与冻结验证通过；三个GET及两轮原生持久化通过隔离应用HTTP验证。独立审查的输入workflow归属及重复全会话读取问题已补反例修复。执行证据见[P40_EXECUTION](../../P40_EXECUTION.md)，前端浏览器闭环继续待P4.1，P3冻结结论仍未通过。
