"""
JDBC-соединение с Oracle.
Единая точка создания соединений.
"""
import jaydebeapi

from jdbc_oracle_mcp.core.config import JDBC_JAR, JDBC_URL, USER, PASSWORD


def get_connection(autocommit: bool = True) -> jaydebeapi.Connection:
    """Создает JDBC-соединение с Oracle."""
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
    conn.autocommit = autocommit
    return conn
