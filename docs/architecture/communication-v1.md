# DevPilot 跨语言通信契约 v1.0

日期：2026-11-16。范围：M1 Task 2，冻结格式、边界与消费规则；不是已经实现消息调度、可信授权或外部写入。

## 1. 权威文件与校验层次

权威Schema位于 `contracts/v1/*.schema.json`，采用JSON Schema Draft2020-12；ID使用保留的 `https://contracts.devpilot.invalid/v1/`，只是标识，不是下载站点。Python和Java加载同一组本地Schema，不按输入中的URL取Schema。

| Schema | 用途 |
|---|---|
| `envelope` | 公共字段与defs；不能单独作为完整消息的验收入口 |
| `analysis-requested` | Java向Python派发分析命令 |
| `cancel-requested` | Java要求取消某一execution |
| `execution-event` | Python回传12类执行事件 |
| `task-request` | 前端向Java提交分析任务的body |
| `task-receipt` | HTTP202不可变受理快照 |

两端校验器提供：指定根Schema的格式校验、可选的可信执行绑定比较、时间先后/usage求和检查、HTTP请求指纹。错误只暴露稳定code，不回传原始JSON或底层解析器正文。

**校验器不认证用户、不查数据库、不消费许可，也不证明报告结论正确。** `binding`只比较tenant/project/task/execution/attempt/generation六项；调用方必须从可信数据库或授权接口取得当前绑定，并另行核验requested_by、session、配置版本、预算、授权引用和当前权限/取消。不能把消息自身的字段当作可信binding传回校验器。

## 2. Wire JSON规则

- UTF-8，无BOM；拒绝重复key、尾随第二个JSON、非法UTF-8、孤立surrogate、NaN/Infinity、超32层嵌套。
- 控制消息中的数值只接受十进制整数记号；不接受`1.0`、`1e0`。计数范围为0至9007199254740991，预算/代次/序号从1开始。Boolean不能替代integer。
- ID为1–128字符的受限ASCII标识，比较区分大小写；数据库唯一约束/查找必须使用对应的二进制或区分大小写语义。不能从ID直接解析网络地址或文件路径，所有ref只能查服务端注册项。
- UTC时间为公元0001–9999年、`YYYY-MM-DDTHH:MM:SS[.1至6位小数]Z`；不接受时区偏移、无效日期、闰秒或尾随空白。
- `schema_version`当前只接受`"1.0"`，message_type以`.v1`结尾。未知major/minor/type均不静默降级；升级须同步契约与消费者。
- 所有业务对象拒绝未知字段。goal/message保留原文、Unicode与CRLF；不做trim、NFC或换行替换。空白目标拒绝。
- 非空文本使用显式Unicode White_Space集合：U+0009–000D、0020、0085、00A0、1680、2000–200A、2028、2029、202F、205F、3000；不能依赖Java/Python各自的`\s`。合法文字前后的空白保留；ID、错误代码和UTC字段禁止该集合中的字符。
- **命令与HTTP body最大262144字节；事件最大65536字节**，按原始UTF-8 bytes计算，包含JSON空白及字段。不能用Java字符数替代字节数。
- 时长以非负整数毫秒传输，原生小数毫秒向下取整；原始精度可留在引擎run。此整数profile不适用于另行读取的原生报告/指标artifact正文。

## 3. 公共envelope与派发命令

所有MQ消息必须有 `schema_version, message_id, message_type, occurred_at, trace_id, tenant_id, project_id, task_id, execution_id, attempt_no, generation, payload`。

- task_id为Java业务任务，execution_id为不可复用执行尝试；attempt_no为该任务的尝试序号。
- generation由Java分配，标识当前业务执行授权；lease_epoch由引擎分配，标识worker占有代次，不能互换。
- message_id标识物理消息；重投同一Outbox保留message_id和不可变内容。sequence是同一execution的持久事件序号，不是业务task序号。
- trace_id用于关联，不是鉴权凭据；occurred_at用于审计，不代替sequence或数据库竞争顺序。

`analysis.requested.v1` payload固定：

| 字段 | 含义 |
|---|---|
| requested_by / session_id | 由Java认证与会话归属生成 |
| goal | 用户原始目标，最多16384个Unicode字符 |
| repository_ref | 服务端仓库配置引用；知识路径可为null；M6补充允许受信任的owner/repo（总长≤128），仍禁止路径/任意URL，由服务端配置和引擎注册共同绑定 |
| project_config_version / knowledge_version | 固定配置与已发布索引版本，knowledge可为null |
| execution_grant_ref | 与执行/作用域/期限绑定的授权引用；不是长期Bearer密钥 |
| deadline_at | 必须晚于命令occurred_at；消费者还要与当前时钟/授权期限核对 |
| context_budget / output_budget | 分别限制输入与输出；必须再受服务端配置和真实模型能力约束 |

禁止携带API Key、GitHub写令牌、任意模型URL、工作区绝对路径或Shell授权。JSON合法的budget或ref不能扩大服务器允许范围。

`execution.cancel.requested.v1` payload为requested_by与reason（user_requested、authorization_revoked、deadline_exceeded）。取消先由Java持久化，再发送命令；消费者写共享执行控制记录，不依赖消息恰好被执行该任务的worker收到。已发出的外部请求无法由取消消息撤回。

## 4. 执行事件

事件额外要求sequence、lease_epoch。accepted的lease_epoch为0；started/heartbeat/阶段/上下文/工具/usage/report/finished/lost要求正数；派发前失败或取消可为0。

| message_type（均带.v1） | 关键payload | 对业务状态的影响 |
|---|---|---|
| execution.accepted | 空对象 | 引擎已持久接管；不代表模型已执行 |
| execution.started | native_run_id（允许null） | 当前attempt可进入RUNNING |
| execution.heartbeat | lease_expires_at | 监测信号；不能凭一条消息替代引擎数据库租约 |
| execution.stage_changed | stage/status/可选summary | 可展示阶段进度，不改变终态 |
| execution.context_prepared | 估算输入、预算、snapshot_ref、来源数 | 上下文审计，不代表provider真实usage |
| execution.tool_completed | stage/tool_name/duration_ms/source_refs | 只读取证轨迹 |
| execution.usage_reported | usage_id、usage_scope、model_id、tokens | 独立计量，不改变任务是否完成 |
| execution.report_ready | report_ref | 报告就绪，不能仅凭此报成功 |
| execution.finished | outcome/task_completed/report_ref | 核验报告后，正常执行结束 |
| execution.failed | execution_error、错误码、脱敏message、false | 当前attempt失败 |
| execution.cancelled | reason/false | 按取消竞争规则收敛 |
| execution.lost | EXECUTION_LOST、脱敏message、false | 标记LOST，不自动重跑模型 |

finished仅允许：completed/true、insufficient_evidence/false、needs_clarification/false。不能把“执行正常结束”转换为“业务成功”或PENDING_APPROVAL。批准与GitHub写入另属M5对象。

usage_scope区分agent_call与provider_request，不能把角色阶段次数当作HTTP请求数。reported时input/output/total必须为整数且total=input+output；unavailable时三者都为null，不伪造零消耗。usage_id用于幂等计量，不是供应商请求ID证明。

report_ref包含artifact_id、64位小写SHA256、size_bytes（1–16777216）、application/json。只向固定的引擎内部artifact端点按ID读取；验证实际字节上限、hash、execution及作用域后才能接收。示例的全a hash仅证明格式，不对应真实报告或完整性成功。

## 5. 重复、乱序、取消与恢复

Schema合法不直接推动状态。M2消费者必须执行以下规则：

1. 同message_id不重复应用；同execution_id换message_id也不能新增job。不同payload/hash或作用域必须拒绝并审计。
2. 事件按execution_id+sequence另设唯一约束；相同序号不同内容为冲突，不能用最后到达覆盖。
3. Java只接受当前active execution/generation的业务投影。历史合法事件可以归档；不能从旧attempt回写当前任务。
4. terminal先到、started后到不回退RUNNING；缺序号按内部事件API补取并标覆盖缺口，不伪造事件。
5. accepted/queued尚未执行的job可换worker；RUNNING租约失效标LOST。finish、LOST、cancel的数据库条件更新决定先后。
6. 同一attempt通过重投恢复交付，不能因MQ/RPC超时创建新attempt；重跑模型需要明确新attempt。
7. 最终应用状态/结果与engine_outbox同事务；Agno原生run先持久并核验，孤立原生run由恢复核对处理。

Java的task_event另有task_sequence/event_id用于SSE；不能把MQ message_id或引擎sequence直接当成跨attempt的SSE游标。断连补取、授权与终止事件视图在M2验收。

## 6. RabbitMQ路由与去重保留

| exchange | routing key | 逻辑队列/消费者 |
|---|---|---|
| devpilot.commands | analysis.requested.v1 | devpilot.analysis.v1 / Python |
| devpilot.commands | execution.cancel.requested.v1 | devpilot.execution-control.v1 / Python |
| devpilot.events | execution.*.v1 | devpilot.execution-events.v1 / Java |

首版持久队列、持久消息、publisher confirms及mandatory不可路由检测；ACK仅在本服务持久接管/投影事务成功后发生。传输重试不等于业务重试；格式/授权/内容冲突不无限requeue。

保留策略：首版对API幂等键、execution身份、message_id/sequence去重标识**不配置自动TTL**。可归档消息正文，但保留去重tombstone；Redis失效不释放身份。引入自动清理须另有归档/保留ADR，不能先删除去重记录再允许旧DLQ重放。

DLQ人工重放必须保留原message_id/execution/generation/sequence及内容，复核当前权限、deadline与账本；不得改ID绕过去重。无法核对身份、期限已过或内容变化时隔离处理。外部operation的DISPATCHING/UNKNOWN绝不通过重新投递来重发POST。

GitHub Webhook使用独立投递身份（可信安装/仓库/事件范围+X-GitHub-Delivery），验签后落库。同一delivery重投不新增任务；不同delivery指向同Issue不应永久被Issue号去重。Webhook是M6新增入口，不把MQ message_id冒充Webhook身份。

## 7. HTTP任务受理与幂等

`POST /api/v1/tasks`：认证主体和tenant由Java派生；Header必须有1–128字符受限Idempotency-Key。body只允许project_id、message、可选session_id/null，拒绝user_id/tenant_id/模型Key等附加字段。

首次成功返回202及task-receipt，固定task_id、execution_id、attempt_no、generation、project_id、分配的session_id，lifecycle=QUEUED/outcome=null/task_completed=false。

**receipt是首次受理的不可变快照，不是任务当前状态。** 同键同内容在重新授权后返回同一202快照，可加`Idempotency-Replayed: true`；前端随后GET任务当前视图。不得因快照仍为QUEUED而重复派发或覆盖已完成任务。

幂等域为tenant_id/requester_id/project_id/key。内容指纹只包含规范化body：键按ASCII排序、无额外空白、UTF-8、中文/补充Unicode不转义、缺省session_id归一为null；message的内容、CRLF、Unicode组合形式均不改变。哈希用于内容一致性，不是授权签名。

- 同域同key同指纹：复用原task与原receipt。
- 同域同key不同指纹：409 IDEMPOTENCY_CONFLICT。
- 不同用户/项目/tenant的同key：独立授权与受理，不返回其他人的任务。
- JSONprofile错误或缺少/非法幂等Header：400；body schema错误：422；未认证：401；无权访问项目：404；基础设施不可用或并发事务暂无法确定结果：503，保持原key重试，不换key盲提交。
- 任务、首attempt、指纹/receipt与Outbox原子保存。只有数据库竞争的获胜者创建任务，不能用Redis按钮锁替代。

本批实现的是Schema、内容指纹与消费规则；HTTP端点、幂等表和角色检查由M1 Task3实现。

## 8. 测试与交付边界

`contracts/v1/cases.json`为两端共同的97个有效/无效样例，包括UTF-8字节上限、Unicode空白、日期、错误类型、缺grant、格式合法但绑定不匹配、未知字段、业务完成/usage约束。examples目录的JSON与所有错误码均使用合成数据，无密钥。

2026-11-16 Task3已统一整数token最多1000位十进制数字，负号不计位数。超限两端返回INVALID_JSON，HTTP映射400；范围内超过业务安全整数上界仍返回SCHEMA_INVALID。

Python与Java独立解析/验证同一批输入，并各验证请求指纹、缺包失败及Schema加载。结果见 [M1契约批次验收](execution/M1_CONTRACT_ACCEPTANCE.md)。

下一入口是M1 Task3（控制面骨架、授权与任务受理），随后Task4（Outbox/RabbitMQ/Compose）。本批不声称这些业务已运行，也不启动M0容器或新增真实模型/Issue写入。


## M2实现更新

2026-11-16新增task-view与task-event，合计8份Schema、99个共享案例。task-view包含event_coverage和report_ref。task-event包含持久event_id/task_sequence和可见投影事件。取消竞争时可见事件使用cancelled/false，原始消息保留在execution_event。

M2已实现执行接管、结果投影和持久SSE，详见[M2验收](execution/M2_ACCEPTANCE.md)。引擎历史API按绑定作用域读取，每次最多100条，缺口保持gap并定时补取。
