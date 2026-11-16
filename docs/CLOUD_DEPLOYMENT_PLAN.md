# DevPilot 云服务器部署方案

2026-11-07制定规划，2026-11-08已按后续授权完成服务器部署。网站 https://devpilot.lqtoday.top ，当前release20261108-r2。实际结果见 [云部署验收](CLOUD_DEPLOYMENT_EXECUTION.md)，日常操作见 [服务器运维](CLOUD_SERVER_OPERATIONS.md)。以下保留原始设计与环境基线。

详细实施步骤见 [执行计划](../frontend/docs/superpowers/plans/2026-11-07-cloud-deployment.md)。既有通用 Compose 教程见 [部署说明](../deploy/README.md)，服务器部署将补专用 overlay，不能直接照通用示例占用现有80端口。

## 已核实的服务器基线

| 项目 | 当前证据 |
|---|---|
| SSH | 通过 `serverInfo.txt` 的凭据连接成功；仅在内存读取密码，主机密钥已保存在本机忽略目录 |
| 系统 | Ubuntu 24.04.5 LTS，x86_64，4个逻辑CPU |
| 资源 | 内存约3.8GiB，总量3915MiB；检查时可用2723MiB，无Swap；根盘剩余约30GiB |
| Docker / Compose | 29.9.2 / v5.6.1，用户lq属于docker和sudo组 |
| 已有容器 | nginx-dev、mysql:8.4、postgres:18；实际运行，不归DevPilot Compose管理 |
| HTTP | nginx-dev映射宿主80，配置检查通过；只有localhost默认虚拟主机，配置和HTML挂载于 `/home/lq/mydata/nginx` |
| HTTPS | 443原由x-ui的Xray子进程占用；现已释放 |
| x-ui | 已执行 `systemctl disable --now x-ui.service`，状态inactive/dead、MainPID=0、UnitFileState=disabled；保留软件和配置 |
| 防火墙 | UFW active，80/443已允许；云安全组和真正公网可达性尚需独立验证 |
| Nginx重启策略 | nginx-dev当前restart policy为no，部署收尾需纳入开机恢复设计 |
| 公网IPv4 | 服务器出口与hk.lqtoday.top公网A记录均为 `155.103.157.191` |
| 新域名DNS | 用户配置后复核：Google/Cloudflare公共DNS均返回A=155.103.157.191，无AAAA；配置前NXDOMAIN已消除 |
| 外部HTTP复核 | 从本机直连公网IP并发送devpilot域名Host，首页200；未创建的ACME路径404，当前仍是既有Nginx默认站点 |

环境证据在本机被Git忽略的 `artifacts/server-connection/`。这些是本轮实测快照，正式执行前复查端口、资源、容器及DNS。

本机代理DNS曾返回198.18网段和2001:2地址，不能作为公网解析依据。本计划采用服务器侧HTTPS公共DNS查询及后续独立外部解析验证，不把FakeIP填入域名记录。

## 推荐拓扑

```mermaid
flowchart LR
  U[浏览器] -->|HTTP 80| H[现有 nginx-dev]
  H --> A[ACME webroot 验证]
  H -->|其余请求跳转 HTTPS| E
  U -->|HTTPS 443| E[DevPilot edge]
  E --> F[Next.js frontend / BFF]
  F --> B[Python DevPilot API]
  B --> D[(应用SQLite及项目文件卷)]
  F --> S[(Web会话卷)]
  B --> C[(embedding缓存卷)]
  W[可选 governance worker] --> D
```

推荐保留现有Nginx的80映射，增加**只匹配devpilot.lqtoday.top**的虚拟主机，用于HTTP-01验证和跳转。由已有DevPilot Compose中的独立edge接管443，仅向私有网络中的frontend转发。frontend/backend不发布宿主端口，MySQL与PostgreSQL继续保持现状，DevPilot复用后端现有SQLite架构。

另一方案是重建现有nginx-dev，统一发布80/443，再接入DevPilot网络。它可以合并入口，但必须重建现有容器并精确复原所有运行参数；当前推荐方案复用已开发的edge，变更范围更清楚。推荐拓扑是本轮规划选择，尚未实际执行。

现有Nginx只新增独立域名配置，并在配置备份、`nginx -t`通过后reload。不会替换default.conf。其restart policy建议由no调整为unless-stopped并记录原值，避免重启后HTTP验证入口不启动。无需停止MySQL/PostgreSQL或重启整个Docker daemon。

## 域名和证书

DNS需要新增：

| 类型 | 主机记录 | 值 |
|---|---|---|
| A | devpilot | 155.103.157.191 |

当前先使用直接解析。若启用CDN代理，需另行核对TLS、真实客户端IP与SSE超时后才能标记通过。没有已验证的IPv6入口时不新增AAAA记录，避免浏览器或证书验证走不可用链路。当前没有DNS平台写入权限或已授权API工具，因此本轮不修改域名记录。

证书采用Let's Encrypt HTTP-01 webroot：现有80保持运行，挑战文件放其已挂载HTML目录下，仅新增本域名的ACME location。先从外部取回随机测试文件，再向staging CA验证，成功后申请正式证书。申请所需ACME联系邮箱和条款接受方式在执行前补齐。

证书完整账户目录放服务器shared目录，续期后将解析真实文件的fullchain/key安全部署到shared/tls，保留严格私钥权限。edge绑定整个tls目录；先校验证书/私钥配对及 `nginx -t`，再reload。配置systemd定时续期及失败日志，验证renew dry-run。不能只挂载live目录中的单独软链接而遗漏archive目标。

HTTP-01要求公网80可访问，见 [Let's Encrypt验证说明](https://letsencrypt.org/docs/challenge-types/)。Docker发布端口不应仅依赖UFW推断隔离，见 [Docker防火墙说明](https://docs.docker.com/engine/network/packet-filtering-firewalls/)。

## 文件、数据与凭据

建议部署根目录 `/home/lq/apps/devpilot`，由UID1000的lq管理：

```text
/home/lq/apps/devpilot/
  releases/<release-id>/   # 每次发布的源文件清单与校验值
  current -> releases/... # 当前版本
  shared/
    env/                  # 持久配置；发布版本值独立记录
    secrets/              # AUTH_SECRET、模型与GitHub凭据
    tls/                  # edge读取的证书文件
    certbot/              # ACME账户、完整证书树
    backups/              # 卷归档、SHA-256与运维元数据
    evidence/             # 脱敏验收记录、镜像ID、回滚信息
```

Compose project固定为devpilot，应用/Web会话/embedding三个命名卷不会随release-id变化。镜像用release-id标记并记录实际镜像ID，backend/worker/ops必须使用同一后端版本；回滚不依赖不断被覆盖的`:local`标签。首次默认新建服务器运行数据和独立账号，本机历史、数据库及业务凭据不自动迁移；需要历史迁移时单独列任务。

当前工作区仍有未提交的部署和前端改动，不能仅在服务器git clone/pull旧HEAD。执行时按允许清单打包当前工作区，记录SHA-256与文件manifest，经SFTP传输并在服务器校验。排除serverInfo.txt、真实.env/密钥、本机数据库/向量、node_modules/.next、.venv、artifacts和其他项目。秘密通过独立受限通道写服务器文件，不能进入源包、镜像层、浏览器或验收日志。

`APP_ORIGIN=https://devpilot.lqtoday.top`；内部API地址保持 `http://backend:7777`。AUTH_SECRET在服务器独立生成并持久保存，不随每次发布重新生成。使用已有Auth CLI创建独立开发者、只读用户和审批人，业务令牌只交付给用户，不收集进日志。首次治理worker保持关闭，未知/dispatching状态只读核对，不能因重启、超时或恢复重发写操作。

## 发布顺序与验收门禁

| 阶段 | 工作 | 完成标志 |
|---|---|---|
| P1 入口准备 | DNS、目录、发布清单、Nginx基线备份；补server overlay与ops脚本参数 | DNS真实指向正确、变更可回滚、Compose全profile校验 |
| P2 镜像构建 | Linux上锁定依赖，后端/前端顺序构建，固定版本标签 | 两镜像成功、非root/secret/卷权限检查、记录镜像ID |
| P3 内部联调 | 先起API/Web，Mock仅用于环境烟测；初始化独立账号，上传真实项目资料并索引 | health/ready、容器内MCP、知识检索、登录及持久任务通过 |
| P4 公网HTTPS | ACME staging/正式证书、edge443、本域名80跳转、续期 | 有效证书、正确Origin、外部TLS与SSE验证、续期dry-run |
| P5 产品验收 | 多轮/历史、任务/审批、Memory/Knowledge/MCP、Dashboard/观测和隔离 | 真实服务器浏览器闭环，重启后数据/会话符合预期 |
| P6 恢复与交付 | 协调备份、独立空卷恢复、版本回退演练、运维文档 | 校验匹配、恢复数据一致、worker不自动推进未知动作 |

4GiB服务器与已有数据库共享资源：镜像顺序构建，先单任务验证并观察内存、磁盘和容器退出状态。如果构建资源不足，暂停并改Linux CI构建/镜像导入，不以停止数据库腾资源。首次模型下载和索引须在业务任务前预热。跨任务全历史查询尚无生产规模压测，本机/单用户验证不能推导并发容量。

Mock用于验证安装和链路，不等于正式模型质量通过。正式体验阶段需填入真实provider凭据，进行一次受控真实模型任务；真实GitHub写入另行明确授权及仓库范围。计划不会根据模型Key存在而自动触发付费任务或外部写入。

## 原计划中的配置适配（现已实施）

1. 增加服务器Compose overlay：固定版本镜像、443入口、shared路径、日志轮转和实际资源观测；保留通用Compose本地能力。
2. `deploy/manage.py`当前只识别默认Compose文件和固定env。增加显式且可重复的compose-file/env-file参数，并统一传给check/backup/restore，保证server overlay下ops使用正确镜像/卷。未补此项前不能直接用旧脚本声称服务器备份已完成。
3. 增加域名专用80配置模板、证书部署/续期入口，以及实际命令与退出码记录。
4. 增加可复核发布包manifest及校验，独立管理运行secret和证书，不将本机工作区全量上传。

这些适配已在后续实施中完成，实际代码、服务器镜像和验收结果见云部署记录；本节保留原始变更范围。

## 回滚和完成边界

- 每次上线前保留当前镜像ID、配置和卷备份；支持切回上一个release。若数据结构不兼容，必须匹配恢复归档，不能只换镜像硬降级。
- DevPilot异常时仅停止其project服务，保留三个卷。撤销本次新增的域名Nginx配置时先 `nginx -t` 再reload，保留现有80服务和数据库。
- 本轮授权停用的x-ui继续disabled，不作为DevPilot回滚动作重新启用。
- 服务器全局重启会中断其他数据库，本计划默认通过DevPilot容器重启、Nginx策略核对和systemd定时器验证恢复；实际整机重启另约维护窗口。
- 只有公网HTTPS、真实SSE、用户隔离、持久任务、证书续期及备份恢复等实际验收完成，才标记“服务器部署通过”。真实模型语义质量、真实外部写入和生产规模压测分别记录，不互相替代。

后续用户已接受证书协议并选择无邮箱注册，已写真实DeepSeek与GitHub读取Key，指定私有测试仓库CasterLQ/devpilot-p2-acceptance；执行前条件现已完成，443已由DevPilot网关接管。实际HTTPS/模型/仓库/恢复结果见验收记录，不能仅凭HTTP200判断通过。离机secret/证书备份、整机重启窗口和生产规模容量仍按独立运维事项管理。
