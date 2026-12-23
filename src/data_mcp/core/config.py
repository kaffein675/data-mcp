"""
Конфигурация MCP-сервера — из YAML-файла.

Путь к файлу: переменная DATA_MCP_CONFIG или ~/.config/data-mcp/config.yaml.

Структура файла:

    server:
      host: 127.0.0.1
      port: 8000
    mode: readonly            # readonly | readwrite
    write_schemas: [SCHEMA1]  # Oracle (readwrite)
    postgres_write_schemas: [public]
    sources:                  # см. core.sources.parse_sources
      oracle:
        type: oracle
        jar: /path/ojdbc8.jar
        url: jdbc:oracle:thin:@host:1521:xe
        user: user
        password: pass
    limits:
      default_row_limit: 100
      ...
    settings:
      audit_enabled: true
      ...

Значения читаются при импорте модуля; validate_config() перечитывает
файл при старте сервера (файл мог измениться после импорта).
"""
import os
import logging
import sys
from enum import Enum

import yaml


# ==================== Загрузка YAML-конфига ====================

CONFIG_PATH = os.path.expanduser(
    os.environ.get("DATA_MCP_CONFIG") or "~/.config/data-mcp/config.yaml"
)

_KNOWN_SECTIONS = {"server", "mode", "write_schemas", "postgres_write_schemas",
                   "sources", "limits", "settings"}


def _load_yaml(path: str) -> dict:
    """
    Читает YAML-конфиг. Файл отсутствует — пустой dict (не ошибка:
    сервер не стартует только если нет источников, см. validate_config).
    Битый YAML или не-словарь на верхнем уровне — выход с ошибкой.
    """
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except (OSError, yaml.YAMLError) as e:
        print(f"Ошибка: не удалось прочитать конфиг {path!r}: {e}", file=sys.stderr)
        sys.exit(1)
    if data is None:
        return {}
    if not isinstance(data, dict):
        print(
            f"Ошибка: конфиг {path!r} должен быть словарём (KEY: value), "
            f"получено {type(data).__name__}.",
            file=sys.stderr,
        )
        sys.exit(1)
    return data


_raw_config = _load_yaml(CONFIG_PATH)

# Неизвестные верхнеуровневые секции — предупреждаем (опечатки).
for _section in sorted(_raw_config):
    if _section not in _KNOWN_SECTIONS:
        print(
            f"Предупреждение: неизвестная секция '{_section}' в конфиге "
            f"{CONFIG_PATH!r} — проигнорирована.",
            file=sys.stderr,
        )


class McpMode(str, Enum):
    readonly = "readonly"
    readwrite = "readwrite"

    @property
    def can_write(self) -> bool:
        return self is McpMode.readwrite


def _parse_mode() -> McpMode:
    raw = str(_raw_config.get("mode") or "readonly").strip().lower()
    if not raw:
        return McpMode.readonly
    try:
        return McpMode(raw)
    except ValueError:
        valid = ", ".join(m.value for m in McpMode)
        print(
            f"Ошибка: mode={raw!r} в конфиге {CONFIG_PATH!r} — "
            f"недопустимое значение. Допустимые: {valid}",
            file=sys.stderr,
        )
        sys.exit(1)


# ==================== Источники ====================

# Все включённые источники: {имя: {"type", "name", "config"}}.
SOURCES: dict = {}
# Предупреждения разбора источников (печатает validate_config при старте).
SOURCE_WARNINGS: list = []


def _build_sources() -> tuple:
    from data_mcp.core import sources as _sources
    return _sources.parse_sources(_raw_config.get("sources"))


SOURCES, SOURCE_WARNINGS = _build_sources()


def get_source(name: str = None, type_name: str = None) -> dict:
    """
    Возвращает конфигурацию источника по имени.
    name=None и type_name задан — единственный источник этого типа
    (ошибка, если их несколько: вернёт сообщение со списком имён).
    Бросает RuntimeError с внятным сообщением.
    """
    if name is not None:
        src = SOURCES.get(name)
        if src is None:
            available = ", ".join(sorted(SOURCES)) or "нет"
            raise RuntimeError(
                f"Источник '{name}' не настроен. Доступные источники: {available}."
            )
        return src

    if type_name is not None:
        of_type = {n: s for n, s in SOURCES.items() if s["type"] == type_name}
        if not of_type:
            raise RuntimeError(
                f"Источник типа '{type_name}' не настроен. "
                f"Доступные источники: {', '.join(sorted(SOURCES)) or 'нет'}."
            )
        if len(of_type) > 1:
            names = ", ".join(sorted(of_type))
            raise RuntimeError(
                f"Настроено несколько источников типа '{type_name}': {names}. "
                f"Укажите параметр source явно."
            )
        return next(iter(of_type.values()))

    raise RuntimeError("Не задан ни источник по имени, ни тип.")


def source_config(name: str) -> dict:
    """Config-словарь источника (jar/url/user/password или bootstrap_servers)."""
    return get_source(name)["config"]


# ==================== Лимиты ====================

_limits = _raw_config.get("limits") or {}
if not isinstance(_limits, dict):
    print(
        f"Ошибка: секция 'limits' в конфиге {CONFIG_PATH!r} должна быть словарём.",
        file=sys.stderr,
    )
    sys.exit(1)


def _limit(key: str, default: int) -> int:
    value = _limits.get(key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        print(
            f"Ошибка: limits.{key}={value!r} в конфиге {CONFIG_PATH!r} — "
            f"должно быть целым числом.",
            file=sys.stderr,
        )
        sys.exit(1)


DEFAULT_ROW_LIMIT = _limit("default_row_limit", 100)
INSERT_BATCH_SIZE = _limit("insert_batch_size", 1000)
MAX_WRITE_ROWS = _limit("max_write_rows", 10000)
PLSQL_MAX_OUT_ROWS = _limit("plsql_max_out_rows", 100)
QUERY_TIMEOUT = _limit("query_timeout", 30)
TRANSACTION_IDLE_TIMEOUT = _limit("transaction_idle_timeout", 300)
KAFKA_CONSUME_LIMIT = _limit("kafka_consume_limit", 100)

# ==================== Настройки (аудит, логирование) ====================

_settings = _raw_config.get("settings") or {}
if not isinstance(_settings, dict):
    print(
        f"Ошибка: секция 'settings' в конфиге {CONFIG_PATH!r} должна быть словарём.",
        file=sys.stderr,
    )
    sys.exit(1)


def _flag(key: str, default: bool) -> bool:
    value = _settings.get(key, default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


AUDIT_ENABLED = _flag("audit_enabled", True)
ALLOW_UNRESTRICTED_SQL = _flag("allow_unrestricted_sql", False)
LOG_ENABLED = _flag("log_enabled", False)
AUDIT_LOG_PATH = str(_settings.get("audit_log_path", "mcp_audit.log"))
QUERY_LOG_PATH = str(_settings.get("query_log_path", "mcp_queries.log"))

# ==================== Сервер (HTTP-транспорт) ====================

_server = _raw_config.get("server") or {}
if not isinstance(_server, dict):
    print(
        f"Ошибка: секция 'server' в конфиге {CONFIG_PATH!r} должна быть словарём.",
        file=sys.stderr,
    )
    sys.exit(1)

MCP_HOST = str(_server.get("host") or "127.0.0.1").strip() or "127.0.0.1"
_raw_port = _server.get("port", 8000)
try:
    MCP_PORT = int(_raw_port)
except (TypeError, ValueError):
    print(
        f"Ошибка: server.port={_raw_port!r} в конфиге {CONFIG_PATH!r} — "
        f"должен быть числом (1–65535)",
        file=sys.stderr,
    )
    sys.exit(1)
if not 1 <= MCP_PORT <= 65535:
    print(
        f"Ошибка: server.port={MCP_PORT} вне диапазона 1–65535",
        file=sys.stderr,
    )
    sys.exit(1)

# ==================== Режим ====================

mcp_mode = _parse_mode()

# ==================== Пулы схем для записи ====================


def _schema_list(key: str, upper: bool) -> frozenset:
    raw = _raw_config.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        print(
            f"Ошибка: {key} в конфиге {CONFIG_PATH!r} должен быть списком.",
            file=sys.stderr,
        )
        sys.exit(1)
    items = [str(s).strip() for s in raw if str(s).strip()]
    return frozenset(s.upper() for s in items) if upper else frozenset(items)


# Oracle-схемы traditionally в верхнем регистре; PG — регистрозависимы.
WRITE_SCHEMAS: frozenset = _schema_list("write_schemas", upper=True)
POSTGRES_WRITE_SCHEMAS: frozenset = _schema_list("postgres_write_schemas", upper=False)


def validate_config():
    """
    Проверяет конфигурацию:
    - перечитывает YAML-файл (мог измениться после импорта модуля);
    - печатает предупреждения разбора источников;
    - требует хотя бы один включённый источник;
    - для Oracle в readwrite-режиме требует write_schemas.
    """
    global _raw_config, SOURCES, SOURCE_WARNINGS

    _raw_config = _load_yaml(CONFIG_PATH)
    from data_mcp.core import sources
    SOURCES, SOURCE_WARNINGS = sources.parse_sources(_raw_config.get("sources"))

    for warning in SOURCE_WARNINGS:
        print(f"Предупреждение: {warning}", file=sys.stderr)

    if not SOURCES:
        print(
            f"Ошибка: в конфиге {CONFIG_PATH} нет ни одного включённого источника. "
            "Добавьте секцию sources, например:\n"
            "  sources:\n"
            "    oracle:\n"
            "      type: oracle\n"
            "      jar: /path/ojdbc8.jar\n"
            "      url: jdbc:oracle:thin:@host:1521:xe\n"
            "      user: user\n"
            "      password: pass",
            file=sys.stderr,
        )
        sys.exit(1)

    has_oracle = any(s["type"] == "oracle" for s in SOURCES.values())
    if has_oracle and mcp_mode.can_write and not WRITE_SCHEMAS:
        print(
            "Ошибка: режим readwrite требует write_schemas "
            "(список схем Oracle в конфиге, например: [SCHEMA1, SCHEMA2])",
            file=sys.stderr,
        )
        sys.exit(1)

    logger = logging.getLogger("data_mcp")
    logger.info(
        "Config loaded | file=%s | mode=%s | sources=%s | write_schemas=%s | http=%s:%s",
        CONFIG_PATH,
        mcp_mode,
        ",".join(sorted(SOURCES)),
        WRITE_SCHEMAS or "(readonly)",
        MCP_HOST,
        MCP_PORT,
    )


def setup_logging():
    """
    Настраивает файловое логирование запросов.
    Если settings.log_enabled=false (по умолчанию) — no-op, логи не пишутся.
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