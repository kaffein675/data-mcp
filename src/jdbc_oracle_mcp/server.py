"""
MCP-сервер для Oracle 10g XE через JDBC (JayDeBeApi).
Адаптирован для Apple Silicon + старая БД.

Поддерживает режимы: readonly (default) и readwrite.
JDBC driver должен быть размещён пользователем и указан через ORACLE_JDBC_JAR.
"""
import logging
from typing import Optional
from fastmcp import FastMCP
import jaydebeapi

from jdbc_oracle_mcp.app import mcp
from jdbc_oracle_mcp.config import (
    JDBC_JAR,
    JDBC_URL,
    USER,
    PASSWORD,
    DEFAULT_ROW_LIMIT,
    mcp_mode,
    validate_config,
    register_write_tool,
    is_schema_writable,
)
from jdbc_oracle_mcp.schema_pool import (
    format_write_schemas,
    validate_write_schema,
)
from jdbc_oracle_mcp import dml  # noqa: F401 — регистрация DML-инструментов
from jdbc_oracle_mcp import plsql  # noqa: F401 — регистрация PL/SQL инструментов
from jdbc_oracle_mcp import transaction  # noqa: F401 — регистрация транзакционных инструментов

# Настройка логирования запросов
logging.basicConfig(
    filename="mcp_queries.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger(__name__)


def _get_connection():
    """
    Создает JDBC-соединение с обходом бага таймзон Oracle 10g.
    Использует словарь props вместо списка [user, pass].
    """
    props = {
        "user": USER,
        "password": PASSWORD,
        "oracle.jdbc.timezoneAsRegion": "false",
    }
    return jaydebeapi.connect(
        "oracle.jdbc.OracleDriver",
        JDBC_URL,
        props,
        JDBC_JAR,
    )


def _format_table(columns: list, rows: list) -> str:
    """Форматирует результат в Markdown-таблицу."""
    if not rows:
        return "*Результат пуст*"

    header = "| " + " | ".join(str(c) for c in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    data_rows = [
        "| " + " | ".join(
            str(cell) if cell is not None else "NULL" for cell in row
        ) + " |"
        for row in rows
    ]
    return "\n".join([header, separator] + data_rows)


def _apply_row_limit(query: str, limit: int) -> str:
    """
    Добавляет лимит строк через ROWNUM (Oracle 10g не поддерживает FETCH FIRST).
    Пропускает wrapping, если ROWNUM уже присутствует в запросе.
    """
    q_upper = query.upper().strip()
    if "ROWNUM" in q_upper:
        return query
    return f"SELECT * FROM ({query}) WHERE ROWNUM <= {limit}"


# ==================== ИНСТРУМЕНТЫ ====================

@mcp.tool()
def get_schema_info() -> str:
    """
    Возвращает список доступных схем и таблиц в базе данных.
    Вызывай этот инструмент в начале работы, чтобы понять структуру БД.
    """
    conn = _get_connection()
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
        logger.error(f"get_schema_info error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def describe_table(schema: str, table_name: str) -> str:
    """
    Возвращает структуру таблицы: имена колонок, типы данных и nullable.

    Args:
        schema: Имя схемы (владельца таблицы)
        table_name: Имя таблицы
    """
    conn = _get_connection()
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

        # Комментарий к таблице (может быть недоступен в XE)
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
        logger.error(f"describe_table error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def execute_query(query: str, row_limit: Optional[int] = None) -> str:
    """
    Выполняет SELECT-запрос к Oracle 10g XE и возвращает результат.

    ВАЖНО: Только SELECT. DDL/DML запрещены.
    Oracle 10g НЕ поддерживает: LISTAGG, PIVOT, OFFSET/FETCH, CTE (WITH ... AS работает).
    Для LEFT JOIN используй синтаксис (+). Для лимитов — ROWNUM.
    Для конкатенации строк — XMLAGG или SYS_CONNECT_BY_PATH.

    Args:
        query: SQL-запрос (только SELECT)
        row_limit: Максимум строк (по умолчанию 100)
    """
    query = query.strip().rstrip(";")

    if not query.upper().startswith("SELECT"):
        return "Разрешены только SELECT-запросы."

    dangerous = [
        "INSERT", "UPDATE", "DELETE", "DROP", "ALTER",
        "TRUNCATE", "CREATE", "GRANT", "MERGE", "REVOKE"
    ]
    if any(kw in query.upper() for kw in dangerous):
        return "Запрос содержит запрещённые операции."

    limit = row_limit or DEFAULT_ROW_LIMIT
    safe_query = _apply_row_limit(query, limit)

    logger.info(f"Executing: {safe_query}")

    conn = _get_connection()
    try:
        curs = conn.cursor()
        curs.execute(safe_query)

        if curs.description is None:
            return "Запрос выполнен, но не вернул данных."

        columns = [desc[0] for desc in curs.description]
        rows = curs.fetchall()

        logger.info(f"Returned {len(rows)} rows")

        result = f"Запрос вернул **{len(rows)}** строк:\n\n"
        result += _format_table(columns, rows)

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
def get_write_schemas() -> str:
    """
    Возвращает список схем, доступных для записи.
    Доступен в обоих режимах (readonly/readwrite).
    В readonly-режиме возвращает информацию о том, что запись отключена.
    """
    return format_write_schemas()


# ==================== ЗАПУСК ====================

def main():
    validate_config()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
