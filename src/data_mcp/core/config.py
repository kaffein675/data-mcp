"""
Конфигурация MCP-сервера для подключения к источникам данных.
Поддержка режимов: readonly (default), readwrite.

Переменные могут задаваться через окружение или env-файл DATA_MCP_ENV
(KEY=VALUE на строку); реальные переменные окружения имеют приоритет.
"""
import os
import logging
import sys
from enum import Enum


def _load_env_file(path: str) -> None:
    """
    Загружает переменные из env-файла KEY=VALUE в os.environ,
    не перезаписывая уже заданные переменные окружения.
    Пустые строки и комментарии (#) пропускаются, кавычки обрезаются.
    Файл отсутствует — не ошибка (сервер может запускаться без него).
    """
    if not path:
        return
    expanded = os.path.expanduser(path)
    if not os.path.isfile(expanded):
        print(
            f"Предупреждение: DATA_MCP_ENV={path!r} — файл не найден, "
            "используется только окружение.",
            file=sys.stderr,
        )
        return
    try:
        with open(expanded, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip("\"'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError as e:
        print(
            f"Ошибка: не удалось прочитать env-файл DATA_MCP_ENV={path!r}: {e}",
            file=sys.stderr,
        )
        sys.exit(1)


# Env-файл загружаем ПЕРВЫМ — остальной конфиг читается уже с учётом него.
_load_env_file(os.environ.get("DATA_MCP_ENV", ""))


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

# ==================== PostgreSQL ====================

PG_JDBC_JAR = os.environ.get("POSTGRES_JDBC_JAR")
PG_JDBC_URL = os.environ.get("POSTGRES_JDBC_URL")
PG_USER = os.environ.get("POSTGRES_USER")
PG_PASSWORD = os.environ.get("POSTGRES_PASSWORD")

# ==================== Kafka ====================

KAFKA_BOOTSTRAP_SERVERS = os.environ.get("KAFKA_BOOTSTRAP_SERVERS")
KAFKA_CONSUME_LIMIT = int(os.environ.get("KAFKA_CONSUME_LIMIT", "100"))

# ==================== Сервер (HTTP-транспорт) ====================

MCP_HOST = os.environ.get("MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"
_raw_port = os.environ.get("MCP_PORT", "8000").strip()
try:
    MCP_PORT = int(_raw_port)
except ValueError:
    print(
        f"Ошибка: MCP_PORT={_raw_port!r} — должен быть числом (1–65535)",
        file=sys.stderr,
    )
    sys.exit(1)
if not 1 <= MCP_PORT <= 65535:
    print(
        f"Ошибка: MCP_PORT={MCP_PORT} вне диапазона 1–65535",
        file=sys.stderr,
    )
    sys.exit(1)

# ==================== Режим ====================

mcp_mode = _parse_mode()

# ==================== Пул схем для записи ====================

_raw_schemas = os.environ.get("WRITE_SCHEMAS", "").strip()
WRITE_SCHEMAS: frozenset = frozenset(
    s.upper() for s in _raw_schemas.split(",") if s.upper()
)

_raw_pg_schemas = os.environ.get("POSTGRES_WRITE_SCHEMAS", "").strip()
# PostgreSQL-схемы чувствительны к регистру — не приводим к верхнему регистру.
POSTGRES_WRITE_SCHEMAS: frozenset = frozenset(
    s.strip() for s in _raw_pg_schemas.split(",") if s.strip()
)


def validate_config():
    """
    Проверяет конфигурацию:
    - задан хотя бы один полностью настроенный источник данных;
    - частичная конфигурация источника — предупреждение (источник отключается);
    - для Oracle в readwrite-режиме заданы WRITE_SCHEMAS.
    """
    from data_mcp.core import sources

    # Частично настроенные источники — предупреждаем, но не падаем:
    # переменные могли унаследоваться из окружения (например, ORACLE_PASSWORD).
    for source in sorted(sources.SOURCE_VARS):
        if sources.partially_configured(source):
            missing = sources.missing_vars(source)
            print(
                f"Предупреждение: источник '{source}' настроен неполностью "
                f"(не заданы: {', '.join(missing)}) — источник отключён.",
                file=sys.stderr,
            )

    enabled = sources.enabled_sources()
    if not enabled:
        print(
            "Ошибка: не задан ни один источник данных. "
            "Настройте Oracle (ORACLE_JDBC_JAR, ORACLE_JDBC_URL, ORACLE_USER, "
            "ORACLE_PASSWORD), PostgreSQL (POSTGRES_JDBC_JAR, POSTGRES_JDBC_URL, "
            "POSTGRES_USER, POSTGRES_PASSWORD) или Kafka (KAFKA_BOOTSTRAP_SERVERS).",
            file=sys.stderr,
        )
        sys.exit(1)

    if "oracle" in enabled and mcp_mode.can_write and not WRITE_SCHEMAS:
        print(
            "Ошибка: режим readwrite требует WRITE_SCHEMAS "
            "(например: SCHEMA1,SCHEMA2)",
            file=sys.stderr,
        )
        sys.exit(1)

    logger = logging.getLogger("data_mcp")
    logger.info(
        "Config loaded | mode=%s | sources=%s | write_schemas=%s | http=%s:%s",
        mcp_mode,
        ",".join(sorted(enabled)),
        WRITE_SCHEMAS or "(readonly)",
        MCP_HOST,
        MCP_PORT,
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
