# M4 前端第一批接入记录

更新于 2026-11-16。

## 当前结果

第一批完成 Java 身份、BFF、角色和部署能力接入代码。16 项定向检查、TypeScript、ESLint 与 Next.js 生产构建通过。第二批已使用用户提供的连接信息补齐真实 Java 登录、CSRF、退出重放、项目切换及 READER 拒绝验收，见 [第二批记录](M4_BATCH2_EXECUTION.md)。下文保留第一批结束时的联调待办记录。

## 会话与 BFF

登录表单将个人 Bearer 交给 Next.js，向 Java `/api/v1/auth/session` 交换 Redis 会话。后续请求只转发 Java SESSION Cookie。Java 返回的会话 Cookie 统一到前端同源根路径，保持 HttpOnly、SameSite=Strict，HTTPS 使用 Secure。

新增 `/api/session/csrf`，变更请求从 Java 获取 token 并携带返回约定的 X-CSRF-TOKEN。退出调用 Java DELETE session，成功后清理 Cookie、查询缓存及活动连接。退出失败显示可重试错误。401 清理客户端会话并要求重新登录。

产品代理入口为 `/api/proxy/v1/*`，上游为 Java `/api/v1/*`。白名单覆盖交接中的公共产品端点，支持 PUT、幂等键、Last-Event-ID、SSE 透传、256 KiB 请求上限与受控错误 code。文件名按独立路径段编码。内部服务及 Webhook 入口由各自服务协议处理。

前端原 SQLite 会话记录与 Bearer 加密存储代码已移除。原限流计数保留，独立存放 WEB_RATE_LIMIT_DB，不存账户权限。就绪检查改读 Java actuator readiness。环境样例及 Docker 前端限流文件位置同步更新。

## 身份、项目与页面

读取 Java tenant_id、user_id、项目 singular role 与 capabilities。角色采用 ANALYST、ADMIN、READER，按钮权限需结合部署能力与项目角色。未知角色按无操作权限处理。

缓存作用域加入 tenant。身份、项目、角色或能力变化时清理旧查询并中止活动连接，身份请求支持 AbortSignal，每 30 秒或窗口重新激活时核对。读取身份失败保留重试入口。

首页展示真实租户、账户、已授权项目和部署能力，设置页使用新角色名称。任务、资源和治理消费者保留原实现以便后续逐批迁移，当前由统一页面边界展示接入状态。访问这些入口时不会挂载旧消费者或请求旧 DTO。此处是本批分阶段接入的实现选择，后续模块完成时需同步开放入口。

CurrentIdentitySchema 从 Java singular role 派生同值 roles 数组，仅供尚未迁移的页面 props 过渡。数组中保持 ANALYST/ADMIN/READER 值，后续消费者仍需改用新权限函数和新 DTO。

## 本次验证

- 7 个测试文件、16 项定向检查通过，覆盖登录换会话、退出失败、Cookie 范围、CSRF 注入、SSE 头、PUT 与幂等头、错误脱敏、旧/内部路由拒绝、角色能力组合及跨租户缓存/流中止。
- pnpm typecheck、pnpm lint、pnpm build 通过。
- 本次按快速推进要求仅执行相关检查。历史 Python 架构浏览器脚本和未迁移模块测试仍需跟随对应模块更新。

构建中发现代理源码编码错误，已统一 UTF-8 后重新构建通过。限流存储使用运行时外置路径，已明确排除构建追踪，生产构建消除了整项目追踪警告。

原始日志位于忽略目录 `artifacts/m4-frontend-batch1/`。

## 真实联调待完成项

已尝试 `lqtoday@192.168.88.128` 的 SSH 密钥登录，返回 Permission denied。本机未发现 38080 转发监听，虚拟机登录与新架构业务令牌尚待用户提供文件路径或现成入口。

入口就绪后验证 Java 实际登录、CSRF、退出后旧 Cookie 重放、READER 与 ADMIN 身份、项目切换。后续任务 SSE、报告和资源作业浏览器门禁随第二、第三批推进。公网新架构切换按 M7 交接继续安排。
