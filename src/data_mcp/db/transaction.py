"""
Универсальное состояние транзакций по источникам данных.
Состояние хранится отдельно для каждого источника ("oracle", "postgres").
MCP-инструменты begin/commit/rollback живут в модулях tools/ соответствующих источников.
"""
import logging
import time
from typing import Callable, Dict, Optional

from data_mcp.core.config import TRANSACTION_IDLE_TIMEOUT

logger = logging.getLogger(__name__)


class _TxnState:
    """Состояние активной транзакции одного источника."""

    __slots__ = ("conn", "schema", "started_at")

    def __init__(self, conn, schema: str, started_at: float):
        self.conn = conn
        self.schema = schema
        self.started_at = started_at


# source -> состояние транзакции
_active_txns: Dict[str, _TxnState] = {}


def get_active_connection(source: str):
    """Возвращает активное транзакционное соединение источника, если есть."""
    state = _active_txns.get(source)
    return state.conn if state else None


def get_active_schema(source: str) -> Optional[str]:
    """Возвращает схему активной транзакции источника."""
    state = _active_txns.get(source)
    return state.schema if state else None


def clear_transaction(source: str) -> None:
    """Сбрасывает состояние транзакции источника."""
    _active_txns.pop(source, None)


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


def check_txn_idle_timeout(source: str) -> None:
    """
    Проверяет, не истёк ли таймаут бездействия транзакции источника.
    При истечении — авто-rollback и сброс состояния, бросает RuntimeError.
    """
    state = _active_txns.get(source)
    if state is None:
        return
    elapsed = time.monotonic() - state.started_at
    if elapsed > TRANSACTION_IDLE_TIMEOUT:
        logger.warning(
            f"Транзакция {state.schema} ({source}) неактивна {elapsed:.0f}с "
            f"(лимит {TRANSACTION_IDLE_TIMEOUT}с) — авто-rollback"
        )
        _rollback_and_close(state)
        clear_transaction(source)
        raise RuntimeError("Транзакция отменена по таймауту бездействия")


def start_transaction(source: str, schema: str, connect: Callable) -> str:
    """
    Начинает транзакцию источника.
    Если транзакция уже активна — автоматически откатывает её.
    connect() — фабрика соединений с autocommit=False.
    Возвращает имя схемы (как передано вызывающей стороной).
    """
    existing = _active_txns.get(source)
    if existing is not None:
        logger.warning(
            f"Активная транзакция для {existing.schema} ({source}) — авто-rollback"
        )
        _rollback_and_close(existing)
        clear_transaction(source)

    conn = connect()
    _active_txns[source] = _TxnState(conn=conn, schema=schema, started_at=time.monotonic())
    logger.info(f"start_transaction: source={source} schema={schema}")
    return schema


def commit_transaction(source: str) -> str:
    """
    Фиксирует активную транзакцию источника и сбрасывает состояние.
    Возвращает имя схемы транзакции.
    """
    state = _active_txns.get(source)
    if state is None:
        raise ValueError("Активной транзакции нет. Сначала вызовите begin_transaction().")

    schema = state.schema
    try:
        state.conn.commit()
    except Exception as e:
        _rollback_and_close(state)
        clear_transaction(source)
        raise RuntimeError(f"Ошибка фиксации транзакции: {e}")

    try:
        state.conn.close()
    except Exception:
        pass
    clear_transaction(source)
    return schema


def rollback_transaction(source: str) -> str:
    """
    Откатывает активную транзакцию источника и сбрасывает состояние.
    Возвращает имя схемы транзакции.
    """
    state = _active_txns.get(source)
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
    clear_transaction(source)
    return schema