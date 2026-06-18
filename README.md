# 数据库 AI Agent

这是一个最小可运行的只读数据库 Agent。CLI 支持配置多个数据库连接并按需切换，当前支持 Oracle、PostgreSQL、MySQL 的只读查询。

## 能力

- 根据自然语言问题生成数据库查询 SQL
- 展示 Agent 的执行过程和简短查询思路
- 执行只读 `SELECT` / `WITH` 查询
- 自动限制返回行数
- 拦截 `INSERT`、`UPDATE`、`DELETE`、`MERGE`、`DROP` 等危险 SQL
- 支持查看表清单和表结构
- 支持 `/dbs` 查看连接、`/use <name>` 切换当前数据库

建议使用数据库只读账号运行 Agent。应用层 SQL 拦截是保护网之一，数据库权限才是最终边界。

## 项目结构

```text
.
├── .env.example
├── main.py
├── requirements.txt
└── db_agent
    ├── __init__.py
    ├── client_factory.py
    ├── config.py
    ├── db_clients.py
    ├── llm.py
    ├── mysql_client.py
    ├── oracle_client.py
    ├── postgres_client.py
    ├── prompts.py
    ├── sql_guard.py
    └── table_format.py
```

## 安装

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 配置

复制配置文件：

```powershell
Copy-Item .env.example .env
```

然后编辑 `.env`：

```env
OPENAI_API_KEY=你的模型API_KEY
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4.1-mini

DB_CONNECTIONS=dev_oracle

DB_DEV_ORACLE_TYPE=oracle
DB_DEV_ORACLE_USER=你的用户名
DB_DEV_ORACLE_PASSWORD=你的密码
DB_DEV_ORACLE_DSN=127.0.0.1:1521/XEPDB1
DB_DEV_ORACLE_SCHEMA=你的SCHEMA

DB_MAX_ROWS=100
```

`DB_CONNECTIONS` 是连接名称列表。每个连接都使用 `DB_<连接名大写>_` 作为配置前缀。

如果不配置 `DB_CONNECTIONS`，程序也会自动发现 `.env` 里的 `DB_*_TYPE` 配置，例如 `DB_OUT_ORACLE_TYPE=oracle` 会生成连接名 `out_oracle`。

如果要配置多个 Oracle：

```env
DB_CONNECTIONS=dev_oracle,test_oracle,prod_oracle

DB_DEV_ORACLE_TYPE=oracle
DB_DEV_ORACLE_USER=dev_user
DB_DEV_ORACLE_PASSWORD=dev_password
DB_DEV_ORACLE_DSN=10.1.1.10:1521/DEVDB
DB_DEV_ORACLE_SCHEMA=DEV_SCHEMA

DB_TEST_ORACLE_TYPE=oracle
DB_TEST_ORACLE_USER=test_user
DB_TEST_ORACLE_PASSWORD=test_password
DB_TEST_ORACLE_DSN=10.1.1.20:1521/TESTDB
DB_TEST_ORACLE_SCHEMA=TEST_SCHEMA

DB_PROD_ORACLE_TYPE=oracle
DB_PROD_ORACLE_USER=prod_user
DB_PROD_ORACLE_PASSWORD=prod_password
DB_PROD_ORACLE_DSN=10.1.1.30:1521/PRODDB
DB_PROD_ORACLE_SCHEMA=PROD_SCHEMA
```

PostgreSQL 示例：

```env
DB_CONNECTIONS=dev_oracle,dev_pg

DB_DEV_PG_TYPE=postgres
DB_DEV_PG_USER=你的用户名
DB_DEV_PG_PASSWORD=你的密码
DB_DEV_PG_DSN=host=127.0.0.1 port=5432 dbname=postgres
DB_DEV_PG_SCHEMA=public
```

MySQL 示例：

```env
DB_CONNECTIONS=dev_oracle,dev_mysql

DB_DEV_MYSQL_TYPE=mysql
DB_DEV_MYSQL_USER=你的用户名
DB_DEV_MYSQL_PASSWORD=你的密码
DB_DEV_MYSQL_DSN=127.0.0.1:3306/test
DB_DEV_MYSQL_SCHEMA=test
```

Oracle `DSN` 可以是 `host:port/service_name`，例如：

```env
DB_DEV_ORACLE_DSN=10.20.26.250:1521/ORCLCDB
```

PostgreSQL `DSN` 使用 psycopg2 连接串：

```env
DB_DEV_PG_DSN=host=127.0.0.1 port=5432 dbname=postgres
```

MySQL `DSN` 使用 `host:port/database`：

```env
DB_DEV_MYSQL_DSN=127.0.0.1:3306/test
```

## 运行

```powershell
python main.py
```

进入交互模式后可以输入：

```text
列出最近10条订单
/dbs
/current
/use dev_pg
/tables
/schema USERS
/sql select * from users fetch first 5 rows only
/trace off
/exit
```

默认会输出过程，例如读取 schema、调用模型、SQL 校验、执行查询。可以用 `/trace off` 关闭，用 `/trace on` 再打开。

## 给 Claude Code 调用

Claude Code 可以直接通过命令行单次调用当前 Agent，不需要进入交互模式。

自然语言查询：

```powershell
.\.venv\Scripts\python.exe main.py --db dev_oracle --ask "统计用户表有多少条记录" --format json --no-trace
```

手写只读 SQL：

```powershell
.\.venv\Scripts\python.exe main.py --db dev_oracle --sql "select * from users fetch first 5 rows only" --format json --no-trace
```

查看数据库连接：

```powershell
.\.venv\Scripts\python.exe main.py --list-dbs --format json
```

查看表清单：

```powershell
.\.venv\Scripts\python.exe main.py --db dev_oracle --tables --format json --no-trace
```

查看表结构：

```powershell
.\.venv\Scripts\python.exe main.py --db dev_oracle --schema USERS --format json --no-trace
```

在 Claude Code 里可以这样描述工具用法：

```text
当需要查询数据库时，运行：
F:\aiAgent\dist\db-agent.exe --db <连接名> --ask "<问题>" --format json --no-trace

只允许查询，不要要求它执行写入 SQL。
```

## 打包成 exe

运行：

```powershell
.\scripts\build-exe.ps1 -Clean
```

成功后会生成：

```text
dist\db-agent.exe
```

打包后的 exe 默认会读取 `DB_AGENT_HOME` 指向目录下的 `.env`。如果没有设置 `DB_AGENT_HOME`，本项目的 Skill 脚本会默认设置为 `F:\aiAgent`。

直接调用 exe：

```powershell
.\dist\db-agent.exe --list-dbs --format json
.\dist\db-agent.exe --db out_oracle --ask "读取OT_TSHOWCONFIG表的所有数据" --format json --no-trace
```

Claude Code Skill 会优先调用 `dist\db-agent.exe`；如果 exe 不存在，才回退到 `.venv\Scripts\python.exe main.py`。

## 后续扩展方向

- 新增 `postgres_client.py` 和 `mysql_client.py`
- 加入数据库选择参数，例如 `--db oracle|postgres|mysql`
- 加入更细的权限控制，例如白名单表、字段脱敏
- 加入 Web UI 或 API 服务
