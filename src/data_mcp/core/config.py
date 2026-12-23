"""
Конфигурация MCP-сервера для подключения к источникам данных.
Поддержка режимов: readonly (default), readwrite.
"""
import os
import logging
import sys
from enum import Enum


class McpMode(str, Enum):
    readonly = "readonly"
    readwrite = "readwrite"

    @property
    def can_write(self) -> bool:
        return self is McpMode.readwrite


def _parse_mode() -> McpMode:
    raw = os.environ.get("MCP_MODE", "readonly").strip().lower()
    if not raw:
        return McpMode.readonly
    try:
        return McpMode(raw)
    except ValueError:
        valid = ", ".join(m.value for m in McpMode)
        print(
            f"Ошибка: MCP_MODE={raw!r} — недопустимое значение. "
            f"Допустимые: {valid}",
            file=sys.stderr,
        )
        sys.exit(1)


# ==================== JDBC ====================

JDBC_JAR = os.environ.get("ORACLE_JDBC_JAR")
JDBC_URL = os.environ.get("ORACLE_JDBC_URL")
USER = os.environ.get("ORACLE_USER")
PASSWORD = os.environ.get("ORACLE_PASSWORD")
DEFAULT_ROW_LIMIT = int(os.environ.get("DEFAULT_ROW_LIMIT", "100"))
INSERT_BATCH_SIZE = int(os.environ.get("INSERT_BATCH_SIZE", "1000"))
MAX_WRITE_ROWS = int(os.environ.get("MAX_WRITE_ROWS", "10000"))
PLSQL_MAX_OUT_ROWS = int(os.environ.get("PLSQL_MAX_OUT_ROWS", "100"))
QUERY_TIMEOUT = int(os.environ.get("QUERY_TIMEOUT", "30"))
TRANSACTION_IDLE_TIMEOUT = int(os.environ.get("TRANSACTION_IDLE_TIMEOUT", "300"))
AUDIT_ENABLED = os.environ.get("AUDIT_ENABLED", "true").lower() in ("true", "1", "yes")
ALLOW_UNRESTRICTED_SQL = os.environ.get("ALLOW_UNRESTRICTED_SQL", "false").lower() in ("true", "1", "yes")
LOG_ENABLED = os.environ.get("LOG_ENABLED", "false").lower() in ("true", "1", "yes")
AUDIT_LOG_PATH = os.environ.get("AUDIT_LOG_PATH", "mcp_audit.log")
QUERY_LOG_PATH = os.environ.get("QUERY_LOG_PATH", "mcp_queries.log")

# ==================== Режим ====================

mcp_mode = _parse_mode()

# ==================== Пул схем для записи ====================

_raw_schemas = os.environ.get("WRITE_SCHEMAS", "").strip()
WRITE_SCHEMAS: frozenset = frozenset(
    s.upper() for s in _raw_schemas.split(",") if s.upper()
)


def validate_config():
    """Проверяет обязательные переменные окружения."""
    missing = []
    for name, val in [
        ("ORACLE_JDBC_JAR", JDBC_JAR),
        ("ORACLE_JDBC_URL", JDBC_URL),
        ("ORACLE_USER", USER),
        ("ORACLE_PASSWORD", PASSWORD),
    ]:
        if not val:
            missing.append(name)

    if missing:
        print(
            f"Ошибка: не заданы переменные окружения: {', '.join(missing)}",
            file=sys.stderr,
        )
        sys.exit(1)

    if mcp_mode.can_write and not WRITE_SCHEMAS:
        print(
            "Ошибка: режим readwrite требует WRITE_SCHEMAS "
            "(например: SCHEMA1,SCHEMA2)",
            file=sys.stderr,
        )
        sys.exit(1)

    logger = logging.getLogger("data_mcp")
    logger.info(
        "Config loaded | mode=%s | write_schemas=%s | user=%s | url=%s | jar=%s",
        mcp_mode,
        WRITE_SCHEMAS or "(readonly)",
        USER,
        JDBC_URL,
        JDBC_JAR,
    )


def setup_logging():
    """
    Настраивает файловое логирование запросов.
    Если LOG_ENABLED=false (по умолчанию) — no-op, логи не пишутся.
    """
    if not LOG_ENABLED:
        return
    logger = logging.getLogger("data_mcp")
    logger.setLevel(logging.INFO)
    handler = logging.FileHandler(QUERY_LOG_PATH, encoding="utf-8")
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    ))
    logger.addHandler(handler)
    logger.propagate = False


def register_write_tool(mcp):
    """Декоратор-фабрика: регистрирует инструмент только в readwrite режиме."""
    def decorator(fn):
        if mcp_mode.can_write:
            return mcp.tool()(fn)
        return fn
    return decorator
