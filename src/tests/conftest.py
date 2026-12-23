import os
import sys
import tempfile
import pytest
from unittest.mock import MagicMock, patch


_fake_jar_path = None


def fake_jar() -> str:
    """
    Реальный (пустой) файл вместо JDBC-драйвера:
    обёртки соединений проверяют существование JAR на диске.
    """
    global _fake_jar_path
    if _fake_jar_path is None or not os.path.isfile(_fake_jar_path):
        fd, path = tempfile.mkstemp(suffix=".jar", prefix="data_mcp_fake_")
        os.close(fd)
        _fake_jar_path = path
    return _fake_jar_path


@pytest.fixture(autouse=True)
def env_cleanup():
    """
    Сбрасывает тестовые env vars до дефолтных значений.
    После теста полностью восстанавливает исходное окружение —
    включая добавленные тестом переменные (именованные источники
    вида ORACLE_SALES_JDBC_URL и т.п.), чтобы тесты не протекали друг в друга.
    """
    test_keys = [
        "MCP_MODE", "WRITE_SCHEMAS",
        "MCP_HOST", "MCP_PORT", "DATA_MCP_ENV",
        "ORACLE_JDBC_JAR", "ORACLE_JDBC_URL",
        "ORACLE_USER", "ORACLE_PASSWORD",
        "DEFAULT_ROW_LIMIT", "INSERT_BATCH_SIZE", "MAX_WRITE_ROWS",
        "PLSQL_MAX_OUT_ROWS", "QUERY_TIMEOUT", "TRANSACTION_IDLE_TIMEOUT",
        "AUDIT_ENABLED", "AUDIT_LOG_PATH", "QUERY_LOG_PATH",
        "ALLOW_UNRESTRICTED_SQL", "LOG_ENABLED",
        "POSTGRES_JDBC_JAR", "POSTGRES_JDBC_URL",
        "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_WRITE_SCHEMAS",
        "KAFKA_BOOTSTRAP_SERVERS", "KAFKA_CONSUME_LIMIT",
    ]
    original = dict(os.environ)
    for k in test_keys:
        os.environ.pop(k, None)
    yield
    os.environ.clear()
    os.environ.update(original)


@pytest.fixture
def readonly_env(env_cleanup):
    """Окружение: readonly режим, JDBC vars заданы."""
    os.environ["MCP_MODE"] = "readonly"
    os.environ["ORACLE_JDBC_JAR"] = fake_jar()
    os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@localhost:1521:xe"
    os.environ["ORACLE_USER"] = "test_user"
    os.environ["ORACLE_PASSWORD"] = "test_pass"


@pytest.fixture
def readwrite_env(env_cleanup):
    """Окружение: readwrite режим, WRITE_SCHEMAS заданы."""
    os.environ["MCP_MODE"] = "readwrite"
    os.environ["WRITE_SCHEMAS"] = "TESTSCHEMA,OTHERSCHEMA"
    os.environ["ORACLE_JDBC_JAR"] = fake_jar()
    os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@localhost:1521:xe"
    os.environ["ORACLE_USER"] = "test_user"
    os.environ["ORACLE_PASSWORD"] = "test_pass"


@pytest.fixture
def kafka_env(env_cleanup):
    """Окружение: Kafka настроена, readonly режим."""
    os.environ["MCP_MODE"] = "readonly"
    os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"


@pytest.fixture
def kafka_readwrite_env(env_cleanup):
    """Окружение: Kafka + readwrite режим."""
    os.environ["MCP_MODE"] = "readwrite"
    os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"


@pytest.fixture(autouse=True)
def reset_kafka_clients():
    """Сбрасывает Kafka-клиенты между тестами."""
    yield
    try:
        from data_mcp.core.kafka_client import reset_clients
        reset_clients()
    except Exception:
        pass


@pytest.fixture
def pg_env(env_cleanup):
    """Окружение: PostgreSQL настроен, readonly режим."""
    os.environ["MCP_MODE"] = "readonly"
    os.environ["POSTGRES_JDBC_JAR"] = fake_jar()
    os.environ["POSTGRES_JDBC_URL"] = "jdbc:postgresql://localhost:5432/testdb"
    os.environ["POSTGRES_USER"] = "pg_user"
    os.environ["POSTGRES_PASSWORD"] = "pg_pass"


@pytest.fixture
def pg_readwrite_env(env_cleanup):
    """Окружение: PostgreSQL + readwrite режим, POSTGRES_WRITE_SCHEMAS заданы."""
    os.environ["MCP_MODE"] = "readwrite"
    os.environ["POSTGRES_WRITE_SCHEMAS"] = "public,analytics"
    os.environ["POSTGRES_JDBC_JAR"] = fake_jar()
    os.environ["POSTGRES_JDBC_URL"] = "jdbc:postgresql://localhost:5432/testdb"
    os.environ["POSTGRES_USER"] = "pg_user"
    os.environ["POSTGRES_PASSWORD"] = "pg_pass"


@pytest.fixture
def mock_jdbc_conn():
    """Mock jaydebeapi.Connection."""
    conn = MagicMock()
    conn.autocommit = True
    conn.rowcount = 1
    return conn


@pytest.fixture
def mock_cursor(mock_jdbc_conn):
    """Mock cursor, привязанный к mock connection."""
    curs = MagicMock()
    curs.description = None
    curs.rowcount = 1
    mock_jdbc_conn.cursor.return_value = curs
    return curs


@pytest.fixture(autouse=True)
def clear_transaction_state():
    """Сбрасывает состояние транзакции после каждого теста."""
    yield
    try:
        from data_mcp.db.transaction import clear_transaction
        clear_transaction("oracle")
        clear_transaction("postgres")
    except Exception:
        pass


@pytest.fixture(autouse=True)
def mock_jdbc_connect():
    """Патчит jaydebeapi.connect, чтобы не подключаться к реальной БД."""
    mock_conn = MagicMock()
    mock_conn.autocommit = True
    mock_curs = MagicMock()
    mock_curs.description = None
    mock_curs.rowcount = 1
    mock_conn.cursor.return_value = mock_curs

    with patch("jaydebeapi.connect", return_value=mock_conn):
        yield mock_conn
