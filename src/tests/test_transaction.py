import importlib
import os
import sys
from unittest.mock import patch, MagicMock
import pytest
import time


def _reload_for_txn():
    """Перезагружает зависимости транзакций."""
    if "jdbc_oracle_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.core.config"])
    if "jdbc_oracle_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.db.schema_pool"])
    if "jdbc_oracle_mcp.db.connection" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.db.connection"])
    if "jdbc_oracle_mcp.db.transaction" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.db.transaction"])


class TestBeginTransaction:
    def test_begin_sets_state(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            get_active_connection,
            get_active_schema,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_get_conn.return_value = MagicMock()
            begin_transaction("TESTSCHEMA")
            assert get_active_connection() is not None
            assert get_active_schema() == "TESTSCHEMA"
            _clear_transaction()

    def test_begin_double_raises(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            get_active_connection,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_conn1 = MagicMock()
            mock_conn2 = MagicMock()
            mock_get_conn.side_effect = [mock_conn1, mock_conn2]
            begin_transaction("TESTSCHEMA")
            begin_transaction("TESTSCHEMA")
            assert get_active_connection() == mock_conn2
            mock_conn1.rollback.assert_called_once()
            mock_conn1.close.assert_called_once()
            _clear_transaction()

    def test_begin_invalid_schema(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import begin_transaction
        with pytest.raises(ValueError):
            begin_transaction("BADSCHEMA")


class TestCommitTransaction:
    def test_commit_clears_state(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            commit_transaction,
            get_active_connection,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_conn = MagicMock()
            mock_get_conn.return_value = mock_conn
            begin_transaction("TESTSCHEMA")
            commit_transaction()
            assert get_active_connection() is None
            mock_conn.commit.assert_called_once()
            mock_conn.close.assert_called_once()

    def test_commit_without_begin(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import commit_transaction
        with pytest.raises(ValueError):
            commit_transaction()


class TestRollbackTransaction:
    def test_rollback_clears_state(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            rollback_transaction,
            get_active_connection,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_conn = MagicMock()
            mock_get_conn.return_value = mock_conn
            begin_transaction("TESTSCHEMA")
            rollback_transaction()
            assert get_active_connection() is None
            mock_conn.rollback.assert_called_once()
            mock_conn.close.assert_called_once()

    def test_rollback_without_begin(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import rollback_transaction
        with pytest.raises(ValueError):
            rollback_transaction()


class TestBeginAutoRollback:
    def test_begin_double_auto_rollback(self, readwrite_env):
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            get_active_connection,
            get_active_schema,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_conn1 = MagicMock()
            mock_conn2 = MagicMock()
            mock_get_conn.side_effect = [mock_conn1, mock_conn2]
            begin_transaction("TESTSCHEMA")
            begin_transaction("OTHERSCHEMA")
            assert get_active_connection() == mock_conn2
            assert get_active_schema() == "OTHERSCHEMA"
            mock_conn1.rollback.assert_called_once()
            mock_conn1.close.assert_called_once()
            _clear_transaction()


class TestIdleTimeout:
    def test_idle_timeout_auto_rollback(self, readwrite_env):
        os.environ["TRANSACTION_IDLE_TIMEOUT"] = "1"
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            _check_txn_idle_timeout,
            get_active_connection,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_conn = MagicMock()
            mock_get_conn.return_value = mock_conn
            begin_transaction("TESTSCHEMA")
            with patch("jdbc_oracle_mcp.db.transaction._txn_started_at", time.monotonic() - 10):
                with pytest.raises(RuntimeError, match="таймаут"):
                    _check_txn_idle_timeout()
            assert get_active_connection() is None
            mock_conn.rollback.assert_called_once()
            mock_conn.close.assert_called_once()
        _clear_transaction()

    def test_idle_timeout_raises_runtime_error(self, readwrite_env):
        os.environ["TRANSACTION_IDLE_TIMEOUT"] = "1"
        _reload_for_txn()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            _check_txn_idle_timeout,
            _clear_transaction,
        )
        with patch("jdbc_oracle_mcp.db.transaction.get_connection") as mock_get_conn:
            mock_get_conn.return_value = MagicMock()
            begin_transaction("TESTSCHEMA")
            with patch("jdbc_oracle_mcp.db.transaction._txn_started_at", time.monotonic() - 10):
                with pytest.raises(RuntimeError, match="таймаут"):
                    _check_txn_idle_timeout()
        _clear_transaction()
