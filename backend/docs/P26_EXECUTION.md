# P2.6 执行记录

2026-11-04，**P2.6 当前范围及 P2 整体验收通过**。按 P2 设计 Task 10–11 完成离线故障矩阵、真实场景 C、独立环境及第二阶段验收。用户已允许新建验收仓库，并对完整预览中的一条真实动作作出针对性人工批准。

计划：`backend/docs/superpowers/plans/2026-11-04-p26.md`。

## 进度账本

- Pre-flight: Task 1 产出进程/fixture/清单，由 Task 2 live 复用；通过 mode 严格分离凭据和端点，live 永远固定 api.github.com。
- Pre-flight: Task 3 消费两模式清单，只在 offline+live+独立环境均通过时关闭 P2。
- Ruling: Git unborn，当前有未提交全量工程；在当前工作区增加验收脚本，以备份作源基线，绝不创建隐式初始提交。
- Ruling: 原 spec 的项目技术和验收范围已明确，本轮只实现既定门禁；缺少仓库/写令牌已向用户提出，用户答复填写完成并允许新建仓库。

- Task 1: 新入口 `accept_p2.py` 的三项缺失能力测试已先失败，后通过；13 场景实现已跑通，最终脚本修复后的双环境矩阵正在复验。
- Task 2: 用户随后明确允许复用已填 `GITHUB_TOKEN`，因此只在 isolated acceptance 用 `--allow-shared-token`。没有给生产只读分析 MCP 增加写工具或将 PAT 发给模型。
- Task 2: 创建私有 `CasterLQ/devpilot-p2-acceptance`；创建 POST 返回 502 后仅 GET 即确认成功，没有第二次创建请求。用户在完整标题/正文/hash 预览后批准 action `ba36376b-a7f4-4849-a1a0-f73d1bd2ec97`。
- Task 2: 审批 API＋真实 writer stdio MCP＋GitHub POST/GET 创建 Issue #1；不同 API PID 重复同键和 resume，远端同标记唯一、新增总量 1。最终脚本对同一已完成动作续跑再次通过，没有新增 Issue。
- Ruling: 本次 live 是实际外部写入治理验收，源报告明确为 controlled_governance_fixture（无缺陷发现声明、无模型调用）。不将 P1 历史真实模型证据冒充本轮模型调用。
- Task 3: 独立虚拟环境 `artifacts/p26-clean-venv` 由同一 uv.lock 安装 124 个包，宿主 Python 3.13.9；复用机器和 embedding 缓存，不能称为全新 OS/生产部署。

## 审查发现与修复

应用 `requesting-code-review` 进行新上下文只读审查；审查者不执行外部写入、不读取密钥。发现三项 Important：

1. live 预检失败会覆盖顶层准备引用，后续无法正常续跑。以版本化证据目录＋独立 `.prepared.json` 保存不可变绑定，失败仍标 failed；同一 action/hash 可再次恢复。
2. 旧清单 parsing、版本/hash 采集在异常捕获之前，初始化异常可能保留旧 passed。现在先写最小 running 清单，随后全部采集进入捕获范围，失败有明确 phase/error_type。
3. 父进程异常退出可能留下本轮 API/worker。统一 OwnedProcess；Windows 监听父进程 HANDLE 生命周期并只终止自己与后代，POSIX 使用独立进程组/存活管道。live setup 和 deadline worker 也纳入统一 helper。

三项反例先失败，记录 `artifacts/p26-review-red.log`，随后修复通过。修复过程中又复现 Python 缓冲 stdin 在退出时锁错误，以及阻塞 stdin 与 NumPy 原生导入的组合超时；前者记录 `p26-owner-shutdown-red.log`，后者记录 `p26-native-import-red.log`。最终 Windows 方案不再读取标准输入，父级强杀/短进程正常退出/原生导入三类回归通过。较早的 `.final`/`.final2` 故障矩阵清单保留失败状态，不用最后成功覆盖这些历史 bundle。

最终 Windows 实现通过 OpenProcess/WaitForSingleObject 持有父进程句柄，准确检测父进程退出后终止本轮进程树；不依赖 stdin。POSIX 分支仍使用独立进程组和存活管道，其跨平台运行未在本次实测。`p26-review-final-green.log` 的较早失败记录保留；最终 9 项定向结果纳入最终完整 suite。

审查者的范围是静态代码和已保存的证据，不是对远端、POSIX 或所有清理路径的独立执行确认。最终修复门禁由主执行者通过实际测试核对；不扩大“独立审查已通过”的含义。

## 数据与工程边界

备份为 `artifacts/p26-backup/source-before-p26.zip`（119 项，不含 `.env`）与 `state-before-p26.db`。本轮生产 `backend/src` 与备份逐字节比较一致；只增加验收脚本、测试和文档。副本迁移两次后原有 28 表/40 行不变，10 会话/15 运行可读；历史原库中无 task 行，不能据此宣称真实旧 task 全量迁移。密钥扫描对新证据/源码文本与库文件均未发现当前配置敏感值。

## 最终门禁与阶段退出

- Task 1: complete。双环境最终各 13 场景、7 次总 POST；逐 operation≤1，六类禁止写入为 0。最终清单为 `artifacts/p26-offline-final3.json`、`p26-clean-offline-final3.json`，源码 hash 与当前脚本逐项一致。
- Task 2: complete。`artifacts/p26-live.json` passed：真实 Issue #1，匹配 operation 标记数量 1，新增量 1；审批前四个负例零新增。用户批准绑定见 `p26-human-approval.json`，共享 PAT 复用是用户明确授权的本次验收取舍。
- Task 3: complete。最终主/独立环境均 **273 passed、1 skipped、1 warning**；用时 290.24/290.30 秒。双环境 P1 四组件 offline、28 表副本兼容、ruff/format/lock 均通过；两个 venv 的 124 个包版本一致。
- 审查后的关键失败反例与 Windows 原生导入反例均加入最终 9 项 `test_p2_acceptance.py`，完整 suite 包含这些用例。最终新上下文静态 review 的反馈及各项裁定写入 `artifacts/p26-review-summary.md`；运行时门禁不由审查者的口头结论替代。
- `backend/docs/P2_ACCEPTANCE.md`、README、后端说明、INTERVIEW_NOTES、SESSION_HANDOFF、P2 设计和长期目标按本次状态同步。长期目标仅文末追加；旧章节保留历史状态。
- 没有修改 `.env`、用户数据库原件、现有后端业务代码或前端。无提交/推送，无本轮验收服务或 worker 留驻；Git 仍为原 unborn 分支，保留工作区交付，不引入无关 Git 初始提交。

最终结论和全部证据入口见 [P2 整体验收](P2_ACCEPTANCE.md) 与 `artifacts/p26-gates.json`。下一阶段为 P3 质量评估规划，尚未自动启动。
