from __future__ import annotations

from typing import Any

import psycopg2

from db_agent.config import DatabaseConfig


class PostgresClient:
    db_type = "postgres"

    def __init__(self, config: DatabaseConfig) -> None:
        self.config = config
        self.name = config.name
        self.connection = None
        self.schema = config.schema or "public"

    def connect(self) -> None:
        self.connection = psycopg2.connect(
            dsn=self.config.dsn,
            user=self.config.user,
            password=self.config.password,
        )
        self.connection.autocommit = True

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
            select table_name, table_type
            from information_schema.tables
            where table_schema = %s
            order by table_name
        """
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, (self.schema,))
            rows = cursor.fetchall()
        return ["TABLE_NAME", "TABLE_TYPE"], rows

    def describe_table(self, table_name: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        sql = """
            select column_name, data_type, is_nullable, column_default
            from information_schema.columns
            where table_schema = %s and table_name = %s
            order by ordinal_position
        """
        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, (self.schema, table_name))
            rows = cursor.fetchall()
        return ["COLUMN_NAME", "DATA_TYPE", "IS_NULLABLE", "COLUMN_DEFAULT"], rows

    def build_schema_context(self, table_limit: int) -> str:
        sql = """
            select table_name, column_name, data_type, is_nullable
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
        for table_name, column_name, data_type, nullable in columns:
            grouped.setdefault(table_name, []).append(
                f"{column_name} {data_type}{' not null' if nullable == 'NO' else ''}"
            )

        lines = [f"database_type: postgres", f"schema: {self.schema}"]
        for table_name, table_columns in grouped.items():
            lines.append(f"- {table_name}({', '.join(table_columns)})")
        return "\n".join(lines)

    def _connection(self):
        if self.connection is None:
            raise RuntimeError("PostgreSQL 尚未连接")
        return self.connection
