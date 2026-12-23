"""
Универсальное состояние транзакций по источникам данных.
Состояние хранится отдельно для каждой пары (MCP-сессия, источник):
несколько клиентов могут держать свои транзакции одновременно.
MCP-инструменты begin/commit/rollback живут в модулях tools/ соответствующих источников.

Вне контекста MCP-запроса (тесты, фоновые задачи) используется общий ключ
"_shared" — поведение как у глобального состояния.
"""
import logging
import time
from typing import Callable, Dict, Optional, Tuple

from data_mcp.core.config import TRANSACTION_IDLE_TIMEOUT

logger = logging.getLogger(__name__)

# Ключ транзакции: (session_id, source)
_TxnKey = Tuple[str, str]
_SHARED_SESSION = "_shared"


class _TxnState:
    """Состояние активной транзакции одной сессии и источника."""

    __slots__ = ("conn", "schema", "started_at")

    def __init__(self, conn, schema: str, started_at: float):
        self.conn = conn
        self.schema = schema
        self.started_at = started_at


# (session_id, source) -> состояние транзакции
_active_txns: Dict[_TxnKey, _TxnState] = {}


def _current_session_id() -> str:
    """
    Возвращает id текущей MCP-сессии или _shared, если контекста нет
    (вызов вне MCP-запроса: тесты, фоновые задачи).
    """
    try:
        from fastmcp.server.dependencies import get_context
        return get_context().session_id or _SHARED_SESSION
    except Exception:
        return _SHARED_SESSION


def _key(source: str) -> _TxnKey:
    return (_current_session_id(), source)


def get_active_connection(source: str):
    """Возвращает активное транзакционное соединение текущей сессии, если есть."""
    state = _active_txns.get(_key(source))
    return state.conn if state else None


def get_active_schema(source: str) -> Optional[str]:
    """Возвращает схему активной транзакции текущей сессии."""
    state = _active_txns.get(_key(source))
    return state.schema if state else None


def clear_transaction(source: str) -> None:
    """
    Сбрасывает состояние транзакции источника для ВСЕХ сессий
    (используется тестами и общей очисткой).
    """
    for key in [k for k in _active_txns if k[1] == source]:
        _active_txns.pop(key, None)


def _rollback_and_close(state: _TxnState) -> None:
    """Тихо откатывает и закрывает соединение транзакции."""
    try:
        state.conn.rollback()
    except Exception:
        pass
    try:
        state.conn.close()
    except Exception:
        pass


def _purge_expired(source: str) -> None:
    """Удаляет (с авто-rollback) просроченные транзакции источника всех сессий."""
    for key in [k for k in _active_txns if k[1] == source]:
        state = _active_txns[key]
        elapsed = time.monotonic() - state.started_at
        if elapsed > TRANSACTION_IDLE_TIMEOUT:
            logger.warning(
                f"Транзакция {state.schema} {key} неактивна {elapsed:.0f}с "
                f"(лимит {TRANSACTION_IDLE_TIMEOUT}с) — авто-rollback"
            )
            _rollback_and_close(state)
            _active_txns.pop(key, None)


def check_txn_idle_timeout(source: str) -> None:
    """
    Проверяет таймаут бездействия транзакции текущей сессии.
    При истечении — авто-rollback и RuntimeError.
    Заодно чистит просроченные транзакции ВСЕХ сессий этого источника
    (клиенты могли отключиться, не сделав commit/rollback).
    """
    key = _key(source)
    state = _active_txns.get(key)
    if state is not None:
        elapsed = time.monotonic() - state.started_at
        if elapsed > TRANSACTION_IDLE_TIMEOUT:
            logger.warning(
                f"Транзакция {state.schema} {key} неактивна {elapsed:.0f}с "
                f"(лимит {TRANSACTION_IDLE_TIMEOUT}с) — авто-rollback"
            )
            _rollback_and_close(state)
            _active_txns.pop(key, None)
            raise RuntimeError("Транзакция отменена по таймауту бездействия")

    # Чужие просроченные транзакции — молча чистим, текущую сессию не трогаем.
    _purge_expired(source)


def start_transaction(source: str, schema: str, connect: Callable) -> str:
    """
    Начинает транзакцию источника для текущей MCP-сессии.
    Если транзакция этой же сессии уже активна — автоматически откатывает её.
    connect() — фабрика соединений с autocommit=False.
    Возвращает имя схемы (как передано вызывающей стороной).
    """
    key = _key(source)
    existing = _active_txns.get(key)
    if existing is not None:
        logger.warning(
            f"Активная транзакция для {existing.schema} {key} — авто-rollback"
        )
        _rollback_and_close(existing)
        _active_txns.pop(key, None)

    conn = connect()
    _active_txns[key] = _TxnState(conn=conn, schema=schema, started_at=time.monotonic())
    logger.info(f"start_transaction: {key} schema={schema}")
    return schema


def commit_transaction(source: str) -> str:
    """
    Фиксирует активную транзакцию текущей сессии и сбрасывает состояние.
    Возвращает имя схемы транзакции.
    """
    key = _key(source)
    state = _active_txns.get(key)
    if state is None:
        raise ValueError("Активной транзакции нет. Сначала вызовите begin_transaction().")

    schema = state.schema
    try:
        state.conn.commit()
    except Exception as e:
        _rollback_and_close(state)
        _active_txns.pop(key, None)
        raise RuntimeError(f"Ошибка фиксации транзакции: {e}")

    try:
        state.conn.close()
    except Exception:
        pass
    _active_txns.pop(key, None)
    return schema


def rollback_transaction(source: str) -> str:
    """
    Откатывает активную транзакцию текущей сессии и сбрасывает состояние.
    Возвращает имя схемы транзакции.
    """
    key = _key(source)
    state = _active_txns.get(key)
    if state is None:
        raise ValueError("Активной транзакции нет. Сначала вызовите begin_transaction().")

    schema = state.schema
    try:
        state.conn.rollback()
    except Exception:
        pass
    try:
        state.conn.close()
    except Exception:
        pass
    _active_txns.pop(key, None)
    return schema