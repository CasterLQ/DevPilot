# M0 隔离集成环境要求

本文件描述预检环境，不是新架构生产部署配置。实际版本与限制见 `docs/architecture/adr/0001-runtime-and-storage-baseline.md`。

## 执行位置

- Windows：Java21/Maven和Python3.13.9/uv客户端，运行Java技术栈与Python预检。
- Linux虚拟机：Docker运行独立MySQL8.4、RabbitMQ、Redis和LinuxPython对照探针。
- 本次VM有4vCPU/约8GiBRAM，并运行其他项目；只使用独立`devpilot-m0-20261116`资源。
- 数据库在VM回环绑定，客户端经SSH转发。不要把旧MySQL3306或Redis6379作为M0目标。

## 安全与复现

1. 将`tests/probes/infra/compose.yaml`、`bootstrap.py`放到新的M0目录；执行`python3 bootstrap.py`生成私有随机凭据，再启动Compose。
2. bootstrap的runtime目录不可提交。初始化脚本必须能被容器mysql用户读取，宿主父目录保持0700。
3. Windows SSH转发：本机33306→VM回环33306、36379→36379、35672→35672。使用已验证的SSH主机密钥，交互输入登录凭据。
4. Testcontainers另需临时本机回环23750→VM的`/var/run/docker.sock`隧道；不在Docker daemon开启公网TCP端口。
5. 仅在当前测试进程注入`M0_ENGINE_DB_URL`、`M0_CONTROL_DB_URL`、`M0_MYSQL_CONTROL_PASSWORD`、`M0_RABBIT_PASSWORD`。不要把真实值写进POM、命令行、示例配置或日志。
6. Maven测试还需`DOCKER_HOST=tcp://127.0.0.1:23750`、`TESTCONTAINERS_HOST_OVERRIDE=<VM地址>`；本轮`TESTCONTAINERS_RYUK_DISABLED=true`，必须显式检查并清理测试容器。

从仓库根运行：

```powershell
uv sync --project tests/probes --locked --python backend/.venv/Scripts/python.exe
uv run --project tests/probes --locked pytest tests/probes -q
mvn -f tests/probes/java/pom.xml -B -ntp verify
uv run --project tests/probes --locked ruff check tests/probes
uv run --project tests/probes --locked ruff format --check tests/probes
```

完整probe套件缺少真实MySQL连接时会失败，不会把缺少环境算成通过。仅运行索引探针时可显式选择`test_index_generation_probe.py`，但这不能替代M0全门禁。

## Linux对照

Linux源码包只允许包含`backend/src`与`tests/probes`必要文件，排除`.env`、venv、target、runtime、历史数据库与artifacts。复制本地FastEmbed模型缓存至新的M0模型卷，验证hash，不复制任何项目知识/向量/用户数据库。

将源码解压到M0目录的`source`，模型缓存到`model-cache`，把`tests/probes/infra/run_linux.sh`复制到M0目录运行。脚本固定Python镜像digest，使用独立Docker网络、只读源码、私有凭据挂载、2560MiB/2CPU上限，并在结束时删除probe容器。模型缓存不是付费LLM调用。

预检日志保存原失败与最终通过两个版本，去除实际凭据。测试结束后可对该M0 Compose执行`stop`以释放资源，保留卷与证据；禁止执行全局`docker system prune`或停止已有其他项目容器。
