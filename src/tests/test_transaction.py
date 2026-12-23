import importlib
import os
import sys
import time
from unittest.mock import patch, MagicMock

import pytest

from data_mcp.db import transaction as txn


def _reload_for_txn():
    """Перезагружает зависимости транзакций."""
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.schema_pool"])
    if "data_mcp.db.transaction" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.transaction"])


def _connect_factory(mock_conn):
    """Фабрика соединений для start_transaction."""
    return lambda: mock_conn


class TestStartTransaction:
    def test_begin_sets_state(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            get_active_connection,
            get_active_schema,
            clear_transaction,
        )
        mock_conn = MagicMock()
        start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        assert get_active_connection("oracle") is mock_conn
        assert get_active_schema("oracle") == "TESTSCHEMA"
        clear_transaction("oracle")

    def test_begin_double_auto_rollback(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            get_active_connection,
            get_active_schema,
            clear_transaction,
        )
        mock_conn1 = MagicMock()
        mock_conn2 = MagicMock()
        conns = [mock_conn1, mock_conn2]
        start_transaction("oracle", "TESTSCHEMA", lambda: conns.pop(0))
        start_transaction("oracle", "OTHERSCHEMA", lambda: conns.pop(0))
        assert get_active_connection("oracle") is mock_conn2
        assert get_active_schema("oracle") == "OTHERSCHEMA"
        mock_conn1.rollback.assert_called_once()
        mock_conn1.close.assert_called_once()
        clear_transaction("oracle")

    def test_sources_isolated(self, readwrite_env):
        """Транзакции разных источников не мешают друг другу."""
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            get_active_connection,
            get_active_schema,
            clear_transaction,
        )
        oracle_conn = MagicMock()
        pg_conn = MagicMock()
        start_transaction("oracle", "ORA_SCHEMA", _connect_factory(oracle_conn))
        start_transaction("postgres", "pg_schema", _connect_factory(pg_conn))

        assert get_active_connection("oracle") is oracle_conn
        assert get_active_connection("postgres") is pg_conn
        assert get_active_schema("oracle") == "ORA_SCHEMA"
        assert get_active_schema("postgres") == "pg_schema"

        # Откат oracle не должен трогать postgres
        from data_mcp.db.transaction import rollback_transaction
        rollback_transaction("oracle")
        assert get_active_connection("oracle") is None
        assert get_active_connection("postgres") is pg_conn
        clear_transaction("postgres")


class TestCommitTransaction:
    def test_commit_clears_state(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            commit_transaction,
            get_active_connection,
        )
        mock_conn = MagicMock()
        start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        commit_transaction("oracle")
        assert get_active_connection("oracle") is None
        mock_conn.commit.assert_called_once()
        mock_conn.close.assert_called_once()

    def test_commit_without_begin(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import commit_transaction
        with pytest.raises(ValueError):
            commit_transaction("oracle")

    def test_commit_error_rollback_and_clears(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            commit_transaction,
            get_active_connection,
        )
        mock_conn = MagicMock()
        mock_conn.commit.side_effect = RuntimeError("boom")
        start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        with pytest.raises(RuntimeError, match="фиксации"):
            commit_transaction("oracle")
        assert get_active_connection("oracle") is None
        mock_conn.rollback.assert_called_once()


class TestRollbackTransaction:
    def test_rollback_clears_state(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import (
            start_transaction,
            rollback_transaction,
            get_active_connection,
        )
        mock_conn = MagicMock()
        start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        rollback_transaction("oracle")
        assert get_active_connection("oracle") is None
        mock_conn.rollback.assert_called_once()
        mock_conn.close.assert_called_once()

    def test_rollback_without_begin(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db.transaction import rollback_transaction
        with pytest.raises(ValueError):
            rollback_transaction("oracle")


class TestIdleTimeout:
    def test_idle_timeout_auto_rollback(self, readwrite_env):
        os.environ["TRANSACTION_IDLE_TIMEOUT"] = "1"
        _reload_for_txn()
        from data_mcp.db import transaction as txn_mod
        mock_conn = MagicMock()
        txn_mod.start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        # Искусственно старим транзакцию
        txn_mod._active_txns["oracle"].started_at = time.monotonic() - 10
        with pytest.raises(RuntimeError, match="таймаут"):
            txn_mod.check_txn_idle_timeout("oracle")
        assert txn_mod.get_active_connection("oracle") is None
        mock_conn.rollback.assert_called_once()
        mock_conn.close.assert_called_once()
        txn_mod.clear_transaction("oracle")

    def test_no_timeout_when_fresh(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db import transaction as txn_mod
        mock_conn = MagicMock()
        txn_mod.start_transaction("oracle", "TESTSCHEMA", _connect_factory(mock_conn))
        txn_mod.check_txn_idle_timeout("oracle")  # не должен бросить
        mock_conn.rollback.assert_not_called()
        txn_mod.clear_transaction("oracle")

    def test_no_active_txn_is_noop(self, readwrite_env):
        _reload_for_txn()
        from data_mcp.db import transaction as txn_mod
        txn_mod.check_txn_idle_timeout("oracle")  # не должен бросить