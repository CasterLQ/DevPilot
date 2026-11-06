# 部署配置目录

- `nginx/`：预留前后端统一入口、反向代理和 SSE 配置。
- `docker/`：预留后端与 Next.js 的容器构建配置。

当前仅建立目录边界，尚无经过验收的 Docker 或 Nginx 部署配置。
根目录 `docker-compose.yml` 将在前后端启动、依赖和数据卷契约明确后实现，
本次后端目录迁移不生成不可运行的 Compose 占位文件。
