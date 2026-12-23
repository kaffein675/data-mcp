"""
Read-only инструменты Oracle: схема, описание таблиц, выполнение запросов.
"""
import logging
from typing import Optional

from data_mcp.core.app import mcp
from data_mcp.core.config import DEFAULT_ROW_LIMIT
from data_mcp.db.connection import get_connection
from data_mcp.core.utils import format_table, apply_row_limit
from data_mcp.db.schema_pool import format_write_schemas
from data_mcp.core.security import DANGEROUS_SQL_RE

logger = logging.getLogger(__name__)


@mcp.tool()
def oracle_get_schema_info(source: Optional[str] = None) -> str:
    """
    Возвращает список доступных схем и таблиц в базе данных.
    Вызывай этот инструмент в начале работы, чтобы понять структуру БД.

    Args:
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    conn = get_connection(source)
    try:
        curs = conn.cursor()
        curs.execute("""
            SELECT OWNER, TABLE_NAME 
            FROM ALL_TABLES 
            WHERE OWNER NOT IN (
                'SYS','SYSTEM','DBSNMP','OUTLN','XDB',
                'WMSYS','CTXSYS','MDSYS','FLOWS_FILES','APEX_PUBLIC_USER'
            )
            ORDER BY OWNER, TABLE_NAME
        """)
        tables = curs.fetchall()

        if not tables:
            return "В базе не найдено пользовательских таблиц."

        result = "# Доступные таблицы в Oracle 10g XE\n\n"
        result += "| Схема | Таблица |\n| --- | --- |\n"
        for owner, table in tables[:200]:
            result += f"| {owner} | {table} |\n"

        if len(tables) > 200:
            result += f"\n*...и ещё {len(tables) - 200} таблиц*"

        return result
    except Exception as e:
        logger.error(f"oracle_get_schema_info error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def oracle_describe_table(schema: str, table_name: str, source: Optional[str] = None) -> str:
    """
    Возвращает структуру таблицы: имена колонок, типы данных и nullable.

    Args:
        schema: Имя схемы (владельца таблицы)
        table_name: Имя таблицы
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    conn = get_connection(source)
    try:
        curs = conn.cursor()
        curs.execute("""
            SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, NULLABLE
            FROM ALL_TAB_COLUMNS
            WHERE OWNER = :owner AND TABLE_NAME = :tbl
            ORDER BY COLUMN_ID
        """, [schema.upper(), table_name.upper()])
        columns = curs.fetchall()

        if not columns:
            return f"Таблица {schema}.{table_name} не найдена."

        result = f"# Структура {schema}.{table_name}\n\n"
        result += "| Колонка | Тип | Длина | Nullable |\n| --- | --- | --- | --- |\n"
        for col_name, dtype, length, nullable in columns:
            result += f"| {col_name} | {dtype} | {length or '-'} | {nullable} |\n"

        try:
            curs.execute("""
                SELECT COMMENTS FROM ALL_TAB_COMMENTS 
                WHERE OWNER = :owner AND TABLE_NAME = :tbl
            """, [schema.upper(), table_name.upper()])
            row = curs.fetchone()
            if row and row[0]:
                result = f"**Описание:** {row[0]}\n\n{result}"
        except Exception:
            pass

        return result
    except Exception as e:
        logger.error(f"oracle_describe_table error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def oracle_execute_query(
    query: str,
    row_limit: Optional[int] = None,
    source: Optional[str] = None,
) -> str:
    """
    Выполняет SELECT-запрос к Oracle 10g XE и возвращает результат.

    ВАЖНО: Только SELECT. DDL/DML запрещены.
    Oracle 10g НЕ поддерживает: LISTAGG, PIVOT, OFFSET/FETCH, CTE (WITH ... AS работает).
    Для LEFT JOIN используй синтаксис (+). Для лимитов — ROWNUM.
    Для конкатенации строк — XMLAGG или SYS_CONNECT_BY_PATH.

    Args:
        query: SQL-запрос (только SELECT)
        row_limit: Максимум строк (по умолчанию 100)
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    query = query.strip().rstrip(";")

    if not query.upper().startswith("SELECT"):
        return "Разрешены только SELECT-запросы."

    # Это защита от AI-агента, не от злоумышленника.
    # Доступ БД ограничен правами ORACLE_USER.
    if ";" in query:
        return "Множественные операторы (;) запрещены."
    
    if DANGEROUS_SQL_RE.search(query):
        return "Запрос содержит запрещённые операции."

    limit = row_limit or DEFAULT_ROW_LIMIT
    safe_query = apply_row_limit(query, limit)

    logger.info(f"Executing: {safe_query}")

    conn = get_connection(source)
    try:
        curs = conn.cursor()
        curs.execute(safe_query)

        if curs.description is None:
            return "Запрос выполнен, но не вернул данных."

        columns = [desc[0] for desc in curs.description]
        rows = curs.fetchall()

        logger.info(f"Returned {len(rows)} rows")

        result = f"Запрос вернул **{len(rows)}** строк:\n\n"
        result += format_table(columns, rows)

        if len(rows) >= limit:
            result += (
                f"\n\n *Вывод ограничен {limit} строками. "
                f"Уточни WHERE или ROWNUM.*"
            )

        return result
    except Exception as e:
        logger.error(f"Query error: {e} | SQL: {safe_query}")
        return (
            f"Ошибка: {e}\n\n"
            f"*Напоминание: Oracle 10g не поддерживает LISTAGG, PIVOT, "
            f"OFFSET/FETCH. Используй ROWNUM и (+) для JOIN.*"
        )
    finally:
        conn.close()


@mcp.tool()
def oracle_get_write_schemas() -> str:
    """
    Возвращает список схем, доступных для записи.
    Доступен в обоих режимах (readonly/readwrite).
    В readonly-режиме возвращает информацию о том, что запись отключена.
    """
    return format_write_schemas()
