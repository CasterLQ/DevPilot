# P1 阶段验收与执行记录

日期：2026-11-04。整体 P1：**当前约定范围验收通过**；P1.1–P1.6（任务 1–9）已交付，P2 未开始。最终主环境和独立虚拟环境均为 122 passed、1 skipped、1 warning，两套离线场景与真实 DeepSeek Flash＋GitHub 总验收通过。以下按批次保存证据；旧状态与计数保留其运行时含义，最终结论见 P1.6。

## P1.1 已交付能力

- 基于 Agno `MemoryManager` / `UserMemory` / `SqliteDb` 保存版本化偏好、项目事实和任务情景；应用层管理来源、范围、时间、更新和删除。
- 用户全局偏好可跨同用户项目使用，项目事实/任务情景仅供当前用户与项目；项目目录由受信任配置注册，模型不能指定任意工作区。
- 用户明确表达通过独立 Agno Agent 提取，验证 value 受到原文 source_quote 支持；Mock 提取器仅用于确定性回归。自动提取不代表完整语义准确性评估。
- 新会话读取持久化任务证据及当前有效偏好，保留本轮新增要求；没有历史时返回 needs_clarification。
- 只将历史证据引用用于重建，不将原始旧消息、旧标题和原始旧目标重新注入，避免删除偏好从历史回流。用户再次明确表达时可重新保存。
- 非流式执行错误与流式错误事件保存 failed 情景，不作为成功续聊来源；Agno 原生运行错误记录继续保留。
- P0 默认项目纯文本入口、URL 编码表单执行接口、JSON/SSE 及旧中文 user/session 哈希保持兼容；合法同用户 P0 完成报告可只读提供历史证据，不重建其长期偏好。
- 新增 `/devpilot/memories` GET、`/capture` POST、`/{memory_id}` PATCH/DELETE，以及项目感知的 `/devpilot/tasks` POST。业务任务 API 当前为非流式；原生执行端点保留 SSE。
- 原生 memory/session/trace 等原始数据管理端点请求返回 404，避免绕过作用域和删除策略。原生执行仅接受 message/user_id/session_id/stream 表单字段，内部运行 ID 服务端生成；不开放 multipart 上传。

## 验证证据

测试入口：`tests/test_p11.py`，并保留全部 P0 测试。测试覆盖新数据库连接、用户/项目桶、偏好冲突更新与删除、实际 Agent 输入不含已删除偏好、跨项目同名会话、旧 P0 完成记录、错误情景、原生管理端点禁止、匿名续聊、敏感字段不持久化、客户端 ID 防伪及长目标无截断。

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python scripts/demo_p1_memory.py --provider mock --isolated
# 显式真实模型验收：调用 .env 中配置的在线模型，会产生模型 API 费用
uv run --locked python scripts/demo_p1_memory.py --provider live --isolated --output artifacts/p11-live-final.json
```

独立进程演示分为两个 Python 子进程：第一进程捕获偏好并执行一次分析，第二进程仅请求续聊；验证 continuation_of 指向首个真实 run_id，读取当前偏好并输出 Markdown，再删除偏好并验证后续任务不再应用。两种模式均已实际通过；live 使用真实 DeepSeek Flash，仓库数据仍为 Mock。本次演示使用临时 SQLite/向量目录及独立用户，不修改实际用户偏好和 P0 数据。结果摘要在 `artifacts/p11-demo.json`、`artifacts/p11-live-final.json`。

最终全套回归：**37 passed、1 skipped、1 warning**（42.52 秒）；ruff 检查通过，41 个 Python 文件格式检查通过。符号链接测试仍因 Windows 权限跳过，上游 OpenAPI 重复 operation ID 警告仍存在；二者不作为已解决项。

最终自动化运行输出保存于 `artifacts/p11-final-tests.log`。本批没有提前实现 `HistoryService.load`/完整历史快照接口，和完整历史预算/过滤一起纳入 P1.2；当前只重建有界证据引用，实际调用内容的删除回归已覆盖。

## 独立审查与修复

已完成一次只读独立代码审查，未发现 Critical。Important 问题均补充失败测试后修复：JSON 引号敏感字段漏检、中文 P0 会话哈希差异、匿名原生续聊预检不一致、HTTP 运行标识可由表单伪造、续聊丢失新增约束及旧标题回流、旧 P0 历史兼容、输入与情景存储长度冲突。最终修复通过自动化回归验证，不将审查前测试结果作为最终证据。

## 执行决定与限制

- Ruling: 原仓库没有任何提交，无法从 HEAD 建立 Git worktree；保留现有文件，建立 feature/p1-memory 分支并备份源码/数据库，未自动提交所有原有未跟踪文件。代价：本批没有提交级 diff，应按文件与备份检查。
- Ruling: 为形成 P1.1 可操作闭环，提前提供最小记忆 CRUD 和非流式任务 API；P1.5 的完整 task 查询、细分事件追踪、业务 SSE 仍未实施。
- Ruling: P1.1 不从旧会话再次提取偏好；续聊仅带入历史证据引用和当前有效记忆，保证删除行为清晰。代价：旧任务的全部细节/约束压缩重建要在 P1.2 进一步实现。
- Ruling: 使用表单白名单和请求层限制封闭原生管理绕过；不将 AgentOS UI 的完整管理能力作为当前业务入口。代价：需要原生管理数据的 UI 暂不可用，后续按作用域适配开放。
- P1.1 只取最多五条最新有效偏好，相关性召回、整体 Token 预算、摘要快照属于 P1.2；并未宣称完成整个 P1。
- 身份仍是本地调用方声明，不是可信认证；两个本机调用者若冒用相同 user_id，不具备 P2 的身份防冒用保护。
- 记忆 CRUD 顺序写入已验证，尚未承诺多进程并发更新的线性一致版本号；生产并发写治理留给后续可靠性建设。
- 敏感检测覆盖明确的 key/value、JSON 字段及常见 key 格式，不是通用 DLP；工作区、文档和调用输入仍应只包含允许交给模型的材料。
- 本次不启动常驻服务、不执行外部写操作；P1.2–P1.6、P2–P4 均未标记通过。

## 备份与状态

实施前源码备份：`artifacts/p1-backup/source-before-p11.zip`；SQLite 使用在线 backup API 保存到 `artifacts/p1-backup/state-before-p11.db`。不覆盖 `.env`，备份与运行产物被 `.gitignore` 排除。

## P1.2：相关性召回、上下文预算与重建

### 本批实现

- 先按用户/项目过滤，再分别取最多 10 条用户偏好和 10 条项目事实，复用 Agno MemoryManager 的 agentic 搜索。候选以只读内存投影交给选择模型，不允许选择模型接触其他作用域；最终最多 5 条，用户偏好优先占用相关项名额。选择后重读原记录，删除/修改的记录不回填。
- `ContextManager.prepare` 为角色选择目标、保护块、适用记忆、必要安全历史和证据；过阈值先摘要历史、缩短证据摘录，再裁剪可选历史/文档/记忆。原始证据保留在运行状态中，保护块不由摘要模型改写。
- 复用 `Model.count_tokens` 估算输入；内部模型每次 invoke/ainvoke（以及可用的流式入口）重新检查最终消息、工具和输出 schema。计数副本按与 provider 相同的压缩开关选择正文，不能用短压缩文本替代实际发送的长原文计数。
- 工作流接入原生 CompressionManager，摘要模型、MemoryCapture、原生记忆搜索、Planner/Research/Developer/Reviewer 均使用预算适配器。模型输出上限独立配置，不将摘要压缩开关视为整体预算保证。
- `context_manifest` 记录来源选择/排除原因、摘要版本、分类与总估算、动作、快照 ID、实际调用检查以及 provider usage。分类估算包含各自序列化开销，不要求简单相加等于最终实际请求估算。
- 快照按 user/project 查询，保存保护块和处理后的 payload；恢复检查当前预算及所有有效偏好/项目事实的指纹。指纹包含内容与更新时间，删除后同 key 重新创建也不会使旧快照重新有效。准备前、摘要等待后和实际模型调用前均检查记忆状态。
- HistoryService.load 只提供受控情景的 outcome/来源引用，不从旧原始消息或标题重新提取偏好。新进程可重建快照并发起受预算控制的实际模型调用；这不代表中断任务的执行恢复。

### 验证方式与真实结果

新增 `tests/test_p12.py`，覆盖预算内请求、工具回合超预算、系统/schema/工具定义开销、provider transport 之前拒绝、原文/压缩选择一致性、保护信息、无关记忆与跨桶候选、外来/陈旧记忆拒绝、摘要源校验、准备期间删除、删除重建同 key、快照作用域与失效，以及完整四角色上下文清单。原有 P0/P1.1 回归保留。

最终全套自动化回归为 **49 passed、1 skipped、1 warning**（46.07 秒），ruff 与 47 个 Python 文件的格式检查通过。原始日志为 `artifacts/p12-final-tests.log`。跳过项与上游警告沿用 P1.1 的已知限制，没有把它们标记为解决。

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python scripts/demo_p12_context.py --mode mock
uv run --locked python scripts/demo_p12_context.py --mode live --output artifacts/p12-context-live-final.json
uv run --locked python scripts/demo_p1_memory.py --provider live --isolated --output artifacts/p12-workflow-live-final.json
```

Mock 与真实 DeepSeek 的上下文演示已实际通过：使用临时数据库，第一子进程选择记忆、摘要超阈值历史并保存快照，第二子进程重建后实际调用模型；随后删除记忆，断言旧快照被拒绝，并在 provider 请求前拒绝新的超预算输入。另实际调用原生 CompressionManager 压缩含来源的重复工具日志，并检查来源仍在结果中。

最终真实上下文产物 `artifacts/p12-context-live-final.json`：预算 2000，准备后估计输入为 544；保护块和来源保留，跨进程重建、恢复后的模型调用、删除失效与超预算拒绝均为 true。这是合成重复历史的单次验证，不是生产 Token 节省率、成本收益或答案质量基准。

完整研发流程首次在线回归的 write 子进程失败；旧演示脚本丢弃 stderr，无法复原具体失败原因，不能推断为已定位修复。随后为演示脚本补充仅失败时保存的脱敏诊断，并执行一次受控诊断运行，完整记忆/续聊/删除链路通过。最终版本还执行独立的完整回归，结果以最终记录为准；不将“最终通过”表述为所有历史在线尝试均成功。

### 独立审查与修复

两项 Important 已通过失败测试复现并修复：删除后重建同 key 导致旧快照错误有效；provider 未启用压缩时估算却读取 compressed_content 的预算绕过。审查提出的候选桶挤占和 manifest 信息不足也已补齐。未发现 Critical，不以审查前的回归结果替代修复后的测试。

### 本批决定与边界

- Ruling: 快照使用同一 SQLite 中增量创建的 `dp_context_snapshots` 应用表，而非并发改写 Agno 会话状态。原因是当前函数步骤和运行持久化会写回会话，单独修改 session_data 有覆盖风险。代价：多一个应用表，需要后续运维/保留策略；没有引入新数据库或替代 Runtime。
- Ruling: 历史摘要最多处理 8 个受预算控制的片段，仅压缩可选历史；目标/约束/事实/待办/证据引用由外部保护块保留，不依赖模型摘要完整复制。超长历史的可选尾部可能不进入当前输入；不承诺完整事实理解。
- Ruling: 当前环境没有 tiktoken，Agno 使用字符启发式估算并可能打印一次依赖提示。本批以现有锁定依赖验证，不将估计值宣称为精确 Token 上限或供应商账单。真实使用成本看 provider usage。
- Ruling: 记忆变化时旧快照直接失效，由调用方重新 prepare；不自动从旧摘要尝试恢复已删除/修改的信息。代价是删除无关偏好也可能让同用户/项目快照失效。
- 删除保证停止未来注入；审计运行与失效快照可能仍含历史内容，不承诺物理清除数据库文件和备份。P1.2 尚无快照保留期限/后台清理界面。
- 初始目标/约束已超过预算时明确失败；原生压缩变长或失败后仍由最终预算检查兜底，不保证每次请求都能被压缩到可执行。
- P1.3 的真实 GitHub 工具、P1.4 的动态路由与有限复核、P1.5 完整任务追踪/业务 SSE 均未开始；仓库数据仍为 Mock。

## P1.3：项目知识、MCP 稳定性与真实 GitHub 只读查询

### 已交付能力

- 保留 Agno＋AgentOS、LanceDB/FastEmbed 和官方 MCP SDK，不改变技术方向。测试集中在 `tests/test_p13.py`，没有为计划中三个测试文件名额外拆分重复设施。
- 默认项目使用 `GITHUB_REPOSITORY=owner/repo`；额外项目在受信任 `PROJECTS_FILE` 每项配置 `github_repository`。仓库在服务端绑定，模型参数只有 limit，不能指定 URL、主机或其他仓库。留空仍使用显式 Mock 快照；配置真实仓库后失败会中止，不回退 Mock。
- `RepositoryReader` 仅向固定 `api.github.com` 发 GET 请求，关闭重定向，单次 HTTP 阶段超时 10 秒，瞬态错误最多初次＋一次重试、间隔 0.2 秒。响应流最多 1 MiB；limit 为 1–20，提交信息最多 500 字符、Issue 标题 250、正文 1000，保留真实 SHA/Issue ID、规范 GitHub URL、采集时间与 github 模式。
- 真实 MCP 子进程发现六个工具：四个原文件工具和 `github_recent_commits`、`github_open_issues`。未知工具、参数错误、越界/权限拒绝、超时、限流及服务不可用返回受控结构化错误，不返回原始服务端正文和异常。403 配额耗尽/429 不立即重试。
- MCPTools 负责发现、连接和关闭；调用通过同一底层 Client 的公开 `call_tool_mcp` 保留原生结构化结果和 typed MCPError，避免 Agno entrypoint 将超时转换成普通文本。MCP 请求超时 30 秒、外层等待 35 秒；应用接收的 JSON 结果最多 512 KiB，按 UTF-8 计算，包含文件 JSON 转义与封装余量。
- 子进程环境采用必要系统变量白名单，只有显式 GitHub token 额外传入；不传模型密钥，不从工具服务加载 `.env`。GitHub token 仅用于 HTTP Authorization。常见 Bearer/sk 格式有基础脱敏，不承诺通用 DLP。
- 文件枚举采用 `os.walk`，在进入隐藏、依赖和符号链接目录前剪枝；列表最多 200 项、搜索最多 20 项，文件最多 64 KiB。保留绝对路径、父目录、外部解析路径和扩展名边界，增加 Windows drive-relative 与 NTFS ADS 拒绝。
- Knowledge 使用独立项目向量目录，禁止不同注册项目的向量目录相同或互相包含。索引先筛选 Markdown/TXT，再取最多 200 份可访问文档；不让代码/配置文件占用文档配额。重新索引移除更新前片段和已删除文件。
- 知识元数据保存 source、project_id、更新时间与内容 SHA256；`evidence_id` 使用项目/路径/hash 前 12 位。Reviewer 白名单、保护引用、上下文 manifest 和报告引用使用该 ID；`documents.source` 与 `evidence_catalog` 保留展示文件名和版本，跨项目同名文件不会共享引用 ID。
- Developer 的必需收集调用实际执行 GitHub、文件摘要、搜索及读取；报告保存 `file_evidence`。当前文件搜索关键词为固定演示值 retry，读取列表首个文件；这些结果证明文件工具已执行，不宣称按任务自动选取了最相关代码。任务驱动的路由/检索改进属于 P1.4。

### 最终工程与在线验证

```powershell
uv run --locked pytest tests/test_p13.py -q
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
# 显式在线：真实 GitHub＋已配置的 DeepSeek，会产生模型 API 费用
uv run --locked python scripts/accept_p13.py --mode live --output artifacts/p13-github-live-final.json
```

最终全套：**65 passed、1 skipped、1 warning**（57.99 秒）；ruff 检查与 50 个 Python 文件格式检查通过。日志：`artifacts/p13-final-tests.log`。仍跳过 Windows 符号链接测试，上游 OpenAPI 重复 operation ID 警告保留；没有宣称修复这两项。

定向覆盖真实 stdio 发现/搜索/读取、参数与路径错误、中文结果大小、超限响应、原生 MCP 超时、GitHub HTTP 替身的 GET/固定主机/PR 过滤/限流/重定向/超时/有限重试、实际 MCP 子进程中的 HTTP 503 传播、同名文档隔离、更新/删除和索引配额、引用 ID 进入报告。离线回归没有访问真实 GitHub，也不使用真实模型密钥。

在线验收读取公开仓库 `agno-agi/agno`，实际发现六个 MCP 工具；最终采样为 5 条提交、2 条开放 Issue，执行本地文档检索和 DeepSeek 四角色分析，产生三项带实际 GitHub URL 的调查/回归验证建议（Issue 与提交均可作为来源）；新建 SQLite 适配器读取本次会话验证持久化。完整报告保存在 `artifacts/p13-github-live-final.json`。该脚本的 `--mode mock` 仅替换模型，GitHub 仍在线，不能称为纯离线测试。

脚本使用临时工作区、知识库、向量目录和 SQLite。首轮真实业务验证成功后曾在 Windows 清理临时数据库时报文件占用；已改为父进程持有临时目录、子进程运行 SDK，待子进程退出后清理。修复后的整条命令已退出 0；在线最终文件来自独立复验，不以首轮业务成功掩盖清理失败。P1.3 产物已检查未包含实际配置的模型密钥和 GitHub token；未覆盖用户 `.env` 或写入外部 GitHub。

### 独立审查与范围

独立只读审查未发现 Critical；发现原生 MCP 超时被误标 unavailable（Important），以及中文 JSON 大小计算、索引前配额过滤和版本引用未贯通（Minor）。四项均先用失败测试复现，再修复，定向与最终回归通过。复核未发现新的 Critical/Important；Markdown 中知识依据目前展示完整引用 ID，友好文件名可从 catalog 取得。

- GitHub 工具仅分析有限样本：工作流最近最多 5 条提交、首批最多 5 条开放记录中的 Issue（过滤 PR 后可能更少），没有分页全量扫描、远端源码验证或代码复现。Issue 内容是报告描述，不自动构成已验证缺陷；不承诺完整仓库的 Top 3 排名。
- 知识库重建仍为项目专用表的独占全量重建；不承诺原子换表、重建失败回滚或并行读写一致性。升级后应重新索引以补齐版本元数据；历史报告不改写旧引用。
- 权限为服务端项目/仓库白名单及只读工具策略，仍无可信身份认证/RBAC；不提供任何 GitHub 写工具或人工审批写入。
- `RepositoryReader` 实例绑定一个受信任仓库，方法接收 limit，project_id 由 ProjectRegistry 在上层解析，未重复在每次 HTTP 调用中传项目身份。成功结果保留现有 dict 兼容，失败统一 error/message/retryable，而非另造通用工具 Runtime。
- P1.4–P1.6 仍未交付；本批不等于完整 P1、任务中断恢复或生产质量验收。长期目标文档保持不变。

## P1.4：计划驱动路由、并行取证与有限复核

### 已交付能力

- `planning.py` 定义 TaskPlan、BranchResult、EvidenceBundle、ReviewDecision；`contracts.py` 增加 TaskResult；`agents.py` 集中原生 Agno Agent 构造和角色提示。保留既有 Runtime、预算检查、工具压缩、作用域、MCP 与来源验证。
- TaskPlan 包含 route、reason、need_knowledge、need_repository、actions、dependencies、acceptance_criteria、max_evidence_rounds。服务端只接受注册动作和一致依赖，拒绝额外字段、新权限、不一致路径和超过一轮补取证的计划。模型不能自行选择 memory_only 逃避分析。
- 明确纯偏好请求经受控捕获后返回 memory_only，不启动仓库工具；混合请求先保存有效偏好，再继续分析。knowledge_only 使用 Planner → Research → Reviewer；repo_analysis 使用 Planner → 原生 Parallel（Research、Developer）→ 作用域检查与证据合并 → Reviewer。原生 Router 根据已验证计划选择路径。
- 分支返回各自 BranchResult，不写共享会话状态；执行时复制本任务输入，合并时检查 user/project/session/task 四项 scope。文档按 source＋内容 SHA256 去重，保留不同正文；工具与上下文记录确定性合并。报告 trace 是逻辑角色顺序，不冒充并行开始/结束时间。
- Reviewer 使用 accept / needs_evidence / insufficient_evidence。原生 Loop 最多两次审核，只允许一次补取证；计划可将 max_evidence_rounds 设为 0。补取证仅执行最多三条、每条最多 200 字符的本地知识查询，不重放 Planner/Developer 或扩大 GitHub 权限。第二轮仍不足则 task_completed=false。
- 未知引用、无效 schema、权限或取证失败直接终止；不能通过补检索掩盖。原生容器将异常转为失败 StepOutput 时，合并/路由边界递归检查 success，并在顶层抛出受控错误，保持 Agno ERROR 持久化。其他已经启动的只读并行分支可能完成，但失败任务不会进入 Reviewer 或输出成功报告。
- 原生 Loop 更新重复步骤名后，默认最后字典项可能仍指向旧 Reviewer；本实现显式读取本轮 Supplement 输出，确保第二轮看到新增证据和计数。`context_manifest` 保留 ReviewerRound1/ReviewerRound2，Reviewer 键保持最后一轮兼容视图。
- 最终报告保留 P0 字段，增加 outcome、task_completed、route、plan、review_rounds、supplemental_rounds、missing_evidence 等；无有效答案或无证据不能 accept。证据不足保存为 insufficient_evidence 情景，不作为成功续聊来源。needs_clarification 也返回 task_completed=false。
- Markdown 由当前召回且实际注入的 output_format 偏好渲染，不仅依靠本轮关键词；不删除原 JSON 依据。原生 SSE 的 WorkflowCompleted 可以承载业务不足，客户端必须读取 task_completed/outcome。

### 验证记录

```powershell
uv run --locked pytest tests/test_routing.py tests/test_parallel_evidence.py tests/test_review_loop.py -q
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
# 完全离线模型与仓库快照；真实本地 embedding/MCP/SQLite
uv run --locked python scripts/accept_p14.py --mode mock --output artifacts/p14-mock-final.json
# 显式真实 DeepSeek＋真实 GitHub；调用模型 API，会产生费用
uv run --locked python scripts/accept_p14.py --mode live --output artifacts/p14-live-post-review.json
```

实施前基线 **65 passed、1 skipped、1 warning**（57.96 秒），日志 `artifacts/p14-baseline-tests.log`。新增任务测试先运行出现 **14 failed、4 passed**，确认原实现缺少能力后实施；新逻辑与审查修复的定向失败记录保存在 `artifacts/p14-red-tests.log`、`artifacts/p14-review-red.log`。

最终全套 **88 passed、1 skipped、1 warning**（54.41 秒）；ruff 与 58 个 Python 文件格式检查通过，锁文件检查通过。最终日志 `artifacts/p14-final-tests.log`。Windows 符号链接测试仍因权限跳过，上游 OpenAPI 重复 operation ID 警告仍存在，不将二者宣称为已修复。

并行测试在 Research 和 Developer 进入实际 Agent 调用前设置两个异步事件，双方必须等待对方已进入才能继续；不依赖耗时阈值。跨任务并发、四项作用域拒绝、内容去重、混合请求、非法计划、补检索新增证据进入第二轮、最多两次 Reviewer、禁用补检索、schema/来源/权限失败 ERROR、原生流式不足结果及持久化一致均已覆盖。P0 的 Developer 强制收集、前置说明文字、多次 Research 累积和无重试失败仍保留；并行后容器异常改为受控 ValueError，原“Developer 必未启动”断言改为“另一独立分支最多启动一次、Reviewer 不得启动”。P1.2 manifest 测试允许新增轮次记录，仍逐项检查实际 provider budget checks。

离线演示已退出 0；真实演示也已退出 0，并在最终路由修复后再次运行。最终真实产物 `artifacts/p14-live-post-review.json` 使用 DeepSeek，读取公开 `agno-agi/agno`：

| 场景 | 实际路径 | 业务结果 | 审核/补取证 |
|---|---|---|---|
| 纯偏好保存 | memory_only | completed / true | 0 / 0 |
| 本地知识重试规范 | knowledge_only，未进入 Developer | completed / true；1 项带知识依据回答，应用已保存 Markdown 偏好 | 1 / 0 |
| 近期仓库分析 | repo_analysis，repository_mode=github | completed / true；3 项带实际 GitHub URL 的调查/回归建议 | 1 / 0 |
| 无可用知识证据 | knowledge_only | insufficient_evidence / false | 1 / 0 |

两轮审核和一次补检索由可控模型替身验证；本次真实模型直接接受或返回不足，没有真实触发补取证，不能将替身分支称为真实模型的补检索成功证据。真实演示从新 SQLite 适配器读取并逐份比较已保存报告。临时数据在 SDK 子进程退出后由父进程清理，不覆盖实际用户数据或 `.env`；P1.4 产物已检查未包含实际模型密钥/GitHub token，没有外部写操作。

### 独立审查、决定与限制

已完成一次独立只读审查，未发现 Critical；发现 1 项 Important：英文 report 包含子串 repo，导致显式文档请求误入仓库路径。先用两个“禁止 MCP”的端到端测试复现，再改为英文词边界匹配，并优先执行“仅使用文档”的明确限制；两个失败测试已转绿，之后全套与真实验收重新通过。审查另以第二轮未知引用探针确认 ERROR 持久化；未报告其他可复现问题。没有请求第二轮审查代替修复测试。

完整执行决定见 [P1.4 执行记录](P14_EXECUTION.md)。本批边界：

- 请求意图由有限规则约束，模糊目标默认沿用仓库路径；模型在规范路由内输出计划、原因与验收条件，不是任意 DAG/自主授权。显式知识限定优先，复杂自然语言歧义仍可能需要改进。
- 复核是模型判断＋代码 schema/引用/轮次约束，不是系统性语义质量评估；有来源也不证明每项结论正确。真实仓库仍仅有限近期样本，没有远端源码复现。
- 证据不足可能对应框架 COMPLETED，这是正常业务返回；执行异常对应 ERROR。不能只看 HTTP 200、SSE 完成事件或框架状态判断业务成功。
- 补取证仅限本地知识，不自动申请新工具、写入或读取任意远端资源。需要这些能力时返回不足。
- Git 仍无初始提交，沿用 feature/p1-memory 和不含密钥的源码备份，未自动提交/推送或创建 PR；无法提供提交范围 diff。依赖与长期目标保持不变。
- P1.5 任务追踪 API/业务 SSE、P1.6 整体验收与后续审批/中断恢复未开始。

## P1.5：业务 API、任务追踪与 SSE 一致性

### 实现与接口

- 业务执行继续委托原生 Workflow。`POST /devpilot/tasks` 接受 JSON 并保留原 content/status/run_id/session_id，增加 task_id、outcome、task_completed、作用域和事件。stream=true 使用实际 StreamingResponse；原生表单执行/SSE 保持兼容。
- `GET /devpilot/tasks/{task_id}` 必须提供 user_id、project_id（默认 default），先读取服务端创建的绑定，再读取对应原生会话中的同一 run。未绑定、其他用户或其他项目返回 404；缺少 user_id 为 422。任务 ID 与 run_id 同值且由服务端生成，客户端传入 run_id 等未知字段被拒绝。
- `POST /devpilot/memories` 为自然语言保存入口，原 `/capture` 保留；GET 增加 scope=user/project 过滤。PATCH/DELETE 校验归属，任务情景不通过记忆管理 API 删除；用户全局偏好按长期设计允许跨同用户项目，项目事实和任务追踪不跨项目。
- 同一 SQLite 增量增加 `dp_tasks`、`dp_trace_events` 与索引。事件包含唯一 event_id、关联 task/run/session/user/project、stage、event_type、duration_ms、status、usage、独立 estimated_tokens、source_refs 与脱敏 summary。事件按持久化序号排序，不复制模型原始输入/输出或另存完整报告。
- 工具事件覆盖记忆捕获/召回、知识检索、collector 和内部每个 MCP 子调用；GitHub、文件摘要、搜索、读取分别计数。计划选择、上下文 manifest/快照引用、记忆 ID、证据合并及审核 verdict 独立保存。
- 模型阶段记录实际 model_id/provider、耗时及原生 Agent metrics，measurement=agent_run_including_tools；它表示一次角色 Agent 调用，不是每个供应商 HTTP 请求。context_prepared 的估算与 usage 分字段保存；并行/父子耗时不能直接相加成总耗时，provider usage 也不是本地估算或费用账单。
- AgentOS 原生 deep_copy 仅复制 dataclass 字段，会遗漏应用作用域/追踪服务；子类显式保留 project_id、scope/history 服务与 TraceSink，确保原生执行端点不会丢失策略。原生错误、步骤结果与最终报告仍由原有 Agno SQLite 保存。
- 业务 SSE 从已持久化事件增量读取，不转发未过滤的原生事件消息。最终 task_completed/task_failed 事件包含 result（查询视图省略 events）；JSON、GET、SSE 共用原生结果读取和脱敏函数。status=RUNNING 时不提前发布原生已写入的成功内容；终止状态和终止事件同一事务提交，事件写失败会回滚，重复 finish 不重复终止事件。
- 输入/作用域错误在执行前拒绝；执行失败的 JSON 返回 500、status=ERROR、outcome=failed 以及可查询标识，SSE 返回明确 task_failed 终止事件。业务证据不足仍可正常结束执行，但 outcome=insufficient_evidence、task_completed=false。不能用 HTTP 200 或 task_completed 事件名代替业务判定。
- 事件、业务响应和已启用的 Agno/应用日志过滤常见 token/password/Authorization、Bearer/sk 格式及实际配置密钥；保留异常摘要与清理后的栈，不把原始 provider 异常发给调用方。过滤不是通用 DLP，也不保证第三方自设日志器或历史数据库物理清除。

已核对 [Agno 原生 tracing 文档](https://docs.agno.com/agent-os/tracing/overview) 和锁定源码：原生 tracing 是进程全局配置，采集输入/输出，后建应用不能自动重定向已有 exporter。本批复用原生运行/步骤存储和 metrics，以小范围应用事件补充项目作用域和内部 MCP 字段；不启用全局原始消息采集或开放未受应用策略约束的原生 trace 管理 API。

### 工程与真实 HTTP 验收

```powershell
uv run --locked pytest tests/test_memory_api.py tests/test_task_trace.py tests/test_api.py -q
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
uv run --locked python scripts/accept_p15.py --mode mock --output artifacts/p15-http-mock-final.json
# 显式真实 DeepSeek＋真实 GitHub，会产生模型 API 费用
uv run --locked python scripts/accept_p15.py --mode live --output artifacts/p15-http-live-final.json
```

重新运行 P1.4 基线：**88 passed、1 skipped、1 warning**（52.93 秒），记录于 `artifacts/p15-baseline-tests.log`。初始 API/追踪失败测试 **7 failed、2 passed**，记录 `artifacts/p15-red-tests.log`。

最终全套 **101 passed、1 skipped、1 warning**（74.32 秒）；ruff 与 63 个 Python 文件格式检查、锁文件检查通过。最终输出 `artifacts/p15-final-tests.log`。仍跳过 Windows 符号链接测试，仍保留上游 OpenAPI 重复 operation ID 警告。

定向验证包括记忆 scope 与项目归属、禁止删除任务情景、伪造/未绑定 task_id、跨 user/project 查询拒绝、新应用读取持久化结果、原生复制兼容、JSON/SSE/数据库一致、证据不足与错误非成功、模型异常脱敏、终止事务写失败回滚、终止事件唯一，以及运行中不提前发布成功。真实 localhost TCP 测试在 Reviewer 调用前用事件阻塞，验证客户端已收到 task_started 且可查询 RUNNING 后才放行；另一个场景关闭连接后放行，验证任务仍可完成并查询。不以总耗时或缓冲后的 HTTP 200 证明流式进度。

中途一次全套受并行负载影响，原 P1.3 的 1 秒 MCP 请求超时同时作用于子进程 initialize，导致测试在慢工具执行前失败。已将测试握手预算与工具预算分开：正常 30 秒连接，slow 工具仍通过公开 call_tool_mcp(timeout=1) 验证真实原生超时；未改变生产超时或删除失败断言。修正后定向与全套通过，不将首次失败隐藏为全程成功。

离线和真实 HTTP 演示最终均退出 0。脚本在子进程创建临时工作区/知识/SQLite、启动随机 localhost 端口的 Uvicorn，以 httpx 实际请求；子进程退出后父进程清理文件，不启动常驻服务。最终在线结果：

| 验证 | 实际证据 |
|---|---|
| 模型/仓库 | DeepSeek；repository_mode=github，公开 agno-agi/agno |
| 记忆接口与知识 JSON | POST 保存 Markdown 偏好；知识请求明确使用已保存格式，报告实际包含 Markdown 与知识引用 |
| 仓库 SSE | completed/true，3 项带真实 GitHub URL 的调查/回归建议；34 条持久化事件 |
| MCP 子调用 | github_recent_commits、github_open_issues、get_project_summary、search_project_files、read_project_file 均有独立完成事件，collector 另计 |
| 模型与上下文 | 四角色实际模型阶段和非零 provider input_tokens；上下文估算、引用、manifest 单独保存 |
| 一致性与归属 | SSE event_id 列表与 GET 相同，最终 content 相同；新 SqliteDb 适配器核对原生结果；跨用户和项目查询均 404 |

完整在线记录 `artifacts/p15-http-live-final.json`；离线记录 `artifacts/p15-http-mock-final.json`。首次在线尝试在知识回答缺少 Markdown 时按原断言停止，失败诊断保留于 `artifacts/p15-http-live.diagnostic.log`；该次不足以证明偏好已进入上下文。随后将请求明确为“按我已保存的报告格式偏好”，保留 Markdown 断言，再独立验收通过。不能将首次尝试描述成成功。错误和不足流式场景由确定性测试验证，未对真实供应商故意制造异常或宣称完成供应商故障演练。

### 独立审查、决定与边界

独立只读审查发现 **1 Important、0 Critical、0 Minor**：部分 provider 异常被 Agno 捕获并以 status=ERROR 返回，原实现只检查抛异常，错误写入 model_completed。先补实际原生错误路径测试确认失败，再检查 response.status、发 model_failed 并终止；同批“运行中提前发布内容”失败测试也已修复。定向与最终回归通过，未以第二次审查代替测试。

执行决定见 [P1.5 执行记录](P15_EXECUTION.md)。源码备份 `artifacts/p1-backup/source-before-p15.zip`，原用户数据库在线备份 `artifacts/p1-backup/state-before-p15.db`；本批演示不覆盖 `.env`、用户实际偏好或旧运行，不执行 GitHub 写操作。源码/文档和 P1.5 产物已扫描实际配置密钥，未发现泄漏。

- task_id 查询只覆盖有应用绑定的新任务；不根据猜测的历史 run_id 自动绕过绑定读旧会话。没有任务列表或任意原始会话浏览接口。
- SSE 断连后任务仅在当前进程继续；没有进程重启后恢复、自动重放执行、Last-Event-ID 恢复或取消接口。进程意外退出可能留下 RUNNING 标记，后续可靠性阶段再治理，不宣称已恢复任务。
- 身份仍是本机调用方声明，归属过滤不是可信登录或 RBAC；同 user_id 冒用防护留待后续。
- SQLite/原生运行与应用追踪不是跨模块的分布式事务；已保证应用终止标记/事件原子性，不承诺磁盘故障、进程强杀或并发恢复下的生产一致性。尚无事件保留期限/后台清理策略。
- 本批保持依赖和技术方向不变；未自动提交、推送或创建 PR，仓库仍无初始提交。P1.6 整体验收未开始，整体 P1 不标记通过。

## P1.6：整体验收与交接（最终结论）

本批完成 Task 9。统一入口 `scripts/accept_p1.py` 顺序运行跨进程记忆矩阵、上下文管理、真实 localhost HTTP/SSE 和有限反馈；每次建立独立证据目录，验证模式标签、路径、SHA256、引用和实际业务结果。失败即停止，保留该次清单和脱敏诊断，不自动回退或重跑整批。完整执行决定与失败历史见 [P1.6 执行记录](P16_EXECUTION.md)，技术问答见 [INTERVIEW_NOTES](../../INTERVIEW_NOTES.md)，下一次开发入口见 [项目交接](SESSION_HANDOFF.md)。

### 最终门禁与复现

| 门禁 | 实际结果 | 本地证据 |
|---|---|---|
| 主环境完整 pytest | 122 passed、1 skipped、1 warning，146.89 秒 | `artifacts/p16-final-tests.log` |
| 独立虚拟环境完整 pytest | 122 passed、1 skipped、1 warning，142.79 秒 | `artifacts/p16-clean-tests.log` |
| uv sync/lock、ruff、格式检查 | 125 个包解析、124 个安装包检查；ruff 与格式检查通过 | 锁文件与本批执行输出；独立安装日志 `p16-clean-sync.log` |
| 主环境离线总验收 | passed；execution_id=`cf046f0b-f40f-4aa5-bb5e-388fad4428ee` | `artifacts/p1-offline.json` |
| 独立虚拟环境离线总验收 | passed；execution_id=`ada1efc0-79b8-4172-9105-761b630d4301` | `artifacts/p1-offline-clean.json` |
| DeepSeek Flash＋GitHub 总验收 | passed；execution_id=`72842c24-17bf-42d8-ae36-3d83adc1a8ef` | `artifacts/p1-live.json` |
| 旧数据兼容 | 10 个会话、15 次运行可读取；15 张原有数据表的 25 行保留，新任务可查询 | `artifacts/p16-legacy-compat.json` |
| 最终证据核对 | 三份清单各 41 个源码/锁文件/长期基准 hash 匹配当前文件，四组件内容与证据 hash 通过 | `artifacts/p16-gates.json` |

版本：Python 3.13.9，Agno 3.1.12，MCP 2.3.0，FastEmbed 0.9.1，LanceDB 0.41.0，SQLAlchemy 2.1.6。独立环境为 `artifacts/p1-clean-venv`，解释器及包路径记录在 `p16-clean-runtime.json`；复用当前 Python 和缓存 embedding，未声称全新操作系统安装。跳过项仍为 Windows 符号链接测试，警告仍为上游 OpenAPI 重复 get_config operation ID。

```powershell
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
uv run --locked python scripts/accept_p1.py --mode offline --output artifacts/p1-offline.json
# 会调用付费模型；需要已配置在线供应商与密钥
uv run --locked python scripts/accept_p1.py --mode live --output artifacts/p1-live.json
# 独立环境安装/复现命令及环境变量恢复方式见 README
```

### 场景覆盖与证据含义

- **记忆**：独立 writer/reader 进程；A 的 Markdown/FastAPI 与 B 的 JSON 隔离；A 的另一项目 Django 实际进入 Reviewer 输入；同一客户端会话 ID 在不同项目绑定不同原生会话。检查六次实际报告、各角色引用、持久任务绑定与实际 Reviewer 快照；更新为 JSON 后生效，删除后引用/偏好/实际输入均不再使用该项，旧快照拒绝重建。同名知识文档按项目隔离，更新内容 hash 变化，删除后无命中。
- **上下文**：真实摘要和原生工具压缩、新进程重建后的真实模型调用、保护块保留、记忆删除导致快照失效、必要输入超预算时明确拒绝。token 为框架估算，与 provider usage 分开，不报告未经评估的节省率。
- **协作和工具**：知识路径跳过 Developer；仓库路径运行实际并行角色及 MCP GitHub 子调用。有限反馈用 controlled_mock 强制缺口，证明两次 Reviewer、一次补检索和不足业务判定；同一场景另经真实 stdio 发现六个工具/schema，实际搜索/读取并验证越界拒绝。
- **接口与持久化**：真实 localhost TCP 的 JSON、SSE、GET 和 SQLite 对齐，task/event/source 标识关联；引用必须非空且来自实际来源。最终真实知识 task_id=`20c3c28d-062b-40ad-aaf7-ac9927a0cc5e`，仓库 task_id=`e55faa07-81da-4f36-a9d0-8ab6402e6a28`，两者均为 completed/true。验收临时库已清理，这些 ID 用于产物关联，不能拿到常驻服务查询。
- **旧数据**：仅在备份副本执行兼容检查，原库未写入；按原生 typed API 读历史运行，对原有行做 SHA256 保留校验并实际写入/查询新 Mock 任务。这不等于任意历史版本迁移认证。

offline 的模型与仓库为 Mock；两模式的 embedding、stdio MCP、SQLite、localhost HTTP/SSE 都实际执行。live 的记忆/上下文/HTTP 模型为 DeepSeek，model_id=`deepseek-flash`，仓库为真实 `agno-agi/agno`；强制反馈仍为 controlled_mock。简单声明的捕获为严格整句规则，Markdown/JSON 格式偏好确定性应用；其他表达抽取、项目事实相关性选择及分析仍使用模型，不能将规则部分写成模型记忆能力证明。

### 修复、失败历史与剩余边界

独立审查发现的三项 Important（项目事实只验证静态桶、删除偏好可藏在上下文、HTTP 空证据可通过）均先由反例复现再修复；另补标签不一致、诊断覆盖、真实 MCP 发现测试。真实总验收共五次，前四次在 memory 组件停止，分别涉及用例索取未保存事实、格式偏好丢失、另一项目 fixture 自称越域、非法 JSON/空捕获。每次先校正用例或实现、补回归，再启动新的独立尝试；失败目录保留，细节见执行记录。不将最后一次成功解释为模型稳定成功率。

最终扫描源码、测试、脚本、文档及验收 JSON/log 未发现当前配置密钥原文；这是指定文本范围和已配置密钥的检查，不是通用 DLP。哈希用于文件关联和意外修改检测，不是签名；完整 pytest 与独立安装结果单列，不由场景清单的 passed 代替。

P1 至此关闭。P2 的人工审批、外部写入幂等、中断执行恢复、生产认证/RBAC，P3 的系统性语义质量评估，P4 的界面与 Docker 均未实现。当前本地调用方声明身份、有限近期 GitHub 样本、自然语言路由规则与检索阈值仍有边界；有合法引用也不代表结论一定正确。未提交/推送、未建 PR，长期目标文档与锁定技术方向保持不变。
