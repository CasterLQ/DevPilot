# M6 配额、Webhook与诊断契约

2026-11-16。沿用M4身份、M5治理边界。公共配额/诊断走Java，外部Webhook只有固定入口；真实GitHub writer不因启用Webhook而开启。前端仍由独立对话接入。

## 配额语义与查询

`GET /api/v1/quota?project_id=...` 要求项目可读，返回window=UTC_calendar_day、quota_day、buckets、reservations、unknown_policy。buckets包含TENANT与PROJECT的token_limit、charged_or_held_tokens、remaining_tokens；reservations按RESERVED/UNKNOWN/SETTLED计数，仅当前项目/日期。tenant总量是本租户共同额度，不是其他项目报告详情。

默认每天tenant10000000、project1000000 Token；数据库quota_policy按tenant/scope_type/project_id覆盖，TENANT的project_id为空字符串。额度范围0..10^12，由宿主运维配置，本批没有前端改额度接口。按UTC自然日记账，跨日返回仍结算到预留原日，不向新日转移。不是滑动窗口或费用账单。

单次预留为受信任原始分析命令的context_budget+output_budget，不接收客户端自由amount。Java验证持久命令/授权与引擎当前worker/lease_epoch，Python在调用provider前再次检查自身租约、在线授权和上下文预算。所有provider请求（含显式mock）都走同一准入链；每任务最大模型请求数仍保留。

MySQL按TENANT→PROJECT锁住日bucket，为持久权威；Redis Lua只镜像这次事务所依据的用量并作为必需的准入依赖。缓存丢失/事务回滚造成镜像偏差时，下次准入以MySQL值重建，不以缺key视作0。Redis故障返回503并阻止新预留，额度不足429。Redis不是唯一配额账本，也不承担精确计费。

调用后：真实input/output同时可用才结算为SETTLED，使用实际总量替换原预留；可用usage为0才是真实0。大于预留的实际量仍完整记账，可能超过限额并阻止后续调用，不能声称绝对不会超出供应商账单。缺失usage或结果未知→UNKNOWN，actual_tokens=null、保留原预留，不自动到期退款。UNKNOWN可由同一绑定call的后到真实usage升级SETTLED；SETTLED之后不同结果409，同结果幂等。

内部协议前缀 `/internal/v1/quota/`，只接受引擎服务身份，版本schema_version=1.0：

| 操作 | 输入 |
|---|---|
| `POST reserve` | call_id、完整原command、worker_id、lease_epoch、role、provider |
| `POST settle` | call_id、execution_id、generation、worker_id、lease_epoch、usage_status=reported/unavailable、input_tokens/output_tokens |

reserve返回 `{call_id,state,reserved_tokens,actual_tokens,quota_day}`；内部quota_day按SQL日期序列化为UTC零点时间戳（如2026-11-16T00:00:00.000Z），公共GET summary的quota_day为YYYY-MM-DD。call_id稳定并与完整请求hash绑定；重复预留不重复扣额，不同内容409。settle沿用首次预留绑定，unavailable要求两个tokens为null，reported要求两个非负整数；迟到usage允许结算原call的真实费用，但不能修改另一lease/call或发布旧任务结果。

引擎m6_quota_call在provider调用前保存申请，在返回后先保存settlement_json，再发Java结算；网络不可用不丢已保存usage，reaper按稳定请求重试。失效/完成运行留下的未返回调用转为未知并保留额度。预留请求本身超时不保证Java未提交，保守保留待核对，不能由超时推断“未消耗”。无provider执行断点重跑，没有把未知调用自动再次发送给模型。

配额请求/返回Schema见 [contracts/quota](../../contracts/quota/README.md)。预留网络失败但Java最终没有记录时，引擎会保留PENDING并周期重试结算，可能持续收到404；当前由操作员结合两端call_id核对，未实现自动清理，不据此退款或重发provider请求。

## Webhook入口与可信映射

`POST /api/v1/integrations/github/webhook`，最大原始body262144字节；默认503 WEBHOOK_DISABLED。启用需Java私有env的DEVPILOT_GITHUB_WEBHOOK_ENABLED=true与DEVPILOT_GITHUB_WEBHOOK_SECRET。该单一路由使用HMAC认证，免业务Bearer/CSRF；其他业务路由保持原认证。原始bytes按X-Hub-Signature-256的sha256摘要常量时间比较，先验签再解析，改空格/换行也会失效。secret不存入Git/引擎/响应。

必需X-GitHub-Delivery（最长128、字母数字及._:-）及X-GitHub-Event。首批只支持issues/opened、issues/reopened；其他有效签名事件202 IGNORED。Bot发送者/Issue作者或正文含服务端operation标记也IGNORED，防本系统writer触发回环。

可信表github_webhook_binding以installation_id/repository_id为主键，绑定精确repository_full_name→tenant/project/user/credential。项目repository_ref必须匹配；服务身份/角色/项目有效性由现有任务准入再次检查。payload中的tenant_id/project_id/user_id、Issue正文和标题不用于决定目标/身份或模型提示正文；只从服务器固定模板和有效正整数Issue号生成只读分析目标。不自动提案或批准writer。

返回 `{delivery_id,status,reason_code,task_id}`，status=ACCEPTED/IGNORED。receipt、analysis_task、任务Outbox同MySQL事务提交；并发重复delivery返回原receipt，body或event头不同却复用id返回409。只保留请求hash/事件/状态/任务关联，不持久化Webhook原始敏感正文。失败事务回滚receipt与任务，修复授权后可用相同delivery重试。未知映射IGNORED；之后新增映射不自动重放此前已忽略的delivery。

## 诊断与权限

`GET /api/v1/ops/diagnostics?project_id=...` 要求ADMIN。返回项目tasks按状态计数、控制Outbox状态/最高重试、Webhook关联状态计数、quota，以及engine执行状态/过期RUNNING计数、事件Outbox和配额交付状态。没有模型输入、凭据、原始工具输出或任意数据库查询能力。

DLQ没有可靠项目归属索引，API返回`project_message_count:null`、coverage=project_attribution_unavailable_use_host_diagnose。宿主操作员运行 `python3 deploy/m6/diagnose.py --project devpilot-m1-20261116` 查看本vhost队列的全局ready/unacknowledged计数。该命令不取走/重投消息，不清空队列，也不把全局数冒充项目数。

## 前端接续

配额展示区分已知实际与未知保留，remaining=0时说明新请求无法准入；429/503应明确错误，不伪造模型结果。运维诊断仅ADMIN，项目切换/退出清理缓存。Webhook由服务端配置，不在浏览器输入secret或任意映射地址。M4/M5浏览器门禁继续独立追踪，本批接口/HTTP夹具不代替浏览器验收。
