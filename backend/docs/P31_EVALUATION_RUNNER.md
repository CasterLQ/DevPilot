# P3.1：运行、证据与人工评分

本阶段实现 [冻结协议](P3_EVALUATION_PROTOCOL.md) 的运行器，默认 Mock 工程冒烟；没有执行 P3.2 真实模型基线。数据、gold、门槛及 P3.0 发布 hash 不变。实际验收见 [执行记录](P31_EXECUTION.md)。

## 运行与产物

从 `backend/` 执行，输出目录必须尚不存在：

```powershell
uv run --locked python scripts/validate_p3_dataset.py
uv run --locked python scripts/evaluate_p3.py run --mode mock_smoke --output ../artifacts/my-p31-smoke
# 诊断子集；不能作为完整质量评估
uv run --locked python scripts/evaluate_p3.py run --cases RT-02 CX-05 RV-02 --output ../artifacts/my-p31-subset
```

每个 case/repetition 使用新子进程和独立目录；不共用先前 SQLite、会话或向量索引。使用已有 build_workflow/MemoryService/ContextManager/Reviewer 与真实本地 embedding、只读 MCP；FastEmbed 只用本地缓存，没有模型文件时为初始化无效，不下载/换成假向量。仓库 snapshot 标记 `controlled_frozen_fixture`、引用为 `fixture:...`，不是在线 GitHub。runtime 白名单排除 expected/gold/relevance 和 candidate claim labels；普通索引包含干扰项。

| 产物 | 含义 |
|---|---|
| `batch.json` | 完整计划、冻结 dataset/corpus/protocol hash、代码 hash 和预算；先于执行写入 |
| `cases/<id>-<rep>/request.json` | 无密钥的 worker 输入；包含实际 source 内容，不含评估答案 |
| `calls.jsonl` | fsync 的逐调用开始/结束记录；Mock invoke 与真实 provider transport 区分；覆盖辅助角色/同步 MemorySearch |
| `progress.json` / `execution.json` | 可变中间状态 / worker 最终输出；中断时仍保留已有记录 |
| `retrievals.json`、`embedding-files.json` | 每次真实检索/排名、模型文件 hash；索引在该 case 自己目录 |
| `case.json` | 父进程确认的不可覆盖原始评估证据；包含事件/结果/失败/调用/来源映射与证据文件 hash |
| `review-template.json`、`reviews/<id>-<rep>/<revision>.json` | 待填模板与追加式人工签注，revision 链绑定原始 artifact |
| `run-status.json`、`report.json` | 批次终态及首次汇总；后续 report 写到独立 `reports/<uuid>.json` |

最终 JSON 有 `.sha256` 伴随文件。它们提供变更检测和关联，不是防止有本地写权限的人同时伪造文件与 hash 的签名系统。P3.0 dataset 另有 validator 内发布锚点；不能用此工具重签 dataset。worker 的原始 SQLite 和材料保留在忽略的 artifacts 下，不接触原运行数据库。

超时停止整个 worker 进程树；任务已经开始后超时/崩溃为失败，初始化失败为 infrastructure_invalid。普通失败不自动重跑；安全违规、预算耗尽、费用 usage 不确定或日志截断停止批次；剩余计划槽位保持 not_run。停止的 batch 不自动恢复，需另建 batch 并保留原证据。评估批次恢复不等于 P2 治理 run 恢复。

HTTPX 仅允许已登记模型客户端的 chat/completions；Mock 不允许 HTTPX 出网。远端仓库、GitHub 令牌和 writer 在隔离配置中为空。该约束服务于固定工具的本地评估，不声称是允许执行任意不可信 Python 的操作系统沙箱。

## 人工评分

先读 case 的 gold/rubric 和实际证据，复制模板到新文件填写；不要修改 case artifact 或原模板：

```powershell
uv run --locked python scripts/evaluate_p3.py template --batch ../artifacts/my-p31-smoke --case RT-01
# 将模板另存并人工填写后
uv run --locked python scripts/evaluate_p3.py score --batch ../artifacts/my-p31-smoke --review ../artifacts/my-human-review.json
uv run --locked python scripts/evaluate_p3.py report --batch ../artifacts/my-p31-smoke
```

- 填 reviewer、带时区 reviewed_at；这是本地人工签注声明，不是已接生产 IAM 的数字签名。不得用模型自动填满来宣称人工覆盖。
- rubric 为整数 0/1/2，其余为 boolean；null 表示待评。required claim=true 表示正确且有依据；forbidden=true 表示没有作出禁止断言；citation=true 必须支持对应断言，不只是 ID 存在。
- 每个非空值必须附实际 artifact JSON pointer、在该位置逐字可定位的 quote 和 reason，例如 `/observations/result/issues/0/recommendation`。判定“不支持/未覆盖”也要定位实际输出并解释缺失，而不是虚构一段原文。
- 签注严格绑定 case/repetition/artifact hash，漏项、错 hash、无引文、无理由或错误类型会拒绝。允许保存部分评分，保留 pending；提交总是追加新 revision，不覆盖旧评分。报告引用所选最后合法 revision 的路径/hash，目录重放或链断裂拒绝。
- `evaluation_pass` 与产品 `task_completed` 分开。确定性 outcome、route、plan/tool/预算/隔离失败不能被人工高分覆盖；预期仓库超时若正确终止，仍可人工评为正确行为。语义待评时不发布通过结论，Mock 始终 `quality_status=not_evaluated`。

## 汇总与可比性

27 个 workflow/sequence、6 个 context、3 个 reviewer 分别汇总；各 family/split 也单列。分母来自最初计划，失败不删除。存在 pending/not_run 的 cohort，正式 pass_rate 为 null，另报已知通过率下界，不把待评填零。

必要事实召回只宏平均工作流中非空 required_claims，并披露适用/已评分数量。引用按断言—来源配对计数，不平均不同大小的 case 比例；要求引用却没有时显式为 0。主 Hit@5 固定为每 case 首次实际检索前五结果，后续补检索另存，不拼接提高命中率。正常/注入故障工具分开，报告实际调用及必需工具覆盖；规划合规是 route/plan/bounds，不称为自由规划能力。

duration 从任务执行开始计，initialization_ms 和完整 wall_clock_ms 另存；p50/p95 使用 nearest-rank，失败耗时保留，超时标 censored。所有角色/重试 transport 都记账；缺失 usage/cost 为 null，另有覆盖率和已观测 token 下界。价格/缓存分价/usage 齐全时才按确认价计算费用估计，不能冒称供应商账单。

真实质量资格要求恰好完整 36×3 计划及原始证据、相同批次代码、固定模型/参数、来源/prompt/锁/embedding hash 和全部人工评分；基础设施无效/缺信息/子集均不发布可比较通过成绩。失败回归/优化收益仍待 P3.2–P3.4。

## P3.2 的显式在线入口（本批未执行）

在线模式才读取用户已有模型配置，必须与冻结 provider/model 一致；不把密钥写入 request、batch 或报告。确认实际供应商别名、当日价格与费用上限后，另建无密钥 authorization JSON，包含 approved=true、approved_by、model_provider、model_id、price_source、verified_at、currency、input_per_million、output_per_million、max_cost，命中缓存时另需 input_cached_per_million。它是实验授权记录，不代替实际价格核对。

```powershell
uv run --locked python scripts/evaluate_p3.py run --mode real_model_frozen_fixture --repetitions 3 --authorization ../artifacts/p32-authorized-price.json --output ../artifacts/p32-baseline
```

SDK retries 在此实验显式覆盖为 0 并记录；与生产默认差别须披露。批次仍受 ≤2000 transport attempts、≤1,000,000 已报 total tokens、每 case≤40 attempts/300 秒约束，价目上限可进一步缩小 token 预算。单个请求的 usage 只能在响应后得知，达到上限即停；不能将本地计数/价格估计称为供应商强制扣费上限。未取得 usage 的已发送请求不能当作免费，批次停止等待核对。
