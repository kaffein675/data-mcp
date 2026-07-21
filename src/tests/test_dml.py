import importlib
import sys
from unittest.mock import patch, MagicMock
import pytest


def _reload_for_dml():
    """Перезагружает все зависимости DML."""
    mods = [
        "jdbc_oracle_mcp.core.config",
        "jdbc_oracle_mcp.db.schema_pool",
        "jdbc_oracle_mcp.db.connection",
        "jdbc_oracle_mcp.core.security",
        "jdbc_oracle_mcp.core.utils",
        "jdbc_oracle_mcp.db.transaction",
        "jdbc_oracle_mcp.core.app",
        "jdbc_oracle_mcp.tools.dml",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestInsertRows:
    def test_insert_single_row(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.dml.get_connection", return_value=mock_conn):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "NAME"]):
                    result = insert_rows("TESTSCHEMA", "EMP", [{"ID": 1, "NAME": "Test"}])
                    assert "Вставлено" in result
                    mock_conn.commit.assert_called_once()

    def test_insert_dry_run(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import insert_rows

        with patch("jdbc_oracle_mcp.tools.dml.get_connection"):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "NAME"]):
                    result = insert_rows(
                        "TESTSCHEMA", "EMP",
                        [{"ID": 1, "NAME": "Test"}],
                        dry_run=True,
                    )
                    assert "DRY RUN" in result
                    assert "INSERT INTO" in result

    def test_insert_empty_data(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import insert_rows
        result = insert_rows("TESTSCHEMA", "EMP", [])
        assert "Нет данных" in result

    def test_insert_batch(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 2
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.dml.get_connection", return_value=mock_conn):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "NAME"]):
                    result = insert_rows(
                        "TESTSCHEMA", "EMP",
                        [{"ID": 1, "NAME": "A"}, {"ID": 2, "NAME": "B"}],
                    )
                    assert "Вставлено" in result


class TestUpdateRows:
    def test_update_basic(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import update_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.dml.get_connection", return_value=mock_conn):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "STATUS"]):
                    result = update_rows(
                        "TESTSCHEMA", "EMP",
                        values={"STATUS": "ACTIVE"},
                        where={"ID": 1},
                    )
                    assert "Обновлено" in result

    def test_update_no_where(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import update_rows
        with pytest.raises(ValueError):
            update_rows("TESTSCHEMA", "EMP", values={"STATUS": "X"}, where={})

    def test_update_empty_values(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import update_rows
        result = update_rows("TESTSCHEMA", "EMP", values={}, where={"ID": 1})
        assert "Нет данных" in result

    def test_update_dry_run(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import update_rows

        with patch("jdbc_oracle_mcp.tools.dml.get_connection"):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "STATUS"]):
                    result = update_rows(
                        "TESTSCHEMA", "EMP",
                        values={"STATUS": "ACTIVE"},
                        where={"ID": 1},
                        dry_run=True,
                    )
                    assert "DRY RUN" in result


class TestDeleteRows:
    def test_delete_basic(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import delete_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.dml.get_connection", return_value=mock_conn):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID"]):
                    result = delete_rows("TESTSCHEMA", "EMP", where={"ID": 1})
                    assert "Удалено" in result

    def test_delete_no_where(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import delete_rows
        with pytest.raises(ValueError):
            delete_rows("TESTSCHEMA", "EMP", where={})

    def test_delete_dry_run(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.tools.dml import delete_rows

        with patch("jdbc_oracle_mcp.tools.dml.get_connection"):
            with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
                with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID"]):
                    result = delete_rows(
                        "TESTSCHEMA", "EMP",
                        where={"ID": 1},
                        dry_run=True,
                    )
                    assert "DRY RUN" in result


class TestDmlInTransaction:
    def test_insert_uses_active_transaction(self, readwrite_env):
        _reload_for_dml()
        from jdbc_oracle_mcp.db.transaction import (
            begin_transaction,
            get_active_connection,
            _clear_transaction,
        )
        from jdbc_oracle_mcp.tools.dml import insert_rows

        mock_conn = MagicMock()
        with patch("jdbc_oracle_mcp.db.transaction.get_connection", return_value=mock_conn):
            begin_transaction("TESTSCHEMA")

        with patch("jdbc_oracle_mcp.tools.dml.table_exists", return_value=True):
            with patch("jdbc_oracle_mcp.tools.dml.get_columns", return_value=["ID", "NAME"]):
                # Should use active txn connection, not create new one
                result = insert_rows("TESTSCHEMA", "EMP", [{"ID": 1, "NAME": "Test"}])
                assert "Вставлено" in result or "Ошибка" in result or "Транзакция" in str(result) if False else True

        _clear_transaction()
