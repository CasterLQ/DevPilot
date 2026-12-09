# M6 配额、Webhook与诊断验收

2026-11-16，基线 `8929a0ef8100bd2f7ba2334dc8298e7ff5d9852b`（M5），开发分支 `feat/java-control-plane-python-engine`。本批后端实施完成，前端保持独立接入。主环境Webhook/真实writer均默认关闭，没有真实GitHub回调、写入或新增付费模型请求。

## 实现

- Java `quota/`与V10迁移管理tenant/project UTC日额度、日bucket和call_id预留。按TENANT→PROJECT锁序检查余额，单次预留取原始持久命令context_budget+output_budget。Redis Lua镜像以锁住的MySQL事实为基线，连接失败不准入；MySQL保留唯一事实，缓存缺失不会视为预算清零。
- Python V5与`runtime/quota.py`在provider前持久化申请，`guard.py`接入预留/调用边界复核与返回结算。真实usage可用才替换预留，UNKNOWN保留；reaper重试已落库的结算，不重跑模型。已失效lease不能申请新调用，迟到usage只结算同call/worker/epoch，不能修改旧任务结果。
- Java `integration/github/webhook/`验证原始bytes HMAC、事件/action、可信installation/repository映射与服务身份。receipt、任务与Outbox同事务，delivery重复幂等，payload不能改变tenant/project/user。Bot和operation标记阻断回环。首批仅issues opened/reopened，只读分析，不自动审批writer。
- ADMIN项目诊断汇总控制任务/Outbox、引擎执行/租约、配额交付和Webhook状态。DLQ没有可靠项目归属，公共API返回null；宿主只读命令提供本vhost队列总量，不取消息正文或重投。
- 服务认证复用既有边界，新增引擎当前lease查询；内部EngineClient对作用域query参数编码。两端共享契约补充受信任owner/repo作为repository_ref，保留opaque引用/null，未放宽其他ID。旧M5验收的合成source直接存入outbox，未覆盖实际新任务命令schema；本次真实Webhook提交发现并补齐这个具体互通缺口。

## 真实服务门禁

运行 `python3 tests/acceptance/m6_quota_webhook.py --project devpilot-m1-20261116`，使用独立tenant `m6-5f8bcbef45`、临时Java实例和现有隔离MySQL/Redis/RabbitMQ/Python。全部13组通过：

| 门禁 | 实际验证 |
|---|---|
| 原始验签/上限/默认关闭 | 缺签名、改body空格401；超256KiB拒绝；主入口503关闭 |
| 并发delivery与可信映射 | 两请求返回同task，Outbox只有1条；相同id不同body409；伪造tenant/project不改变绑定目标 |
| 事件/仓库/机器人/operation回环 | 不支持action/event、未知映射、Bot和operation标记均IGNORED |
| 身份撤销 | credential失效时receipt与task一起回滚；恢复后同delivery可重试 |
| 两级额度/重复预留 | 项目仅剩一次额度时并发两call只有一个200、另一429；tenant额度也限制另一项目；同call重放不重复扣额 |
| 结算/未知/超预留 | UNKNOWN actual=null保留；已知usage替换预留，同结果幂等、不同结果409；真实量大于预留完整记账并阻止后续准入 |
| Redis不可用 | 独立Java配置真实TCP拒绝连接，新预留503且无记录；同实例已有调用结算仍成功 |
| 缓存丢失 | 仅删除本次两个准确quota key，下次以MySQL余额重建，非0重新放大 |
| lease/epoch/结算归属 | 旧epoch、过期lease不能新预留；不同epoch不能改已有结算 |
| 调用后控制面不可用 | 引擎先保存usage，临时不可达控制URL后仍留PENDING；恢复后稳定请求重放SETTLED，不丢计量 |
| 预留后进程退出 | 子进程实际exit71，lease失效后转UNKNOWN保留，未自动退款/重新调用 |
| 诊断 | ADMIN真实读取、READER403；DLQ项目数null，宿主读取全局队列计数 |
| 实际Agno链路 | 手动与Webhook任务均SUCCEEDED（生命周期）；离线模型任务分别5与6次调用，均经过新预留/持久结算链 |

手动任务 `task-e012aef9-3ad9-4b82-b9e7-7765ac547c2a`，Webhook任务 `task-26fcac61-1b04-48f5-8143-da5b0b314c62`。模型与仓库快照显式mock；真实Agno、MCP、FastEmbed/LanceDB与MySQL/HTTP执行，不是新增语义质量验证。另一个用于撤权后重投的Webhook任务也被准入，未把投递次数当作模型质量统计。模拟usage仅测试结算，不能视为真实供应商账单。

本地Java新增2项定向测试通过；因修改共享repository_ref契约，运行双端契约集：Python105、Java106通过。Ruff/格式与锁文件检查通过；3个quota Schema与实际请求/返回核对通过。重用M2–M5已有故障/审批证据，不重复旧全量集或真实模型。

## 修正、审查与收尾

首次Webhook入库失败422源于共享repository_ref只接受无斜杠引用；补充该字段精确owner/repo规则后，两端测试及本次完整链路通过。内部SQL日期实际序列化为UTC零点时间戳，Schema按实际值记录，公共summary保留YYYY-MM-DD；未为Schema假设改动运行行为。

一次独立只读审查未发现Critical/Important。次要边界：预留请求网络失败但Java最终不存在记录时，引擎PENDING可能持续收到404；保守重试并保留诊断，不在本批增加自动清理/退款。已在接口与运维说明记录。

验收finally恢复agent-worker并移除两个带标签的临时Java容器。主Compose10服务运行、5个healthcheck健康；没有修改其他项目容器、清空共享服务或开放新长期宿主端口。部署jar/wheel和实际JSON样例关联见 [机器证据](evidence/M6_VERIFICATION.json)。

## 限制与下一入口

日额度是保守工程准入，不是精确费用上限；unknown保留且不自动到期退款，超预留真实usage可使已发生用量超过限额。Redis镜像在下次准入时重建，settle先确保MySQL提交。没有滑动窗口、自动供应商账单核对或通用执行断点重跑。

Webhook只验证本地签名HTTP与可信映射/执行链，真实GitHub App注册、公网HTTPS与真实交付待后续部署专项。治理writer保持M5默认禁写，需要新的具体人工审批。前端M4/M5/M6浏览器验收、双实例完整部署与备份恢复禁写仍分别追踪；P3冻结语义结论仍未通过。

接口与前端交接：[M6契约](../M6_QUOTA_WEBHOOK_API.md)。运行：[M6部署](../../../deploy/m6/README.md)。下一批：[M7交付计划](../../superpowers/plans/2026-11-16-m7-delivery.md)。
