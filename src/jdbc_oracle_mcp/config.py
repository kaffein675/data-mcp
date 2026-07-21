"""
Конфигурация MCP-сервера для Oracle JDBC.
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

# ==================== Режим ====================

mcp_mode = _parse_mode()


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

    logger = logging.getLogger("jdbc_oracle_mcp")
    logger.info(
        "Config loaded | mode=%s | user=%s | url=%s | jar=%s",
        mcp_mode,
        USER,
        JDBC_URL,
        JDBC_JAR,
    )


def register_write_tool(mcp, fn):
    """Регистрирует инструмент только в readwrite режиме."""
    if mcp_mode.can_write:
        return mcp.tool()(fn)
    return fn
