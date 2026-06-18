from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class LlmConfig:
    api_key: str
    base_url: str | None
    model: str


@dataclass(frozen=True)
class DatabaseConfig:
    name: str
    db_type: str
    user: str
    password: str
    dsn: str
    schema: str | None


@dataclass(frozen=True)
class AppConfig:
    llm: LlmConfig
    databases: list[DatabaseConfig]
    max_rows: int
    schema_table_limit: int

    @classmethod
    def from_env(cls) -> "AppConfig":
        load_agent_dotenv()

        api_key = os.getenv("OPENAI_API_KEY", "").strip()

        missing = []
        if not api_key:
            missing.append("OPENAI_API_KEY")
        databases = _load_database_configs()
        if not databases:
            missing.append("至少一组数据库配置")
        if missing:
            raise ValueError("缺少必要配置：" + ", ".join(missing))

        return cls(
            llm=LlmConfig(
                api_key=api_key,
                base_url=os.getenv("OPENAI_BASE_URL", "").strip() or None,
                model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip(),
            ),
            databases=databases,
            max_rows=int(os.getenv("DB_MAX_ROWS", "100")),
            schema_table_limit=int(os.getenv("DB_SCHEMA_TABLE_LIMIT", "80")),
        )


def load_agent_dotenv() -> None:
    env_path = find_agent_env_path()
    if env_path is not None:
        load_dotenv(env_path)
    else:
        load_dotenv()


def find_agent_env_path() -> Path | None:
    candidates = []
    agent_home = os.getenv("DB_AGENT_HOME", "").strip()
    if agent_home:
        candidates.append(Path(agent_home) / ".env")

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent.parent / ".env")
        candidates.append(Path(sys.executable).resolve().parent / ".env")

    candidates.append(Path.cwd() / ".env")
    candidates.append(Path(__file__).resolve().parent.parent / ".env")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _load_database_configs() -> list[DatabaseConfig]:
    names = [name.strip() for name in os.getenv("DB_CONNECTIONS", "").split(",") if name.strip()]
    for discovered_name in _discover_database_names():
        if discovered_name not in names:
            names.append(discovered_name)
    if names:
        configs = []
        errors = []
        for name in names:
            try:
                config = _load_named_database_config(name)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            if config is not None:
                configs.append(config)
        if not configs and errors:
            raise ValueError("；".join(errors))
    else:
        configs = _load_legacy_oracle_config()
    return [config for config in configs if config is not None]


def _discover_database_names() -> list[str]:
    names = []
    for key in os.environ:
        if key.startswith("DB_") and key.endswith("_TYPE"):
            name = key[len("DB_") : -len("_TYPE")].lower()
            if name not in names:
                names.append(name)
    return names


def _load_named_database_config(name: str) -> DatabaseConfig | None:
    prefix = f"DB_{name.upper()}_"
    db_type = os.getenv(prefix + "TYPE", "").strip().lower()
    user = os.getenv(prefix + "USER", "").strip()
    password = os.getenv(prefix + "PASSWORD", "")
    dsn = os.getenv(prefix + "DSN", "").strip()
    schema = os.getenv(prefix + "SCHEMA", "").strip() or None

    if not db_type or not user or not password or not dsn:
        raise ValueError(f"数据库配置 {name} 不完整，需要 TYPE、USER、PASSWORD、DSN")

    return DatabaseConfig(
        name=name,
        db_type=db_type,
        user=user,
        password=password,
        dsn=dsn,
        schema=schema,
    )


def _load_legacy_oracle_config() -> list[DatabaseConfig]:
    user = os.getenv("ORACLE_USER", "").strip()
    password = os.getenv("ORACLE_PASSWORD", "")
    dsn = os.getenv("ORACLE_DSN", "").strip()
    schema = os.getenv("ORACLE_SCHEMA", "").strip() or None

    if not user and not password and not dsn:
        return []
    if not user or not password or not dsn:
        raise ValueError("Oracle 配置不完整，需要 ORACLE_USER、ORACLE_PASSWORD、ORACLE_DSN")

    return [
        DatabaseConfig(
            name="oracle",
            db_type="oracle",
            user=user,
            password=password,
            dsn=dsn,
            schema=schema,
        )
    ]
