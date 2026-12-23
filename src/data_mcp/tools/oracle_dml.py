"""
DML-инструменты для Oracle: INSERT, UPDATE, DELETE.
Регистрируются только в readwrite-режиме.
Поддержка транзакций, dry-run, аудита и таймаутов.
"""
import logging
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple

from data_mcp.core.app import mcp
from data_mcp.core.config import (
    register_write_tool,
    INSERT_BATCH_SIZE,
    MAX_WRITE_ROWS,
)
from data_mcp.db.connection import get_connection
from data_mcp.core.utils import table_exists, get_columns
from data_mcp.db.schema_pool import validate_write_schema
from data_mcp.core.security import (
    validate_identifier,
    audit_action,
    query_timeout,
    dry_run_result,
)
from data_mcp.db.transaction import (
    get_active_connection,
    get_active_schema,
    clear_transaction,
    check_txn_idle_timeout,
    start_transaction,
    commit_transaction,
    rollback_transaction,
)

logger = logging.getLogger(__name__)

_SOURCE = "oracle"


def _txn_source(source: Optional[str]) -> str:
    """Ключ транзакции: дефолтный источник — "oracle", именованный — "oracle:<имя>"."""
    return _SOURCE if source is None else f"{_SOURCE}:{source}"


def _get_dml_connection(source: Optional[str] = None):
    """
    Возвращает (connection, in_transaction).
    Если есть активная транзакция — возвращает её соединение.
    """
    txn_key = _txn_source(source)
    check_txn_idle_timeout(txn_key)
    active = get_active_connection(txn_key)
    if active is not None:
        return active, True
    return get_connection(source, autocommit=False), False


def _finish_operation(conn, in_transaction: bool, success: bool, source: Optional[str] = None):
    """
    Завершает операцию: commit/rollback + close (только если не в транзакции).
    При ошибке внутри транзакции — rollback + сброс состояния.
    """
    if in_transaction:
        if not success:
            try:
                conn.rollback()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
            clear_transaction(_txn_source(source))
            logger.warning("Транзакция отменена из-за ошибки в DML-операции.")
    else:
        if success:
            conn.commit()
        else:
            conn.rollback()
        conn.close()


@contextmanager
def _dml_context(schema: str, table: str, source: Optional[str] = None):
    """
    Общий контекст для DML-операций: валидация, подключение, проверка таблицы.
    Yield: (conn, table_cols_upper, in_transaction).
    Автоматически завершает операцию при ошибке.
    """
    validate_identifier(schema, "Схема")
    validate_identifier(table, "Таблица")
    validate_write_schema(schema)

    conn, in_transaction = _get_dml_connection(source)
    txn_key = _txn_source(source)

    if get_active_schema(txn_key) and schema.upper() != get_active_schema(txn_key):
        if in_transaction:
            raise ValueError(
                f"Схема '{schema}' не совпадает со схемой активной транзакции "
                f"'{get_active_schema(txn_key)}'. Используйте одну схему в транзакции."
            )

    try:
        if not table_exists(conn, schema, table):
            raise ValueError(f"Таблица {schema.upper()}.{table.upper()} не найдена.")
        table_cols = get_columns(conn, schema, table)
        table_cols_upper = {c.upper(): c for c in table_cols}
        yield conn, table_cols_upper, in_transaction
    except Exception:
        _finish_operation(conn, in_transaction, success=False, source=source)
        raise


# ==================== INSERT ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def oracle_insert_rows(
    schema: str,
    table: str,
    data: List[Dict[str, Any]],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Вставляет строки в таблицу Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        data: Массив объектов, где ключи — имена колонок, значения — данные.
              Пример: [{"ID": 1, "NAME": "Test"}, {"ID": 2, "NAME": "Test2"}]
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not data:
        return "Нет данных для вставки."

    if len(data) > INSERT_BATCH_SIZE:
        return f"Превышен лимит вставки: {len(data)} > {INSERT_BATCH_SIZE}."

    try:
        with _dml_context(schema, table, source) as (conn, table_cols_upper, in_transaction):
            # Нормализация колонок
            normalized_rows = []
            for row in data:
                norm = {}
                for key, val in row.items():
                    key_upper = key.upper()
                    if key_upper not in table_cols_upper:
                        raise ValueError(
                            f"Колонка '{key}' отсутствует в таблице {schema}.{table}. "
                            f"Допустимые: {', '.join(table_cols_upper.values())}"
                        )
                    norm[key_upper] = val
                normalized_rows.append(norm)

            # Единый список колонок
            all_keys = []
            seen = set()
            for row in normalized_rows:
                for k in row.keys():
                    if k not in seen:
                        all_keys.append(k)
                        seen.add(k)

            sql_cols = [table_cols_upper[k] for k in all_keys]

            if len(normalized_rows) == 1:
                row = normalized_rows[0]
                placeholders = ", ".join(["?" for _ in all_keys])
                values = [row.get(k) for k in all_keys]
                sql = (
                    f"INSERT INTO {schema.upper()}.{table.upper()} "
                    f"({', '.join(sql_cols)}) VALUES ({placeholders})"
                )
            else:
                parts = []
                values = []
                for row in normalized_rows:
                    ph = ", ".join(["?" for _ in all_keys])
                    parts.append(
                        f"INTO {schema.upper()}.{table.upper()} "
                        f"({', '.join(sql_cols)}) VALUES ({ph})"
                    )
                    values.extend([row.get(k) for k in all_keys])
                sql = "INSERT ALL\n" + "\n".join(parts) + "\nSELECT 1 FROM DUAL"

            if dry_run:
                return dry_run_result("INSERT", sql, values)

            curs = conn.cursor()
            curs.execute(sql, values)
            count = curs.rowcount
            curs.close()

            _finish_operation(conn, in_transaction, success=True, source=source)
            logger.info(f"oracle_insert_rows: {count} row(s) into {schema}.{table}")
            return f"Вставлено {count} строк в {schema.upper()}.{table.upper()}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"oracle_insert_rows error: {e}")
        raise RuntimeError(f"Ошибка вставки: {e}")


# ==================== UPDATE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def oracle_update_rows(
    schema: str,
    table: str,
    values: Dict[str, Any],
    where: Dict[str, Any],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Обновляет строки в таблице Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        values: Объект с колонками и новыми значениями. Пример: {"STATUS": "ACTIVE"}
        where: Объект с условиями фильтрации. Пример: {"ID": 5, "STATUS": "INACTIVE"}
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not values:
        return "Нет данных для обновления."

    if not where:
        raise ValueError("WHERE-условие обязательно для UPDATE.")

    try:
        with _dml_context(schema, table, source) as (conn, table_cols_upper, in_transaction):
            # SET-пары
            set_pairs = []
            set_params = []
            for key, val in values.items():
                key_upper = key.upper()
                if key_upper not in table_cols_upper:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                set_pairs.append(f"{table_cols_upper[key_upper]} = ?")
                set_params.append(val)

            # WHERE-условия
            where_parts = []
            where_params = []
            for key, val in where.items():
                key_upper = key.upper()
                if key_upper not in table_cols_upper:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                where_parts.append(f"{table_cols_upper[key_upper]} = ?")
                where_params.append(val)

            sql = (
                f"UPDATE {schema.upper()}.{table.upper()} "
                f"SET {', '.join(set_pairs)} "
                f"WHERE {' AND '.join(where_parts)}"
            )
            all_params = set_params + where_params

            if dry_run:
                return dry_run_result("UPDATE", sql, all_params)

            curs = conn.cursor()
            curs.execute(sql, all_params)
            count = curs.rowcount
            curs.close()

            if count > MAX_WRITE_ROWS:
                _finish_operation(conn, in_transaction, success=False, source=source)
                raise ValueError(
                    f"Превышен лимит затронутых строк: {count} > {MAX_WRITE_ROWS}. "
                    f"Уточните WHERE-условие."
                )

            _finish_operation(conn, in_transaction, success=True, source=source)
            logger.info(f"oracle_update_rows: {count} row(s) in {schema}.{table}")
            return f"Обновлено {count} строк в {schema.upper()}.{table.upper()}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"oracle_update_rows error: {e}")
        raise RuntimeError(f"Ошибка обновления: {e}")


# ==================== DELETE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def oracle_delete_rows(
    schema: str,
    table: str,
    where: Dict[str, Any],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Удаляет строки из таблицы Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        where: Объект с условиями фильтрации. Пример: {"ID": 5}
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not where:
        raise ValueError("WHERE-условие обязательно для DELETE.")

    try:
        with _dml_context(schema, table, source) as (conn, table_cols_upper, in_transaction):
            where_parts = []
            where_params = []
            for key, val in where.items():
                key_upper = key.upper()
                if key_upper not in table_cols_upper:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                where_parts.append(f"{table_cols_upper[key_upper]} = ?")
                where_params.append(val)

            sql = (
                f"DELETE FROM {schema.upper()}.{table.upper()} "
                f"WHERE {' AND '.join(where_parts)}"
            )

            if dry_run:
                return dry_run_result("DELETE", sql, where_params)

            curs = conn.cursor()
            curs.execute(sql, where_params)
            count = curs.rowcount
            curs.close()

            if count > MAX_WRITE_ROWS:
                _finish_operation(conn, in_transaction, success=False, source=source)
                raise ValueError(
                    f"Превышен лимит затронутых строк: {count} > {MAX_WRITE_ROWS}. "
                    f"Уточните WHERE-условие."
                )

            _finish_operation(conn, in_transaction, success=True, source=source)
            logger.info(f"oracle_delete_rows: {count} row(s) from {schema}.{table}")
            return f"Удалено {count} строк из {schema.upper()}.{table.upper()}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"oracle_delete_rows error: {e}")
        raise RuntimeError(f"Ошибка удаления: {e}")


# ==================== ТРАНЗАКЦИИ ====================

@register_write_tool(mcp)
def oracle_begin_transaction(schema: str, source: Optional[str] = None) -> str:
    """
    Начинает новую транзакцию для указанной схемы Oracle.

    Все последующие DML-операции (oracle_insert_rows, oracle_update_rows,
    oracle_delete_rows) будут выполняться в рамках этой транзакции,
    пока не вызван oracle_commit_transaction() или oracle_rollback_transaction().

    Args:
        schema: Имя схемы для транзакции
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    validate_identifier(schema, "Схема")
    validate_write_schema(schema)

    start_transaction(
        _txn_source(source), schema.upper(),
        lambda: get_connection(source, autocommit=False),
    )
    return f"Транзакция начата для схемы {schema.upper()}."


@register_write_tool(mcp)
def oracle_commit_transaction(source: Optional[str] = None) -> str:
    """
    Фиксирует текущую транзакцию Oracle.
    Все изменения, выполненные с момента oracle_begin_transaction(), будут сохранены.

    Args:
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    schema = commit_transaction(_txn_source(source))
    logger.info(f"oracle_commit_transaction: schema={schema}")
    return f"Транзакция зафиксирована для схемы {schema}."


@register_write_tool(mcp)
def oracle_rollback_transaction(source: Optional[str] = None) -> str:
    """
    Отменяет текущую транзакцию Oracle.
    Все изменения с момента oracle_begin_transaction() будут отброшены.

    Args:
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    schema = rollback_transaction(_txn_source(source))
    logger.info(f"oracle_rollback_transaction: schema={schema}")
    return f"Транзакция отменена для схемы {schema}."
