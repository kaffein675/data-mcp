"""
Защита и безопасность: валидация, аудит, таймауты, dry-run.
"""
import re
import logging
import threading
import functools
import traceback
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from data_mcp.core.config import QUERY_TIMEOUT, AUDIT_ENABLED, AUDIT_LOG_PATH, LOG_ENABLED

logger = logging.getLogger(__name__)

# ==================== ВАЛИДАЦИЯ ИДЕНТИФИКАТОРОВ ====================

_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]{0,29}$")

# Правила идентификаторов PostgreSQL: 1-63 символа,
# буквы/цифры/подчёркивание, не начинается с цифры.
_PG_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def validate_identifier(name: str, label: str = "Имя") -> None:
    """Проверяет, что имя соответствует правилам Oracle."""
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(
            f"Недопустимый идентификатор '{name}'. "
            f"{label} должен содержать 1-30 символов, начинаться с буквы."
        )


def validate_pg_identifier(name: str, label: str = "Имя") -> None:
    """Проверяет, что имя соответствует правилам PostgreSQL."""
    if not _PG_IDENTIFIER_RE.match(name):
        raise ValueError(
            f"Недопустимый идентификатор '{name}'. "
            f"{label} должен содержать 1-63 символа "
            f"(буквы, цифры, подчёркивание), начинаться с буквы или подчёркивания."
        )


# ==================== ОПАСНЫЕ SQL-ОПЕРАЦИИ ====================

# Используется read-only инструментами (Oracle и PostgreSQL)
# для блокировки DML/DDL внутри "SELECT"-запросов.
DANGEROUS_SQL_RE = re.compile(
    r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|'
    r'MERGE|REVOKE|RENAME|COPY)\b|EXECUTE\s+IMMEDIATE',
    re.IGNORECASE,
)


# ==================== АУДИТ ====================

_audit_logger = logging.getLogger("mcp_audit")
_audit_logger.setLevel(logging.INFO)
_audit_logger.propagate = False

# Файл аудита создаётся только если логи включены (LOG_ENABLED) и аудит не выключен.
if LOG_ENABLED and AUDIT_ENABLED and not _audit_logger.handlers:
    _audit_handler = logging.FileHandler(AUDIT_LOG_PATH, encoding="utf-8")
    _audit_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    )
    _audit_logger.addHandler(_audit_handler)


def _sanitize_params(params: Any) -> str:
    """
    Санитайзит параметры для логирования аудита.

    Обрабатывает ТОЛЬКО плоские dict (str -> value).
    Вложенные dict/list не рекурсируются — их значения логируются как-есть.
    """
    if isinstance(params, dict):
        sanitized = {}
        for k, v in params.items():
            kl = k.lower()
            if "password" in kl or "passwd" in kl or "secret" in kl:
                sanitized[k] = "****"
            else:
                sanitized[k] = v
        return str(sanitized)
    return str(params)


def audit_action(func: Callable) -> Callable:
    """
    Декоратор: логирует вызов DML/PLSQL-операции.
    Логирует: функцию, аргументы (без паролей), результат или ошибку.
    Пустой no-op если LOG_ENABLED=False или AUDIT_ENABLED=False.
    """
    if not (LOG_ENABLED and AUDIT_ENABLED):
        return func

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        param_str = _sanitize_params(kwargs)
        _audit_logger.info(f"[START] {func.__name__} | params={param_str} | t={ts}")

        try:
            result = func(*args, **kwargs)
            _audit_logger.info(
                f"[OK]    {func.__name__} | result={result[:200]} | t={ts}"
            )
            return result
        except Exception as e:
            _audit_logger.info(
                f"[ERROR] {func.__name__} | error={e} | t={ts}"
            )
            raise

    return wrapper


# ==================== ТАЙМАУТЫ ====================

class QueryTimeoutError(TimeoutError):
    """Запрос превысил QUERY_TIMEOUT."""
    pass


def query_timeout(func: Callable) -> Callable:
    """
    Декоратор: прерывает выполнение, если операция заняла больше QUERY_TIMEOUT секунд.
    Использует threading.Timer для кросс-платформенности.
    """
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        result = [None]
        error = [None]
        done = threading.Event()

        def target():
            try:
                result[0] = func(*args, **kwargs)
            except Exception as e:
                error[0] = e
            finally:
                done.set()

        worker = threading.Thread(target=target, daemon=True)
        worker.start()

        if not done.wait(timeout=QUERY_TIMEOUT):
            _audit_logger.info(
                f"[TIMEOUT] {func.__name__} exceeded {QUERY_TIMEOUT}s | params={_sanitize_params(kwargs)}"
            )
            worker.join(timeout=10)
            if worker.is_alive():
                logger.warning(
                    f"Worker thread for {func.__name__} did not terminate within 10s "
                    f"after timeout — connection may leak until JVM GC"
                )
            raise QueryTimeoutError(
                f"Запрос превысил лимит времени ({QUERY_TIMEOUT} сек). "
                f"Увеличьте QUERY_TIMEOUT или оптимизируйте запрос."
            )

        if error[0] is not None:
            raise error[0]
        return result[0]

    return wrapper


# ==================== DRY-RUN ====================

def dry_run_result(operation: str, sql: str, params: Any) -> str:
    """
    Формирует ответ для dry-run режима.
    Показывает SQL и параметры без выполнения.
    """
    return (
        f"DRY RUN (запрос не выполнен):\n\n"
        f"**Операция:** {operation}\n"
        f"**SQL:**\n```\n{sql}\n```\n"
        f"**Параметры:** {params}"
    )
