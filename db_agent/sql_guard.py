from __future__ import annotations

import re


class SqlGuardError(ValueError):
    pass


FORBIDDEN_WORDS = {
    "alter",
    "begin",
    "call",
    "comment",
    "commit",
    "create",
    "delete",
    "drop",
    "exec",
    "execute",
    "grant",
    "insert",
    "merge",
    "revoke",
    "rollback",
    "truncate",
    "update",
}


def ensure_readonly_sql(sql: str, max_rows: int, db_type: str = "oracle") -> str:
    cleaned = _normalize_sql(sql)
    _reject_forbidden_tokens(cleaned)
    if not _starts_with_readonly_keyword(cleaned):
        raise SqlGuardError("只允许 SELECT/WITH 查询")
    if _contains_for_update(cleaned):
        raise SqlGuardError("不允许 SELECT FOR UPDATE")

    if _has_row_limit(cleaned):
        return cleaned

    if db_type == "mysql":
        return f"{cleaned} limit {max_rows}"
    return f"{cleaned} fetch first {max_rows} rows only"


def _normalize_sql(sql: str) -> str:
    cleaned = sql.strip()
    if not cleaned:
        raise SqlGuardError("SQL 不能为空")

    cleaned = cleaned.rstrip(";").strip()
    if ";" in cleaned:
        raise SqlGuardError("不允许多语句 SQL")
    if re.search(r"(--|/\*)", cleaned):
        raise SqlGuardError("不允许 SQL 注释")
    return cleaned


def _reject_forbidden_tokens(sql: str) -> None:
    tokens = {token.lower() for token in re.findall(r"[A-Za-z_]+", sql)}
    forbidden = sorted(tokens & FORBIDDEN_WORDS)
    if forbidden:
        raise SqlGuardError("包含禁止关键字：" + ", ".join(forbidden))


def _starts_with_readonly_keyword(sql: str) -> bool:
    return re.match(r"^\s*(select|with)\b", sql, flags=re.IGNORECASE) is not None


def _contains_for_update(sql: str) -> bool:
    return re.search(r"\bfor\s+update\b", sql, flags=re.IGNORECASE) is not None


def _has_row_limit(sql: str) -> bool:
    return (
        re.search(r"\bfetch\s+(first|next)\s+\d+\s+rows?\s+only\b", sql, flags=re.IGNORECASE)
        is not None
        or re.search(r"\brownum\s*(<=|<)\s*\d+\b", sql, flags=re.IGNORECASE) is not None
        or re.search(r"\blimit\s+\d+\b", sql, flags=re.IGNORECASE) is not None
    )
