"""
DML-инструменты для PostgreSQL: INSERT, UPDATE, DELETE, транзакции.
Регистрируются только в readwrite-режиме.
Поддержка транзакций, dry-run, аудита и таймаутов.
"""
import logging
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from data_mcp.core.app import mcp
from data_mcp.core.config import (
    register_write_tool,
    INSERT_BATCH_SIZE,
    MAX_WRITE_ROWS,
)
from data_mcp.db.postgres import get_connection, table_exists, get_columns
from data_mcp.db.schema_pool import validate_pg_write_schema
from data_mcp.core.security import (
    validate_pg_identifier,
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

_SOURCE = "postgres"


def _txn_source(source: Optional[str]) -> str:
    """Ключ транзакции: дефолтный источник — "postgres", именованный — "postgres:<имя>"."""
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
    Yield: (conn, col_map, in_transaction), где col_map —
    {имя_колонки_в_нижнем_регистре: реальное_имя_колонки}.
    Автоматически завершает операцию при ошибке.
    """
    validate_pg_identifier(schema, "Схема")
    validate_pg_identifier(table, "Таблица")
    validate_pg_write_schema(schema)

    conn, in_transaction = _get_dml_connection(source)
    txn_key = _txn_source(source)

    if get_active_schema(txn_key) and schema != get_active_schema(txn_key):
        if in_transaction:
            raise ValueError(
                f"Схема '{schema}' не совпадает со схемой активной транзакции "
                f"'{get_active_schema(txn_key)}'. Используйте одну схему в транзакции."
            )

    try:
        if not table_exists(conn, schema, table):
            raise ValueError(f"Таблица {schema}.{table} не найдена.")
        table_cols = get_columns(conn, schema, table)
        # Регистронезависимый поиск колонок (PG-колонки обычно в нижнем регистре)
        col_map = {c.lower(): c for c in table_cols}
        yield conn, col_map, in_transaction
    except Exception:
        _finish_operation(conn, in_transaction, success=False, source=source)
        raise


# ==================== INSERT ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def pg_insert_rows(
    schema: str,
    table: str,
    data: List[Dict[str, Any]],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Вставляет строки в таблицу PostgreSQL.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        data: Массив объектов, где ключи — имена колонок, значения — данные.
              Пример: [{"id": 1, "name": "Test"}, {"id": 2, "name": "Test2"}]
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not data:
        return "Нет данных для вставки."

    if len(data) > INSERT_BATCH_SIZE:
        return f"Превышен лимит вставки: {len(data)} > {INSERT_BATCH_SIZE}."

    try:
        with _dml_context(schema, table, source) as (conn, col_map, in_transaction):
            # Нормализация колонок (регистронезависимо)
            normalized_rows = []
            for row in data:
                norm = {}
                for key, val in row.items():
                    key_lower = key.lower()
                    if key_lower not in col_map:
                        raise ValueError(
                            f"Колонка '{key}' отсутствует в таблице {schema}.{table}. "
                            f"Допустимые: {', '.join(col_map.values())}"
                        )
                    norm[key_lower] = val
                normalized_rows.append(norm)

            # Единый список колонок
            all_keys = []
            seen = set()
            for row in normalized_rows:
                for k in row.keys():
                    if k not in seen:
                        all_keys.append(k)
                        seen.add(k)

            sql_cols = [col_map[k] for k in all_keys]
            placeholders = ", ".join(["?" for _ in all_keys])

            # Множественная вставка через VALUES (...), (...)
            value_groups = []
            values = []
            for row in normalized_rows:
                value_groups.append(f"({placeholders})")
                values.extend(row.get(k) for k in all_keys)

            sql = (
                f"INSERT INTO {schema}.{table} "
                f"({', '.join(sql_cols)}) VALUES "
                + ", ".join(value_groups)
            )

            if dry_run:
                return dry_run_result("INSERT", sql, values)

            curs = conn.cursor()
            curs.execute(sql, values)
            count = curs.rowcount
            curs.close()

            _finish_operation(conn, in_transaction, success=True, source=source)
            logger.info(f"pg_insert_rows: {count} row(s) into {schema}.{table}")
            return f"Вставлено {count} строк в {schema}.{table}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"pg_insert_rows error: {e}")
        raise RuntimeError(f"Ошибка вставки: {e}")


# ==================== UPDATE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def pg_update_rows(
    schema: str,
    table: str,
    values: Dict[str, Any],
    where: Dict[str, Any],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Обновляет строки в таблице PostgreSQL.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        values: Объект с колонками и новыми значениями. Пример: {"status": "ACTIVE"}
        where: Объект с условиями фильтрации. Пример: {"id": 5}
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not values:
        return "Нет данных для обновления."

    if not where:
        raise ValueError("WHERE-условие обязательно для UPDATE.")

    try:
        with _dml_context(schema, table, source) as (conn, col_map, in_transaction):
            # SET-пары
            set_pairs = []
            set_params = []
            for key, val in values.items():
                key_lower = key.lower()
                if key_lower not in col_map:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                set_pairs.append(f"{col_map[key_lower]} = ?")
                set_params.append(val)

            # WHERE-условия
            where_parts = []
            where_params = []
            for key, val in where.items():
                key_lower = key.lower()
                if key_lower not in col_map:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                where_parts.append(f"{col_map[key_lower]} = ?")
                where_params.append(val)

            sql = (
                f"UPDATE {schema}.{table} "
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
            logger.info(f"pg_update_rows: {count} row(s) in {schema}.{table}")
            return f"Обновлено {count} строк в {schema}.{table}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"pg_update_rows error: {e}")
        raise RuntimeError(f"Ошибка обновления: {e}")


# ==================== DELETE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def pg_delete_rows(
    schema: str,
    table: str,
    where: Dict[str, Any],
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Удаляет строки из таблицы PostgreSQL.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        where: Объект с условиями фильтрации. Пример: {"id": 5}
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    if not where:
        raise ValueError("WHERE-условие обязательно для DELETE.")

    try:
        with _dml_context(schema, table, source) as (conn, col_map, in_transaction):
            where_parts = []
            where_params = []
            for key, val in where.items():
                key_lower = key.lower()
                if key_lower not in col_map:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}."
                    )
                where_parts.append(f"{col_map[key_lower]} = ?")
                where_params.append(val)

            sql = (
                f"DELETE FROM {schema}.{table} "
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
            logger.info(f"pg_delete_rows: {count} row(s) from {schema}.{table}")
            return f"Удалено {count} строк из {schema}.{table}."
    except RuntimeError:
        raise
    except Exception as e:
        logger.error(f"pg_delete_rows error: {e}")
        raise RuntimeError(f"Ошибка удаления: {e}")


# ==================== ТРАНЗАКЦИИ ====================

@register_write_tool(mcp)
def pg_begin_transaction(schema: str, source: Optional[str] = None) -> str:
    """
    Начинает новую транзакцию для указанной схемы PostgreSQL.

    Все последующие DML-операции (pg_insert_rows, pg_update_rows,
    pg_delete_rows) будут выполняться в рамках этой транзакции,
    пока не вызван pg_commit_transaction() или pg_rollback_transaction().

    Args:
        schema: Имя схемы для транзакции
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    validate_pg_identifier(schema, "Схема")
    validate_pg_write_schema(schema)

    start_transaction(
        _txn_source(source), schema,
        lambda: get_connection(source, autocommit=False),
    )
    return f"Транзакция начата для схемы {schema}."


@register_write_tool(mcp)
def pg_commit_transaction(source: Optional[str] = None) -> str:
    """
    Фиксирует текущую транзакцию PostgreSQL.
    Все изменения, выполненные с момента pg_begin_transaction(), будут сохранены.

    Args:
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    schema = commit_transaction(_txn_source(source))
    logger.info(f"pg_commit_transaction: schema={schema}")
    return f"Транзакция зафиксирована для схемы {schema}."


@register_write_tool(mcp)
def pg_rollback_transaction(source: Optional[str] = None) -> str:
    """
    Отменяет текущую транзакцию PostgreSQL.
    Все изменения с момента pg_begin_transaction() будут отброшены.

    Args:
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    schema = rollback_transaction(_txn_source(source))
    logger.info(f"pg_rollback_transaction: schema={schema}")
    return f"Транзакция отменена для схемы {schema}."