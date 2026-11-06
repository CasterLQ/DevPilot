# P3.1 执行记录

2026-11-04。状态：**P3.1 当前约定范围完成**；P3 整体未验收、真实质量 not_evaluated。

范围：[设计](superpowers/specs/2026-11-04-p31-evaluation-runner-design.md)、[计划](superpowers/plans/2026-11-04-p31.md)、[使用与评分](P31_EVALUATION_RUNNER.md)。不改 P3.0 冻结数据或协议、前端、业务 API、用户 .env 和原数据库。

## 已实现

- 冻结输入白名单投影、含干扰文档的真实检索、隔离 SQLite/索引/workspace、固定仓库 fixture 和只读 MCP；稳定来源映射。
- 原工作流与 MemoryService 序列；6 个 ContextManager 探针（含真实新进程 rebuild）；生产 role_agent Reviewer 配置复用和 prompt/schema hash。
- 逐 transport/invoke 增量记录、同步/异步辅助角色、缺 usage 处理、预算停止与安全 HTTP 拦截。
- 完整计划先写、每 case 子进程、超时树停止、失败/未运行保留、不可覆盖 artifact、hash/评分 revision 链与独立 cohort 汇总。
- 人工逐项评分模板/录入；空项 pending、确定性失败不能人工改成通过、Mock 无质量资格。

## 验证进度与边界

TDD 的 RED/GREEN 与首轮定向日志在 `artifacts/p31-*.log`。首轮 36 case Mock 冒烟保存在 `artifacts/p31-smoke-initial`：全部槽位执行，RV-04 按预设只读故障保留失败，其余 worker 完成；期间继续完善观测/评分代码，仅作为开发诊断，最终稳定代码的冒烟另存，不覆盖初稿。

早期 HTTP 安全反例首轮误用了未隔离真实外部地址，未配置 GitHub 凭据；随后已改为内存 HTTP 替身和 external.invalid，先 RED 后验证出网守卫。最终测试不重复这次隔离疏漏；不能据本阶段记录声称从未发生过测试出网。未调用 GitHub writer、没有执行真实模型基线。

## 最终验证

- 新增定向：**44 passed（13.82秒）**，`artifacts/p31-targeted-release.log`。
- 完整后端回归：**328 passed、1 skipped、1 warning（250.19秒）**，`artifacts/p31-full-release.log`。跳过既有 Windows 符号链接测试；保留上游重复 OpenAPI operation ID 警告。修复前的313 passed记录也保留，未用最后成功覆盖历史。
- `ruff check src tests scripts`、`ruff format --check src tests scripts`、`uv lock --check` 通过；118个 Python 文件符合格式、125个锁定包。没有新增依赖。
- 最终稳定批次 `artifacts/p31-smoke-release`：**36/36槽位执行**（workflow/sequence 27、context 6、reviewer 3），35个 worker succeeded，RV-04 按冻结的仓库超时注入为 failed。失败有原始事件/错误/调用记录，不从分母删除。所有 case 与 batch 的代码 hash 一致，36份原始 case/伴随证据 hash 核验通过，见 `artifacts/p31-release-validation.json`。
- 最终 Mock 批次 provider transport=0、HTTP拦截事件=0、GitHub writer调用=0；没有执行 P3.2 付费基线或新 GitHub 写入。**这不是36个语义任务通过**：人工覆盖率为0，quality_status=not_evaluated，不发布真实任务成功率/token/费用/优化结论。
- 独立审查的5项重要问题（usage、崩溃停止信号、超时证据/耗时、未结束工具分母、RV-04检索适用性）与补充边界均已通过反例修复；14项 RED→GREEN 证据及处置见 `artifacts/p31-review.md`。不以作者或 reviewer 的口头结论代替最终完整测试。
- 模板/报告 CLI 实际运行；未签注模板通过 score CLI 被拒绝（非零退出），没有自动提交虚假人工分数。评分 revision/旧签注重放、错 artifact、漏项与无引文等由定向测试验证。
- P3.0 发布 manifest 仍为 `c9e61796af0525549948b71e7c43ec3189088929c199fc11750c4c735bf4cd59`，固定数据/协议/validator/原测试保持原 hash。44个既有生产运行文件与P2.6源码 hash 一致；仅新增 evaluation 模块，不改原工作流策略、API 或前端。174个本地文档链接目标存在，未验证页内 anchor。

汇总为 `artifacts/p31-gates.json`。入口文档备份为 `artifacts/p31-backup/before-p31.zip`。Git 无 HEAD，未进行初始提交/推送。临时数据在忽略的 artifacts 目录，模型缓存只读复用，未清理用户数据。没有重跑独立 venv 或前端/浏览器验收。

## 下一阶段

P3.2：核对真实 DeepSeek Flash 配置与当日价格/费用授权，运行冻结真实基线，完成人工语义签注，保留失败回归。P3.1 的 Mock 工程结果不等于真实成功率、模型 token/费用或优化收益；P3.3–P3.4 尚未执行。

最终补充：费用可选缓存字段为 null/非映射时的解析反例先 RED（2 failed）后 GREEN；追加回归和新批次均保留，未覆盖此前326项通过的记录。最终44项定向、328项完整回归通过；在线供应商兼容与真实费用/质量仍待P3.2。
