from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def format_rows(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    if not columns:
        return "(无结果列)"
    if not rows:
        return "(无数据)"

    rendered_rows = [[_cell(value) for value in row] for row in rows]
    widths = [
        max(len(str(column)), *(len(row[index]) for row in rendered_rows))
        for index, column in enumerate(columns)
    ]

    header = " | ".join(str(column).ljust(widths[index]) for index, column in enumerate(columns))
    divider = "-+-".join("-" * width for width in widths)
    body = [
        " | ".join(value.ljust(widths[index]) for index, value in enumerate(row))
        for row in rendered_rows
    ]

    return "\n".join([header, divider, *body])


def _cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    return text if len(text) <= 120 else text[:117] + "..."
