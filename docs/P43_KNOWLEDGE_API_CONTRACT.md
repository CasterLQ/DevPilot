# P4.3 Knowledge 后端接口与前端交接

2026-11-06。Knowledge为P4.3第二个资源子批次，后端当前范围已交付。前端由独立对话接续资源页面和浏览器验收，后端下一子批次为受信任MCP只读管理。

## 文件和权限

项目知识目录由服务端ProjectRegistry配置，各项目知识目录和向量目录分别保持隔离。请求携带当前project_id，Bearer决定主体。项目成员共享该项目知识，viewer具备knowledge.read，developer具备knowledge.read/write。仅approver角色保持必要审批预览权限。

管理范围为UTF-8的MD/TXT，单文件最多65536字节，当前项目最多200份安全可读文档。上传仅接受单层filename，路径穿越、分隔符、Windows ADS/设备名、隐藏名称及其他扩展名被拒绝。遍历排除symlink/junction及原有禁止目录。

JSON上传时浏览器应以严格UTF-8解码文件，例如TextDecoder的fatal选项，再传filename和content。服务端按接收文本的UTF-8字节长度检查上限。配置中的知识目录需预先保证属于该项目。

## 文档接口

| 接口 | 请求 | 返回及语义 |
|---|---|---|
| GET `/devpilot/knowledge/documents` | 必填project_id，可选q≤200字符，limit默认20且1–100，offset≥0 | `{documents,total,limit,offset,index_status}`，q按filename字面匹配，updated_at DESC/id DESC |
| POST `/devpilot/knowledge/documents` | JSON `{project_id,filename,content}` | 201返回Document。重名409，文件独占创建，上传后需单独触发索引 |
| DELETE `/devpilot/knowledge/documents/{document_id}` | query必填project_id | `{deleted:true,document_id,index_status}`，文件删除后旧检索来源会被当前文件校验排除 |

Document为`{id,project_id,filename,content_hash,size_bytes,updated_at,status}`。id由项目与相对路径确定，content_hash沿用现有UTF-8文本读取后的SHA256。时间为Unix秒，size_bytes为实际文件字节数。

status可为unindexed、indexed、index_failed。列表从真实文件与持久catalog计算，文件内容变更会使旧hash失配。只枚举受控目录内安全、未超限、可读取的MD/TXT，其他文件应由管理员按目录规则整理。

空列表和越界页200。上传或删除不会自动运行模型或重建整个项目索引。重复上传文件仍保留原文件，前端收到409后重新读取列表。

## 索引与持久作业

| 接口 | 请求 | 返回 |
|---|---|---|
| POST `/devpilot/knowledge/reindex` | JSON `{project_id}` | 同步重建项目整体索引，成功`{index_status:ready,job}` |
| POST `/devpilot/knowledge/documents/{document_id}/reindex` | JSON `{project_id}` | 先确认该文档可访问，再执行同一项目整体重建 |
| GET `/devpilot/knowledge/index` | query必填project_id | `{project_id,index_status,job}`，job可为null |

Job为`{job_id,project_id,actor_id,status,started_at,finished_at,document_count,error_code}`，持久记录位于应用SQLite。状态为running、succeeded、failed或interrupted，返回最新作业。内部输入文档元数据快照保存在账本，公开响应提供必要进度字段。

index_status的含义如下。

| 状态 | 含义 |
|---|---|
| untracked | 旧索引尚无新的状态标记，沿用原检索兼容路径 |
| stale | 文件操作后标记需重建，现有搜索仍逐条校验当前文件/hash |
| indexing | 重建进行中，持有项目索引锁 |
| ready | 最近一次重建完成，文档当前状态仍以文件/hash为准 |
| failed | 重建失败或中断，当前检索拒绝并要求显式重建 |

重建与搜索、上传、删除使用同一跨进程锁。忙时409并附Retry-After=1，GET index可用于查询进行中的作业。API启动在索引占锁期间可用，实际知识操作按锁状态响应。

索引为同步HTTP操作，首次本地embedding缓存准备和较大文档集可能超过BFF超时。发生超时后先GET index确认当前状态。前端重新读取持久状态，再由用户决定是否触发新的重建。

进程中断会释放硬锁。下次状态查询可把未完成作业标为interrupted，或依据同一job的ready标记修复已完成但数据库结果未提交的记录。中断后的后续构建由用户显式触发。后续CLI已经完成的新代次会被保留。

## 检索测试

POST `/devpilot/knowledge/search`接JSON `{project_id,query,limit?}`，query为1–500字符且非空白，limit默认5且1–5。

响应为`{project_id,results,index_status}`。结果包含source、content、score、project_id、content_hash、evidence_id以及现有检索来源字段。content先按配置凭据脱敏，再裁剪至2000字符，truncated说明裁剪情况。分数来自实际本地检索。

索引失败或中断后返回503，索引占锁409，合法查询无匹配返回200且results=[]。删除/修改文件后，旧向量结果通过当前文件和内容哈希复核。旧RAG实例会在索引代次变化后重开表句柄。

## 错误和前端接续

| HTTP | 含义 |
|---|---|
| 400 | 文件名、文本编码、空文本、配置凭据或无效UTF-8 JSON |
| 401 | 未登录、令牌失效或账号停用 |
| 403 / 404 | 缺少项目/资源权限或文档不存在 |
| 409 | 同名文件、项目容量达到上限或知识操作忙 |
| 413 | 文件UTF-8字节数超过64KiB |
| 422 | 必填字段、参数类型或长度不符合接口要求 |
| 503 | 索引失败或当前索引不可使用 |

前端需为上述路径增加BFF方法白名单和service/schema，再实现项目列表、严格UTF-8上传、索引状态/作业、检索测试及删除确认。文件上传成功后展示实际unindexed状态，按需由用户触发整体重建。索引中可读GET index，离页停止轮询，切身份/项目清理旧数据。

浏览器验收应覆盖上传→索引→检索→删除→重读，另一项目同名隔离、项目共享只读、viewer写入拒绝、撤权停止、索引失败与超时后状态确认。新API均沿用JSON请求。

## 证据与限制

后端88 passed、2 skipped、1个既有warning，Ruff、111文件格式与锁文件检查通过。跳过均涉及本机symlink权限，另有受控junction裁剪测试。实际HTTP和本地向量证据见 [响应样例](../artifacts/p43-knowledge-api-evidence.json)，过程见 [执行记录](../backend/docs/P43_KNOWLEDGE_EXECUTION.md)。验证中付费模型调用及真实外部写入均为0。

当前采用项目整体同步重建和最多200文档的扫描，外部手工文件修改不参与API锁。授权检查与文件/向量提交未构成跨存储事务，并发内容版本确认尚待后续设计。

2026-11-06已修复重名上传的索引状态副作用。文件独占创建成功后才标记stale，重名409保留原ready状态、文件内容和作业记录。Knowledge接口27项测试通过、1项symlink权限跳过，见后端执行记录追加。

P4.3还待MCP与资源浏览器验收，P3冻结质量状态为未通过。
