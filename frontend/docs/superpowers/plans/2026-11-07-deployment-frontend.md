# 第六项，单机服务器部署准备

> 用户授权“推进6”。使用writing-plans及executing-plans实施，沿用精简测试要求。

**Goal** 交付独立frontend/backend/worker的服务器Compose资产、可撤销Web会话、HTTPS代理和运维文档，完成本机可执行验证。

**Spec** [P4阶段计划](../../../../docs/P4_PHASE_PLAN.md)、[B8计划](2026-11-04-frontend-p2-integration.md)。

## 已核对边界

本机无Docker Engine/WSL。用户明确Docker不急，后续服务器已有Docker。本轮执行Compose结构验证、本机生产运行与安全烟测，镜像构建/容器启动/卷恢复演练由服务器阶段验证。当前无HEAD工作区保存目标原文件及hash，部署适配写deploy目录，不修改既有Python业务。

后端新增INSIGHTS_API_CONTRACT已收到，两个聚合接口另列前端接续状态，本批主目标为部署。

## 设计

- Next.js standalone独立镜像，Python3.13+锁定依赖独立镜像，worker复用后端镜像及既有governance.worker模块，默认人工恢复，worker需显式profile启动。
- 仅Nginx暴露HTTPS，frontend/backend无宿主端口。代理覆盖外来转发头，SSE不缓冲，APP_ORIGIN显式配置，Secure Cookie和nonce CSP。
- 浏览器Cookie改为随机不透明ID，服务端SQLite存加密Bearer和过期时间，8小时固定寿命，登录轮换、退出及上游401可撤销。旧Cookie需重新登录。单机frontend卷，SQLite适用于同机进程，不宣称多机HA。
- 登录每来源15分钟10次，业务写每主体每分钟30次，SQLite事务计数，可配置。只有明确受信任的内部代理部署才使用已覆盖的X-Real-IP，开发默认关闭限流。
- backend/worker共用应用SQLite、知识/向量/工作区，前端会话独立卷，embedding缓存独立卷。秘密通过文件注入，不进入镜像/前端bundle。
- 协调备份先停止写入服务，再保存全部卷和校验清单，恢复仅允许空目标，禁止因恢复重放dispatching/unknown。

## 工作项

- [x] 关键会话/撤销/过期/固定窗口限流反例先失败后实现。
- [x] 接入登录/代理/身份/布局，nonce CSP、健康和就绪端点。
- [x] Dockerfiles、Compose、Nginx、初始化/备份恢复脚本和服务器部署文档。
- [x] 生产standalone烟测，验证登录/退出重放拒绝、生产Cookie/CSP、真实后端和SSE，现有必要回归。
- [x] 一次有界独立审查，test/lint/build/typecheck与Compose配置校验，更新同步/启动/状态文档。

## 执行与决策记录

232项前端检查、3项归档检查、1个生产HTTPS和1个开发多轮浏览器场景，lint/build/typecheck及Compose全profiles配置校验通过。完整证据见 [执行记录](../../DEPLOYMENT_EXECUTION.md)。独立审查发现特殊文件可备份但不能恢复，反例RED后复用成员类型过滤修复GREEN，无其他保留项。

Ruling: 用户明确Docker延后服务器，因此本机不安装Engine/WSL；用原生standalone双进程与专用TLS测试代理验证会话和SSE，不作为Linux/Nginx容器验收。代价是镜像构建、Linux权限和实际卷恢复仍待服务器验证。

Ruling: 当前工作区已是main/有效HEAD，继续仅修改本批文件，不切换共享分支/不提交；与起始unborn快照不同，以实际Git状态核对归属。

Ruling: SQLite会话只针对单机；多机扩容需要替换存储。停写备份有停机窗口，secret/TLS需另行安全备份。
