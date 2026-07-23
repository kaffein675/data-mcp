"""
Управление транзакциями: begin, commit, rollback.
Поддерживает группировку DML-операций в одну транзакцию.
"""
import logging
import time
from typing import Optional

import jaydebeapi

from jdbc_oracle_mcp.core.app import mcp
from jdbc_oracle_mcp.core.config import register_write_tool, TRANSACTION_IDLE_TIMEOUT
from jdbc_oracle_mcp.db.connection import get_connection
from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
from jdbc_oracle_mcp.core.security import validate_identifier

logger = logging.getLogger(__name__)

# Module-level состояние транзакции
_active_txn: Optional[jaydebeapi.Connection] = None
_active_txn_schema: Optional[str] = None
_txn_started_at: Optional[float] = None


def get_active_connection() -> Optional[jaydebeapi.Connection]:
    """Возвращает активное транзакционное соединение, если есть."""
    return _active_txn


def get_active_schema() -> Optional[str]:
    """Возвращает схему активной транзакции."""
    return _active_txn_schema


def _clear_transaction():
    """Сбрасывает состояние транзакции."""
    global _active_txn, _active_txn_schema, _txn_started_at
    _active_txn = None
    _active_txn_schema = None
    _txn_started_at = None


def _check_txn_idle_timeout():
    """Проверяет, не истек ли таймаут бездействия транзакции."""
    if _active_txn is not None and _txn_started_at is not None:
        elapsed = time.monotonic() - _txn_started_at
        if elapsed > TRANSACTION_IDLE_TIMEOUT:
            logger.warning(
                f"Транзакция {_active_txn_schema} неактивна {elapsed:.0f}с "
                f"(лимит {TRANSACTION_IDLE_TIMEOUT}с) — авто-rollback"
            )
            try:
                _active_txn.rollback()
            except Exception:
                pass
            try:
                _active_txn.close()
            except Exception:
                pass
            _clear_transaction()
            raise RuntimeError("Транзакция отменена по таймауту бездействия")


@register_write_tool(mcp)
def begin_transaction(schema: str) -> str:
    """
    Начинает новую транзакцию для указанной схемы.

    Все последующие DML-операции (insert_rows, update_rows, delete_rows)
    будут выполняться в рамках этой транзакции, пока не вызван
    commit_transaction() или rollback_transaction().

    Args:
        schema: Имя схемы для транзакции
    """
    global _active_txn, _active_txn_schema, _txn_started_at

    if _active_txn is not None:
        logger.warning(
            f"Активная транзакция для {_active_txn_schema} — авто-rollback"
        )
        try:
            _active_txn.rollback()
        except Exception:
            pass
        try:
            _active_txn.close()
        except Exception:
            pass
        _clear_transaction()

    validate_identifier(schema, "Схема")
    validate_write_schema(schema)

    _active_txn = get_connection(autocommit=False)
    _active_txn_schema = schema.upper()
    _txn_started_at = time.monotonic()

    logger.info(f"begin_transaction: schema={schema}")
    return f"Транзакция начата для схемы {schema.upper()}."


@register_write_tool(mcp)
def commit_transaction() -> str:
    """
    Фиксирует текущую транзакцию.
    Все изменения, выполненные с момента begin_transaction(), будут сохранены.
    """
    global _active_txn, _active_txn_schema

    if _active_txn is None:
        raise ValueError("Активной транзакции нет. Сначала вызовите begin_transaction().")

    schema = _active_txn_schema

    try:
        _active_txn.commit()
    except Exception as e:
        try:
            _active_txn.rollback()
        except Exception:
            pass
        _clear_transaction()
        raise RuntimeError(f"Ошибка фиксации транзакции: {e}")
    finally:
        try:
            _active_txn.close()
        except Exception:
            pass
        _clear_transaction()

    logger.info(f"commit_transaction: schema={schema}")
    return f"Транзакция зафиксирована для схемы {schema}."


@register_write_tool(mcp)
def rollback_transaction() -> str:
    """
    Отменяет текущую транзакцию.
    Все изменения с момента begin_transaction() будут отброшены.
    """
    global _active_txn, _active_txn_schema

    if _active_txn is None:
        raise ValueError("Активной транзакции нет. Сначала вызовите begin_transaction().")

    schema = _active_txn_schema

    try:
        _active_txn.rollback()
    except Exception:
        pass
    finally:
        try:
            _active_txn.close()
        except Exception:
            pass
        _clear_transaction()

    logger.info(f"rollback_transaction: schema={schema}")
    return f"Транзакция отменена для схемы {schema}."
