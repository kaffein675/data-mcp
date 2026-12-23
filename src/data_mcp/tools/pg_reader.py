"""
Read-only инструменты PostgreSQL: схема, описание таблиц, выполнение запросов.
"""
import logging
from typing import Optional

from data_mcp.core.app import mcp
from data_mcp.core.config import DEFAULT_ROW_LIMIT
from data_mcp.db.postgres import get_connection, apply_row_limit
from data_mcp.core.utils import format_table
from data_mcp.db.schema_pool import format_pg_write_schemas
from data_mcp.core.security import DANGEROUS_SQL_RE

logger = logging.getLogger(__name__)


@mcp.tool()
def pg_get_schema_info(source: Optional[str] = None) -> str:
    """
    Возвращает список доступных схем и таблиц в базе PostgreSQL.
    Вызывай этот инструмент в начале работы, чтобы понять структуру БД.

    Args:
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    conn = get_connection(source)
    try:
        curs = conn.cursor()
        curs.execute("""
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema NOT IN (
                'pg_catalog', 'information_schema'
            )
              AND table_type IN ('BASE TABLE', 'FOREIGN TABLE')
            ORDER BY table_schema, table_name
        """)
        tables = curs.fetchall()

        if not tables:
            return "В базе не найдено пользовательских таблиц."

        result = "# Доступные таблицы в PostgreSQL\n\n"
        result += "| Схема | Таблица |\n| --- | --- |\n"
        for schema, table in tables[:200]:
            result += f"| {schema} | {table} |\n"

        if len(tables) > 200:
            result += f"\n*...и ещё {len(tables) - 200} таблиц*"

        return result
    except Exception as e:
        logger.error(f"pg_get_schema_info error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def pg_describe_table(schema: str, table_name: str, source: Optional[str] = None) -> str:
    """
    Возвращает структуру таблицы PostgreSQL: имена колонок, типы данных и nullable.

    Args:
        schema: Имя схемы (владельца таблицы)
        table_name: Имя таблицы
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    conn = get_connection(source)
    try:
        curs = conn.cursor()
        curs.execute("""
            SELECT column_name, data_type,
                   COALESCE(character_maximum_length::text,
                            numeric_precision::text, '-') AS length,
                   is_nullable
            FROM information_schema.columns
            WHERE table_schema = ? AND table_name = ?
            ORDER BY ordinal_position
        """, [schema, table_name])
        columns = curs.fetchall()

        if not columns:
            return f"Таблица {schema}.{table_name} не найдена."

        result = f"# Структура {schema}.{table_name}\n\n"
        result += "| Колонка | Тип | Длина | Nullable |\n| --- | --- | --- | --- |\n"
        for col_name, dtype, length, nullable in columns:
            result += f"| {col_name} | {dtype} | {length} | {nullable} |\n"

        # Описание таблицы (best effort)
        try:
            curs.execute("""
                SELECT d.description
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                LEFT JOIN pg_catalog.pg_description d
                       ON d.objoid = c.oid AND d.objsubid = 0
                WHERE n.nspname = ? AND c.relname = ?
            """, [schema, table_name])
            row = curs.fetchone()
            if row and row[0]:
                result = f"**Описание:** {row[0]}\n\n{result}"
        except Exception:
            pass

        return result
    except Exception as e:
        logger.error(f"pg_describe_table error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def pg_execute_query(
    query: str,
    row_limit: Optional[int] = None,
    source: Optional[str] = None,
) -> str:
    """
    Выполняет SELECT-запрос к PostgreSQL и возвращает результат.

    ВАЖНО: Только SELECT. DDL/DML запрещены.
    Для лимитов строк использовать LIMIT.

    Args:
        query: SQL-запрос (только SELECT)
        row_limit: Максимум строк (по умолчанию 100)
        source: Имя источника PostgreSQL (см. list_sources). По умолчанию — единственный настроенный.
    """
    query = query.strip().rstrip(";")

    if not query.upper().startswith("SELECT"):
        return "Разрешены только SELECT-запросы."

    # Это защита от AI-агента, не от злоумышленника.
    # Доступ БД ограничен правами POSTGRES_USER.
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
                f"Уточни WHERE или LIMIT.*"
            )

        return result
    except Exception as e:
        logger.error(f"Query error: {e} | SQL: {safe_query}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def pg_get_write_schemas() -> str:
    """
    Возвращает список схем PostgreSQL, доступных для записи.
    Доступен в обоих режимах (readonly/readwrite).
    В readonly-режиме возвращает информацию о том, что запись отключена.
    """
    return format_pg_write_schemas()