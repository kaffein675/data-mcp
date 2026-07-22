"""
Утилиты: форматирование, лимиты, метаданные таблиц.
"""
import re

from jdbc_oracle_mcp.core.config import DEFAULT_ROW_LIMIT


def format_table(columns: list, rows: list) -> str:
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


def apply_row_limit(query: str, limit: int) -> str:
    """
    Добавляет лимит строк через ROWNUM (Oracle 10g).
    Пропускает wrapping, если ROWNUM уже присутствует.
    """
    q_upper = query.upper().strip()
    if re.search(r'\bROWNUM\b', q_upper):
        return query
    return f"SELECT * FROM ({query}) WHERE ROWNUM <= {limit}"


def table_exists(conn, schema: str, table: str) -> bool:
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


def get_columns(conn, schema: str, table: str) -> list:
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
