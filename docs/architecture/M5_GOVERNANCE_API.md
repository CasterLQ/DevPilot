# M5 Java 治理接口与前端交接

2026-11-16。公共前缀 `/api/v1/governance`，沿用 [M4身份/项目约定](M4_FRONTEND_HANDOFF.md)。Java独占动作、审批、许可和操作账本，Python只生成分析报告。前端由独立对话接续，当前 `/me.capabilities.governance_backend=true`，产品 `governance/github_writer=false`；不能用旧Python接口或原生Agno审批状态代替本契约。

## 业务与权限

ANALYST/ADMIN可根据自己的成功分析提案，ADMIN可读取项目动作的最小完整审批预览并审批其他人的动作；READER不可访问治理。不能自批。ADMIN读取别人的动作不获得别人的完整报告、模型消息、凭据或会话权限。申请人可以取消/撤销并手动推进；ADMIN可只读核对。tenant来自认证主体，不接受客户端指定。

源任务必须是同tenant/project/requester的SUCCEEDED、outcome=completed、task_completed=true，报告绑定当前execution/artifact的精确字节hash，仓库模式github且与当前受信任项目repository_ref一致。配置版本必须仍匹配原分析命令。文档删除撤销grant/项目阻塞或资源版本变化后不能沿用旧报告派发。没有适用问题/来源的报告不能提案。

首版只从报告第一项问题产生Issue标题、建议正文与证据，保留来源ref，不接受自由标题/正文/目标仓库。标题最多250字符，建议最多16000，最终正文主体最多20000，引用1..25项。正文规范化CRLF/CR为LF，服务端加唯一operation标记和固定风险说明；预览展示完整仓库、标题、正文、引用、风险、内容hash和来源hash。内容需要修改时以新分析/新动作重新审批，没有可编辑的已审批快照。

## 路由

| 路由 | 请求 | 返回 |
|---|---|---|
| `POST /actions` | `{source_task_id}`，必须Idempotency-Key | 202，完整动作视图；同key/同源重放原动作，换源409 |
| `GET /actions` | project_id，limit/offset，可选source_task_id/state | `{items,total,limit,offset}`，本人或ADMIN范围 |
| `GET /approvals` | 同上 | 待审/历史动作视图，排除本人申请；state筛选如PENDING_APPROVAL |
| `GET /actions/{action_id}` | 无 | 完整动作视图 |
| `GET /actions/{action_id}/audit` | limit/offset | `{items,total,limit,offset}`；actor/event/detail/时间，不含密钥 |
| `POST /approvals/{approval_id}/decision` | `{expected_version,expected_hash,decision}` | decision=APPROVED/REJECTED；完整动作视图 |
| `POST /approvals/{approval_id}/revoke` | `{expected_version,expected_hash}` | 仅派发前撤销；完整动作视图 |
| `POST /actions/{action_id}/resume` | `{}` | 申请人推进；可能等待审批、成功、明确失败或UNKNOWN |
| `POST /actions/{action_id}/cancel` | `{}` | 派发前CANCELLED；派发后只记录late_cancel |
| `POST /actions/{action_id}/reconcile` | `{issue_number?}` | 申请人/ADMIN只读核对DISPATCHING/UNKNOWN；可显式指定正整数Issue号 |

limit默认20、范围1..100，offset>=0。未知字段拒绝。Idempotency-Key最长128、格式同M4。审批第一次version=1，决定后递增，消费后再次递增。审批人以原version、相同hash、相同decision重试，消费前返回原决定；消费后须刷新视图，不能再次批准或新建动作来“重试写入”。过期/撤权/版本冲突返回409或被推进为终态；无认证401，无权限403/404。

## 动作视图 v1

```
{
  "schema_version": "1.0",
  "action_id": "action-...", "project_id": "...", "requester_id": "...",
  "source_task_id": "task-...", "source_execution_id": "execution-...",
  "source_report_hash": "sha256", "source_artifact_id": "artifact-...",
  "config_version": 2, "content_hash": "sha256", "expires_at": "UTC timestamp",
  "state": "PENDING_APPROVAL", "reason_code": null, "late_cancel": false,
  "payload": {"repository":"owner/repo","title":"...","body":"...",
              "evidence":["..."],"risk":"..."},
  "approval": {"approval_id":"approval-...","version":1,"decision":"PENDING",
               "approver_id":null,"decided_at":null},
  "operation": {"operation_id":"operation-...","state":"PREPARED","dispatch_count":0,
                "issue_number":null,"issue_url":null,"error_code":null},
  "task_completed": false, "created_at": "UTC timestamp"
}
```

JSON Schema与中文/换行/emoji hash样例在 [contracts/governance](../../contracts/governance/README.md)。内容hash针对payload按对象键递归排序、数组顺序保留、紧凑UTF-8 JSON计算SHA256。报告hash直接针对精确artifact字节，不能先parse/reformat后计算。前端提交服务端返回的content_hash，不自行构造新预览覆盖它。

## 状态与恢复语义

- action：PENDING_APPROVAL → APPROVED → DISPATCHING → SUCCEEDED/FAILED/UNKNOWN；派发前还可能REJECTED/REVOKED/EXPIRED/CANCELLED，授权/来源失效可能FAILED。
- approval：PENDING/APPROVED/REJECTED/REVOKED/EXPIRED/CONSUMED，独立版本。operation：PREPARED/DISPATCHING/UNKNOWN/SUCCEEDED/FAILED。未派发的被拒绝动作可以保持operation=PREPARED，不能仅按该字段显示“仍会执行”。
- action/task_completed只有经远端全文/URL确认的operation SUCCEEDED才为true。分析任务状态与治理动作不同，不改写原分析任务结果。治理当前提供GET/轮询与审计，没有复用分析SSE伪造治理事件。
- 最终消费SQL同时检查动作和双方凭据的当前有效期。权限/配置/报告锁在事务内复核；一次许可消费、dispatch_count=1和DISPATCHING同事务提交，随后才发一次POST。Redis锁不是防重事实。
- 超时、掉线、消费后崩溃进入UNKNOWN或保留DISPATCHING，恢复仅GET。没有找到不能认定未创建，保持待核对；最多查最近100个Issue，可人工给出Issue号。201也必须GET核验完整标题/正文/仓库URL及非PR。UNKNOWN不得自动重发POST，也不通过“再建后关闭”补偿。
- 派发后取消显示“已记录取消请求，远端结果待核对”；late_cancel=true即使随后SUCCEEDED也保留，不能显示“已撤销远端Issue”。
- 调度器只挑本实例配置的允许仓库，跳过有效claim，以ledger更新时间轮转UNKNOWN核对。其他仓库保持未消费，手动推进503，不阻塞允许仓库的动作。实例重启/恢复不清空账本。

默认writer关闭、unlock=false，UI能力关闭。M5只做隔离fixture验证，旧P2人工批准不能用于新版真实写入。启用真实writer需按 [M5运行说明](../../deploy/m5/README.md) 配置独立Java凭据和允许仓库；真实每个动作仍需操作者阅读完整新预览并人工批准。恢复备份时保持writer关闭及unlock=false，恢复门禁在M7单独演练。

## 前端接续

保留原治理页面产品结构，适配上述DTO；项目切换/退出时清理请求与缓存。完整预览、另一身份决定、版本/hash冲突刷新、UNKNOWN及late_cancel、只读核对和最小权限拒绝需真实API浏览器验收。M4产品门禁仍按独立对话完成，后端fixture通过不代表这些浏览器门禁通过。没有后端能力时明确不可用，不填静态审批/审计数据。
