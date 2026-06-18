from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import oracledb

from db_agent.config import DatabaseConfig


class OracleClient:
    db_type = "oracle"

    def __init__(self, config: DatabaseConfig) -> None:
        self.config = config
        self.name = config.name
        self.connection: oracledb.Connection | None = None
        self.schema = (config.schema or config.user).upper()

    def connect(self) -> None:
        self.connection = oracledb.connect(
            user=self.config.user,
            password=self.config.password,
            dsn=self.config.dsn,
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
        connection = self._connection()
        with connection.cursor() as cursor:
            if self._is_current_schema():
                sql = """
                    select table_name, num_rows, last_analyzed
                    from user_tables
                    order by table_name
                """
                cursor.execute(sql)
            else:
                sql = """
                    select table_name, num_rows, last_analyzed
                    from all_tables
                    where owner = :owner
                    order by table_name
                """
                cursor.execute(sql, owner=self.schema)
            rows = cursor.fetchall()
        return ["TABLE_NAME", "NUM_ROWS", "LAST_ANALYZED"], rows

    def describe_table(self, table_name: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        connection = self._connection()
        with connection.cursor() as cursor:
            if self._is_current_schema():
                sql = """
                    select column_name, data_type, data_length, nullable, data_default
                    from user_tab_columns
                    where table_name = :table_name
                    order by column_id
                """
                cursor.execute(sql, table_name=table_name.upper())
            else:
                sql = """
                    select column_name, data_type, data_length, nullable, data_default
                    from all_tab_columns
                    where owner = :owner and table_name = :table_name
                    order by column_id
                """
                cursor.execute(sql, owner=self.schema, table_name=table_name.upper())
            rows = cursor.fetchall()
        return ["COLUMN_NAME", "DATA_TYPE", "DATA_LENGTH", "NULLABLE", "DATA_DEFAULT"], rows

    def build_schema_context(self, table_limit: int) -> str:
        connection = self._connection()
        with connection.cursor() as cursor:
            if self._is_current_schema():
                tables_sql = """
                    select table_name
                    from (
                        select table_name
                        from user_tables
                        order by table_name
                    )
                    where rownum <= :table_limit
                """
                columns_sql = """
                    select table_name, column_name, data_type, nullable
                    from user_tab_columns
                    where table_name in (
                        select table_name
                        from (
                            select table_name
                            from user_tables
                            order by table_name
                        )
                        where rownum <= :table_limit
                    )
                    order by table_name, column_id
                """
                cursor.execute(tables_sql, table_limit=table_limit)
                table_names = [row[0] for row in cursor.fetchall()]
                cursor.execute(columns_sql, table_limit=table_limit)
            else:
                tables_sql = """
                    select table_name
                    from (
                        select table_name
                        from all_tables
                        where owner = :owner
                        order by table_name
                    )
                    where rownum <= :table_limit
                """
                columns_sql = """
                    select table_name, column_name, data_type, nullable
                    from all_tab_columns
                    where owner = :owner
                      and table_name in (
                          select table_name
                          from (
                              select table_name
                              from all_tables
                              where owner = :owner
                              order by table_name
                          )
                          where rownum <= :table_limit
                      )
                    order by table_name, column_id
                """
                cursor.execute(tables_sql, owner=self.schema, table_limit=table_limit)
                table_names = [row[0] for row in cursor.fetchall()]
                cursor.execute(columns_sql, owner=self.schema, table_limit=table_limit)

            columns = cursor.fetchall()

        grouped: dict[str, list[str]] = {table_name: [] for table_name in table_names}
        for table_name, column_name, data_type, nullable in columns:
            grouped.setdefault(table_name, []).append(
                f"{column_name} {data_type}{' not null' if nullable == 'N' else ''}"
            )

        lines = [f"schema: {self.schema}"]
        for table_name, table_columns in grouped.items():
            lines.append(f"- {table_name}({', '.join(table_columns)})")
        return "\n".join(lines)

    def build_schema_context_for_tables(self, table_names: Sequence[str]) -> str:
        normalized = []
        for table_name in table_names:
            upper_name = table_name.upper()
            if upper_name not in normalized:
                normalized.append(upper_name)
        if not normalized:
            return ""

        bind_names = [f"t{index}" for index, _ in enumerate(normalized)]
        placeholders = ", ".join(f":{name}" for name in bind_names)
        params = dict(zip(bind_names, normalized))

        if self._is_current_schema():
            sql = f"""
                select table_name, column_name, data_type, nullable
                from user_tab_columns
                where table_name in ({placeholders})
                order by table_name, column_id
            """
        else:
            sql = f"""
                select table_name, column_name, data_type, nullable
                from all_tab_columns
                where owner = :owner
                  and table_name in ({placeholders})
                order by table_name, column_id
            """
            params["owner"] = self.schema

        connection = self._connection()
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            columns = cursor.fetchall()

        if not columns:
            return ""

        grouped: dict[str, list[str]] = {}
        for table_name, column_name, data_type, nullable in columns:
            grouped.setdefault(table_name, []).append(
                f"{column_name} {data_type}{' not null' if nullable == 'N' else ''}"
            )

        lines = [f"schema: {self.schema}"]
        for table_name, table_columns in grouped.items():
            lines.append(f"- {table_name}({', '.join(table_columns)})")
        return "\n".join(lines)

    def _is_current_schema(self) -> bool:
        return self.schema == self.config.user.upper()

    def _connection(self) -> oracledb.Connection:
        if self.connection is None:
            raise RuntimeError("Oracle 尚未连接")
        return self.connection
