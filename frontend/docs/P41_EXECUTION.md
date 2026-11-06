# P4.1 持久会话历史执行记录

2026-11-05，P4.1当前工程范围验收完成。基于共享 P40_FRONTEND_HANDOFF 和 B2_HISTORY_API_REQUEST 验收工作台历史闭环。

- [x] 核对真实接口，补历史恢复、续聊归属、输入缺失和撤权的受控反例，完成最小修正。
- [x] 使用隔离真实后端+BFF+Chromium，完成两轮、刷新、历史、继续第三轮、重新登录、分页、搜索和隔离验收。
- [x] 单元/组件/路由、lint、build、typecheck串行验证，完成一次独立审查并同步交接。

实施决定沿用当前无HEAD目录，相关源文件快照及hash保存在 artifacts/p41-before.zip 和 p41-before-hashes.json。成本是没有可用Git提交差异，交付按该快照核对。

接口核对发现任务URL刷新尚未补入服务器session，session-only URL尚未绑定续聊输入，历史404被当作接口缺失。先补具体行为测试，再修复。复用既有身份、查询缓存、SSE与权威TaskView。

本批联调使用临时账号/项目/数据库、Mock模型及明确标记的受控持久化夹具，P3质量状态沿用未通过。

## 实现和受控验证

新增回归先得到6 failed / 7 passed，见 `artifacts/p41-unit-red.log`。修复后相关17项通过。修正包括以下行为。

- 任务URL读取到权威结果后用replaceState补服务器session，刷新读取完整历史，浏览器返回仍沿用原任务条目。
- 已通过详情校验的session-only URL可携带该session继续，历史尚在加载或读取失败时禁用提交。
- task/session不一致时隐藏错配结果并禁用提交。详情通过服务层校验项目和每条任务的session。
- 原始输入不可恢复时显示暂不可用，消息只来自当前绑定响应。
- 三个历史API已经可用，列表404按资源/授权错误处理。搜索长度对齐200字符，空页显示0/0，分页使用响应limit。
- 每次提交结束刷新当前作用域会话列表与详情缓存，复用既有SSE和最终权威GET。

扩展浏览器首次8 passed / 1 failed，见 `artifacts/p41-e2e-expanded.log`。失败时任务刷新得到404，但React Query缓存仍显示旧会话消息和标题。检查发现全局refetchOnWindowFocus=false，测试原先触发focus的假设无效，任务拒绝也未通知历史查询。新增单元反例先失败，见 `p41-revocation-red.log`。现在任务访问拒绝会立即隐藏当前内容，并触发当前主体/项目的列表与详情重新授权查询。相关13项通过，见 `p41-revocation-green.log`。

## 当前验证结果

| 命令，在frontend执行 | 结果 | 证据 |
|---|---|---|
| pnpm test | 16文件，68 passed | artifacts/p41-unit-final.log |
| pnpm exec playwright test workspace.spec.ts | 9 passed，33.6秒 | artifacts/p41-e2e-release.log，frontend/test-results/p41-results.json |
| pnpm lint | 通过 | artifacts/p41-lint-final.log |
| pnpm build | 通过 | artifacts/p41-build-final.log |
| pnpm typecheck，在build后串行 | 通过 | artifacts/p41-typecheck-final.log |

浏览器使用Chromium、独立端口的真实Next BFF和DevPilot后端。两轮、刷新、历史选择、session-only继续第三轮、重新登录读取第三轮均由正常POST任务入口及实际记忆工作流生成。真实检索场景显示Agents/Tools/Sources/Context。分页测试以测试host内43条有限合成绑定记录覆盖22个会话和22轮详情，详情中结构化原生输入实际返回null。通过BFF另验证limit=1的任务和详情响应。测试控制路由只在e2e/support/backend.py注册。

其他场景覆盖跨用户/跨项目404、退出切身份、GET断线补读且零创建POST、主动中断和项目切换、令牌撤销、项目撤权后的缓存清理。每个场景断言无浏览器pageerror，390px检查横向边界。截图已检查，见frontend/test-results/p41/下history-desktop.png、history-paging.png、analysis.png、mobile.png。

本批早期使用pnpm test:e2e --附带grep时，脚本将--视为参数分隔，实际运行全部6个既有场景并通过。后续明确使用pnpm exec playwright执行9个场景。产物目录现已切到p41，早期6场景运行曾使用旧B2默认report路径，原B2日志仍保存在artifacts，当前验收只引用p41产物。

## 验收边界与下一批

本轮目标是B2/F0工作台工程闭环，证据采用明确Mock和隔离夹具。真实模型语义质量继续由P3问题清单与冻结报告管理，当前状态为未通过。付费模型调用0，GitHub写入0。普通分析通用恢复、可撤销Web会话、单机Compose及后续治理/资源管理仍按P4后续批次验收。

查询缓存会在请求得到拒绝时清理与复核。当前客户端通过用户请求发现项目撤权，尚无服务端即时撤权推送。offset分页在新增记录期间按后端契约可能移动。

下一批为P4.2治理与任务管理，复用现有后端P2提案/审批/恢复/取消/核对，不重复实现后端状态机。

## 独立审查和一次修复

独立只读审查发现2项Important，未报告Critical或延期Minor。两个发现均复现为失败测试，再合并修复。

- 列表或详情先发现403/404时，其他区域未同步清理。新增列表先拒绝和详情先拒绝两个单元反例。列表现在通知工作台拒绝状态，清除当前详情并中止流，详情拒绝也触发列表复核。保留明确重读入口。
- task ID尚未返回时，仅session变化的浏览器导航没有废弃旧POST回调。新增延迟POST反例。URL监听现在覆盖task和session，正常补入权威session保留当前读取，导航切换则中止旧读取并由generation拒绝迟到回调。

3个反例初始均失败，见 `artifacts/p41-review-red-aligned.log`，修复后相关测试通过，见 `p41-review-green.log`。最终前端全测试71 passed，见 `p41-unit-acceptance.log`。

浏览器新增task/list/detail三种撤权入口。审查后的首轮为10 passed / 1 failed，详情撤权夹具的目标会话位于列表第二页，测试补搜索定位后继续验证。随后一轮为10 passed / 1 failed，分页加载期间暂有两条原始输入不可用提示，修正唯一元素定位并在全页加载后验证只剩真正缺输入的一条。之后一轮为10 passed / 1 failed，旧断流夹具四秒自动完成与中断按钮存在时序竞争，改为测试host内显式完成事件。各轮失败日志保留。构建也检出测试误用Playwright的exact选项，已改为Testing Library支持的精确名称正则。

最终门禁和状态将在本文件后续追加，早期9个浏览器场景与68项单元结果按其运行时范围保留。


## 最终验收

P4.1及B2/F0工作台工程范围通过。最终71项前端测试、11个浏览器场景均通过，lint/build/typecheck通过。所有独立审查Important已补失败反例并修复。最终命令与日志为下表。

| 命令，在frontend执行 | 最终结果 | 日志 |
|---|---|---|
| pnpm test | 16文件，71 passed | [unit](../../artifacts/p41-unit-acceptance.log) |
| pnpm exec playwright test workspace.spec.ts | 11 passed，38.9秒 | [E2E](../../artifacts/p41-e2e-completion.log)，[JSON](../test-results/p41-results.json) |
| pnpm lint | 通过 | [lint](../../artifacts/p41-lint-completion.log) |
| pnpm build | 通过 | [build](../../artifacts/p41-build-completion.log) |
| pnpm typecheck | build后串行通过 | [typecheck](../../artifacts/p41-typecheck-completion.log) |

截图使用最终运行的 [三轮历史](../test-results/p41/history-desktop.png)、[分页](../test-results/p41/history-paging.png)、[真实检索](../test-results/p41/analysis.png) 和 [移动端](../test-results/p41/mobile.png)。初次创建临时LanceDB及NO_COLOR/FORCE_COLOR环境提示出现在E2E日志，浏览器pageerror为0。

308项P3保护文件hash核对一致，P4.0五个实现/测试文件hash核对一致。前端本批修改5个业务文件、3个单元测试文件、2个E2E支持文件和Playwright配置，明细见 [保护与变更记录](../../artifacts/p41-preservation.json)。P3质量状态为not_passed。实际模型调用费用和GitHub写入均为0。

按计划保留现有无HEAD目录并使用文件快照核查。测试使用Mock与43条合成分页记录，原始输入null和断线夹具均明确标记。撤权在客户端请求收到拒绝后处理，即时推送撤权仍待后续设计。普通任务语义正确率、真实模型只读演示、生产Web会话和Compose部署继续由相应阶段验证。

下一入口为 [P4后续交接](../../docs/P4_NEXT_HANDOFF.md)，接续P4.2治理与任务管理。
