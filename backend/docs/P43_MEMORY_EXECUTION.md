# P4.3 Memory 后端执行记录

2026-11-06，P4.3第一个资源子批次Memory后端范围完成。阶段计划要求每次处理一个资源，本次下一入口为MD/TXT Knowledge，再接受信任MCP只读管理。

共同契约见 [Memory前端交接](../../docs/P43_MEMORY_API_CONTRACT.md)，前端由独立对话负责。本轮变更集中于后端及共享契约。

## 修改

- api.py的记忆列表增加q、kind、limit、offset，沿用scope筛选。未传limit保留完整列表，响应补total/limit/offset。接口读取/修改前后复核身份和权限。
- memory/service.py增加list_page，基于已限定owner的既有存储记录筛选、计数和updated_at DESC/id DESC稳定分页。任务episode与过期记录排除。
- capture_explicit支持可选authorize回调，在提取后和返回前复核，并传入存储层。工作流原调用不传回调，沿用现有行为。
- memory/store.py在内部lookup/记录准备完成后、SDK实际写入或删除紧前调用授权回调，补上审查发现的可控窗口。
- 新增test_memory_management.py，17项受控场景覆盖查询、CRUD持久化、隔离、敏感输入、recall和多个撤权时点。
- test_p11.py旧删除记忆测试改为检查实际JSON业务payload的preferences、已删除记忆ID与最终applied_preferences。

底层记忆架构、作用域和提取策略沿用原实现。用户偏好跨该用户的授权项目，项目事实按用户/项目限定。编辑继续更新值、版本和来源字段。

## 失败与修复证据

新增管理测试初始11 failed，保存在p43-memory-red.log；首次实现11 passed，见p43-memory-green.log。随后增加API首次lookup后撤权的读取/编辑/删除3个反例，对旧API确认3 failed，见p43-memory-lookup-red.log。

首次相关回归77 passed / 1 failed，失败为P1删除偏好测试对全部模型输入禁止Markdown。P3已有固定提示说明应用负责JSON/Markdown序列化，该固定文字与是否仍有用户偏好无关。将API/service恢复本批前快照并单独复跑，仍失败，见p43-memory-p11-baseline-failure.log。

测试修正后要求实际业务payload的preferences为空、任何payload均无删除的记忆ID、最终applied_preferences为空。保留对实际Agent输入和交付结果的检查，P3提示词与冻结协议按既有版本使用。

独立审查发现1项Important，指出store内部还有一次lookup，外层授权检查后仍可能撤权再写入。新增capture/edit/delete三个内部lookup反例，先得到3 failed，见p43-memory-review-red.log。authorize下沉存储SDK调用紧前，连同旧P1测试修正后18 passed，见p43-memory-review-green.log。一次集中修复后以最终相关回归收尾。

## 最终验证

Python命令目录为backend，使用uv run --locked。

| 验证 | 结果 | 证据 |
|---|---|---|
| Memory管理、既有Memory、P1记忆/上下文、认证/授权和API | 81 passed，1个既有OpenAPI warning，59.80秒 | [最终回归](../../artifacts/p43-memory-final.log) |
| Ruff | check src tests通过 | [静态记录](../../artifacts/p43-memory-static.log) |
| 格式 | 107个Python文件通过 | 同上 |
| 锁文件 | 125 packages，检查通过 | 同上 |
| 真实隔离应用HTTP与SQLite | 捕获→搜索→编辑→新app读取→删除→再次新app确认，以及当前recall使用编辑值、删除后排除 | [实际响应](../../artifacts/p43-memory-api-evidence.json) |
| P3保护 | 308项历史/协议/数据/锁保护文件逐文件hash核对一致 | [当前状态](../../artifacts/p43-memory-current-state.json) |

相关回归命令为

```powershell
uv run --locked pytest tests/test_memory_management.py tests/test_memory_api.py tests/test_p11.py tests/test_p12.py tests/test_auth.py tests/test_authorization.py tests/test_api.py -q
```

重现HTTP证据可在同一命令前设置DEVPILOT_MEMORY_EVIDENCE为目标JSON路径，管理测试中的真实HTTP场景将保存合成响应。普通测试运行不写该文件。

验证使用临时SQLite/项目、合成身份、明确声明及Mock配置，付费模型调用0，GitHub写入0。warning来自既有Agno重复get_config OpenAPI operation ID。证据中的app重建验证持久存储，浏览器联调由前端子批次接续。

源文件基线保存在artifacts/p43-memory-before.zip与p43-memory-before-hashes.json。Git当前无HEAD，沿用现有目录并按文件快照核查。

## 限制及低优先级待办

- 当前SDK按owner读取全部记忆，Python筛选排序分页，尚未验证大规模负载和跨请求快照分页。
- 授权检查与SDK提交使用独立连接，最后一次复核与实际提交间仍存在竞态。验证保证限于受控提取/lookup窗口，不提供事务级授权原子性。
- 多候选捕获逐条写入，可能部分成功。修改与删除后的最终响应也可能因权限变化失败，客户端需要重新认证并查询实际状态。
- 原存储没有CAS，version是修订信息，并发编辑仍可能后写覆盖。
- 审查的Minor覆盖待办包括不同updated_at的直接排序断言、source_ref/source_type的完整变更断言、多候选中途撤权及写后返回失败语义。

本轮前端已有独立对话并行变更，因此前端基线可能变化，当前对话未写入frontend/。共同文档采用新契约和进度追加保留并行成果。

P3冻结质量状态为未通过。P4.3的Knowledge、MCP及各资源浏览器验收继续待接续。
