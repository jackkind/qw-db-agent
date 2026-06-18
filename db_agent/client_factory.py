from __future__ import annotations

from db_agent.config import DatabaseConfig
from db_agent.db_clients import DatabaseClient


def create_database_client(config: DatabaseConfig) -> DatabaseClient:
    if config.db_type == "oracle":
        from db_agent.oracle_client import OracleClient

        return OracleClient(config)
    if config.db_type in {"postgres", "postgresql", "pg"}:
        from db_agent.postgres_client import PostgresClient

        return PostgresClient(config)
    if config.db_type == "mysql":
        from db_agent.mysql_client import MySqlClient

        return MySqlClient(config)
    raise ValueError(f"暂不支持数据库类型：{config.db_type}")
