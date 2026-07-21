"""
Управление транзакциями: begin, commit, rollback.
Поддерживает группировку DML-операций в одну транзакцию.
"""
import logging
from typing import Optional

import jaydebeapi

from jdbc_oracle_mcp.app import mcp
from jdbc_oracle_mcp.config import (
    JDBC_JAR,
    JDBC_URL,
    USER,
    PASSWORD,
    register_write_tool,
)
from jdbc_oracle_mcp.schema_pool import validate_write_schema
from jdbc_oracle_mcp.security import validate_identifier

logger = logging.getLogger(__name__)

# Module-level состояние транзакции
_active_txn: Optional[jaydebeapi.Connection] = None
_active_txn_schema: Optional[str] = None


def get_active_connection() -> Optional[jaydebeapi.Connection]:
    """Возвращает активное транзакционное соединение, если есть."""
    return _active_txn


def get_active_schema() -> Optional[str]:
    """Возвращает схему активной транзакции."""
    return _active_txn_schema


def _clear_transaction():
    """Сбрасывает состояние транзакции."""
    global _active_txn, _active_txn_schema
    _active_txn = None
    _active_txn_schema = None


def _create_connection() -> jaydebeapi.Connection:
    """Создает новое соединение с autocommit=False."""
    props = {
        "user": USER,
        "password": PASSWORD,
        "oracle.jdbc.timezoneAsRegion": "false",
    }
    conn = jaydebeapi.connect(
        "oracle.jdbc.OracleDriver",
        JDBC_URL,
        props,
        JDBC_JAR,
    )
    conn.autocommit = False
    return conn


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
    global _active_txn, _active_txn_schema

    if _active_txn is not None:
        raise ValueError(
            f"Транзакция уже активна для схемы {_active_txn_schema}. "
            f"Сначала выполните commit_transaction() или rollback_transaction()."
        )

    validate_identifier(schema, "Схема")
    validate_write_schema(schema)

    _active_txn = _create_connection()
    _active_txn_schema = schema.upper()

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
