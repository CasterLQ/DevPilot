# M6 配额与Webhook运行

沿用M5隔离卷/身份，Java与Python镜像均升级为m6。Java Flyway V10增量建立配额/绑定/投递表，Python V5新增持久配额请求与结算交付表；不导入旧审批或删除旧数据。

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp -Dtest=WebhookVerifierTest package
uv build --project devpilot-agent-engine --wheel
Copy-Item devpilot-agent-engine/dist/*.whl devpilot-agent-engine/dist/wheels/ -Force
```

已有Linux依赖wheelhouse保留；首次机器先按M3构建完整wheelhouse并准备模型缓存。将jar/wheel/Compose与验收脚本同步至隔离VM项目目录后：

```bash
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait
python3 tests/acceptance/m6_quota_webhook.py --project devpilot-m1-20261116
python3 deploy/m6/diagnose.py --project devpilot-m1-20261116
```

验收会暂停本项目agent-worker，新增两个带devpilot.m6-fixture=true标签的临时Java实例（loopback38092/38093），分别启用本地Webhook夹具和模拟Redis连接不可用，最后恢复worker并移除临时容器。只删除本次准确的两个Redis quota key以验证缓存丢失，不使用FLUSH/模糊扫描；MySQL夹具按m6-*租户隔离。一次真实Agno工作流使用离线模型与仓库快照，不产生计费模型请求或真实GitHub写入。不是健康探针，不应随意对承载正常任务的环境执行。

主环境Webhook与GitHub writer默认关闭。需要接真实GitHub App时，由操作员在Java私有env配置DEVPILOT_GITHUB_WEBHOOK_ENABLED/SECRET，并在github_webhook_binding写入真实installation_id、repository_id、精确仓库及已有服务身份；该credential必须属于同tenant/user，membership有ANALYST/ADMIN，project.repository_ref匹配。不得从Webhook正文决定这些配置。当前VM只loopback HTTP，公网TLS/入口切换属于M7，没有声称真实GitHub交付已联调。

M6同时升级Java与Python中的repository_ref校验；确认所有消费者均为m6并ready后，才启用owner/repo格式的新触发，避免旧schema消费者拒绝。原opaque引用/null不自动改写，也不代表已建立真实仓库绑定。

quota_policy可由宿主DB运维按TENANT（project_id=''）或PROJECT配置日Token上限；缺少覆盖时默认1000万/100万。日bucket与quota_reservation是事实，Redis只是准入镜像，不清空MySQL来“解除熔断”。UNKNOWN留存，未经提供商证据核对不退款；额度不足用新一天或明确调整policy处理，不重置未知provider调用。

返回usage已在引擎m6_quota_call保存后，Java结算失败会由reaper重试。优先查看ADMIN诊断的quota_delivery以及quota RESERVED/UNKNOWN数量；调用租约失效只能核对/保留，不能让旧worker重新执行模型。模型估算、provider真实usage与费用分开解释。

DLQ全局计数命令只读，由拥有Docker权限的宿主操作员执行；不提供自动重投或恢复未知GitHub操作。生产备份恢复仍默认writer关闭及unlock=false，M7另做恢复演练。

公共及内部契约见 [M6接口](../../docs/architecture/M6_QUOTA_WEBHOOK_API.md)。
