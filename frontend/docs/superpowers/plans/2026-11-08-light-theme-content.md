# 明暗主题与产品内容补全

> 用户已授权改进线上前端。采用executing-plans按关键行为RED→GREEN实施，一次末尾独立审查，不重复设计审批。当前共享工作区与既有部署资产保持原位，不提交Git。

**Goal:** 默认浅色、可持久切换深色，充实真实产品引导和资料，并更新云端。

**Spec:** 用户“背景全黑不好看、白色切换、填充内容”；沿用真实API、无虚假任务/统计、权限隔离及CSP要求。

**Design:** 沿用现有CSS变量体系，所有遗留硬编码色归入语义色，浅色采用柔和灰蓝底/白色卡片/深色文本/绿色强调。顶栏与登录页常驻切换，设置页提供外观与真实账户项目。localStorage仅保存light/dark，nonce启动脚本在首屏应用主题，禁止放宽CSP；存储不可用仍可本页切换。与其加入虚构样例记录，本批增加使用入口、仅填入不执行的任务模板、实际用户/项目信息及真实项目指南。

## Tasks

- [x] 主题默认/切换/刷新/无存储、模板不自动执行且保留草稿写关键反例，观察RED。
- [x] 新增theme工具、toggle、nonce初始化及全局语义配色，覆盖登录/工作台/资源/弹窗/代码。
- [x] 增加Dashboard使用入口、工作台模板与引导、真实设置页；新建用户指南与项目能力概览，不伪造数据。
- [x] 局部检查、全部前端门禁、桌面/移动与生产CSP浏览器，一次有界审查。
- [x] 允许清单发布新版本，复用已验证后端镜像（先核对业务源码/锁hash），只更新前端并验证云端；真实指南用既有Knowledge API上传/索引，不增加付费模型任务或GitHub写入。
- [x] 更新状态/运维记录，保留回退版本与私密凭据。

## Review Focus

1. SSR/nonce/首屏及hydration，无localStorage时可用；不得放宽script-src。
2. 所有面板/表单/代码/弹窗双主题可读，小屏常驻入口不溢出。
3. 模板只填入、不能自动POST；不能静默丢弃既有草稿，权限仍生效。
4. 使用入口按角色提供，真实身份/项目隔离；静态说明不冒充记录/统计。
5. 云发布保留业务数据和后端版本，上传真实资料遇同名内容不盲目覆盖。

## Decisions

默认浅色符合用户对全黑界面的反馈；深色作为保留选项。偏好是设备级外观数据，不保存身份或凭据。内容按首页引导/任务模板/真实指南填充，不生成付费任务来增加表面数据量。

## Completion ledger

Task 1–3: complete — 新增3项关键检查 RED→GREEN；pnpm test 243/243，pnpm typecheck 和 pnpm lint 退出0。

Task 4: complete — pnpm exec playwright test e2e/theme-content.spec.ts 2/2；一次只读独立审查无Critical/Important。少量审查保留项与执行者裁决见 [交付记录](../../THEME_CONTENT_EXECUTION.md)。

Task 5: complete — 206文件hash校验、79后端/配置输入相同、Linux运维8/8、生产build退出0；r3仅替换前端，HTTPS ready且后端容器身份不变。pnpm exec playwright test --config playwright.cloud.config.ts e2e-cloud/theme-content.spec.ts 最终1/1。两份指南hash核对与真实检索通过，未新增模型任务或GitHub写入。

Task 6: complete — 交付、实施状态、云运维与共享同步更新，保留r1/r2及密钥目录。共享工作区不做提交与分支操作；原日志保留，不删除其他批次文件。
