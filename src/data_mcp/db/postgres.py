"""
JDBC-соединение с PostgreSQL.
Единая точка создания соединений, метаданные и лимиты строк.
Поддержка именованных инстансов PostgreSQL (параметр source).
"""
import jaydebeapi

from data_mcp.core.config import (
    PG_JDBC_JAR, PG_JDBC_URL, PG_USER, PG_PASSWORD, get_source,
)
from data_mcp.db.connection import _connect


def get_connection(source: str = None, autocommit: bool = True) -> jaydebeapi.Connection:
    """
    Создаёт JDBC-соединение с PostgreSQL.
    source — имя источника; None — единственный настроенный PostgreSQL.
    Если источников типа несколько, а source не передан —
    ошибка со списком имён (агент должен выбрать явно, см. list_sources).
    """
    from data_mcp.core.config import SOURCES

    if source is None:
        of_type = sorted(n for n, s in SOURCES.items() if s["type"] == "postgres")
        if len(of_type) > 1:
            raise RuntimeError(
                f"Настроено несколько источников PostgreSQL: {', '.join(of_type)}. "
                f"Укажите параметр source явно (список источников — у инструмента list_sources)."
            )
        if of_type:
            source = of_type[0]

    if source is None:
        # Ни именованных, ни дефолтного — плоский путь даст внятную ошибку _connect.
        props = {
            "user": PG_USER,
            "password": PG_PASSWORD,
        }
        conn = _connect(
            "org.postgresql.Driver", PG_JDBC_JAR, PG_JDBC_URL, props,
            "PostgreSQL", "POSTGRES",
        )
    else:
        src = get_source(source)
        cfg = src["config"]
        props = {
            "user": cfg["user"],
            "password": cfg["password"],
        }
        prefix = src["vars"]["jar"].rsplit("_JDBC_JAR", 1)[0]
        label = "PostgreSQL" if src["name"] == "postgres" else f"PostgreSQL '{src['name']}'"
        conn = _connect(
            "org.postgresql.Driver",
            cfg["jar"], cfg["url"], props, label, prefix,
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