# P4.2 第二批提案与固定快照执行记录

2026-11-06。按用户“开始推进1”执行当前前端任务中的提案入口与固定快照，依据 [既有第二批计划](superpowers/plans/2026-11-06-p42-frontend-governance-tasks.md)。

## 实现

工作台已完成分析报告在条件满足时提供“创建治理提案”入口。依据当前项目、分析工作流、完成状态、github仓库模式和首项问题证据判断，初次打开先查已有提案。创建正文只有source_task_id，后端按实际配置核验并生成不可变payload。

useProposal管理读取、创建、待确认、成功与拒绝状态。发送前落下提交标记，双击使用同步请求锁。成功保存action_id，响应丢失后显式重试沿用原键，刷新打开不会自动重发POST。已有action直接GET，重新登录后先查本人授权审批记录。跨页总数/记录变动时阻断并重新核对。

action-intent使用sessionStorage保存少量恢复标识，按user/project/source任务隔离。存储不可用时内存继续保留本页意图并提示恢复限制，损坏记录阻断新键分配。身份替换和退出通过现有WorkspaceStore边界清理意图。

Dialog采用shadcn风格Radix包装，支持Escape、焦点约束和关闭后返回入口。固定预览完整展示仓库、标题、正文、证据、风险、hash、期限、审批版本/动作版本、动作/审批/操作/治理任务/源任务与run标识。长正文可滚动全文，适配390px布局。状态保留后端原值，过期和未知状态明确显示，Issue链接接受http/https。

治理任务链接进入现有工作台URL读取，审批链接进入真实审批中心。任一提案读取/创建发现401/403/404时通知工作台清理和重新核对源报告/历史、刷新身份并移除审批缓存，身份/项目切换与关闭弹层中止旧请求。

## 实施决定和边界

- 复用无HEAD的feature/p1-memory工作区，目标原文件快照在artifacts/p42-frontend-batch2/before，hash分别为before-hashes.json和identity-before-hash.json。新增文件按最终清单核对。成本为缺少Git提交差异。
- 当前同一源任务已有提案时展示既有快照，过期/拒绝后再次创建的意图入口继续由后续明确交互定义。
- 审批列表查找最多读取10,000条，分页不稳定或达到上限时要求重新核对。可选源任务过滤建议写入共享同步，当前没有必需后端改动。
- 增加@radix-ui/react-dialog 1.3.1与锁文件，复用项目现有样式变量。安装时peer检查提示现有ESLint10超出部分eslint-plugin声明范围，当前lint门禁实际结果见下文。

## 先失败后实现

基线23文件、163项通过。action-intent/proposal-source/findSourceProposal缺失时回归失败，实现后16项通过。预览组件初始缺失，接入后9项组件测试通过。身份替换清理和治理链接先出现2失败、10通过，修正后12项通过。

独立审查发现2项Important，均补具体反例后修复。

1. 跨页总数缩减或重复行导致错误地判定不存在。分页反例2失败、3通过，增加total、offset、短页和重复行检查。
2. 提案请求发现全部项目角色撤销后，源报告缓存仍可显示。工作台反例1失败、12通过，授权拒绝现传播给既有历史/源任务边界并复核身份。

上述修复后相关27项通过，随后全套192项通过。React Compiler要求新回调显式包含稳定setter依赖，已按现有编译规则修正。日志在artifacts/p42-frontend-batch2。

## 联调口径

e2e/support/backend.py新增独立governance测试项目，使用固定test-org/demo配置、临时SQLite及明确标记的合成完成报告。创建提案经过真实后端ActionService、BFF及原生审批初始化，真实外部写入和付费模型调用为0。

首次4个提案浏览器场景通过，覆盖正常创建、完整正文等于服务端payload、刷新/重新登录恢复、后端提交后响应丢失的同键重试、未发送请求刷新后显式重试、390px布局和存储不可用。额外增加真实撤权及viewer重新授权读取回归。

## 当次门禁

| 命令，在frontend目录执行 | 当前结果 | artifacts/p42-frontend-batch2下证据 |
|---|---|---|
| pnpm test | 27文件、193 passed | tests-final.log |
| pnpm lint | 通过，0错误/0警告 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test | 20 passed，1.1分钟，pageerror断言通过 | e2e-final.log |
| pnpm install --frozen-lockfile --ignore-scripts | 通过 | lock-check.log |

首次全套19通过、1失败，失败断言要求撤权后整个Inspector节点消失。页面快照证实源报告/提案入口已清理，Inspector保留空面板、任务ID为“尚未提交”。测试改为验证无原任务私有内容，并在撤权前完成首轮核对、明确等待提案查询404，之后全套20项通过。

收尾补充一项过期标签反例，快照刷新后期限已过且旧组件时钟未更新时应显示过期，先1失败、9通过，修正计时更新后全套193项和20个浏览器场景通过。对应日志为expiry-red.log与tests-final.log。初次lint的一项ref清理提示与后续React Compiler依赖错误均已修正，最终日志分别留存。

本批运行沿用Playwright既有test-results/p41目录，截图和证据另归档到artifacts/p42-frontend-batch2。已查看1440px与390px截图并验证弹层位于视口内、页面无横向溢出、正文等于后端完整payload，见 [桌面截图](../../artifacts/p42-frontend-batch2/screenshots/proposal-desktop.png) 和 [移动截图](../../artifacts/p42-frontend-batch2/screenshots/proposal-mobile.png)。浏览器日志保留NO_COLOR/FORCE_COLOR提示及临时LanceDB初建提示，最终日志含1条既有Next开发服务器destination stream写入信息，具体请求与根因尚未确定。20个场景与浏览器pageerror断言通过。

## 后端同步与接续

目前无新增必需适配项。可选“申请人按source_task_id查询本人提案”的请求、权限和验收期望见 [第二批同步](../../docs/P42_FRONTEND_BATCH2_SYNC.md)。下一批为审批中心筛选分页、决定/撤销和申请人执行控制及结果闭环。
