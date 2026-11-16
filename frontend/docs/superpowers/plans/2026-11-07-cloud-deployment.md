# DevPilot 云服务器部署实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans，用户后续已授权实施，2026-11-08完成，详见docs/CLOUD_DEPLOYMENT_EXECUTION.md。

**Goal:** 将当前完整DevPilot工作区部署到已连接的Ubuntu服务器，通过devpilot.lqtoday.top提供HTTPS产品，并完成恢复演练。

**Architecture:** 复用现有80端口Nginx处理本域名ACME与跳转，独立DevPilot edge绑定443。API/Web独立镜像和私有网络，三个持久卷，治理worker默认关闭；已有数据库继续独立运行。

**Tech Stack:** Docker Compose、Nginx、Let's Encrypt/Certbot、Node24、Python3.13、现有SQLite/Agno/MCP，运维脚本Python3.12兼容。

**Spec:** [共享部署设计](../../../../docs/CLOUD_DEPLOYMENT_PLAN.md)、[现有部署能力](../../../../deploy/README.md)、[API契约](../../../../docs/INSIGHTS_API_CONTRACT.md)。

## Global Constraints

- 域名由用户确定为devpilot.lqtoday.top；后续已授权部署和真实DeepSeek/指定测试仓库只读联调，x-ui维持disabled。
- SSH密码只从本机serverInfo.txt在内存读取；已核对主机密钥，变更时停止连接，不泄漏凭据。
- 不改后端业务架构；SQLite不切换到已有MySQL/PostgreSQL。只按必要契约定向阅读后端。
- 当前未提交工作区是交付源，不能只部署旧HEAD；只传允许清单，先校验后启动。
- 共存服务不纳入DevPilot project，不重启Docker或整台服务器、不执行全局prune/down-v。
- 只edge发布443，API/Web不发布宿主端口；不更改既有数据库防火墙规则。
- 固定COMPOSE_PROJECT_NAME=devpilot，release标签不改变卷名；worker默认关闭。
- Mock链路、真实模型、外部写入、生产容量验收分别记录；不根据Key存在自动调用付费服务。
- 运行secret独立持久化；证书只读绑定目录，续期后先校验再reload。

## Review Focus

1. server overlay、ops脚本和回滚是否使用同一组Compose/env与稳定卷名。
2. 80/443分属不同容器，ACME根目录、软链接目标、续期reload和开机恢复是否一致。
3. 4GiB共享服务器的构建和embedding峰值是否影响现有数据库，失败能否安全暂停。
4. source包/镜像/日志是否混入密码、真实.env、数据库或其他项目；浏览器只持Web会话ID。
5. 不确定写入、恢复后旧会话、数据库版本不兼容是否被误当作可重试/可无损回滚。

## Task 1：配置适配与发布清单

**Files:** 新增deploy/compose.server.yml、deploy/nginx/http-devpilot.conf.template、deploy/release.py；修改deploy/manage.py、deploy/README.md；新增有界运维参数/打包边界测试。

**Interfaces:** 接收服务器shared根路径、RELEASE_ID、固定project/domain、显式compose/env文件；产出固定版本的完整合并Compose与source manifest。通用默认调用兼容。

具体接口：`deploy/manage.py::compose_command(compose_files: list[Path], env_files: list[Path], project_name: str | None = None) -> list[str]`，固定project-directory为当前release仓库根，CLI全局`--compose-file/-f`与`--env-file`可重复，子命令只消费此命令前缀。`deploy/release.py::build_release_archive(repo_root: Path, output: Path, release_id: str) -> dict`生成归档与逐文件SHA-256 manifest，拒绝越界/软链接输入，不能只依赖git tracked列表。

关键反例写入 `deploy/tests/test_server_deploy.py`：`test_compose_files_and_env_files_reach_all_operations`断言两个-f、显式env、固定project在check/backup/restore一致；`test_release_contains_current_untracked_deploy_files_and_excludes_credentials`断言新建未跟踪Dockerfile被打包、serverInfo/.env/DB及凭据目录缺席；`test_release_rejects_symlink_escape`断言允许目录内软链接不能引入工作区外文件。运行 `python -m unittest discover -s deploy/tests -v`，先RED再GREEN。

- [x] 为ops脚本多compose/env透传及源包排除真实.env/secret/DB的行为先写反例并观察RED。
- [x] 实现显式文件选择并用于所有子命令，server overlay统一backend/worker/ops版本、443及shared目录；不能意外丢失healthcheck/secret/网络隔离。
- [x] 固定运行版本标签并生成源包/manifest；校验当前未提交文件包含在包内，serverInfo与本机数据缺席。
- [x] `docker compose -f docker-compose.yml -f deploy/compose.server.yml --env-file ... config --quiet`覆盖所有profiles，测试GREEN，记录脱敏合并结构。server专用命令写入文档。

Expected: 未构建/发布前已得到可审查配置；原通用check/backup/restore仍能使用默认配置。

## Task 2：服务器目录与Linux镜像

**Remote targets:** `/home/lq/apps/devpilot/releases/<release-id>`、shared/{env,secrets,tls,certbot,backups,evidence}；固定project的三个命名卷。

**Interfaces:** 消费Task1源包/hash/manifest，输出服务器校验值、不可变镜像版本和资源证据。

- [x] 复查现有容器/443/内存磁盘与x-ui disabled；为Nginx配置、端口与restart policy留基线副本/hash。
- [x] 经SFTP传输清单包，服务器SHA-256和文件manifest相符后解包到新release，不能覆盖其他项目或旧shared。
- [x] 创建独立secret文件/服务端AUTH_SECRET并核对UID1000访问；不复制本机.env或数据库，不输出秘密。
- [x] 顺序构建backend、frontend，记录镜像ID、构建退出码、资源峰值；资源不足暂停并评估Linux构建器，不停止数据库。
- [x] 检查非root、原生依赖、MCP模块和空卷归属，确认无serverInfo/.env进入镜像。

Expected: 两个真实Linux镜像构建成功，已有三个容器继续运行，尚未暴露DevPilot公网入口。

## Task 3：私有网络与持久数据烟测

**Interfaces:** 消费真实镜像及shared配置，输出内部health/ready、授权数据和索引证据；按后续用户选择直接使用真实DeepSeek，覆盖受控真实任务。

- [x] 先只启动backend/frontend并等待健康，检查数据卷可写和秘密读取；无需为此开放3000/7777。
- [x] CLI创建独立developer/viewer/approver账号，私下交付业务令牌，日志只留身份/credential_id等必要非秘密元数据。
- [x] 用用户允许的真实项目资料上传索引，预热embedding缓存，验证检索与容器内stdio MCP；空知识库不标为已索引。
- [x] 按后续用户选择通过真实DeepSeek任务检查持久事件、历史/会话，确认拒绝匿名/跨身份/跨项目访问。生产浏览器登录放Task4获得HTTPS之后，不为HTTP隧道降低Secure Cookie要求。
- [x] 验证服务重建后卷和会话记录持久，治理worker仍关闭。

Expected: 私有链路可用，模型调用按用户授权执行；外部GitHub写入为0。

## Task 4：DNS、ACME与公网入口

**Remote targets:** 现有Nginx新增 `conf.d/devpilot.conf`，已挂载HTML目录中的ACME子目录；shared/certbot、shared/tls及证书续期systemd单元。

**Interfaces:** 需要域名A记录正确、ACME联系邮箱与条款选择；产出有效证书、443 edge与可持续续期机制。

- [x] 从两个独立解析视角复查A记录指向155.103.157.191；不使用本机FakeIP，不添加未验证AAAA。核实云安全组及外部80/443可达。
- [x] 保存原配置，只新增devpilot虚拟主机和ACME location，`nginx -t`通过后reload；外部取回随机挑战文件。
- [x] 先ACME staging演练再申请正式证书。完整保存ACME账户和证书树；部署真实PEM文件到shared/tls并验证配对、域名和有效期。
- [x] APP_ORIGIN设为https://devpilot.lqtoday.top，启动edge443；验证浏览器受信任证书及80按域名跳转，其他HTTP主机行为保持基线。
- [x] 配置续期systemd timer及受限deploy hook，renew dry-run；证书部署失败不破坏当前运行证书，reload失败保留旧workers并报告。
- [x] 为nginx-dev记录并设置unless-stopped策略，保证HTTP验证入口重启恢复；不通过整机重启验证此项。

Expected: 外网可访问受信任HTTPS，续期链路可演练，API/Web宿主端口关闭。DNS未配置时Task4保持待办，不把内网200当公网通过。

## Task 5：真实服务器产品验收

- [x] 浏览器登录、Secure/HttpOnly/Strict Cookie、退出旧ID重放拒绝及会话持久化；CSP与Origin正常。
- [x] SSE执行时分段到达、工具/多Agent轨迹、刷新恢复、多轮历史；不能只等完整响应后认为流式通过。
- [x] TaskCenter筛选、Dashboard同快照与跨任务UTC统计/明细、Memory CRUD、Knowledge索引/来源、MCP发现/检查/历史。
- [x] 双身份/项目拒绝、跨身份审批与版本冲突；unknown/dispatching只读核对。真实GitHub写入需独立授权，不能用Mock闭环冒充。
- [x] 真实模型凭据安全配置后，按明确用量范围执行一次真实任务，并记录provider和真实检索/MCP结果；未授权或缺Key时保留待办。
- [x] 记录容器内存、健康、磁盘和日志轮转；本批单用户任务不作为生产并发压测。

Expected: 各项以真实服务器证据标记passed/pending，不用某一个HTTP200或截图替代其他门禁。

## Task 6：备份恢复、版本回退与交付

- [x] 使用Task1的同一Compose/env参数协调停写备份，保存三个卷及SHA，发布元数据独立留档。
- [ ] secret/TLS/env/ACME账户的离机加密备份（未执行，作为独立运维事项后续安排）。
- [x] 在独立project/空目标卷恢复，原运行卷不覆盖；检验任务/审批/记忆/知识/会话。恢复环境worker关闭。
- [x] 演练切回已知镜像/配置；若数据结构不兼容，使用匹配数据归档，不自动重放未知操作。
- [x] 确认timer、restart policy、健康与日志；全局重启需另约维护窗口。
- [x] 一次有界独立审查配置/脚本重要边界，更新共享同步、服务器启动/升级/回滚文档与实际验收记录。

Expected: 版本和数据能被核对与恢复，现有数据库/HTTP服务符合基线，所有未执行的真实外部副作用/容量测试明确留待后续。

## 规划阶段记录

- [x] 服务器登录、现有容器/端口/资源/Nginx挂载和防火墙只读核查。
- [x] 用户选定devpilot.lqtoday.top。
- [x] 按用户授权停止并关闭x-ui自启，443确认空闲。
- [x] 创建部署设计和实施计划；未上传应用或更改Nginx/数据库。
- [x] DNS A记录已配置，两家公共DNS均返回155.103.157.191，无AAAA；外部HTTP首页200，未创建的ACME路径404。x-ui disabled，443仍无监听。
- [x] ACME账户、真实模型和仓库读取凭据均由用户确认；已部署r2。

Ruling: 推荐保留80现有入口、独立edge443，避免为端口映射重建旧nginx-dev。代价是维护两个不同职责的Nginx容器，证书webroot/续期路径必须统一。

Ruling: 首次默认全新服务器数据与独立凭据，不迁移本机历史；后续需要迁移时另做验证，不能暗中覆盖正式卷。

Ruling: 构建先顺序执行、验收先单任务；资源不足暂停而不影响数据库。该方案不证明4GiB足以承载任意并发。

## 计划自检

设计中的DNS/TLS、版本清单、持久凭据、三个卷、真实SSE、续期/重启和恢复均已落到Task1–6。Task1统一Compose参数和镜像版本是Task2/6共同前置；Task3不使用HTTP浏览器绕过生产Cookie，Task4后才做浏览器登录；整机重启和外部写入不被误算为已有授权。采用自检，不为规划启动子代理或大型测试。

## 2026-11-08 执行收尾

Task1–6的云部署核心范围已完成：Linux8项运维检查、前端240项检查、3个公网场景、正式证书/renew dry-run及timer、40文件全hash恢复与授权历史、业务源码和锁一致前提下r1回退/r2恢复。Secret/TLS离机备份、整机重启、真实外部写入、生产并发/P3质量仍为独立未执行事项，复选框仅按条件适用的部署核心范围完成；不声称这些额外事项通过。

Ruling: 用户选择直接真实DeepSeek，取代原Mock烟测；总共2条真实逻辑任务，后续重跑只读既有task，未重发。首条缺仓库返回insufficient_evidence，接用户测试仓库后第二条completed。

Ruling: 首次HF缓存内部符号链接导致备份安全失败；新增Linux反例后仅展开同卷普通文件链接，拒绝越界/目录链接，不在恢复时创建链接。代价是归档可能重复模型文件，但真实恢复已逐文件hash验证。

Final review: 一次独立只读审查1项P2（证书写入后失败的重试不reload），RED→GREEN后修复并实际reload通过，无保留审查项。运维docker exec用显式db路径，避免误用未注入MODEL_API_KEY的Settings校验。
