"""
JDBC-соединение с PostgreSQL.
Единая точка создания соединений, метаданные и лимиты строк.
"""
import jaydebeapi

from data_mcp.core.config import PG_JDBC_JAR, PG_JDBC_URL, PG_USER, PG_PASSWORD
from data_mcp.db.connection import _connect


def get_connection(autocommit: bool = True) -> jaydebeapi.Connection:
    """Создаёт JDBC-соединение с PostgreSQL."""
    props = {
        "user": PG_USER,
        "password": PG_PASSWORD,
    }
    conn = _connect(
        "org.postgresql.Driver", PG_JDBC_JAR, PG_JDBC_URL, props, "PostgreSQL", "POSTGRES"
    )
    conn.autocommit = autocommit
    return conn


def apply_row_limit(query: str, limit: int) -> str:
    """
    Добавляет лимит строк через LIMIT (PostgreSQL).
    Оборачивает запрос, чтобы лимит действовал на весь результат
    (включая CTE и ORDER BY).
    """
    return f"SELECT * FROM ({query}) AS _mcp_limited LIMIT {limit}"


def table_exists(conn, schema: str, table: str) -> bool:
    """Проверяет существование таблицы в PostgreSQL."""
    curs = conn.cursor()
    curs.execute(
        "SELECT COUNT(*) FROM information_schema.tables "
        "WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    )
    count = curs.fetchone()[0]
    curs.close()
    return count > 0


def get_columns(conn, schema: str, table: str) -> list:
    """Возвращает список колонок таблицы в PostgreSQL."""
    curs = conn.cursor()
    curs.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = ? AND table_name = ? "
        "ORDER BY ordinal_position",
        [schema, table],
    )
    columns = [row[0] for row in curs.fetchall()]
    curs.close()
    return columns