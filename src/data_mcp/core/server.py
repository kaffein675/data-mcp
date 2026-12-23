"""
MCP-сервер для подключения к источникам данных через JDBC (JayDeBeApi).
Адаптирован для Apple Silicon + старая БД.

Поддерживает режимы: readonly (default) и readwrite.
JDBC driver должен быть размещён пользователем и указан через соответствующую переменную.
Инструменты регистрируются только для включённых источников (см. core.sources).
"""
from data_mcp.core.config import validate_config, setup_logging
from data_mcp.core.app import mcp


def _register_tools():
    """
    Регистрирует инструменты только для включённых источников.
    Регистрация происходит через side-effect импорт модулей (@mcp.tool()).
    Возвращает модуль oracle_plsql, если Oracle включён, иначе None.
    """
    from data_mcp.core.sources import enabled_sources

    sources = enabled_sources()

    if "oracle" in sources:
        from data_mcp.tools import oracle_reader, oracle_dml, oracle_plsql  # noqa: F401

    if "postgres" in sources:
        from data_mcp.tools import pg_reader, pg_dml  # noqa: F401

    if "kafka" in sources:
        from data_mcp.tools import kafka_tools  # noqa: F401

    return sources


def main():
    setup_logging()
    validate_config()
    sources = _register_tools()
    if "oracle" in sources:
        from data_mcp.tools import oracle_plsql
        oracle_plsql._init_db_objects()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()