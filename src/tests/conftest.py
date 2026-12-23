import os
import pytest
from unittest.mock import MagicMock, patch

from tests.helpers import fake_jar, oracle_source, pg_source, write_config, reload_config


@pytest.fixture(autouse=True)
def env_cleanup():
    """Сохраняет и восстанавливает окружение между тестами."""
    original = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(original)


@pytest.fixture(autouse=True)
def config_file(tmp_path):
    """
    YAML-конфиг для тестов: пустой (readonly, без источников),
    DATA_MCP_CONFIG указывает на него. Тесты перезаписывают файл
    через write_config() и перезагружают config (reload_config()).
    """
    path = tmp_path / "config.yaml"
    write_config(path, {"mode": "readonly"})
    os.environ["DATA_MCP_CONFIG"] = str(path)
    return path


@pytest.fixture
def write_cfg(config_file):
    """Возвращает функцию записи произвольного словаря в конфиг теста."""
    def _write(data: dict) -> None:
        write_config(config_file, data)
    return _write


@pytest.fixture
def readonly_env(config_file):
    """Конфиг: readonly режим, Oracle-источник настроен."""
    write_config(config_file, {
        "mode": "readonly",
        "sources": {"oracle": oracle_source()},
    })


@pytest.fixture
def readwrite_env(config_file):
    """Конфиг: readwrite режим, write_schemas + Oracle-источник."""
    write_config(config_file, {
        "mode": "readwrite",
        "write_schemas": ["TESTSCHEMA", "OTHERSCHEMA"],
        "sources": {"oracle": oracle_source()},
    })


@pytest.fixture
def kafka_env(config_file):
    """Конфиг: Kafka-кластер 'kafka' настроен, readonly режим."""
    write_config(config_file, {
        "mode": "readonly",
        "sources": {"kafka": {"type": "kafka",
                              "bootstrap_servers": "localhost:9092"}},
    })


@pytest.fixture
def kafka_readwrite_env(config_file):
    """Конфиг: Kafka + readwrite режим."""
    write_config(config_file, {
        "mode": "readwrite",
        "write_schemas": ["TESTSCHEMA"],
        "sources": {"kafka": {"type": "kafka",
                              "bootstrap_servers": "localhost:9092"}},
    })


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
def pg_env(config_file):
    """Конфиг: PostgreSQL-источник настроен, readonly режим."""
    write_config(config_file, {
        "mode": "readonly",
        "sources": {"postgres": pg_source()},
    })


@pytest.fixture
def pg_readwrite_env(config_file):
    """Конфиг: PostgreSQL + readwrite режим, postgres_write_schemas."""
    write_config(config_file, {
        "mode": "readwrite",
        "postgres_write_schemas": ["public", "analytics"],
        "sources": {"postgres": pg_source()},
    })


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