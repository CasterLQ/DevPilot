# P3.3 v7.1恢复入口

2026-11-05，用户因Codex额度将耗尽允许保存记录后暂停。当前没有模型请求或测试进程运行，v7.1尚未启动新的真实调用。

## 已完成

- 接收LQ签注并核对原case、revision、报告hash。v6.1正式报告仍incomplete/comparable=true，已确认工作流257对引用中至少1对不支持，原产物和签注完整保留。
- 用户批准增加无工具EvidenceVerifier，沿用累计$3，并要求小范围审核。
- 独立核查逐对引用、偏好与交付边界，结构化反馈交回Reviewer最多更正一次。覆盖配对的完整性检查、预算、来源及记忆scope/fingerprint。真实服务失败直接终止。
- 修复新role的调用记账，动态models.make_model纳入现有CallLedger、HTTP白名单、SDK retries=0覆盖及usage。
- 审查发现的请求期间记忆变化竞态已用RED/GREEN修复，返回后重核fingerprint。逐对核查结果持久化在manifest与有作用域控制的trace中。
- v7首批4-case真实诊断完成，MM-02/GR-03/RV-02自动检查通过，RP-06仍product_outcome失败。33,857 tokens、usage100%、峰值估算$0.00691821，目录artifacts/p33-diagnostic-v7，保留该失败。
- v7.1进一步隔离判断锚定。Verifier只接收review_report与实际证据，独立给recommended_verdict，应用比较后反馈，不直接替换Reviewer的终态。新增输入隔离反例RED；23项核查/循环测试GREEN。
- 当前稳定v7.1完整回归 **379 passed、1 skipped、1 warning（262.14秒）**。日志artifacts/p33-v71-full-release.log。首版v7全量378 passed的日志也保留。Ruff和格式检查通过，uv.lock检查无依赖变化。

## 原样恢复所需文件

- 当前源码hash及预登记artifacts/p33-experiment-v71.json，恢复时比较devpilot.evaluation.artifacts.code_hashes()。
- 价格授权artifacts/p33-price-diagnostic-v71.json和p33-price-targeted-v71.json。官方价按当日Flash峰值，若换日期开跑先重新核对价格。
- 成本检查artifacts/p33-budget-pause-v71.json。已知usage峰值累计$0.647392446，历史未知请求按用户批准预留$0.35，保守合计$0.997392446，精确累计为null。后续诊断含在途预留$0.20，定向批次$0.55，均沿用累计$3。没有尚在执行的API请求。
- 源码前快照artifacts/p33-v7-before.zip。Git无HEAD，未创建提交或推送。
- 原已确认case/review/report的hash记录artifacts/p33-v7-prior-evidence.json。9个冻结保护文件、dataset loader、锁文件与依赖再次核验一致。

## 下一步顺序

1. 从backend工作目录读取此文、当前state和新代码，验证当前hash。源码未改且日志完整时沿用本次379通过的回归证据。
2. 使用既有run_batch运行新目录artifacts/p33-diagnostic-v71，case为MM-02、RP-06、GR-03、RV-02，各一次。使用对应price authorization，禁止覆盖或恢复旧诊断批次。
3. 先检查业务outcome、Verifier引用意见和实际来源、usage/费用；尤其检查RP-06是否不再把允许的未知当作未完成。模型核查意见只作为机器证据，不能当人工签注。
4. 诊断可继续时，运行新目录artifacts/p33-targeted-v71，MM-02、RP-06、RT-01、GR-03、RV-01、RV-02、RV-03各3次，共21运行。保留全部失败；新未知usage停止该批次并核对，不按0计。
5. 两个新批次完整且usage100%后，从backend执行`uv run --locked python ../artifacts/finalize-p33-v71.py`。脚本会合并旧v7诊断费用，生成artifacts/p33-review-work-v71，只整理MM-02/RP-06共6运行给用户审核，其余15次保存自动回归证据。脚本不能提前执行，也不要对已有输出重复执行。
6. 更新P33_EXECUTION、定向审核交接、长期目标追加进度与预算。待审值保持null，旧LQ签注绑定原artifact。用户要求定向审核，P3完整语义验收和优化收益仍按未覆盖部分单独保留，禁止把定向通过写成完整P3通过。

## 实现注意

review_guard.py的真实Provider输入没有Reviewer的拟定verdict。Mock仅作为控制流替身，DemoModel的fixture_recommended_verdict属性维持离线夹具行为，不发送给真实Provider，Mock不能证明语义质量。生产与probe共用核查路径。角色响应的解析/一次更正、核查服务故障传播与memory变动检测均有针对性回归。
