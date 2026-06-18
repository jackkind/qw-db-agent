from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

from db_agent.client_factory import create_database_client
from db_agent.config import AppConfig
from db_agent.db_clients import DatabaseClient
from db_agent.encoding import configure_utf8_stdio
from db_agent.llm import SqlGenerator
from db_agent.sql_guard import SqlGuardError, ensure_readonly_sql
from db_agent.table_format import format_rows


def trace(enabled: bool, message: str) -> None:
    if enabled:
        print(f"[过程] {message}")


def print_help() -> None:
    print(
        """
命令：
  直接输入问题              让 Agent 生成并执行只读 SQL
  /dbs                     查看已配置的数据库连接
  /use <name>              切换当前数据库连接
  /current                 查看当前数据库连接
  /tables                  查看当前 schema 的表
  /schema <table_name>     查看表结构
  /sql <select_sql>        手工执行只读 SQL
  /trace on|off            开启或关闭过程输出
  /help                    查看帮助
  /exit                    退出
""".strip()
    )


def run_sql(
    client: DatabaseClient, sql: str, max_rows: int, trace_enabled: bool
) -> tuple[str, list[str], list[tuple[Any, ...]]] | None:
    try:
        trace(trace_enabled, "校验 SQL 是否只读。")
        safe_sql = ensure_readonly_sql(sql, max_rows=max_rows, db_type=client.db_type)
        trace(trace_enabled, "SQL 校验通过，准备执行查询。")
        columns, rows = client.query(safe_sql, max_rows=max_rows)
        trace(trace_enabled, f"查询完成，返回 {len(rows)} 行。")
    except SqlGuardError as exc:
        print(f"SQL 被拒绝：{exc}")
        return None

    print(f"\nSQL:\n{safe_sql}\n")
    print(format_rows(columns, rows))
    return safe_sql, columns, rows


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读数据库 AI Agent")
    parser.add_argument("--db", help="要使用的数据库连接名")
    parser.add_argument("--ask", help="自然语言问题，适合 Claude Code 等外部工具单次调用")
    parser.add_argument("--sql", help="手工执行一条只读 SQL")
    parser.add_argument("--list-dbs", action="store_true", help="列出已配置的数据库连接")
    parser.add_argument("--schema", help="查看指定表结构")
    parser.add_argument("--tables", action="store_true", help="查看当前数据库表清单")
    parser.add_argument("--no-trace", action="store_true", help="关闭过程输出")
    parser.add_argument(
        "--ascii-json",
        action="store_true",
        help="JSON 输出使用 ASCII 转义，避免终端编码导致中文乱码",
    )
    parser.add_argument(
        "--format",
        choices=["table", "json"],
        default="table",
        help="输出格式，默认 table",
    )
    return parser.parse_args(argv)


def main() -> int:
    configure_utf8_stdio()
    args = parse_args(sys.argv[1:])
    config = AppConfig.from_env()

    clients = load_clients(config)

    if not clients:
        print("没有可用的数据库连接。")
        return 1

    if args.list_dbs:
        print_database_list(
            clients,
            args.db,
            output_format=args.format,
            ascii_json=args.ascii_json,
        )
        return 0

    if is_one_shot(args):
        return run_one_shot(args, config, clients)

    current_name = args.db or next(iter(clients))
    if current_name not in clients:
        print(f"未知数据库连接：{current_name}。可用连接：{', '.join(clients)}")
        return 1
    current_client = clients[current_name]

    generator = SqlGenerator(config.llm)

    print("数据库 AI Agent 已启动。输入 /help 查看命令。")
    print(f"当前数据库: {current_client.name} ({current_client.db_type})")
    print("连接会在首次使用时建立。")

    schema_contexts = {}
    trace_enabled = True

    while True:
        try:
            user_input = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见。")
            break

        if not user_input:
            continue

        if user_input in {"/exit", "exit", "quit"}:
            print("再见。")
            break

        if user_input == "/help":
            print_help()
            continue

        if user_input == "/dbs":
            print_database_list(clients, current_name, output_format="table")
            continue

        if user_input == "/current":
            print(
                f"当前数据库: {current_client.name} "
                f"({current_client.db_type}), schema: {current_client.schema}"
            )
            continue

        if user_input.startswith("/use "):
            next_name = user_input[len("/use ") :].strip()
            if next_name not in clients:
                print(f"未知数据库连接：{next_name}。可用连接：{', '.join(clients)}")
                continue
            current_name = next_name
            current_client = clients[current_name]
            print(
                f"已切换到数据库: {current_client.name} "
                f"({current_client.db_type}), schema: {current_client.schema}"
            )
            continue

        if user_input.startswith("/trace "):
            value = user_input[len("/trace ") :].strip().lower()
            if value in {"on", "true", "1", "yes"}:
                trace_enabled = True
                print("过程输出已开启。")
            elif value in {"off", "false", "0", "no"}:
                trace_enabled = False
                print("过程输出已关闭。")
            else:
                print("用法：/trace on|off")
            continue

        inferred_name = infer_database_name(user_input, clients)
        if inferred_name and inferred_name != current_name:
            current_name = inferred_name
            current_client = clients[current_name]
            trace(
                trace_enabled,
                f"根据问题自动切换到数据库：{current_client.name} ({current_client.db_type})。",
            )

        if user_input == "/tables":
            connect_if_needed(current_client, trace_enabled)
            trace(trace_enabled, "读取当前 schema 的表清单。")
            columns, rows = current_client.list_tables()
            print(format_rows(columns, rows))
            continue

        if user_input.startswith("/schema "):
            table_name = user_input[len("/schema ") :].strip()
            if not table_name:
                print("用法：/schema <table_name>")
                continue
            connect_if_needed(current_client, trace_enabled)
            trace(trace_enabled, f"读取表结构：{table_name.upper()}。")
            columns, rows = current_client.describe_table(table_name)
            print(format_rows(columns, rows))
            continue

        if user_input.startswith("/sql "):
            connect_if_needed(current_client, trace_enabled)
            sql = user_input[len("/sql ") :].strip()
            run_sql(current_client, sql, config.max_rows, trace_enabled)
            continue

        try:
            connect_if_needed(current_client, trace_enabled)
            table_names = extract_table_names(user_input)
            direct_sql = build_direct_table_query(current_client, user_input, table_names)
            if direct_sql:
                trace(trace_enabled, "检测到简单表数据查询，直接生成 SQL，跳过 schema 扫描和模型调用。")
                run_sql(current_client, direct_sql, config.max_rows, trace_enabled)
                continue

            schema_key = make_schema_context_key(current_name, table_names)
            if schema_key not in schema_contexts:
                if table_names and hasattr(current_client, "build_schema_context_for_tables"):
                    trace(
                        trace_enabled,
                        "检测到明确表名，仅读取相关表结构作为上下文。"
                    )
                    schema_context = current_client.build_schema_context_for_tables(table_names)
                    if schema_context:
                        schema_contexts[schema_key] = schema_context
                    else:
                        trace(trace_enabled, "未找到相关表结构，改为读取 schema 元数据。")
                        schema_contexts[schema_key] = current_client.build_schema_context(
                            config.schema_table_limit
                        )
                else:
                    trace(trace_enabled, "首次提问，读取 schema 元数据作为上下文。")
                    schema_contexts[schema_key] = current_client.build_schema_context(
                        config.schema_table_limit
                    )
                trace(trace_enabled, "schema 上下文已准备。")
            trace(trace_enabled, "调用模型生成查询思路和 SQL。")
            result = generator.generate_sql(
                db_type=current_client.db_type,
                question=user_input,
                schema_context=schema_contexts[schema_key],
                max_rows=config.max_rows,
            )
            trace(trace_enabled, f"查询思路：{result.thought}")
            sql_to_run = validate_or_fallback_sql(current_client, result.sql, table_names)
            if sql_to_run != result.sql:
                trace(trace_enabled, "模型 SQL 未包含用户指定表名，已回退为按原表名直接查询。")
            trace(trace_enabled, "模型已生成 SQL，进入安全校验与执行。")
            run_sql(current_client, sql_to_run, config.max_rows, trace_enabled)
        except Exception as exc:
            print(f"处理失败：{exc}")

    for client in clients.values():
        client.close()
    return 0


def load_clients(config: AppConfig) -> dict[str, DatabaseClient]:
    clients = {}
    for db_config in config.databases:
        try:
            clients[db_config.name] = create_database_client(db_config)
        except Exception as exc:
            print(f"加载数据库配置失败：{db_config.name}，{exc}")
    return clients


def is_one_shot(args: argparse.Namespace) -> bool:
    return bool(args.ask or args.sql or args.tables or args.schema)


def run_one_shot(
    args: argparse.Namespace, config: AppConfig, clients: dict[str, DatabaseClient]
) -> int:
    current_name = args.db or next(iter(clients))
    if args.ask:
        inferred_name = infer_database_name(args.ask, clients)
        if inferred_name:
            current_name = inferred_name
    if current_name not in clients:
        print(f"未知数据库连接：{current_name}。可用连接：{', '.join(clients)}")
        return 1

    client = clients[current_name]
    trace_enabled = not args.no_trace and args.format != "json"

    try:
        connect_if_needed(client, trace_enabled)
        if args.tables:
            columns, rows = client.list_tables()
            output_result(
                args.format,
                {"db": client.name, "columns": columns, "rows": rows},
                ascii_json=args.ascii_json,
            )
            return 0

        if args.schema:
            columns, rows = client.describe_table(args.schema)
            output_result(
                args.format,
                {"db": client.name, "table": args.schema, "columns": columns, "rows": rows},
                ascii_json=args.ascii_json,
            )
            return 0

        if args.sql:
            result = execute_sql_for_output(client, args.sql, config.max_rows, trace_enabled)
            output_result(args.format, result, ascii_json=args.ascii_json)
            return 0

        if args.ask:
            table_names = extract_table_names(args.ask)
            direct_sql = build_direct_table_query(client, args.ask, table_names)
            if direct_sql:
                result = execute_sql_for_output(client, direct_sql, config.max_rows, trace_enabled)
                result["question"] = args.ask
                result["thought"] = "检测到简单表数据查询，直接按用户指定表名读取前若干行。"
                output_result(args.format, result, ascii_json=args.ascii_json)
                return 0

            generator = SqlGenerator(config.llm)
            if table_names and hasattr(client, "build_schema_context_for_tables"):
                trace(trace_enabled, "检测到明确表名，仅读取相关表结构作为上下文。")
                schema_context = client.build_schema_context_for_tables(table_names)
                if not schema_context:
                    trace(trace_enabled, "未找到相关表结构，改为读取 schema 元数据。")
                    schema_context = client.build_schema_context(config.schema_table_limit)
            else:
                trace(trace_enabled, "读取 schema 元数据作为上下文。")
                schema_context = client.build_schema_context(config.schema_table_limit)
            trace(trace_enabled, "调用模型生成查询思路和 SQL。")
            generation = generator.generate_sql(
                db_type=client.db_type,
                question=args.ask,
                schema_context=schema_context,
                max_rows=config.max_rows,
            )
            trace(trace_enabled, f"查询思路：{generation.thought}")
            sql = validate_or_fallback_sql(client, generation.sql, table_names)
            result = execute_sql_for_output(client, sql, config.max_rows, trace_enabled)
            result["question"] = args.ask
            result["thought"] = generation.thought
            output_result(args.format, result, ascii_json=args.ascii_json)
            return 0
    except Exception as exc:
        if args.format == "json":
            print(
                json.dumps(
                    {"ok": False, "error": str(exc)},
                    ensure_ascii=args.ascii_json,
                    default=str,
                )
            )
        else:
            print(f"处理失败：{exc}")
        return 1
    finally:
        client.close()

    return 0


def execute_sql_for_output(
    client: DatabaseClient, sql: str, max_rows: int, trace_enabled: bool
) -> dict[str, Any]:
    trace(trace_enabled, "校验 SQL 是否只读。")
    safe_sql = ensure_readonly_sql(sql, max_rows=max_rows, db_type=client.db_type)
    trace(trace_enabled, "SQL 校验通过，准备执行查询。")
    columns, rows = client.query(safe_sql, max_rows=max_rows)
    trace(trace_enabled, f"查询完成，返回 {len(rows)} 行。")
    return {
        "ok": True,
        "db": client.name,
        "db_type": client.db_type,
        "schema": client.schema,
        "sql": safe_sql,
        "columns": columns,
        "rows": rows,
    }


def output_result(output_format: str, result: dict[str, Any], ascii_json: bool = False) -> None:
    if output_format == "json":
        print(json.dumps(result, ensure_ascii=ascii_json, default=str))
        return

    if "sql" in result:
        print(f"\nSQL:\n{result['sql']}\n")
    if result.get("thought"):
        print(f"查询思路：{result['thought']}\n")
    print(format_rows(result.get("columns", []), result.get("rows", [])))


def print_database_list(
    clients: dict[str, DatabaseClient],
    current_name: str | None,
    output_format: str,
    ascii_json: bool = False,
) -> None:
    rows = [
        {
            "current": name == current_name,
            "name": client.name,
            "type": client.db_type,
            "schema": client.schema,
        }
        for name, client in clients.items()
    ]
    if output_format == "json":
        print(json.dumps({"ok": True, "databases": rows}, ensure_ascii=ascii_json))
        return

    table_rows = [
        ("*" if row["current"] else "", row["name"], row["type"], row["schema"])
        for row in rows
    ]
    print(format_rows(["CURRENT", "NAME", "TYPE", "SCHEMA"], table_rows))


def infer_database_name(text: str, clients: dict[str, DatabaseClient]) -> str | None:
    lowered = text.lower()
    aliases = {
        "out": "out_oracle",
        "uot": "out_oracle",
        "tcs": "tcs_oracle",
        "lcs": "lcs_oracle",
    }
    for alias, name in aliases.items():
        pattern = rf"(?<![a-z0-9_]){re.escape(alias)}(?:数据库|库|db)?(?![a-z0-9_])"
        if name in clients and re.search(pattern, lowered):
            return name
    for name in clients:
        if name.lower() in lowered:
            return name
    return None


def extract_table_names(text: str) -> list[str]:
    explicit_patterns = [
        r"中的\s*([A-Za-z][A-Za-z0-9_$#]{2,})\s*表",
        r"查询\s*([A-Za-z][A-Za-z0-9_$#]{2,})\s*表",
        r"查看\s*([A-Za-z][A-Za-z0-9_$#]{2,})\s*表",
        r"读取\s*([A-Za-z][A-Za-z0-9_$#]{2,})\s*表",
        r"获取\s*([A-Za-z][A-Za-z0-9_$#]{2,})\s*表",
        r"([A-Za-z][A-Za-z0-9_$#]{2,})\s*表数据",
    ]
    explicit_names = []
    for pattern in explicit_patterns:
        for candidate in re.findall(pattern, text):
            upper_name = candidate.upper()
            if upper_name not in explicit_names:
                explicit_names.append(upper_name)
    if explicit_names:
        return explicit_names[:5]

    candidates = re.findall(r"\b[A-Za-z][A-Za-z0-9_$#]{2,}\b", text)
    table_names = []
    ignored = {
        "select",
        "from",
        "where",
        "and",
        "oracle",
        "out",
        "tcs",
        "lcs",
        "db",
    }
    for candidate in candidates:
        if candidate.lower() in ignored:
            continue
        if "_" in candidate or candidate.isupper():
            upper_name = candidate.upper()
            if upper_name not in table_names:
                table_names.append(upper_name)
    return table_names[:5]


def make_schema_context_key(db_name: str, table_names: list[str]) -> str:
    if not table_names:
        return db_name
    return db_name + ":" + ",".join(sorted(table_names))


def build_direct_table_query(
    client: DatabaseClient, text: str, table_names: list[str]
) -> str | None:
    if len(table_names) != 1:
        return None
    if re.search(
        r"(where|join|count|sum|avg|min|max|group|order|having|条件|过滤|筛选|关联|统计|分组|排序|最大|最小|平均|求和)",
        text,
        re.IGNORECASE,
    ):
        return None

    table_name = table_names[0]
    if client.db_type == "mysql":
        return f"select * from `{client.schema}`.`{table_name}`"
    if client.db_type in {"postgres", "postgresql", "pg"}:
        return f"select * from {client.schema}.{table_name}"
    return f'select * from "{client.schema}".{table_name}'


def validate_or_fallback_sql(
    client: DatabaseClient, sql: str, table_names: list[str]
) -> str:
    if not table_names:
        return sql

    upper_sql = sql.upper()
    missing = [table_name for table_name in table_names if table_name.upper() not in upper_sql]
    if not missing:
        return sql

    direct_sql = build_direct_table_query(client, "", table_names)
    if direct_sql:
        return direct_sql
    raise ValueError("模型生成的 SQL 未包含用户指定表名：" + ", ".join(missing))


def connect_if_needed(client: DatabaseClient, trace_enabled: bool) -> None:
    if getattr(client, "connection", None) is not None:
        return
    trace(trace_enabled, f"连接数据库：{client.name} ({client.db_type})。")
    client.connect()
    trace(trace_enabled, "数据库连接成功。")


if __name__ == "__main__":
    sys.exit(main())
