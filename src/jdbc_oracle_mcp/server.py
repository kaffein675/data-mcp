"""
MCP-сервер для Oracle 10g XE через JDBC (JayDeBeApi).
Адаптирован для Apple Silicon + старая БД.

Поддерживает режимы: readonly (default) и readwrite.
JDBC driver должен быть размещён пользователем и указан через ORACLE_JDBC_JAR.
"""
from jdbc_oracle_mcp.config import validate_config, setup_logging
from jdbc_oracle_mcp.app import mcp

# Регистрация инструментов через side-effect импорты
from jdbc_oracle_mcp import reader  # noqa: F401
from jdbc_oracle_mcp import dml  # noqa: F401
from jdbc_oracle_mcp import plsql  # noqa: F401
from jdbc_oracle_mcp import transaction  # noqa: F401


def main():
    validate_config()
    setup_logging()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
