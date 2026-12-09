# MyBatis迁移后最终联调

2026-11-17，当前分支 `feat/java-control-plane-python-engine`。本轮未修改前后端业务代码，使用现有Next.js前端、Java控制面、RabbitMQ、Python/Agno、MySQL、Redis和LanceDB进行真实浏览器联调。执行模型为mock，GitHub writer/Webhook保持主环境默认关闭。

## 结论

当前部署配置下，用户操作到后端持久化、异步执行及结果恢复的主链路通过，未发现阻断项。**11组浏览器检查全部通过，页面未捕获异常为0**；正式10个容器正常运行，配置了健康检查的5个容器均healthy，engine无OOM。

最终完整样本在独立测试项目 `final-46c1d79b5d` 运行，完成后该项目已停用。Java运行镜像与第二阶段通过17项定向检查及20组治理夹具的版本相同：`sha256:a7402480fd7639b9ca6cd40f93ba1d1a9cbeedb15f67d60e7a4021f6b91e1c14`。

| 链路 | 本轮实际验证 |
|---|---|
| 登录与权限 | 浏览器表单登录、Java/Redis会话、CSRF、ADMIN授权项目切换 |
| 显式记忆 | 页面创建、v1→v2修改、旧v1写入真实409、页面删除 |
| 知识发布 | 页面选择UTF-8文档并上传，轮询发布成功；完整原文及SHA256一致 |
| 新文档检索 | 页面检索唯一词命中新上传文件，返回原文证据片段 |
| 只读MCP | 真实stdio发现成功，6个工具，最新检查持久化可读 |
| 任务执行 | 页面提交→Java任务/Outbox→RabbitMQ→Agno工作流→事件投影/报告→BFF/页面显示 |
| 跨模块绑定 | SQL核对任务命令绑定刚发布的knowledge_version；报告实际包含该上传文档及引用 |
| 刷新与报告 | 刷新后成功状态及报告恢复，同一提问只显示一条；报告BLOB/SHA256一致 |
| 工具、额度及诊断 | 本次任务2条MCP终态记录；额度和ADMIN诊断可读，DLQ项目归属仍为null |
| 后端取消 | 另一临时任务经BFF取消，权威终态CANCELLED、task_completed=false |
| 会话与文档删除 | 页面删除会话后旧session查询404，任务/报告保留；页面删除文档并发布，blocked=false |
| 退出与能力展示 | MCP/额度/诊断/审批页面可渲染；浏览器退出后重放原Cookie得到401 |

11组检查名称与细分断言见 [机器证据](evidence/FINAL_INTEGRATION_20261117.json)；脚本为 [final_browser.mjs](../../../tests/acceptance/final_browser.mjs)。上表将部分检查拆列说明，计数仍以脚本11组为准。

## 数据核对

- 成功任务：`task-1effdc64-1d09-46ab-89b5-8786670a0bf4`，执行ID `execution-9319a183-d22c-4aa8-824c-42eafcb5a0a2`。
- **5次mock模型请求、22条连续持久事件**，`event_coverage=complete`；本次任务及取消任务的Outbox均SENT。
- 命令冻结的知识版本为 `index-e5e96de3-54f9-4ef1-bccc-5a612eb70f2b`，与页面上传后读取的版本相同。
- 报告实际引用 `final-integration-7db556a3.md`，SHA256为 `79a215f276b33fc89bd5afd6e569feec14bdee7327196f3a3c7c40a55dd2fab9`。
- 5笔模型额度交付均为reserve_state=RESERVED、settlement_state=DONE。Java侧5笔UNKNOWN表示mock没有可用真实Token用量，按既有规则保留预留，并非结算消息仍在排队；没有伪造账单用量或自动退款。
- 两条测试会话均已软删除，临时文档及显式记忆已删除，测试项目停用；任务、自动任务情景及审计保留在隔离项目内。

## 运行处理与验证范围

本轮最初浏览器连续重载登录页、未发出表单POST。重启原本机Next开发进程并将标准输出改到系统临时目录后，浏览器表单POST、303跳转、Cookie及身份读取恢复正常；Java的Cookie安全配置保持原样。没有据此修改认证或业务接口。

验收脚本修正了两个调用问题：项目选择器限定到侧边栏，避免与概览页选择器重名；BFF会话DELETE按现有契约发送空JSON对象。先前中止运行生成的临时文档、显式记忆及会话也已清理，最终结论采用完整通过的一轮。

前端仍运行于 `http://localhost:3000`，Java本机转发为 `http://127.0.0.1:38080`。前端开发日志在系统临时目录 `DevPilot-final-frontend.log`，截图在本机 `Temp/devpilot-final-browser-7db556a3/`，不包含令牌或Cookie；本轮传递给浏览器的临时令牌文件已从本机和VM删除，原运行凭据未更改。

本轮没有付费模型调用、真实GitHub写入或外部GitHub Webhook投递。审批页面按当前关闭的写入能力展示；审批状态机、双实例防重、UNKNOWN核对等复用同镜像[第二阶段20组夹具证据](MYBATIS_PHASE2_20261117.md)，不将页面可渲染等同于真实人工审批写入。3MiB边界和并发搜索也复用该版本已有服务证据，不重复压力/故障矩阵或前端旧契约全量测试。
