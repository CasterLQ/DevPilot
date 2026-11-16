# Resource v1

`v1/resource-command.schema.json` 由引擎 `api/resource_contracts.py::ResourceCommand` 生成，约束Java持久Outbox中的资源命令。与分析MQ的 `contracts/v1/` 分开版本管理，本通道通过现有服务认证HTTP投递，Python持久inbox去重；不增加RabbitMQ权限。

外层内部请求为 `{scope: <ResourceCommand>, input: {}}`，目标 `/internal/v1/resources/job`。命令含schema_version=1.0、tenant/project/user/credential、权限与授权/配置版本、job_id、action、target_version、input和最终documents清单。Java在线授权还比较完整持久命令，因此只有schema校验通过不足以执行。input按action由服务端生成，UPLOAD含filename/content、DELETE含filename、REINDEX为空；每次目标配置版本必须为当前版本+1。

引擎状态 ACCEPTED/RUNNING/READY/FAILED，READY携带config_version/knowledge_version/document_count；Java发布后才对外SUCCEEDED。服务端版本、内部路径和凭据不能由公共调用者注入。公共接口及DTO见 [M4交接](../../docs/architecture/M4_FRONTEND_HANDOFF.md)。
