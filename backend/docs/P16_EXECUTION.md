# P1.6 执行记录 — 计划 Task 9

依据：实施计划 Task 9 与 P1 设计验收策略。只做整体门禁、证据清单、复现与交接，不启动 P2。

- 状态：P1.6 完成，P1 当前约定范围整体验收通过（2026-11-04）。最终依据见文末及 [验收记录](P1_ACCEPTANCE.md)。
- Pre-flight：复用 P1.2 跨进程上下文演示和 P1.5 真实 HTTP/SSE 演示，增加多用户/项目记忆与知识更新删除场景、显式标注替身的有限复核，以及带文件 hash 的统一清单。
- Ruling：仓库仍无初始提交，沿用 feature/p1-memory 与源码/SQLite 备份，不自动提交全库；代价是缺少提交级 diff。备份位于 `artifacts/p1-backup/source-before-p16.zip`、`state-before-p16.db`。
- Ruling：live 显式 opt-in 后要求真实供应商与真实 GitHub，记忆/上下文使用真实模型；有限复核的强制缺口仍采用受控替身并在 live 清单单独标记，不能冒充真实模型自主补检索。代价是该分支只证明程序和原生 Loop 边界，不证明真实模型会自主作出相同决定。
- Ruling：每次验收创建唯一证据目录，失败即停止并保留失败清单/脱敏诊断，不自动重试整批挑选成功；hash 仅用于证据关联与意外修改检测，不是签名或防恶意伪造证明。
- Ruling：新虚拟环境保留在忽略的 artifacts 目录，复用当前 Python 与已缓存 embedding 模型，不覆盖现有 .venv；代价是验证独立 Python 依赖环境，不代表全新操作系统或清空模型缓存后的下载验证。
- 基线：101 passed、1 skipped、1 warning（72.78 秒）；原始验收器五项失败测试先行，最初离线来源验证发现 Mock 仓库原始 fixture 未随产物保留，已补入显式 fixture，未放松引用检查。
- 独立只读审查：0 Critical、3 Important、0 Minor。发现 reader 项目事实隔离仅靠 writer 静态桶、删除后的 JSON 偏好可漏检、空引用可通过；另补模式标签一致性反例。五个反例 RED 后，增加 reader 重读、secondary 实际 workflow、六次 Reviewer 快照与持久任务绑定核对，删除后检查 applied_preferences/实际输入及全部角色引用，HTTP 逐项要求非空证据。
- 失败诊断保留反例 RED → GREEN：父级 runner 改用独立日志名，避免覆盖子阶段 diagnostic；失败后只执行一个组件，failed manifest 保留。额外 MCP 场景显式保存实际发现的六个工具 schema、搜索/读取结果与越界错误，不以“工具曾被调用”替代发现清单。
- 独立环境：自动选择解释器时 uv 的下载目录链接失败；显式用当前 Python 3.13.9 新建 `artifacts/p1-clean-venv`，安装 124 个锁定包成功。`p16-clean-runtime.json` 记录独立 executable、prefix、Agno/FastEmbed 路径，排除误用旧 site-packages。
- 中间门禁记录：修复前开发环境/独立环境均有 106 passed 记录；后续修复与增加测试后的最终计数只取 `p16-final-tests.log`、`p16-clean-tests.log`，不混用较早结果。
- 真实尝试 1：`561c12de-0468-49d2-b82e-ace78feecf2c` 在 B 用户 Reviewer 输出 accept＋缺口时按协议失败。用例误要求仅保存过格式偏好的 B 回答已存框架事实，已校正该请求；Reviewer 提示明确 accept 的缺口/查询必须为空。新增矛盾接受回归仍要求 ERROR，不引入自动修复或重试。
- 真实尝试 2：`c837b723-569a-4002-834d-e9b4d6e67ab4` 在 B 的 JSON 偏好未进入 applied_preferences 时停止。临时数据已清理，不能从该次记录完整还原抽取/召回细节；一次独立探针显示抽取/存储/召回可成功，记录为 diagnostic_only，不能算验收通过。
- Ruling：输出格式是本报告工作流中明确、适用的用户指令，已支持的 Markdown/JSON 不再允许语义选择模型任意丢弃；从当前作用域有效记录优先注入，仍受最多五条、版本重读与删除过滤约束，其他偏好/项目事实继续 agentic 选择。代价是格式策略限定当前已支持的两种值，不宣称任意格式推理。受控选择器返回空列表的失败测试 RED → GREEN，并验证更新/删除及用户负对照；P1.1/P1.2 合计 35 项回归通过。
- 增加失败诊断保留：writer 成功后另存合成记录，子进程失败时保留脱敏 scope/run 状态，再由父进程清理临时数据库。第三次真实验收属于上述代码修复后的独立尝试，不是同代码无限重复挑选成功。
- 真实尝试 3：`3236c9c4-46a2-4543-8bc7-76f6e01b9286` 的实际状态证明六次运行中的格式更新/删除与 B JSON 已生效，但 secondary 文档自称“属于另一个项目”，Reviewer 因此返回 insufficient_evidence，整批被正确拒绝。将该项目文档改为自包含的 Django 规范；删除后请求明确使用当前有效偏好/默认结构化输出，避免要求已删除格式。保留全部成功条件，不把不足改成成功。
- 同次诊断发现对整段 JSON 字符串脱敏会将 `time_to_first_token` 数值替换成未加引号文本，破坏辅助 writer JSON；改为解析对象后脱敏并重新序列化。正式主证据未使用此错误路径，scope/run state JSON 可读，已据此定位上述 fixture 问题。

- 真实尝试 4：`0665294b-a639-46c4-8b0e-63e88caac671` 在首个 Research 返回未闭合 JSON 时按 schema 失败；保留的状态还显示 B 的初始捕获为空。没有放松结构校验或重新解释为成功。角色提示增加简洁输出约束，Research summary schema 上限 500 字符；输出仍必须合法闭合、引用有效。
- Ruling：对已支持的无歧义格式/框架声明增加严格整句规则捕获，非规则表达继续模型抽取及原文引用验证；不把规则捕获说成模型能力。三个正例在模型返回空列表时仍保存且不调用模型，四个否定/条件/历史负例不会触发规则。新增规则与上下文/复核定向回归 60 passed。
- 真实尝试 5：`72842c24-17bf-42d8-ae36-3d83adc1a8ef` 四组件全部通过；模型为 DeepSeek / deepseek-flash，HTTP 仓库为 GitHub，强制反馈仍 controlled_mock。前四个失败目录与诊断保留；每次新尝试均有用例或代码修正，不由 runner 自动重试整批。
- 兼容诊断：将备份数据库复制到临时目录，原生 typed API 可读取 10 个 Workflow 会话、15 次运行；创建应用并执行新的纯偏好 Mock 任务后，15 张原有数据表的 25 行 SHA256 均保留，新任务查询与返回内容一致。原库未写入；仅证明该备份快照兼容，不宣称任意历史版本迁移。首次诊断采用当前路由未识别的“记住：”前缀，落入默认仓库路径且空工作区失败；修正诊断为已支持的完整偏好声明后通过，未扩大产品自然语言路由范围。
- 审查覆盖：独立审查覆盖验收器的三项 Important 修复；后续真实联调触发的记忆规则、格式策略和输出约束由作者检查并补回归，没有声称这些后续修改都经过第二位独立审查。

- 最终门禁：主环境 122 passed、1 skipped、1 warning（146.89 秒）；独立虚拟环境相同数量（142.79 秒）。uv sync/锁文件、ruff 与格式检查通过。主环境 offline、独立环境 offline、live 三份清单全部 passed；各自 41 个源码/锁文件/长期目标 hash 与最终文件匹配，四组件证据重新验证通过。完整索引：`artifacts/p16-gates.json`。
- 交接：README、P1_ACCEPTANCE、Task 9、INTERVIEW_NOTES 和 SESSION_HANDOFF 已同步；保留源代码/数据库备份与失败证据。P2 未开始；没有自动提交、推送或启动常驻服务。
