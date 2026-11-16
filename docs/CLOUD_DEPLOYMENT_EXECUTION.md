# DevPilot 云部署执行与验收记录

2026-11-08（Asia/Shanghai）。用户已授权开始部署，接受Let's Encrypt订户协议并选择无邮箱注册，选择真实DeepSeek模型并自行写入服务器密钥，随后提供私有测试仓库及读取Token。本记录区分部署工程、真实链路与业务质量，不将其中一项替代另一项。

## 当前入口与版本

- 网站：https://devpilot.lqtoday.top 。SSH继续使用hk.lqtoday.top。
- 部署根：`/home/lq/apps/devpilot`，current指向`releases/20261108-r4`。独立project=devpilot。r4为 [侧栏固定修复](../frontend/docs/SIDEBAR_LAYOUT_FIX.md)，r3为 [主题和产品内容更新](../frontend/docs/THEME_CONTENT_EXECUTION.md)。下文初次上线证据保留原版本标识。
- 用户指定仓库：`CasterLQ/devpilot-p2-acceptance`，私有测试仓库，只读联调；读取API确认1条提交及1条Issue。未进行GitHub写入，worker没有启动，实际写入凭据文件为空。
- 模型：DeepSeek，`deepseek-flash`，`https://api.deepseek.com`；/models实际鉴权成功，真实逻辑任务已执行。
- 当前镜像：backend仍运行r2，`sha256:9281dcc19a000e55caae509cd5a2d47c79a3e141624ebdf8a8ef16afbc042a84`；frontend已更新r4，`sha256:fe6007e6f9acf3b16ca7ab5471c128fa2d6cde06fe5a4583944ab264dd573bc2`。后端同内容r4标签供当前Compose运维复用，未重新部署后端。原r2、r3前端镜像与源目录保留。
- r2源包199文件，SHA-256 `71b7788f8753359c7e1a549cc443042610142db531a0380d43f645e1d20a8f7d`，逐文件manifest校验通过。r1保留用于回退对照，未覆盖旧release。

## 已执行变更

保留现有nginx-dev:80，仅新增devpilot域名配置处理ACME/跳转；独立edge绑定443。API7777与Web3000只在Compose网络内。nginx-dev重启策略由no改为unless-stopped，原始Nginx配置及策略留档。MySQL/PostgreSQL没有重启或迁移；x-ui按授权停止并关闭自启，保留原文件。

独立三个卷持久化应用SQLite/项目资料、Web会话与embedding缓存。运行secret在shared/secrets，文件600，独立生成AUTH_SECRET；不复制本机真实.env、数据库、向量或其他项目。密钥由用户直接写服务器，操作与测试不输出原始令牌。服务用UID1000运行，Compose文件型secret权限实际通过。

部署脚本新增多Compose/env/project透传、允许清单打包与逐文件hash、服务器overlay、证书签发/部署/续期及systemd timer。frontend镜像补上pnpm-workspace.yaml参与锁定安装，两个Linux镜像真实构建成功；r2缓存构建再次通过。

登录身份和令牌读取、启动/停止、证书续期、备份恢复及升级操作见 [服务器运维手册](CLOUD_SERVER_OPERATIONS.md)。服务器副本位于 `/home/lq/apps/devpilot/OPERATIONS.md`。

## 实测结果

| 检查 | 结果 |
|---|---|
| DNS与HTTP | Google/Cloudflare均A=155.103.157.191，无AAAA；外部按域名Host取回ACME随机测试文件，内容完全匹配 |
| Linux构建与Compose | backend/frontend实际构建，全部profile配置通过；r2服务器8项运维测试全部通过（包含真实Linux符号链接） |
| 证书 | staging通过、正式签发成功，证书覆盖devpilot.lqtoday.top；有效期至2027-02-05，Nginx校验/部署/实际reload成功 |
| 续期 | renew dry-run成功，timer enabled/active；Asia/Shanghai每日03:15/15:15并随机延迟最多30分钟 |
| 真实公网浏览器 | 最后一轮3场景全部通过，HTTPS不忽略证书错误，trace关闭，截图不含密钥 |
| 会话与隔离 | Secure/HttpOnly/Strict Cookie、CSP、前端重启后旧会话仍有效；退出后重放401；viewer不能读owner任务、approver无私有任务指标 |
| 资源 | 真实项目backend/README.md上传、持久索引与检索，stdio MCP检查；隔离临时身份完成Memory捕获/编辑/删除及真实页面读取，随后令牌撤销、账号停用 |
| 真实Agent | 共2条逻辑任务。首条未配置仓库时completed生命周期/outcome=insufficient_evidence；第二条接测试仓库后lifecycle/outcome均completed。角色终态分别6与5条，不等于provider请求数 |
| 持久化 | 同一真实任务刷新可恢复，镜像重建/回退后历史保留；embedding缓存约241MiB实际在持久卷 |
| 备份/恢复 | 停写归档三个卷，独立空卷project恢复，40个文件SHA-256全部相符；恢复backend实际启动并授权读回2条任务，随后停止恢复backend，worker仍关闭 |
| 镜像回退 | 核对r1/r2业务源码与锁文件相同后，实际切r1镜像健康，再切回r2健康。没有承诺任意数据库版本降级 |
| 本机门禁 | 前端35文件/240项通过，typecheck/lint通过；Windows运维8项中2个符号链接检查因系统权限跳过，对应检查已在Linux全部通过 |

恢复归档：`shared/backups/20261107T161142-2a2b93.tar.gz`（文件名时间采用UTC）；SHA文件与restore-result.json保存在服务器。恢复project为devpilot-restore-20261108-r2，数据卷保留供核对，无公网入口，backend已停止。当前磁盘剩余约23GiB，现有数据库持续运行；未测试生产并发容量。

浏览器场景日志：本机被忽略的`artifacts/cloud-deployment/cloud-browser-all-green.log`。构建、证书、恢复、回退及资源证据分别在同目录日志和服务器shared/evidence。前端源码/数据库敏感内容不作为公开日志附录。

补充只读复核在cloud-report-render-verified.log通过：工作台刷新后等待实际“已完成”状态和内容就绪再截图，不只断言URL里的task_id。该复核复用已有真实任务，没有增加模型任务或GitHub写入。

## 遇到的问题及处理

1. 运维docker exec不继承entrypoint在启动进程内注入的MODEL_API_KEY。初始账号脚本误用Settings触发配置校验失败，后改用与部署一致的显式`/data/devpilot.db`，复用原AuthService/CLI；未改后端业务。
2. 首次Knowledge重建请求返回非2xx，约28秒后测试失败；同期embedding首次下载约25秒，BFF普通请求上限20秒。随后GET确认持久job已ready、检索成功，未重复POST。判断为冷启动超时，已预热缓存，并在跨端同步中请求后端核查快速job响应；不把该判断冒充已修复后端问题。
3. 第一次备份被HF缓存内部符号链接安全规则拒绝，失败归档未保留，服务自动恢复。Linux反例先失败后修复：仅展开同一卷内普通文件链接，拒绝越界/目录链接，归档和恢复仅含普通文件/目录。r2重新构建后，真实40文件恢复验证通过。
4. 一次独立只读审查发现证书部署后compose ps失败、重试因文件相同而跳过reload。新增反例先失败后通过，现运行edge总是校验/reload，已更新服务器ops脚本并实际验证。审查无其他保留问题。
5. Memory浏览器断言同时命中值与来源字段中的JSON，属于测试定位歧义；改为记忆列表精确值节点后通过，未改产品数据展示。

## 边界与后续

- 已完成单机部署工程及真实模型/测试仓库只读联调；P3冻结语义质量、人工报告复核、真实GitHub写入和生产规模压测不在此次结果内。
- 本次没有重启整台服务器或Docker daemon；验证了容器重建、前端会话持久、重启策略和timer，整机重启仍需维护窗口。
- 卷归档没有自动包含secret/TLS/env/ACME账户，也未完成离机容灾；需按运维手册独立安全备份。两个发布包含相同业务源码，回退证明不能泛化为有数据库迁移的跨版本回退。
- 首次默认新建云端账号和数据，未搬迁本机历史；测试用临时账号完成后已撤销停用。真实模型调用只发生在用户授权的两条任务，后续验证重读既有任务，不自动重发。
- 源包与应用镜像不含服务器密码和API Key。代码保留共享工作区现有差异，未暂存/提交或推送。

相关计划：[云部署设计](CLOUD_DEPLOYMENT_PLAN.md)、[实施清单](../frontend/docs/superpowers/plans/2026-11-07-cloud-deployment.md)。后端协调：[部署同步](DEPLOYMENT_FRONTEND_BACKEND_SYNC.md)。
