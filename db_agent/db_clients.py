from __future__ import annotations

from typing import Any, Protocol


class DatabaseClient(Protocol):
    name: str
    db_type: str
    schema: str

    def connect(self) -> None:
        ...

    def close(self) -> None:
        ...

    def query(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple[Any, ...]]]:
        ...

    def list_tables(self) -> tuple[list[str], list[tuple[Any, ...]]]:
        ...

    def describe_table(self, table_name: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        ...

    def build_schema_context(self, table_limit: int) -> str:
        ...
