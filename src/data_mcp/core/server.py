"""
MCP-сервер для подключения к источникам данных через JDBC (JayDeBeApi).
Адаптирован для Apple Silicon + старая БД.

Поддерживает режимы: readonly (default) и readwrite.
JDBC driver должен быть размещён пользователем и указан через соответствующую переменную.
"""
from data_mcp.core.config import validate_config, setup_logging
from data_mcp.core.app import mcp

# Регистрация инструментов через side-effect импорты
from data_mcp.tools import reader  # noqa: F401
from data_mcp.tools import dml  # noqa: F401
from data_mcp.tools import plsql  # noqa: F401
from data_mcp.db import transaction  # noqa: F401


def main():
    setup_logging()
    validate_config()
    plsql._init_db_objects()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
