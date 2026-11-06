# P4.3 Knowledge 后端实施计划

> 采用 superpowers:executing-plans，按任务验证，结束时一次独立审查。

2026-11-06。继续P4.3第二个资源子批次Knowledge，依据共享P4阶段计划及Memory后的执行入口。当前对话维护backend/与共同契约。

## 设计

沿用ProjectKnowledge、FastEmbed/LanceDB和项目注册配置。仅接UTF-8 MD/TXT，单文件最多65536字节，项目当前索引容量沿用200份安全文档。上传为JSON `{project_id,filename,content}`，文件名只接受单层安全名称，重复名称409。项目知识由项目成员共享，viewer读，developer读写，approver预览角色沿用原权限边界。

列表从受控文件目录计算实际元数据，文档id由项目与相对路径确定，内容哈希和现有catalog作为来源版本。无需第二套文档内容真相。索引job持久化到应用SQLite，保存文档元数据快照、actor、状态、时间、数量和安全错误码。

索引仍同步执行现有项目整体重建，同时保存可查询的job。客户端超时后可GET当前索引状态。重建项目索引与搜索、上传、删除使用同一跨进程硬文件锁，忙时409。已有锁定环境包含FastEmbed使用的filelock，复用现有安装及锁文件。

ProjectKnowledge自身加入锁和原子状态标记，使工作流/CLI路径也参与互斥。重建开始先标indexing，完成catalog后标ready，异常标failed。搜索遇到indexing/failed安全拒绝，未引入状态标记的旧索引沿用原搜索兼容路径。进程中断后锁自动释放，当前job查询识别并记录interrupted或修复已完成但尚未落库的结果。

上传只落文件，标记stale；删除后旧检索仍通过当前文件/hash验证过滤，完整重建可清理旧向量。GET列表及search返回真实索引状态，文件存在不等于已索引。索引API使用项目整体重建，单文档reindex入口也遵循此行为。

## 文件与接口

新增knowledge_control.py负责锁/状态标记，knowledge_resources.py负责授权文件管理与持久job，knowledge_api.py负责参数与路由，test_knowledge_api.py负责HTTP与故障边界。

最小修改knowledge.py、main.py、auth/policy.py、projects.py。项目知识目录互不重叠，避免跨项目文件暴露。

- GET/POST /devpilot/knowledge/documents
- DELETE /devpilot/knowledge/documents/{document_id}
- POST /devpilot/knowledge/reindex
- POST /devpilot/knowledge/documents/{document_id}/reindex
- GET /devpilot/knowledge/index
- POST /devpilot/knowledge/search

## Task 1 文档与权限

- [x] 先补失败测试，覆盖上传/列表/重启读取/删除、双项目同名、共享知识、viewer只读和approver拒绝。
- [x] 验证扩展名、UTF-8字节大小、路径穿越、Windows ADS/保留名、symlink/junction及重名拒绝。
- [x] 实现真实文件元数据、稳定分页与安全错误，文件修改前后复核授权。

## Task 2 索引、检索和持久状态

- [x] 先补真实向量索引测试及受控故障反例，验证上传未索引、成功可检索、删除后不返回旧来源。
- [x] 实现进程锁、原子index状态、同步索引job，真实job成功/失败/中断可读取。
- [x] 验证忙时互斥、同项目线程/进程冲突、不同项目独立、失败后检索拒绝，以及重启查询。
- [x] 保留既有CLI/工作流检索语义和内容哈希来源验证。

## Task 3 收尾

- [x] 运行新HTTP/故障测试和受影响的知识、检索、权限/API回归，Ruff/格式/锁文件检查。
- [x] 一次独立后端审查，重要问题补反例集中修复。
- [x] 保存实际HTTP证据、后端执行记录及独立前端对话契约，追加共享阶段和长期进度。

验证使用临时数据、真实本地embedding与受控故障替身，付费模型调用和真实外部写入为0。P3冻结质量状态为未通过。索引同步耗时与首次模型缓存准备、文件系统外部手工修改及非事务授权提交边界如实记录。

## 实际退出记录（2026-11-06）

Knowledge后端当前范围完成。原相关回归88 passed、2 skipped、1个既有warning，恢复时9个源码/测试hash一致并补4项定向复验通过，Ruff/111文件格式/锁文件检查通过。独立审查Important已补反例修复，重名上传409标记stale作为延期Minor保留。清理被拒记录已交用户后续处理。详见 [执行记录](../../P43_KNOWLEDGE_EXECUTION.md)，下一后端子批次为受信任MCP只读管理。
