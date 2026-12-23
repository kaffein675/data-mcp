import importlib
import sys
from unittest.mock import patch, MagicMock
import pytest


def _reload_for_dml():
    """Перезагружает все зависимости DML."""
    mods = [
        "data_mcp.core.config",
        "data_mcp.db.schema_pool",
        "data_mcp.db.connection",
        "data_mcp.core.security",
        "data_mcp.core.utils",
        "data_mcp.db.transaction",
        "data_mcp.core.app",
        "data_mcp.tools.oracle_dml",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestInsertRows:
    def test_insert_single_row(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "NAME"]):
                    result = oracle_insert_rows("TESTSCHEMA", "EMP", [{"ID": 1, "NAME": "Test"}])
                    assert "Вставлено" in result
                    mock_conn.commit.assert_called_once()

    def test_insert_dry_run(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_insert_rows

        with patch("data_mcp.tools.oracle_dml.get_connection"):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "NAME"]):
                    result = oracle_insert_rows(
                        "TESTSCHEMA", "EMP",
                        [{"ID": 1, "NAME": "Test"}],
                        dry_run=True,
                    )
                    assert "DRY RUN" in result
                    assert "INSERT INTO" in result

    def test_insert_empty_data(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_insert_rows
        result = oracle_insert_rows("TESTSCHEMA", "EMP", [])
        assert "Нет данных" in result

    def test_insert_batch(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 2
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "NAME"]):
                    result = oracle_insert_rows(
                        "TESTSCHEMA", "EMP",
                        [{"ID": 1, "NAME": "A"}, {"ID": 2, "NAME": "B"}],
                    )
                    assert "Вставлено" in result


class TestUpdateRows:
    def test_update_basic(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_update_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "STATUS"]):
                    result = oracle_update_rows(
                        "TESTSCHEMA", "EMP",
                        values={"STATUS": "ACTIVE"},
                        where={"ID": 1},
                    )
                    assert "Обновлено" in result

    def test_update_no_where(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_update_rows
        with pytest.raises(ValueError):
            oracle_update_rows("TESTSCHEMA", "EMP", values={"STATUS": "X"}, where={})

    def test_update_empty_values(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_update_rows
        result = oracle_update_rows("TESTSCHEMA", "EMP", values={}, where={"ID": 1})
        assert "Нет данных" in result

    def test_update_dry_run(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_update_rows

        with patch("data_mcp.tools.oracle_dml.get_connection"):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "STATUS"]):
                    result = oracle_update_rows(
                        "TESTSCHEMA", "EMP",
                        values={"STATUS": "ACTIVE"},
                        where={"ID": 1},
                        dry_run=True,
                    )
                    assert "DRY RUN" in result


class TestDeleteRows:
    def test_delete_basic(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_delete_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID"]):
                    result = oracle_delete_rows("TESTSCHEMA", "EMP", where={"ID": 1})
                    assert "Удалено" in result

    def test_delete_no_where(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_delete_rows
        with pytest.raises(ValueError):
            oracle_delete_rows("TESTSCHEMA", "EMP", where={})

    def test_delete_dry_run(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_delete_rows

        with patch("data_mcp.tools.oracle_dml.get_connection"):
            with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID"]):
                    result = oracle_delete_rows(
                        "TESTSCHEMA", "EMP",
                        where={"ID": 1},
                        dry_run=True,
                    )
                    assert "DRY RUN" in result


class TestDmlInTransaction:
    def test_insert_uses_active_transaction(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.db.transaction import (
            get_active_connection,
            clear_transaction,
        )
        from data_mcp.tools.oracle_dml import (
            oracle_begin_transaction,
            oracle_insert_rows,
        )

        mock_conn = MagicMock()
        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            oracle_begin_transaction("TESTSCHEMA")

        assert get_active_connection("oracle") is mock_conn

        with patch("data_mcp.tools.oracle_dml.table_exists", return_value=True):
            with patch("data_mcp.tools.oracle_dml.get_columns", return_value=["ID", "NAME"]):
                # Должно использоваться соединение транзакции, а не новое
                result = oracle_insert_rows("TESTSCHEMA", "EMP", [{"ID": 1, "NAME": "Test"}])
                assert "Вставлено" in result

        # Вставка внутри транзакции не коммитит автоматически
        mock_conn.commit.assert_not_called()
        clear_transaction("oracle")


class TestOracleTransactionTools:
    def test_begin_commit_cycle(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.db.transaction import get_active_connection
        from data_mcp.tools.oracle_dml import (
            oracle_begin_transaction,
            oracle_commit_transaction,
        )

        mock_conn = MagicMock()
        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            result = oracle_begin_transaction("TESTSCHEMA")
            assert "Транзакция начата" in result
            assert get_active_connection("oracle") is mock_conn

            result = oracle_commit_transaction()
            assert "зафиксирована" in result
            assert get_active_connection("oracle") is None

        mock_conn.commit.assert_called_once()
        mock_conn.close.assert_called_once()

    def test_begin_invalid_schema(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_begin_transaction
        with pytest.raises(ValueError):
            oracle_begin_transaction("BADSCHEMA")

    def test_begin_without_write_mode_raises(self, readonly_env):
        """В readonly-режиме транзакционные функции всё равно валидируют запись."""
        _reload_for_dml()
        from data_mcp.tools.oracle_dml import oracle_begin_transaction
        with pytest.raises(ValueError, match="readonly"):
            oracle_begin_transaction("TESTSCHEMA")

    def test_rollback_tool(self, readwrite_env):
        _reload_for_dml()
        from data_mcp.db.transaction import get_active_connection
        from data_mcp.tools.oracle_dml import (
            oracle_begin_transaction,
            oracle_rollback_transaction,
        )

        mock_conn = MagicMock()
        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=mock_conn):
            oracle_begin_transaction("TESTSCHEMA")
            result = oracle_rollback_transaction()
            assert "отменена" in result
            assert get_active_connection("oracle") is None

        mock_conn.rollback.assert_called_once()
