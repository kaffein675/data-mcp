"""
DML-инструменты для Oracle: INSERT, UPDATE, DELETE.
Регистрируются только в readwrite-режиме.
Поддержка транзакций, dry-run, аудита и таймаутов.
"""
import logging
from typing import Any, Dict, List

from fastmcp import FastMCP
import jaydebeapi

from jdbc_oracle_mcp.app import mcp
from jdbc_oracle_mcp.config import (
    JDBC_JAR,
    JDBC_URL,
    USER,
    PASSWORD,
    register_write_tool,
    INSERT_BATCH_SIZE,
    MAX_WRITE_ROWS,
)
from jdbc_oracle_mcp.schema_pool import validate_write_schema
from jdbc_oracle_mcp.security import (
    validate_identifier,
    audit_action,
    query_timeout,
    dry_run_result,
)
from jdbc_oracle_mcp.transaction import (
    get_active_connection,
    get_active_schema,
    _clear_transaction,
)

logger = logging.getLogger(__name__)


# ==================== ВСПОМОГАТЕЛЬНЫЕ ====================

def _create_new_connection() -> jaydebeapi.Connection:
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


def _get_dml_connection():
    """
    Возвращает (connection, in_transaction).
    Если есть активная транзакция — возвращает её соединение.
    """
    active = get_active_connection()
    if active is not None:
        return active, True
    return _create_new_connection(), False


def _table_exists(conn, schema: str, table: str) -> bool:
    """Проверяет существование таблицы."""
    curs = conn.cursor()
    curs.execute(
        "SELECT COUNT(*) FROM ALL_TABLES "
        "WHERE OWNER = :owner AND TABLE_NAME = :tbl",
        [schema.upper(), table.upper()],
    )
    count = curs.fetchone()[0]
    curs.close()
    return count > 0


def _get_columns(conn, schema: str, table: str) -> List[str]:
    """Возвращает список колонок таблицы."""
    curs = conn.cursor()
    curs.execute(
        "SELECT COLUMN_NAME FROM ALL_TAB_COLUMNS "
        "WHERE OWNER = :owner AND TABLE_NAME = :tbl "
        "ORDER BY COLUMN_ID",
        [schema.upper(), table.upper()],
    )
    columns = [row[0] for row in curs.fetchall()]
    curs.close()
    return columns


def _finish_operation(conn, in_transaction: bool, success: bool):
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
            _clear_transaction()
            logger.warning("Транзакция отменена из-за ошибки в DML-операции.")
    else:
        if success:
            conn.commit()
        else:
            conn.rollback()
        conn.close()


# ==================== INSERT ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def insert_rows(
    schema: str,
    table: str,
    data: List[Dict[str, Any]],
    dry_run: bool = False,
) -> str:
    """
    Вставляет строки в таблицу Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        data: Массив объектов, где ключи — имена колонок, значения — данные.
              Пример: [{"ID": 1, "NAME": "Test"}, {"ID": 2, "NAME": "Test2"}]
        dry_run: Если True — показывает SQL без выполнения
    """
    validate_identifier(schema, "Схема")
    validate_identifier(table, "Таблица")
    validate_write_schema(schema)

    if not data:
        return "Нет данных для вставки."

    if len(data) > INSERT_BATCH_SIZE:
        return f"Превышен лимит вставки: {len(data)} > {INSERT_BATCH_SIZE}."

    conn, in_transaction = _get_dml_connection()

    if get_active_schema() and schema.upper() != get_active_schema():
        if in_transaction:
            raise ValueError(
                f"Схема '{schema}' не совпадает со схемой активной транзакции "
                f"'{get_active_schema()}'. Используйте одну схему в транзакции."
            )

    finished = False

    try:
        if not _table_exists(conn, schema, table):
            raise ValueError(f"Таблица {schema.upper()}.{table.upper()} не найдена.")

        table_cols = _get_columns(conn, schema, table)
        table_cols_upper = {c.upper(): c for c in table_cols}

        # Нормализация колонок
        normalized_rows = []
        for row in data:
            norm = {}
            for key, val in row.items():
                key_upper = key.upper()
                if key_upper not in table_cols_upper:
                    raise ValueError(
                        f"Колонка '{key}' отсутствует в таблице {schema}.{table}. "
                        f"Допустимые: {', '.join(table_cols)}"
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

        _finish_operation(conn, in_transaction, success=True)
        finished = True
        logger.info(f"insert_rows: {count} row(s) into {schema}.{table}")
        return f"Вставлено {count} строк в {schema.upper()}.{table.upper()}."

    except Exception as e:
        if not finished:
            _finish_operation(conn, in_transaction, success=False)
        logger.error(f"insert_rows error: {e}")
        raise RuntimeError(f"Ошибка вставки: {e}")


# ==================== UPDATE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def update_rows(
    schema: str,
    table: str,
    values: Dict[str, Any],
    where: Dict[str, Any],
    dry_run: bool = False,
) -> str:
    """
    Обновляет строки в таблице Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        values: Объект с колонками и новыми значениями. Пример: {"STATUS": "ACTIVE"}
        where: Объект с условиями фильтрации. Пример: {"ID": 5, "STATUS": "INACTIVE"}
        dry_run: Если True — показывает SQL без выполнения
    """
    validate_identifier(schema, "Схема")
    validate_identifier(table, "Таблица")
    validate_write_schema(schema)

    if not values:
        return "Нет данных для обновления."

    if not where:
        raise ValueError("WHERE-условие обязательно для UPDATE.")

    conn, in_transaction = _get_dml_connection()

    if get_active_schema() and schema.upper() != get_active_schema():
        if in_transaction:
            raise ValueError(
                f"Схема '{schema}' не совпадает со схемой активной транзакции "
                f"'{get_active_schema()}'. Используйте одну схему в транзакции."
            )

    finished = False

    try:
        if not _table_exists(conn, schema, table):
            raise ValueError(f"Таблица {schema.upper()}.{table.upper()} не найдена.")

        table_cols = _get_columns(conn, schema, table)
        table_cols_upper = {c.upper(): c for c in table_cols}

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
            _finish_operation(conn, in_transaction, success=False)
            finished = True
            raise ValueError(
                f"Превышен лимит затронутых строк: {count} > {MAX_WRITE_ROWS}. "
                f"Уточните WHERE-условие."
            )

        _finish_operation(conn, in_transaction, success=True)
        finished = True
        logger.info(f"update_rows: {count} row(s) in {schema}.{table}")
        return f"Обновлено {count} строк в {schema.upper()}.{table.upper()}."

    except Exception as e:
        if not finished:
            _finish_operation(conn, in_transaction, success=False)
        logger.error(f"update_rows error: {e}")
        raise RuntimeError(f"Ошибка обновления: {e}")


# ==================== DELETE ====================

@register_write_tool(mcp)
@audit_action
@query_timeout
def delete_rows(
    schema: str,
    table: str,
    where: Dict[str, Any],
    dry_run: bool = False,
) -> str:
    """
    Удаляет строки из таблицы Oracle.

    Args:
        schema: Имя схемы
        table: Имя таблицы
        where: Объект с условиями фильтрации. Пример: {"ID": 5}
        dry_run: Если True — показывает SQL без выполнения
    """
    validate_identifier(schema, "Схема")
    validate_identifier(table, "Таблица")
    validate_write_schema(schema)

    if not where:
        raise ValueError("WHERE-условие обязательно для DELETE.")

    conn, in_transaction = _get_dml_connection()

    if get_active_schema() and schema.upper() != get_active_schema():
        if in_transaction:
            raise ValueError(
                f"Схема '{schema}' не совпадает со схемой активной транзакции "
                f"'{get_active_schema()}'. Используйте одну схему в транзакции."
            )

    finished = False

    try:
        if not _table_exists(conn, schema, table):
            raise ValueError(f"Таблица {schema.upper()}.{table.upper()} не найдена.")

        table_cols = _get_columns(conn, schema, table)
        table_cols_upper = {c.upper(): c for c in table_cols}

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
            _finish_operation(conn, in_transaction, success=False)
            finished = True
            raise ValueError(
                f"Превышен лимит затронутых строк: {count} > {MAX_WRITE_ROWS}. "
                f"Уточните WHERE-условие."
            )

        _finish_operation(conn, in_transaction, success=True)
        finished = True
        logger.info(f"delete_rows: {count} row(s) from {schema}.{table}")
        return f"Удалено {count} строк из {schema.upper()}.{table.upper()}."

    except Exception as e:
        if not finished:
            _finish_operation(conn, in_transaction, success=False)
        logger.error(f"delete_rows error: {e}")
        raise RuntimeError(f"Ошибка удаления: {e}")
