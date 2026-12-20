# NiuDB

自托管数据库控制台，面向可信内网。Rust / Axum 提供 API、会话、访问控制、并发限制和定时调度，Python 子进程负责数据库适配与备份，前端使用 Vue 3、TypeScript 和 TDesign。平台元数据存储在 MongoDB。

## 快速部署

准备独立 MongoDB 数据库和拥有该库 readWrite 权限的账号。不要复用业务库管理员。以下命令在 mongosh 的管理员会话中执行。

```js
use niudb
db.createUser({user:"niudb",pwd:passwordPrompt(),roles:[{role:"readWrite",db:"niudb"}]})
```

安装 Docker Compose v2，在项目目录执行以下命令。

```sh
umask 077
cp .env.example .env
openssl rand -hex 32  # MASTER_KEY
openssl rand -hex 20  # ADMIN_PASSWORD
```

编辑 .env，分别填入独立生成的主密钥和管理员密码。修改 META_URI 中的地址及密码，特殊字符需进行 URI 编码。容器中的 localhost 指向容器自身。生产环境请配置 TLS。

```sh
docker compose pull
docker compose up -d --no-build
docker compose ps
```

打开 http://127.0.0.1:8099 ，用 admin 登录。远程访问建议使用 HTTPS 反向代理或 SSH 隧道。仅在可信局域网才将 BIND_IP 改成具体网卡地址。切勿将管理端直接映射至公网。

## 管理范围

- 连接 MySQL、PostgreSQL、MongoDB。保存前测试，支持修改、移除、TLS 证书验证。外部服务不依赖 Docker 状态。
- 实例概览、容量、连接、会话内连接数趋势图（可选 15 秒刷新）、参数查看、慢查询统计。PostgreSQL 需要 pg_stat_statements，MongoDB 需已开启 profiler，MySQL 依赖 performance_schema。
- 数据库创建和删除、表或集合列表、用户与权限、改密、断开会话。MySQL 按 user@host 管理，PostgreSQL 面向 public 中现有对象，MongoDB 区分认证库与目标库。授权模板不等同于完整的角色继承分析。
- 工作台以已保存的管理员身份执行 SQL 或 MongoDB JSON 命令。支持读取单条语句文件和导出 JSON。支持前 100 行表预览、CSV 导出和导入。导入需 UTF-8 编码、首行列名，上限 6 MB / 10000 行，按字符串写入，MongoDB 可能部分写入。SQL 展示最多 500 行，MongoDB 读取首批结果。管理员有执行任意语句的能力，请优先使用最小权限账号。
- 只读成员按实例分配概览与表清单权限，不能执行查询。平台操作日志不包含密码、语句内容或返回值。
- 逻辑备份、定时任务及同实例同库名恢复。备份在 backups 卷中，通过 MASTER_KEY 加密。备份计划每个实例一份，保留数量覆盖该实例的手动备份。修改连接后需重新设置计划。请同时离线保管密钥、元数据和备份。遗失密钥后无法还原凭据和备份。

## 可选托管

默认不挂载 Docker Socket。只有信任所有平台管理员并使用隔离 Docker 主机时才启用以下配置。Docker Socket 权限相当于宿主机管理员。Linux 用户将 DOCKER_GID 设为套接字的实际组 ID。

```sh
export DOCKER_GID=$(stat -c %g /var/run/docker.sock)
docker compose -f compose.yaml -f compose.managed.yaml up -d --build
```

托管支持新建 MySQL 8.4、PostgreSQL 17、MongoDB 8.0 容器、启停、重启和日志。数据保存在独立命名卷。容器初始密码由 Docker 环境变量传入，拥有 Docker 权限的用户可以查看。仅控制平台创建并匹配标记的容器。外部数据库只有数据库协议权限，不能通过数据库连接操作宿主机。

## 验证与限制

```sh
docker build -t niudb:test .
tests/run.sh niudb:test
```

测试脚本创建一次性 Docker 网络、三个数据库实例与平台，校验用户权限、备份与恢复并清理。GitHub Actions 分别在 AMD64 和 ARM64 构建，测试通过后推送 GHCR。

当前为早期版本。备份在内存中处理，适合小型库。PostgreSQL 使用版本 17 客户端，MySQL 使用 MariaDB 客户端，MongoDB 备份常规集合的文档和索引。未覆盖所有存储过程、集合选项、跨库一致性、全局用户和大库流式恢复。恢复请使用空库并预先演练。没有自动升级数据库、远程主机代理或操作系统级调优。管理端只适用于受信任用户和网络。

Apache-2.0
