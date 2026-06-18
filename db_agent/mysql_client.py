from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import pymysql

from db_agent.config import DatabaseConfig


class MySqlClient:
    db_type = "mysql"

    def __init__(self, config: DatabaseConfig) -> None:
        self.config = config
        self.name = config.name
        self.connection = None
        self.host, self.port, self.database = _parse_mysql_dsn(config.dsn)
        self.schema = config.schema or self.database

    def connect(self) -> None:
        self.connection = pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.config.user,
            password=self.config.password,
            database=self.database,
            charset="utf8mb4",
            autocommit=True,
        )

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def query(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple[Any, ...]]]:
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchmany(max_rows)
            columns = [col[0] for col in (cursor.description or [])]
        return columns, rows

    def list_tables(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        sql = """
            select table_name, table_type, table_rows
            from information_schema.tables
            where table_schema = %s
            order by table_name
        """
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, (self.schema,))
            rows = cursor.fetchall()
        return ["TABLE_NAME", "TABLE_TYPE", "TABLE_ROWS"], rows

    def describe_table(self, table_name: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        sql = """
            select column_name, column_type, is_nullable, column_default
            from information_schema.columns
            where table_schema = %s and table_name = %s
            order by ordinal_position
        """
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, (self.schema, table_name))
            rows = cursor.fetchall()
        return ["COLUMN_NAME", "COLUMN_TYPE", "IS_NULLABLE", "COLUMN_DEFAULT"], rows

    def build_schema_context(self, table_limit: int) -> str:
        sql = """
            select table_name, column_name, column_type, is_nullable
            from information_schema.columns
            where table_schema = %s
              and table_name in (
                  select table_name
                  from information_schema.tables
                  where table_schema = %s
                  order by table_name
                  limit %s
              )
            order by table_name, ordinal_position
        """
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, (self.schema, self.schema, table_limit))
            columns = cursor.fetchall()

        grouped: dict[str, list[str]] = {}
        for table_name, column_name, column_type, nullable in columns:
            grouped.setdefault(table_name, []).append(
                f"{column_name} {column_type}{' not null' if nullable == 'NO' else ''}"
            )

        lines = [f"database_type: mysql", f"schema: {self.schema}"]
        for table_name, table_columns in grouped.items():
            lines.append(f"- {table_name}({', '.join(table_columns)})")
        return "\n".join(lines)

    def _connection(self):
        if self.connection is None:
            raise RuntimeError("MySQL 尚未连接")
        return self.connection


def _parse_mysql_dsn(dsn: str) -> tuple[str, int, str]:
    if dsn.startswith("mysql://"):
        parsed = urlparse(dsn)
        database = unquote(parsed.path.lstrip("/"))
        params = parse_qs(parsed.query)
        return parsed.hostname or "127.0.0.1", parsed.port or 3306, params.get("database", [database])[0]

    host_port, _, database = dsn.partition("/")
    host, _, port_text = host_port.partition(":")
    return host or "127.0.0.1", int(port_text or "3306"), database
