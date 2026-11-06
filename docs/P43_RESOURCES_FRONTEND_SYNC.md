# Memory 与 Knowledge 前端同步

2026-11-06，用户“推进4”按P4.2任务中心后的资源管理接续，先Memory再Knowledge两个子批次。

## Memory

前端已接既有 memories/capture、列表分页、scope/kind/q、PATCH与DELETE，编辑提交最多2000字符。展示实际保存条目、来源标识/原始陈述、Unix时间、版本和有效期，编辑/删除展示具体对象后确认。user_preference跨同用户授权项目读取，project_fact按当前项目读取，viewer只读。

捕获/编辑/删除后重读真实列表及该用户相关记忆/会话缓存，写请求无自动重试。超时与部分写入按契约提示重读核对。version作为修订号，当前前端不发送expected_version。来源标识按实际字段展示。

## Knowledge

前端增加精确BFF方法路径和service/schema，接文档列表、严格UTF-8 MD/TXT≤64KiB上传、整体重建、GET index、检索测试和确认删除。上传与索引分开触发，索引/job均取持久返回，检索展示真实content、score、evidence_id和hash。

前端使用项目整体重建入口，文档级reindex接口继续复用同一后端能力。重建请求或服务端indexing/running期间读取GET index，超时后先GET核对实际状态，操作无自动重发。跨用户同项目知识共享，切项目清理旧结果。

实际组合回归遇到并发GET documents/index争用知识锁的409，前端现按契约延迟1秒最多补读一次只读GET，持续忙仍显示刷新入口。上传/删除/重建均保持显式触发。

## 后端适配项

本批目前没有必需新增后端适配项。既有契约中的并发编辑覆盖、捕获部分成功和同步索引耗时边界已反映到前端交互。具体异常继续附脱敏最小复现补入本文件。

## 验证与接续

当前真实隔离后端+BFF已验证Memory持久CRUD、敏感输入拒绝与项目/身份/角色隔离，Knowledge上传→真实本地FastEmbed/LanceDB索引→证据检索→删除和共享只读。运行使用Mock模型配置、独立账号和临时数据，真实GitHub写入与付费模型调用为0。

最终门禁、独立审查及截图见 [资源前端执行记录](../frontend/docs/P43_RESOURCES_EXECUTION.md)。P4.3三个资源子批次当前前端核心范围由本记录和 [MCP记录](../frontend/docs/P43_MCP_EXECUTION.md) 汇总，部署和真实模型质量按各自阶段验收。
