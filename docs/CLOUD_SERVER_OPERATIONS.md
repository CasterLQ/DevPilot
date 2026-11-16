# DevPilot 云服务器启动与运维

更新：2026-11-08（Asia/Shanghai）。网站入口 https://devpilot.lqtoday.top ，SSH地址继续使用hk.lqtoday.top。当前部署根 `/home/lq/apps/devpilot`，活动版本通过current软链接指向release目录。服务器现有MySQL/PostgreSQL保持独立，DevPilot使用自己的三个命名卷。

当前 current 指向 `20261108-r4`。r4仅修复桌面侧栏固定与内部滚动，见 [修复记录](../frontend/docs/SIDEBAR_LAYOUT_FIX.md)；r3增加双主题与使用引导，见 [主题记录](../frontend/docs/THEME_CONTENT_EXECUTION.md)。后端仍运行原 r2 镜像，已核对源码/锁/配置相同并补充等价 r4 标签。操作命令继续使用 current，无需改密钥或重建数据。前端默认浅色，右上角按钮或设置页可切换，设备记住偏好。

## 登录和凭据

初始身份：`devpilot-owner`（developer）、`devpilot-reviewer`（approver）、`devpilot-viewer`（viewer）。owner不能自行批准自己的动作。初始业务令牌有效期24小时，保存在服务器 `/home/lq/apps/devpilot/shared/secrets/initial-credentials.json`，权限600。仅在你自己的SSH终端取出需要的令牌，粘贴到网页登录；不要放进截图、日志或Git。

例如取owner令牌（此命令会有意向当前操作者显示秘密）：

```sh
python3 -c "import json; print(json.load(open('/home/lq/apps/devpilot/shared/secrets/initial-credentials.json'))['devpilot-owner']['token'])"
```

过期后可通过原CLI签发，不需要改前端：

```sh
cd /home/lq/apps/devpilot/current
docker compose -f docker-compose.yml -f deploy/compose.server.yml --env-file deploy/.env exec backend python -m devpilot.cli --db /data/devpilot.db issue-token devpilot-owner --ttl-seconds 86400
```

Web会话固定8小时、服务端可撤销；Web退出不撤销独立后端令牌。AUTH_SECRET不要随发布重新生成。DeepSeek及GitHub读取Key保存在shared/secrets对应文件，修改后需重新创建backend进程才会读取新文件。只读仓库为用户指定的私有测试仓库 `CasterLQ/devpilot-p2-acceptance`；它用于联调，不代表真实业务质量验收。治理worker默认关闭，github_write_token应保持空值直到另行启用写流程。

## 启动、状态和停止

所有云服务器命令都必须携带base+server两份Compose文件及相同env，避免用错镜像、卷或secret路径：

```sh
cd /home/lq/apps/devpilot/current
docker compose -f docker-compose.yml -f deploy/compose.server.yml --env-file deploy/.env up -d --wait backend frontend edge
docker compose -f docker-compose.yml -f deploy/compose.server.yml --env-file deploy/.env ps
curl -fsS https://devpilot.lqtoday.top/api/ready
```

按需查看脱敏日志；不要直接打印环境或完整docker inspect。停止应用可使用同样前缀的 `stop edge frontend backend`。不需要停止现有nginx-dev或数据库，不使用down -v、全局prune或重启Docker来清理。

当前入口是现有nginx-dev:80负责该域名ACME/跳转，DevPilot edge:443负责HTTPS；backend7777和frontend3000只在Compose网络内。x-ui已inactive/disabled，保留其文件。nginx-dev已设置unless-stopped，原始配置和策略记录保存在shared/evidence。

## 密钥、证书和续期

```text
shared/secrets/auth_secret        Web会话加密密钥
shared/secrets/model_api_key      DeepSeek密钥
shared/secrets/github_token       GitHub读取凭据
shared/secrets/github_write_token 当前不启用
shared/env/<release>.env          供应商/仓库/路径等运行配置
shared/tls/                      网关读取的证书文件
shared/certbot/                  完整ACME账户/证书树
```

密钥文件权限600，容器业务UID1000需要可读。证书私钥仅由root管理，网关只读挂载目录。Certbot镜像digest固定记录在shared/evidence/certbot-image.txt；证书工具部署于ops/certificates.py，其源码在项目deploy/certificates.py。

```sh
sudo systemctl status devpilot-cert-renew.timer --no-pager
sudo systemctl list-timers devpilot-cert-renew.timer --no-pager
sudo journalctl -u devpilot-cert-renew.service -n 50 --no-pager
sudo python3 /home/lq/apps/devpilot/ops/certificates.py dry-run --shared-root /home/lq/apps/devpilot/shared --release-root /home/lq/apps/devpilot/current --domain devpilot.lqtoday.top --webroot /home/lq/mydata/nginx/html
```

定时器按Asia/Shanghai每天03:15和15:15检查，并有最多30分钟随机延迟；renew成功后校验证书/私钥及Nginx配置，再reload。即使上一次已写文件但中断，下次仍会核对并reload运行网关。正式签发时已按用户选择接受订户协议并无邮箱注册，因此需自行查看timer/失败日志。[Certbot续期说明](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates)。

## 备份与隔离恢复

备份会短暂停止DevPilot三个服务，归档应用、会话、embedding缓存后恢复原运行服务。文件在shared/backups。HF卷内的普通文件符号链接会展开成文件字节，可能重复占用归档空间；越界/目录链接和特殊文件仍拒绝，恢复不创建链接。

```sh
cd /home/lq/apps/devpilot/current
python3 deploy/manage.py -f docker-compose.yml -f deploy/compose.server.yml --env-file deploy/.env backup
```

恢复仅允许独立project、无运行服务、全空目标卷；不要对devpilot正式卷直接覆盖：

```sh
python3 deploy/manage.py -f docker-compose.yml -f deploy/compose.server.yml --env-file deploy/.env --project-name devpilot-restore-new restore /absolute/path/backup.tar.gz
```

首次隔离恢复演练的文件hash和授权历史结果见shared/evidence/restore-result.json。恢复项目不发布edge、不运行worker，检查结束后停止其backend；卷保留用于核对，清理时必须明确列出本恢复project的卷，禁止全局清理。

卷归档不包含运行secret、TLS、ACME账户和env，需独立加密/离机备份并分开管理解密材料。本次部署不代表已完成离机备份或容灾。恢复旧Web会话时需保留原AUTH_SECRET；若要求全部重新登录，先轮换该密钥。dispatching/unknown动作只读核对，不能因恢复而重发。

## 升级与回退

保留releases、镜像ID、source manifest与env；先备份数据，再用新release构建固定版本镜像并验证，最后切换current。不要覆盖旧release源文件或复用不断变化的local标签。源包不含本机.env/数据库、serverInfo或其他项目，运行secret独立配置。

已验证的回退仅适用于本次两份业务源码/依赖一致的镜像发布；未来涉及数据库结构变更时需验证兼容性或恢复对应归档，不能只换镜像。回退DevPilot不重新启用x-ui。

## 当前注意事项

- 首次Knowledge索引会下载embedding模型，冷启动曾超过BFF20秒，服务器持久job随后完成。遇到超时先GET/刷新索引状态，不立即再次POST；当前模型缓存已预热且持久化。
- 模型输出完成、证据充分、人工质量验收是不同结果。未配置仓库时首个任务曾返回insufficient_evidence；之后接入测试仓库的只读任务返回completed，仍不代表冻结P3语义验收或真实业务质量已通过。
- 本机/服务器单用户检查不等于并发容量证明。4GiB机器与数据库共享资源，持续观察内存和磁盘；未执行整机重启、真实GitHub写入或生产规模压测。
