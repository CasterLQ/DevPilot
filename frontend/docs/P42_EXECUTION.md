# P4.2 前端执行记录

2026-11-06第四批已接任务中心授权列表、组合筛选、日期与URL恢复，详情复用治理操作并使用服务器会话跳转。按用户要求精简新增测试，当次范围和结果见 [第四批记录](P42_BATCH4_EXECUTION.md)，后端接口需求见 [第四批同步](../../docs/P42_FRONTEND_BATCH4_SYNC.md)。

2026-11-06第三批已接审批筛选分页、决定/撤销和申请人执行控制，治理闭环经真实隔离后端+BFF验证。当次实现、独立审查修复和门禁见 [第三批记录](P42_BATCH3_EXECUTION.md)，跨端问题统一写 [第三批同步](../../docs/P42_FRONTEND_BATCH3_SYNC.md)。下文为先前批次证据。

2026-11-06第二批已接提案入口、幂等恢复和完整固定快照。当次实现、审查和浏览器范围见 [第二批记录](P42_BATCH2_EXECUTION.md)，后端适配建议见 [共享同步](../../docs/P42_FRONTEND_BATCH2_SYNC.md)。下文保留第一批证据。

2026-11-06。本轮实施第一批契约和统一请求层，后续提案快照、审批闭环和任务中心界面按各自批次验收。

## 第一批实现

- 增加TaskSummary/TaskPage、ApprovalPage与完整ActionPreview，类型从运行时schema推导。三种状态维度保留原值，未知状态继续显示，已知安全组合控制操作入口。
- 新增审批领域服务，提案携带显式Idempotency-Key且正文只有source_task_id。决定和撤销使用guard version，动作快照版本单独保留。
- 接入任务列表组合查询和治理resume。任务详情、cancel envelope、reconcile两种返回均校验项目和对象标识，原有调用方式保持兼容。
- 审批页替换私有类型和裸JSON断言，消费统一服务。查询409提供刷新入口，决定409只重读列表和详情，用户再次点击才发送新决定。
- 请求层在发送前、网络返回和JSON解析后检查中止信号。审批作用域按身份/项目绑定，切详情中止旧写请求，授权拒绝清理当前项目查询缓存，旧对象错误与响应影响限于原作用域。
- 原任务ID入口传递TanStack Query中止信号，离页终止旧读取，并更正此前“后端未提供任务列表”的过期文案。任务列表服务已交付，列表界面按第四批实现。

## 实施决定

现有仓库无HEAD，沿用已授权的feature/p1-memory工作区。修改前的目标源文件与hash保存在artifacts/p42-frontend-batch1/before及before-hashes.json，新增文件和验证记录按本批清单核对。

原任务入口的修改前快照和hash另存lookup-before-hash.json。api-client.ts在修改前已读取，但遗漏于首轮文件快照清单，其原始内容保留在本次执行读取记录中。本批审计据已保存的部分快照、文件清单和验证记录进行。

详情及写服务签名增加预期项目，提案增加预期主体，用于响应校验。后端写入正文沿用已交付契约，角色及资源授权继续以服务端为准。该决定增加后续调用处的显式参数。

## 测试过程

- 基线16文件、71项通过，见artifacts/p42-frontend-batch1/baseline.log。
- 首次新增回归23失败、3通过，并报告缺少审批服务模块。服务层实现后3文件、55项通过，见red.log及green-1.log。
- 审批页新增反例4失败、1通过，迁移后5项通过，见page-red.log及page-green.log。
- 独立补充详情切换反例1失败、5通过，修复后6项通过，见detail-switch-red.log及detail-switch-green.log。
- 后端已交付隔离HTTP样例通过消费schema检查，共7个ActionPreview、3个TaskView、1个TaskPage和1个ApprovalPage，见backend-sample-schema.log。该检查复用已有HTTP证据。
- 原任务ID入口离页中止反例先1失败，接入查询signal后1通过，见lookup-abort-red.log及lookup-abort-green.log。

## 第一批最终门禁

| 命令，在frontend目录执行 | 结果 | artifacts/p42-frontend-batch1下日志 |
|---|---|---|
| pnpm test | 21文件、132 passed | tests-final.log |
| pnpm lint | 通过 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test workspace.spec.ts | 11 passed，36.8秒，浏览器pageerror断言通过 | workspace-e2e-final.log |

build/typecheck与浏览器测试串行运行。模型使用Mock，历史数据和仓库资料为隔离夹具，治理HTTP样例来自后端已交付证据。

## 独立审查与日志现象

独立只读审查确认1项Important。已中止请求的晚到401仍可能先派发全局session-expired事件。新增反例先1失败、1通过，将响应中止检查移到401副作用前后2项通过，全套132项通过。见review-red.log、review-green.log及tests-final.log。审查未提出其他明确问题。

浏览器复跑记录过一条Next开发服务器的“The destination stream errored while writing data”日志，保存在workspace-e2e-stream-diagnostic.log。该次11个场景及pageerror断言均通过，现有堆栈只有ignore-listed frames，具体请求与根因尚未确定。最终再跑11项通过、36.8秒，日志中该错误为0次。另有NO_COLOR/FORCE_COLOR冲突提示。本批保留原日志用于后续复现。

## 后端同步

第一批接口定向核对当前未发现新增必需适配项。后续联调问题写共享 [第一批同步文档](../../docs/P42_FRONTEND_BATCH1_SYNC.md)，由用户转交后端维护方。

本批新增页面交互通过组件级受控响应验证，完整治理浏览器流程属于后续批次。工作台浏览器回归沿用隔离真实后端、BFF、Mock模型与有限合成历史记录的验证范围。
