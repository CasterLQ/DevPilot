# DevPilot P2 治理与可靠性整体验收

日期：2026-11-04。状态：**P2.0–P2.6 当前约定范围整体验收通过**。门禁包括两套环境完整回归、双环境故障矩阵与经人工批准的真实 GitHub Issue 闭环；证据和边界如下。

P2 的阶段目标是：可信用户依据既有分析提出不可变的 GitHub Issue 草案，由另一项目审批身份批准，经服务端执行许可消费后派发；进程退出、响应丢失、取消、权限变化和重复请求均有持久状态与可追溯结果。技术栈延续 Agno＋AgentOS、SQLite、本地访问令牌和项目角色。

## 真实场景 C

- 用户允许使用其本地已填 PAT 创建私有测试仓库并验收；仓库为 [CasterLQ/devpilot-p2-acceptance](https://github.com/CasterLQ/devpilot-p2-acceptance)。令牌通过 acceptance 专用 `--allow-shared-token` 选项映射给独立 writer，不改生产配置，不写入源码或清单；这次使用的是既有 repo scope PAT，不能称为已验收最小权限令牌。
- 用户阅读完整标题、正文、仓库、operation 标记和内容 hash 后，明确批准 action `ba36376b-a7f4-4849-a1a0-f73d1bd2ec97`。审批 API 使用独立本地 reviewer 身份，requester 不能自批；这是同一操作者演示两个应用身份，不是接入企业双人登录系统。
- 固定内容 hash 为 `2340360d45a22cd3988a5f62ebbf22f37a0b9d97aca016c04a3fb9c41ff5f6c5`，operation 为 `6343427c-d328-423d-b30e-d63bf7e0ea91`。真实 MCP 创建 [Issue #1](https://github.com/CasterLQ/devpilot-p2-acceptance/issues/1) 后，以 GitHub GET 核对标题、全文和 URL；新 API 进程重复相同 request key 与 resume，没有产生第二个标记对象。
- 真实准备阶段对 pending/rejected/revoked/expired 四类动作走 HTTP/worker 路径；所有 operation 保持 prepared、task_completed=false，GitHub Issue ID 集合前后一致。最终远端同 operation 标记唯一匹配，新增总量为 1。
- `source_mode=controlled_governance_fixture`：源报告用于验证治理，正文明确这是验收示例、并未声称发现真实缺陷。本次未调用模型 API；它证明真实 GitHub 审批写入与恢复闭环，不是新增一次端到端真实模型质量验证。P1 历史真实模型只读验收另见 P1 记录。

真实仓库创建 POST 曾返回 502；随后只做 GET 即确认仓库已成功建立，没有重复创建。Issue 操作本身遵循 production writer 的一次性许可和无盲重发规则。

## 离线故障矩阵

`backend/scripts/accept_p2.py --mode offline` 编排独立 API、worker、stdio MCP 与持久 HTTP GitHub fixture；每个场景使用独立业务 SQLite 和远端计数 SQLite。`os._exit` 确认进程实际退出，恢复进程使用原 task/run/session/attempt，不直接改写 operation 状态。

| 场景 | 故障/约束 | 预期结果 |
|---|---|---|
| approval_wait | 已持久暂停，HTTP 提案响应前 API 退出 | 新 API 以同一幂等键返回原动作，批准后仅 1 次 POST |
| approved_before_dispatch | worker 已取得许可，POST 前退出 | 租约到期后另一个 worker 重新检查资格，仅 1 次 POST |
| post_response_lost | fixture 已持久创建 Issue，主动断开响应 | 本地 unknown；新进程只读核对，总 POST=1 |
| after_remote_before_db | 真实 writer 子进程在远端成功后、本地结果落库前退出 | operation dispatching；新进程只读核对，总 POST=1 |
| two_workers | 同时启动并用屏障确保 claim 竞争发生 | 一个有效推进，一个 CONFLICT；总 POST=1 |
| late_cancel | POST 结果未知时取消 | action_in_flight；核对真实成功，保留 late_cancel，不误报无副作用 |
| unknown_hidden | 远端暂时查不到已经创建的对象 | 保留 reconciliation_required；恢复可见后 GET 核对，仍不重发 POST |
| no_write_pending | 没有审批 | 零 POST，等待审批 |
| no_write_rejected | 明确拒绝 | 零 POST，业务失败 |
| no_write_cancelled | 未派发时取消 | 零 POST，取消终态 |
| no_write_revoked | 批准后撤销 | 零 POST，失败终态 |
| no_write_expired | 时钟越过持久审批期限 | 零 POST，过期终止；不编辑 operation 状态 |
| no_write_role_revoked | 批准人角色在派发前被撤销 | 零 POST，资格失效终止 |

每个成功场景在完成后再次用新 worker 重复推进，远端同 operation 计数仍为 1；整个 13 场景矩阵总 POST=7，六个禁止写入场景为 0。HTTP JSON、GET、SSE 和审批预览的关键结果字段一致；认证、自批、跨项目读取及伪造游标负例与 P2.1–P2.5 用例联合覆盖。

恢复测试以注入时钟越过持久租约，过期测试以注入时钟越过动作截止时间，避免把测试时间花在实际等待上；没有修改 guard/operation 来伪造到期或发送状态。进程退出和 HTTP/MCP 调用仍真实执行。

## 复现命令

所有命令从 `DevPilot/backend` 执行。

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check src tests scripts
uv run --locked ruff format --check src tests scripts
uv lock --check
uv run --locked python scripts/accept_p2.py --mode offline --output ../artifacts/p2-offline.json
uv run --locked python scripts/accept_p1.py --mode offline --output ../artifacts/p2-p1-offline.json

# live：先准备；只读仓库不得用作写入目标，默认要求独立 GITHUB_WRITE_TOKEN
uv run --locked python scripts/accept_p2.py --mode live --repository owner/test-repo --prepare-only --output ../artifacts/p2-live.json
# 操作者人工核对 preview.md 后，批准这一个 action/hash；勿复用其他动作的批准
uv run --locked python scripts/accept_p2.py --mode live --repository owner/test-repo --approve-action <action-id> --expected-hash <content-hash> --output ../artifacts/p2-live.json
```

脚本不自动创建测试仓库；本次仓库是在用户授权下单独创建的。`--allow-shared-token` 仅用于用户明确允许复用 `GITHUB_TOKEN` 的验收，不改变应用分析工具的只读职责。生成的 `.prepared.json` 持久绑定原动作；预检失败仍可使用相同参数续跑，不必创建新 operation。每次执行生成新证据目录；失败立即覆盖顶层状态为 failed，历史证据目录继续保留。

## 审查与验证边界

新上下文静态审查发现并已用失败测试复现：预检失败丢失 live 续跑绑定、初始化失败残留旧 passed、父进程退出未清理后代。修复后增加父级存活管道；监督进程被强制结束后，本轮夹具停止，正常短进程退出也有单独用例。Windows 已实测，POSIX 进程组实现未在另一操作系统运行，不能宣称跨平台清理都已验收。

继续保留的边界：本地单机 SQLite、60 秒 worker claim、无分布式 HA；unknown 不能解释为远端不存在，默认核对最多最新 100 个 Issue；消费后即使可能尚未发网络也不重新 POST；取消不承诺撤回已发出的请求；没有 OIDC、生产反代/TLS、通用分析断点恢复或模型语义质量评估。本次独立 venv 使用相同机器/宿主 Python/本地 embedding 缓存，不是全新操作系统部署。后续语义评估和产品化仍按 P3/P4 推进。

## 最终门禁

| 门禁 | 实际结果 | 证据 |
|---|---|---|
| 主环境完整 pytest | 273 passed、1 skipped、1 warning，290.24 秒 | `artifacts/p26-pytest-final2.log` |
| 独立环境完整 pytest | 273 passed、1 skipped、1 warning，290.30 秒 | `artifacts/p26-clean-pytest-final2.log` |
| 双环境 P2 离线矩阵 | 各 13 场景通过；各 7 次总 POST，逐 operation≤1，六类零写入 | `p26-offline-final3.json`、`p26-clean-offline-final3.json` |
| 双环境 P1 四组件总场景 | memory/context/http/feedback 全部 passed | `p26-p1-offline.json`、`p26-clean-p1-offline.json` |
| 真实场景 C | 真实 Issue #1；同标记唯一；新增总量 1；原动作重复提交/重启复用 | `p26-live.json`、其证据 bundle 内 `remote-issue.json` |
| 原库兼容副本 | 两次初始化后原有 28 表/40 行不变，10 会话/15 run 可读 | `p26-migration.json` |
| 环境与锁 | 两个 venv 路径不同，124 个包版本相同；lock 检查通过 | `p26-environments.json` |
| 静态与格式 | ruff check / format --check 通过，101 个 Python 文件符合格式 | `p26-gates.json` 的命令结果 |
| 审批、审查与源码 | 一条动作的人工批准；审查三个 Important 有失败/通过反例；生产 src 与备份相同 | `p26-human-approval.json`、`p26-review-summary.md`、`p26-gates.json` |

以上产物均位于项目根 `artifacts/`。唯一跳过为既有 Windows symlink 用例；唯一 warning 为 Agno 上游重复 OpenAPI `get_config` operation ID。较早失败日志和 evidence bundle 保留；`.final3`/`.final2` 等后缀表示实际通过版本，不把历史文件冒充最终结果。SHA256 仅用于关联证据和源码快照，不是不可篡改签名。

**阶段结论：P2 当前约定范围完成，进入 P3 的系统性任务质量评估规划。** 仍按原长期基准追踪 PDF/私有知识、记忆冲突与过期、通用恢复、生产身份/部署等后续缺口；不因通过 P2 而标记全部长期目标完成。
