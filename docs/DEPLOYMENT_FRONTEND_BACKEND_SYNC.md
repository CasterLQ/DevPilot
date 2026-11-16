# 第六项：前端部署与后端同步

## 2026-11-08 r3 主题与内容更新

前端已发布 `20261108-r3`：默认浅色/持久切换、Dashboard 引导与任务模板、真实身份设置。新增两份真实产品指南并使用已有 Knowledge API 上传和索引。无新增必需后端接口；79 项后端/运行输入 hash 与 r2 相同，保留运行后端，仅更新 frontend 容器。详细验收与审查边界见 [本批记录](../frontend/docs/THEME_CONTENT_EXECUTION.md)。下文 r2 为首次上线记录。

## 2026-11-08 云部署已完成

https://devpilot.lqtoday.top 已运行release20261108-r2。独立Linux镜像、HTTPS、真实DeepSeek、用户指定私有测试仓库只读、持久索引/MCP、240项前端检查、8项Linux运维检查和3项公网浏览器场景通过；40文件完整恢复与双发布镜像回退也已实测。详见 [部署验收](CLOUD_DEPLOYMENT_EXECUTION.md)，操作见 [运维手册](CLOUD_SERVER_OPERATIONS.md)。下文为历史阶段记录。

### 需要后端核查的体验问题（非新增接口缺失）

首次冷Knowledge索引请求在约28秒后返回非2xx，同期HF下载约25秒，BFF普通请求上限20秒；随后GET确认持久job ready且检索成功。前端/部署未重复POST，已预热持久缓存。建议后端核查/reindex能否立即返回持久job，再独立后台完成耗时下载/索引，避免大数据重建时也出现同类超时。当前判定为冷启动超时，未修改Python业务，也未宣称后端问题已修复。证据在cloud-browser-first.log、runtime-diagnose.log与后续只读恢复通过记录。

当前没有其他阻塞性的必需后端适配。真实GitHub写入未授权且未执行，worker关闭，P3质量/生产容量/整机重启/离机备份不由本次验收替代。

更新于 2026-11-07。本对话继续负责前端和部署适配，不修改 Python 业务实现。用户明确本机 Docker 不急，后续服务器已有 Docker。

## 2026-11-07 服务器规划更新

服务器已通过SSH连接，确认Ubuntu24.04/x86_64、4逻辑CPU/约4GiB内存、Docker29.9.2及Compose5.6.1，已有nginx-dev80、MySQL和PostgreSQL独立运行。按用户授权x-ui已停止并关闭自启，443空闲。用户选定devpilot.lqtoday.top并配置DNS后，Google/Cloudflare公共解析均确认A=155.103.157.191，无AAAA；外部HTTP200为已有Nginx默认页，未创建的ACME路径404。当前完成规划及DNS/入口前置检查，未上传应用或修改Nginx。

推荐保留现有HTTP入口用于本域名ACME/跳转，由DevPilot独立edge承担443。具体设计和6阶段实施见 [服务器部署方案](CLOUD_DEPLOYMENT_PLAN.md)。下一批先补server overlay、发布清单与运维脚本多Compose/env参数，再构建部署；已有通用资产不等于Linux服务器验收。

当前没有新增必需后端API。后端协作按具体Linux运行、MCP/索引或数据兼容故障提供复现后交接，默认继续SQLite和全新服务器数据，不自动迁移本机历史或使用既有MySQL/PostgreSQL。

## 本批交付

- frontend/backend 独立镜像、根 Compose、HTTPS 同源 Nginx；仅 edge 暴露端口，SSE 关闭缓冲/缓存。
- 复用既有 API、Auth CLI、governance.worker；后端 `_FILE` 凭据由部署 entrypoint 转换为既有环境变量，不改 Settings 或工作流。
- 随机 Cookie ID + 服务端加密 SQLite 会话，8 小时过期、轮换/退出/401 撤销；来源登录与身份业务写限流，nonce CSP。
- 应用数据、Web 会话、embedding 缓存三个独立卷，停写归档、SHA-256、空目标恢复入口。worker 默认关闭。

具体命令见 [部署教程](../deploy/README.md)，证据与限制见 [前端执行记录](../frontend/docs/DEPLOYMENT_EXECUTION.md)。

## 后端适配需求

当前没有本批必须新增的后端业务 API。部署直接复用 `/health`、`devpilot.main:create_app`、CLI、既有 worker 和授权业务接口。

服务器联合验收尚待：Linux 镜像实际构建、锁文件跨平台安装、file secret/卷权限、容器内 MCP 子进程与模型下载、Nginx HTTPS/SSE、服务重启、停写备份及隔离卷恢复。`/health` 和部署就绪检查不验证模型供应商/GitHub/知识索引已可用；不得将 HTTP 200 等同完整上线。

默认 Compose 为一个 default 项目。若要迁移已有多项目 registry，请后端给出 PROJECTS_FILE 与工作区/知识/向量目录在 `/data` 下的映射及迁移注意事项，再单独加挂载；不能直接把 Windows 绝对路径带到 Linux。

恢复后对 dispatching/unknown 只读核对，禁止因为重启或归档恢复重复提交写入。未授权真实模型调用或真实 GitHub 写入，本批均为 0。

## 聚合契约后续接入状态

后端已交付 [总览与跨任务观测契约](INSIGHTS_API_CONTRACT.md) 和 [执行记录](../backend/docs/INSIGHTS_EXECUTION.md)。2026-11-07前端后续批次已完成schema/service/BFF、Dashboard单快照和跨任务趋势接入，见 [补全记录](../frontend/docs/INSIGHTS_COMPLETION_EXECUTION.md)。无需后端重复开发聚合。
