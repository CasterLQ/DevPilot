# P4.3 Knowledge 后端执行记录

2026-11-06，Knowledge后端当前范围完成。用户要求暂停后的文档收尾与保护核查现已完成。前端由独立对话按 [接口契约](../../docs/P43_KNOWLEDGE_API_CONTRACT.md) 接续，P4.3后续为受信任MCP只读管理及资源浏览器验收。

## 交付与实现

- knowledge_api.py提供文档列表/上传/删除、项目及单文档索引入口、索引状态、检索测试共7个路由。上传采用JSON文本，UTF-8 MD/TXT单文件最多65536字节，项目当前最多200份安全文档。
- knowledge_resources.py复用项目配置与Policy，viewer读取项目共享知识，developer读写。列表从实际受控文件与已有catalog派生元数据，文档ID按项目/路径确定，内容哈希沿用现有来源版本。
- SQLite的dp_knowledge_jobs持久化索引输入元数据快照、主体、状态、时间、数量和安全错误码。重建同步运行现有ProjectKnowledge，超时后可通过GET index查询。
- knowledge_control.py使用现有FastEmbed依赖中的filelock，提供跨进程硬锁和原子状态标记。API、CLI及工作流经ProjectKnowledge统一参与互斥，忙时409。失败或中断后检索拒绝，支持识别未完成job及修复已完成但结果尚未提交的记录。
- knowledge.py补真实SDK写入核验、索引代次刷新和占锁时延迟表初始化。旧RAG实例能读取新向量代次，索引进行中API仍可启动。
- projects.py检查知识目录互不重叠，mcp_server.py文件枚举排除symlink/junction。上传文件名拒绝路径穿越、Windows ADS/设备名、隐藏文件和非MD/TXT。
- 检索片段先按配置凭据脱敏，再裁剪至2000字符，返回实际项目、score、内容hash及来源ID。

修改5个既有实现文件，新增3个模块和test_knowledge_api.py。基线位于artifacts/p43-knowledge-before.zip及对应hash；本仓库Git无HEAD，沿用文件快照核对。

## 验证结果

命令工作目录为backend，使用uv run --locked。

| 验证 | 实际结果 | 证据 |
|---|---|---|
| Knowledge管理、既有Core/P13/P33检索、认证/授权和API相关回归 | 88 passed，2 skipped，1 warning，69.24秒 | [最终回归](../../artifacts/p43-knowledge-final.log) |
| 恢复开发后的定向复验 | 4 passed，23 deselected，16.12秒 | [恢复核查](../../artifacts/p43-knowledge-resume-check.log) |
| Ruff/格式/锁文件 | 通过，111个Python文件，125 packages | [最新静态检查](../../artifacts/p43-knowledge-resume-static.log) |
| 实际应用HTTP和本地向量 | 上传→未索引→索引成功→检索→重建app读取job→删除→检索排除旧来源→空项目重建 | [响应样例](../../artifacts/p43-knowledge-api-evidence.json) |
| 内容保护 | 暂停时9个实现/测试hash相符，308项P3保护文件相符，文档链接核查通过 | [当前状态](../../artifacts/p43-knowledge-current-state.json) |

最终相关回归命令如下。

```powershell
uv run --locked pytest tests/test_knowledge_api.py tests/test_core.py tests/test_p13.py tests/test_p33_quality.py tests/test_authorization.py tests/test_auth.py tests/test_api.py -q
```

恢复时源码hash核对一致，补跑以下四个正常入口及恢复场景，随后执行Ruff/格式/锁文件检查。

```powershell
uv run --locked pytest tests/test_knowledge_api.py -k 'upload_reindex_real_search_restart_delete or app_and_rag_can_start or ready_marker_repairs or existing_rag_instance' -q
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv lock --check
```

测试采用临时SQLite、文件和项目、合成身份以及真实本地FastEmbed/LanceDB。两个跳过涉及本机symlink权限，另有可执行的junction裁剪回归。warning为既有Agno get_config重复OpenAPI operation ID。付费模型调用和真实外部写入均为0。

## 失败与审查修正

原始失败日志按当次结果保留。

1. 初始16 failed / 1 skipped，新增路由和行为尚未实现，见p43-knowledge-red.log。
2. 首稿15 passed / 1 failed / 1 skipped，无效Unicode在测试客户端编码时失败。改发原始JSON后发现服务端验证错误回显问题，新增UTF-8 JSON前置校验。旧orphan不能破坏新CLI已完成代次也补失败反例，安全场景3项通过，见p43-knowledge-safety-green.log。
3. 实测旧RAG实例跨drop/recreate仍持有失效表句柄，见p43-knowledge-generation-check.log。按索引job代次重开表后通过纯dense检索反例。
4. Windows设备别名通过仅文件名校验的反例修正为ntpath.isreserved，未尝试打开设备。代次与设备回归2项通过。
5. 独立审查发现1项Important，构造时占锁导致整个API启动失败。已补RED，改为忙时延迟表连接，实际search/reindex仍在锁内执行。启动互斥、ready结果提交间隙恢复、运行中撤权3项通过，见p43-knowledge-review-green.log。
6. 检索在裁剪后脱敏可能暴露跨边界凭据片段，已补RED，改为先脱敏再裁剪，最终相关回归通过。

独立审查无Critical，Important已修复。重名上传的Minor曾延期，用户追问后已补反例修复，当前结果见文末追加。

## 取舍与限制

项目整体索引采用同步重建，API/CLI通过同一文件锁避免检索与重建交叠。选择复用现有本地RAG和锁定环境，成本是长请求可能超过BFF超时，前端需查询持久job确认状态。首次embedding缓存准备依赖运行环境。

文件元数据来自受控目录，状态基于实际文件和索引catalog。当前最多200文档，列表扫描和整体重建未做大规模负载验证。外部手工文件修改不参与API锁，文件操作、授权检查和向量提交未构成跨存储事务。并发内容版本确认仍待后续设计。

曾延期的Minor为重名上传在独占创建之前标记stale。已在同日后续修复，当前重名409保持原ready状态。该条保留当时的取舍背景，最终验证见文末追加。

清理被拒记录按用户要求保留。独立审查的合成临时目录可能残留C:/Users/31212/AppData/Local/Temp/tmplg7084s2，SQLite占用曾导致退出清理失败。自动审批策略拒绝其定点清理，仅返回blocked by policy。用户已表示后续自行处理，本轮未再次清理。

## 当前接续

本轮完成Knowledge后端收尾和交接，前端按 [共同契约](../../docs/P43_KNOWLEDGE_API_CONTRACT.md) 实现页面/BFF/schema及浏览器闭环。暂停记录保留在 [历史暂停交接](P43_KNOWLEDGE_PAUSE_HANDOFF.md)，当前状态以本记录及门禁JSON为准。

下一后端子批次为受信任MCP只读管理。P4.3整体待MCP和资源浏览器验收，P3冻结质量状态为未通过。


## 重名上传状态副作用修复（2026-11-06）

用户追问保留原因后复核，失败上传改变索引状态会造成不必要的重建提示，原先按Minor延期的取舍不够妥当。本次将mark_index_stale移至文件独占创建成功之后、内容写入之前，继续使用xb防止覆盖。状态写入/文件写入异常沿用原有文件清理分支。

新增test_duplicate_upload_preserves_ready_index_and_job，先验证原实现失败，随后Knowledge接口全文件27 passed、1 skipped（42.75秒），Ruff与111文件格式检查通过。测试同时检查原文件字节、索引marker字节、最新作业、indexed列表状态及检索可用性。证据为 [RED](../../artifacts/p43-knowledge-duplicate-red.log)、[GREEN](../../artifacts/p43-knowledge-duplicate-green.log) 和 [静态检查](../../artifacts/p43-knowledge-duplicate-static.log)。原88项相关回归保留其原运行版本范围。
