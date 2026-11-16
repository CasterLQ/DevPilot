# DevPilot 本机前后端完整联调教程

云服务器现已部署到 https://devpilot.lqtoday.top ，使用方式见 [服务器运维手册](CLOUD_SERVER_OPERATIONS.md)。本文仍用于本机开发，不能把本机.env/数据库直接覆盖云端数据。

更新于 2026-11-07。适用于当前代码和 Windows PowerShell。以下使用本机已有项目路径，迁移机器时替换路径即可。服务器 Docker/HTTPS 启动、身份和备份恢复见 [独立部署教程](../deploy/README.md)。

第 1～7 节体验登录、Agent 工作台、多轮历史、记忆和 MCP。第 8 节体验 Knowledge API，第 9 节切换 DeepSeek，第 10 节演示人工审批与 GitHub Issue 写入。

## 1. 当前能体验到什么

| 页面 | 当前能力 |
|---|---|
| `/workspace` | 提交任务、实时事件、执行检查器、报告、服务器历史、刷新恢复及多轮续聊 |
| `/tasks` | 本人授权任务列表、生命周期/工作流/时间筛选、分页、详情及工作台跳转 |
| `/memory` | 项目记忆捕获、搜索、scope/kind筛选、分页、编辑、删除与来源 |
| `/mcp` | 固定服务器、六工具发现、参数 Schema、主动检查、本人终态历史与筛选分页 |
| `/approvals` | 授权审批分页、固定快照、跨身份决定/撤销，申请人恢复/取消和只读核对 |
| `/knowledge` | 文档列表、MD/TXT上传、索引job、重建、检索来源及删除；第8节API仍可用 |
| Dashboard、可观测性 | 单授权快照、生命周期/近期任务/可见待办；跨任务指标、覆盖、独立耗时、UTC趋势、时间/工作流筛选及单任务持久检查器 |
| `/settings` | 已有能力说明，账号/SSO配置管理尚未实现 |

上述产品能力按各批次工程验收范围说明。P3 冻结质量验收以其独立记录为准，不能从页面或部署验证推定通过。

本机请求链路如下。

```text
浏览器 http://localhost:3000
  → Next.js 页面和同源 BFF
  → Python API http://127.0.0.1:7777
  → 工作流 / SQLite / 向量检索 / 本地 stdio MCP
```

准备两个常驻终端 A、B，再开终端 C 做 API 检查。只读 MCP 子进程由后端自行启动，治理 worker 见第 10 节。

## 2. 准备依赖

项目使用 Python 3.13、Node.js 24、uv 和 pnpm 11.25.0。首次下载依赖和 embedding 模型需要可用网络，耗时取决于缓存及网络速度。

### 终端 A，后端

```powershell
Set-Location "C:\Users\31212\Desktop\Engineering Project\DevPilot\backend"
uv --version
uv sync --locked
uv run --locked python --version
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

正常应看到 Python 3.13.x。系统 `python` 若弹出 Microsoft Store，可继续使用上面的 uv 命令。uv 若提示缺少解释器，先执行 `uv python install 3.13`，再执行 `uv sync --locked`。

### 终端 B，前端

```powershell
Set-Location "C:\Users\31212\Desktop\Engineering Project\DevPilot\frontend"
node --version
pnpm --version
pnpm install --frozen-lockfile
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
```

pnpm 版本以 `frontend/package.json` 的 packageManager 为准。若找不到 uv、Node 或 pnpm，先安装相应工具并重新打开终端，再检查版本。

## 3. 配置环境

### 3.1 后端

打开 `backend/.env`，逐项核对原配置，保留已经填写的本机凭据。

```dotenv
MODEL_PROVIDER=mock
MODEL_ID=deepseek-flash
MODEL_BASE_URL=https://api.deepseek.com
DATABASE_URL=
WORKSPACE_ROOT=./data/workspace
KNOWLEDGE_DIR=./data/knowledge
VECTOR_DIR=./data/vectors
GITHUB_REPOSITORY=
```

DATABASE_URL 留空时使用 `backend/data/devpilot.db`。相对工作区、知识目录及向量目录均基于 backend 解析。

GITHUB_REPOSITORY 留空时，仓库分析读取 `data/workspace/repo.json` 中标记的演示快照。填写 owner/repo 后会读取该仓库的实际提交和 Issue，私有仓库还需在后端配置 GITHUB_TOKEN。

模型与仓库来源分别配置。Mock 模型下仓库来源仍由 GITHUB_REPOSITORY 决定。首轮希望同时使用演示仓库快照时，将该项留空。

在终端 A 设置首轮模型模式并检查配置。

```powershell
$env:MODEL_PROVIDER = "mock"
uv run --locked python scripts/smoke_test.py
```

应看到 `Configuration valid; model provider: mock`。该环境变量只作用于终端 A 及其子进程，优先级高于 .env。切换真实模型时按第 9 节清除覆盖。

### 3.2 前端

打开 `frontend/.env.local`，设置以下三项。

```dotenv
BACKEND_INTERNAL_URL=http://127.0.0.1:7777
APP_ORIGIN=http://localhost:3000
AUTH_SECRET=在此填写生成的64位十六进制随机值
```

在终端 B 生成 AUTH_SECRET，将输出替换到环境文件中。

```powershell
node -e "console.log(require('node:crypto').randomBytes(32).toString('hex'))"
```

开发配置中删除模板的 `NODE_ENV=production` 行，由 pnpm dev 设置开发环境。AUTH_SECRET 用于加密服务端 `.data/web-sessions.db` 内的会话记录，浏览器 Cookie 只保存随机会话 ID。本批升级后旧 Cookie 需要重新登录，退出会撤销服务端 Web 会话。密钥保存在本机环境文件。

浏览器统一访问 `http://localhost:3000`，与 APP_ORIGIN 保持一致。BACKEND_INTERNAL_URL 是 Next.js 服务端访问后端的地址。

## 4. 准备索引和登录身份

以下在终端 A、启动后端之前执行。

### 4.1 首次建立知识索引

```powershell
uv run --locked python scripts/ingest_knowledge.py
```

脚本重建当前知识目录的本地向量索引，并执行检索检查。应看到 `Indexed ... documents` 和 `Verified sources`。随附资料包含 architecture、reliability、security、database、testing 文档。

首次可能下载 embedding 模型。已有有效索引可跳过，之后按第 8 节检查索引与检索。重新索引时先结束当前分析任务，避免争用知识锁。

### 4.2 读取实际数据库路径

```powershell
$demoDbOutput = uv run --locked python -c "from devpilot.config import Settings; print(Settings().db_file.resolve())"
if ($LASTEXITCODE -ne 0 -or -not $demoDbOutput) { throw "读取后端数据库配置失败" }
$demoDb = ($demoDbOutput | Out-String).Trim()
Write-Host "本轮账号与角色写入 $demoDb"
```

CLI 默认数据库固定为 backend/data/devpilot.db。设置自定义 DATABASE_URL 时，使用以下命令的显式 --db 路径，确保与 API 一致。--db 放在子命令前。

### 4.3 创建开发者并签发令牌

```powershell
uv run --locked python -m devpilot.cli --db "$demoDb" create-user demo-dev
uv run --locked python -m devpilot.cli --db "$demoDb" set-roles demo-dev default developer
uv run --locked python -m devpilot.cli --db "$demoDb" issue-token demo-dev --ttl-seconds 86400
```

最后一条显示业务访问令牌，并另行显示 credential_id。复制原始令牌用于网页登录，令牌只显示一次，有效期为 24 小时。credential_id 用于后续撤销。令牌是随机字符串，登录页的 dp_... 是占位文字。

create-user 可重复执行。set-roles 会替换该用户在项目内的角色集合，本教程使用独立的 demo-dev 身份。

### 4.4 可选创建只读成员与审批人

```powershell
uv run --locked python -m devpilot.cli --db "$demoDb" create-user demo-viewer
uv run --locked python -m devpilot.cli --db "$demoDb" set-roles demo-viewer default viewer
uv run --locked python -m devpilot.cli --db "$demoDb" issue-token demo-viewer --ttl-seconds 86400

uv run --locked python -m devpilot.cli --db "$demoDb" create-user demo-approver
uv run --locked python -m devpilot.cli --db "$demoDb" set-roles demo-approver default approver
uv run --locked python -m devpilot.cli --db "$demoDb" issue-token demo-approver --ttl-seconds 86400
```

| 角色 | 可观察的差异 |
|---|---|
| developer | 可运行分析、写记忆、管理知识、发现与检查 MCP、提出治理动作 |
| viewer | 可读授权数据并发现 MCP，任务运行及主动检查受限 |
| approver | 可读项目审批必要快照并决定，私有任务与资源查询受限 |

任务、会话、记忆与 MCP 历史具有主体作用域，viewer 登录后可以得到自己的空列表。开发者原有记录由原开发者查看。

## 5. 启动前后端

### 终端 A

```powershell
uv run --locked python -m devpilot.main
```

等待 Uvicorn 输出 127.0.0.1:7777 监听信息，此终端保持运行。

### 终端 B

```powershell
pnpm dev --hostname 127.0.0.1 --port 3000
```

等待 Next.js 输出 Ready，此终端保持运行。

### 终端 C

```powershell
Invoke-RestMethod http://127.0.0.1:7777/health
(Invoke-WebRequest -UseBasicParsing http://localhost:3000/login).StatusCode
```

健康接口正常返回，登录页返回 200。后端 API 文档位于 `http://127.0.0.1:7777/docs`。

打开 `http://localhost:3000/login`，粘贴 demo-dev 业务令牌。成功后进入 Dashboard，再点击“Agent 工作台”，或直接访问 `http://localhost:3000/workspace`。

浏览器 Network 中，业务请求走同源 /api/proxy/...。业务令牌由服务端 Cookie 携带，前端环境文件使用第 3 节配置即可。

## 6. 工作台、历史和记忆

### 6.1 保存偏好

选择 default 项目、新建会话，提交以下内容。

```text
报告使用 Markdown
```

观察显式偏好保存结果。进入记忆管理，在用户偏好中检查 output_format=Markdown。可编辑为 JSON，保存后通过新任务的结构化结果检查生效情况。

### 6.2 文档分析

回到工作台，提交以下任务。

```text
只根据项目文档，说明 retry 和 timeout 的设计建议，并列出证据来源。
```

在右侧任务检查器观察 Plan 的 knowledge_only 分支、Agents、Tools、Trace、Sources 和 Context。记录 task_id，并核对最终业务完成字段和 outcome。Mock 使用固定输出逻辑，报告会标记模式。

### 6.3 仓库分析与 MCP 调用

```text
分析当前仓库的 reliability、security 和 database 风险，结合提交、Issue 与项目文档给出建议和引用。
```

应进入 repo_analysis 分支。检查 repository_mode、工具事件及来源，实际仓库来源由第 3 节配置决定。

展开“查看结构化结果”，检查 applied_preferences、memory_refs、plan、documents、context_manifest。工作台将报告呈现为 Markdown，JSON 偏好可通过结构化结果中的偏好与交付内容核对。

### 6.4 历史恢复与多轮续聊

1. 在原会话继续提交“继续根据刚才的证据，解释 timeout 建议的适用范围”。
2. 等待结束后刷新，选择左侧历史会话，检查多轮记录。
3. 点击“新会话”，再提交分析，检查显式偏好进入新任务。
4. 打开 /tasks，输入记录的 task_id，查询业务结果和持久事件。
5. 退出，再用同一开发者令牌登录，重新打开原会话。

执行时可点击“中断连接”，再点击“恢复事件流 / 刷新状态”补读。该按钮控制浏览器连接，后端任务继续执行。Mock 较快，可能来不及点击。

## 7. 受信任 MCP 管理

打开 `http://localhost:3000/mcp`，选择 default。

1. 查看固定服务器 project-readonly 和本人最近检查。
2. 点击“发现工具”，查看六工具与参数 Schema。
3. developer 点击“检查连接”，观察状态、耗时、检查时间。
4. 刷新页面，检查本人记录仍可读取。工具目录按提示重新显式发现。
5. 在历史中查找第 6.3 节的工具调用，尝试工具与 task_id 筛选、跳回工作台。

```text
list_project_files
read_project_file
search_project_files
get_project_summary
github_recent_commits
github_open_issues
```

未配置仓库时，GitHub 工具显示“仓库未配置”。发现状态 ok 表示 stdio 初始化和工具发现成功，远端读取结果在真实任务事件中检查。

发现与连接检查保存检查记录。调用历史记录工作流已持久的工具完成或失败事件，只做发现时历史可以为空。旧事件以 legacy_tool_name 标记来源推断。

可在另一个浏览器配置文件或隐私窗口登录 demo-viewer，查看可读能力与检查权限差异。同一浏览器普通标签共享 Cookie，切换身份使用隔离窗口。

## 8. 通过 API 体验 Memory 与 Knowledge

以下使用终端 C，直接请求后端。

### 8.1 建立请求函数

执行后粘贴 demo-dev 令牌。输入采用隐藏方式，令牌在当前终端内存中使用。

```powershell
$demoBaseUrl = "http://127.0.0.1:7777"
$demoSecureToken = Read-Host "粘贴 demo-dev 业务令牌" -AsSecureString
$demoHeaders = @{
    Authorization = "Bearer " + [System.Net.NetworkCredential]::new("", $demoSecureToken).Password
}

function Invoke-DevPilot {
    param(
        [ValidateSet("GET", "POST", "PATCH", "DELETE")][string]$Method,
        [string]$Path,
        [object]$Body
    )
    $requestOptions = @{
        Method = $Method
        Uri = "$demoBaseUrl$Path"
        Headers = $demoHeaders
        TimeoutSec = 600
    }
    if ($PSBoundParameters.ContainsKey("Body")) {
        $jsonBody = ConvertTo-Json -InputObject $Body -Depth 20
        $requestOptions.ContentType = "application/json; charset=utf-8"
        $requestOptions.Body = [System.Text.Encoding]::UTF8.GetBytes($jsonBody)
    }
    Invoke-RestMethod @requestOptions
}

Invoke-DevPilot -Method GET -Path "/devpilot/me"
```

应返回 demo-dev 及 default 的 developer 角色。UTF-8 字节编码用于避免 Windows PowerShell 的中文请求编码问题。

### 8.2 捕获、查询、编辑记忆

```powershell
$capture = Invoke-DevPilot -Method POST -Path "/devpilot/memories/capture" -Body @{
    project_id = "default"
    message = "报告使用 JSON"
}
$capture | ConvertTo-Json -Depth 12

Invoke-DevPilot -Method GET -Path "/devpilot/memories?project_id=default&scope=user&q=output_format&limit=20&offset=0"

$formatMemoryId = $capture.memories[0].id
Invoke-DevPilot -Method PATCH -Path "/devpilot/memories/$formatMemoryId" -Body @{
    project_id = "default"
    value = "Markdown"
}
```

刷新 /memory 检查结果，并用新任务检查 applied_preferences。纯“报告使用 JSON/Markdown”走显式捕获路径，其他自然语言抽取可能使用配置的模型。

### 8.3 上传、索引与检索知识

```powershell
Invoke-DevPilot -Method GET -Path "/devpilot/knowledge/documents?project_id=default&limit=20&offset=0"
Invoke-DevPilot -Method GET -Path "/devpilot/knowledge/index?project_id=default"

$demoKnowledgeFilename = "local-demo-$([guid]::NewGuid().ToString('N')).md"
$demoDocument = Invoke-DevPilot -Method POST -Path "/devpilot/knowledge/documents" -Body @{
    project_id = "default"
    filename = $demoKnowledgeFilename
    content = "# 本机联调 retry timeout 规范`n重试应有次数上限，timeout 应区分连接与读取，并记录最终失败原因。"
}
$demoDocument | ConvertTo-Json -Depth 10

Invoke-DevPilot -Method POST -Path "/devpilot/knowledge/reindex" -Body @{
    project_id = "default"
}

$searchResult = Invoke-DevPilot -Method POST -Path "/devpilot/knowledge/search" -Body @{
    project_id = "default"
    query = "本机联调 retry timeout 重试次数上限"
    limit = 5
}
$searchResult | ConvertTo-Json -Depth 15
```

上传返回文档 id，支持 UTF-8 MD/TXT，单文件最多 64 KiB。上传后索引可能变 stale，重建为同步操作，等待请求结束。成功返回 index_status=ready 和持久 job，检索结果包含来源与证据 ID。

可回工作台提交“只根据项目文档，查询本机联调 retry timeout 规范”，检查 Sources 和结构化结果。

按需删除本次演示资料并刷新整体索引。

```powershell
Invoke-DevPilot -Method DELETE -Path "/devpilot/knowledge/documents/$($demoDocument.id)?project_id=default"
Invoke-DevPilot -Method POST -Path "/devpilot/knowledge/reindex" -Body @{
    project_id = "default"
}
```

## 9. 切换到已配置的 DeepSeek

终端 A 按 Ctrl+C 停止后端，编辑 backend/.env 原配置项。

```dotenv
MODEL_PROVIDER=deepseek
MODEL_ID=deepseek-flash
MODEL_BASE_URL=https://api.deepseek.com
MODEL_API_KEY=填写自己的有效密钥
```

这里沿用项目现有的 deepseek-flash 配置。若账户或网关使用其他模型 ID，按该服务支持值填写。

清除第 3 节的进程级覆盖，检查并重新启动。

```powershell
Remove-Item Env:MODEL_PROVIDER -ErrorAction SilentlyContinue
uv run --locked python scripts/smoke_test.py
uv run --locked python -m devpilot.main
```

检查输出应为 `model provider: deepseek`。前端继续使用原服务地址及登录令牌。提交新的分析任务，检查 Agents、Trace、usage 与业务结果。

一个任务可能产生多次模型调用，在线请求按服务商账户计费，运行前确认本次可用预算。模型密钥保存在后端 MODEL_API_KEY，网页登录使用第 4 节的业务令牌。遇到 insufficient_evidence 或安全失败，保留 task_id 和具体原因。

## 10. 可选体验人工审批和 GitHub 写入

本节会在你选择的 GitHub 测试仓库创建并保留一条 Issue，可能通知订阅者。准备可读测试仓库、独立开发者与审批人身份，以及该仓库的 Issues 写权限。

### 10.1 配置仓库并取得合格源报告

停止后端，在 backend/.env 修改以下原配置，再启动。

```dotenv
GITHUB_REPOSITORY=你的账号/测试仓库
GITHUB_TOKEN=该仓库的读取令牌
GITHUB_WRITE_TOKEN=该仓库的Issues写令牌
```

模型沿用此前选择。以 demo-dev 重新运行仓库分析，记下 task_id。源报告须业务完成、outcome=completed、repository_mode=github、目标仓库一致，并有受支持的 Issue 建议和引用。证据不足时补充真实资料后重新分析。

### 10.2 创建冻结提案

沿用终端 C 的函数和开发者令牌。

```powershell
$sourceTaskId = "替换为源分析task_id"
$proposalKey = [guid]::NewGuid().ToString()
$proposalHeaders = $demoHeaders.Clone()
$proposalHeaders["Idempotency-Key"] = $proposalKey
$proposalBody = [System.Text.Encoding]::UTF8.GetBytes((@{
    source_task_id = $sourceTaskId
} | ConvertTo-Json))

$demoAction = Invoke-RestMethod -Method POST -Uri "$demoBaseUrl/devpilot/actions" `
    -Headers $proposalHeaders -ContentType "application/json; charset=utf-8" -Body $proposalBody

$demoAction | Select-Object action_id, approval_id, task_id, content_hash, execution_state
$demoAction.payload | ConvertTo-Json -Depth 12
```

返回的 task_id 是新治理任务，后续执行使用它。服务端取源分析首条 Issue 建议生成固定提案，核对仓库、标题、正文、来源、风险与 hash。

创建提案的网络结果不明确时，保留原 proposalKey，以相同源任务和相同 key 重试该提案请求。新 key 表示新动作意图。

### 10.3 另一身份在页面审批

在隔离浏览器配置文件或隐私窗口登录 demo-approver，打开 `http://localhost:3000/approvals`，刷新并选择该动作。

逐项核对固定快照后批准或拒绝。拒绝可体验零外部写入路径。版本冲突 409 时刷新快照，再根据当前内容决定。

批准后在开发者终端读取状态。

```powershell
$demoAction = Invoke-DevPilot -Method GET -Path "/devpilot/actions/$($demoAction.action_id)"
$demoAction | Select-Object action_id, task_id, execution_state, content_hash
```

execution_state=ready 表示可推进执行，执行结果由治理任务与操作账本记录。

### 10.4 申请人推进并核对结果

确认 ready，且你已决定执行该快照时运行。

```powershell
if ($demoAction.execution_state -ne "ready") { throw "当前动作尚未就绪，请检查审批状态" }
$governanceTaskId = $demoAction.task_id
Invoke-DevPilot -Method POST -Path "/devpilot/tasks/$governanceTaskId/resume"
Invoke-DevPilot -Method GET -Path "/devpilot/tasks/${governanceTaskId}?project_id=default"
Invoke-DevPilot -Method GET -Path "/devpilot/actions/$($demoAction.action_id)"
```

核对 operation_state、outcome、issue_url，并打开实际 GitHub Issue。开发者可在 /tasks 查治理 task_id，审批人可刷新审批页结果。

出现 dispatching、unknown 或 reconciliation_required 时，先只读核对。

```powershell
Invoke-DevPilot -Method POST -Path "/devpilot/tasks/$governanceTaskId/reconcile" -Body @{}
```

保留原 operation、task 和动作记录，按核对结果处理。恢复受现有防重放约束，核对通过外部读取确认既有结果。

### 10.5 可选启动独立 worker

需要体验自动恢复时，在额外终端启动。worker 读取同一份 backend/.env，需使用相同数据库和项目配置。

```powershell
Set-Location "C:\Users\31212\Desktop\Engineering Project\DevPilot\backend"
uv run --locked python -m devpilot.governance.worker --interval 10
```

worker 扫描待处理治理任务，推进已批准且满足条件的动作。启动前检查该数据库中的待处理动作。单次扫描使用 --once，停止时按 Ctrl+C。

## 11. 常见故障

| 现象 | 定位与处理 |
|---|---|
| Python 打开 Microsoft Store | 使用 uv run --locked python，确认 3.13.x |
| 依赖或 embedding 下载等待 | 查看终端下载错误、网络及缓存，先让索引脚本成功 |
| 登录提示后端不可用 | 检查终端 A、/health、BACKEND_INTERNAL_URL，更改前端配置后重启 |
| 令牌无效或无项目 | 检查有效期、账号启用、项目角色及实际数据库，用正确 --db 重新签发 |
| 刚登录又返回登录页 | 检查 AUTH_SECRET 为 64 位十六进制，开发配置删除 NODE_ENV=production 后重启、重登 |
| Origin 来源无效 | 地址栏与 APP_ORIGIN 主机、端口一致，例如均为 localhost:3000 |
| 登录后是 Dashboard 说明 | 进入 /workspace 提交第 6 节任务 |
| 报告显示 Mock | 检查终端 MODEL_PROVIDER 与 .env，按第 9 节重启并提交新任务 |
| MCP 历史为空 | 用当前开发者运行仓库分析，按相同主体与项目查询 |
| MCP timeout/unavailable | 查看错误码，核对 uv 环境、stdio 子进程、工作区路径及权限 |
| 检索为空或证据不足 | 检查文档、索引状态、查询相关性，用第 8 节检索 API 定位 |
| 索引 failed/interrupted 或检索 503 | 保留 job/error_code，修复资料或环境问题后明确发起一次 reindex |
| API 中文乱码 | 使用第 8 节的 UTF-8 字节请求函数 |
| viewer 得到 403，跨用户任务 404 | 检查角色与归属，使用原申请人或有对应权限的身份 |
| 提案 409 | 检查业务完成、GitHub 模式、目标仓库与引用，查看具体冲突信息 |
| 审批为空 | 先用开发者创建提案，审批人在相同项目，刷新列表 |
| 批准后 ready | 申请人 resume 或独立 worker 推进后查询任务和账本 |

检查端口。

```powershell
Get-NetTCPConnection -State Listen -LocalPort 7777,3000 -ErrorAction SilentlyContinue |
    Select-Object LocalAddress, LocalPort, OwningProcess
```

前端改用 3001 时，将 APP_ORIGIN 改为 http://localhost:3001，运行 `pnpm dev --hostname 127.0.0.1 --port 3001`。

后端更换端口可运行 `uv run --locked uvicorn devpilot.main:create_app --factory --host 127.0.0.1 --port 7778`，并同步修改前端 BACKEND_INTERNAL_URL，再重启前端。

## 12. 停止、重启与核对

各服务终端按 Ctrl+C，已启动 worker 时一并停止。日常重启执行第 5 节，按所需模型模式设置终端 A。已有环境文件、数据库和有效索引可继续使用。

| 数据 | 默认位置 |
|---|---|
| 身份、任务、历史、记忆、治理、MCP 检查 | backend/data/devpilot.db |
| 项目知识文件 | backend/data/knowledge/ |
| 向量索引与控制文件 | backend/data/vectors/ |
| 演示工作区 | backend/data/workspace/ |
| 前端配置 | frontend/.env.local |

自定义路径以 Settings 和 ProjectRegistry 为准。Web Cookie 有效期 8 小时，业务令牌按签发时长计算，过期后重新登录或签发。

- [ ] 前后端端口、健康接口与登录正常。
- [ ] 文档与仓库任务有实际报告和来源。
- [ ] 刷新、多轮续聊、重新登录可恢复本人历史。
- [ ] 显式偏好可保存、编辑并进入新任务。
- [ ] MCP 六工具可发现，检查可恢复，仓库任务产生历史。
- [ ] Knowledge 上传、索引、检索、按需删除可完成。
- [ ] 选做真实模型时记录 task_id、provider 与业务结果。
- [ ] 选做治理时记录源 task、治理 task、action/hash、审批身份和外部结果。

问题反馈包含页面、步骤、时间、HTTP 状态、task_id 和脱敏错误摘要，令牌及密钥保留在本机。

教程依据当前源码、前后端记录和 CLI 帮助编写。单机 Compose 新环境复现安排在 P4.4。

## 本次教程核对记录

2026-11-06，核对了实际配置、CLI、业务路由、页面组件、BFF 和当前前端执行记录。

- 本机 uv 管理的解释器为 Python 3.13.9，Node 为 24.18.0，pnpm 为 11.25.0。
- 22 段 PowerShell 示例通过语法解析。
- 请求函数通过受控替身验证，覆盖中文 UTF-8 POST 和无请求体 GET。
- 独立临时 SQLite 验证了三种用户的创建、项目角色设置、令牌签发与认证，原始令牌在验证进程内处理。
- 9 个相对文档链接有效，已有 7 个 MCP 后端源码 hash 核对一致。

本次验证范围为文档、受控请求函数和本机 CLI。浏览器实际展示、付费模型响应和 GitHub 外部结果由执行本教程时逐项记录。第 3 节默认先采用 Mock，切换真实模型和写入分别按第 9、10 节操作。

## 相关记录

- [前端实施状态](../frontend/docs/IMPLEMENTATION_STATUS.md)
- [工作台执行记录](../frontend/docs/P41_EXECUTION.md)
- [治理与任务契约](P42_BACKEND_FRONTEND_CONTRACT.md)
- [Memory 契约](P43_MEMORY_API_CONTRACT.md)
- [Knowledge 契约](P43_KNOWLEDGE_API_CONTRACT.md)
- [MCP 契约](P43_MCP_API_CONTRACT.md)
- [MCP 前端执行记录](../frontend/docs/P43_MCP_EXECUTION.md)
- [后端 README](../backend/README.md)
- [前端 README](../frontend/README.md)

