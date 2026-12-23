import importlib
import sys
from unittest.mock import patch, MagicMock

import pytest


def _reload_for_reader():
    """Перезагружает все зависимости reader."""
    mods = [
        "data_mcp.core.config",
        "data_mcp.db.schema_pool",
        "data_mcp.db.connection",
        "data_mcp.core.utils",
        "data_mcp.core.app",
        "data_mcp.tools.oracle_reader",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestExecuteQueryValidation:
    def test_normal_select_passes(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.description = [("ID",), ("NAME",)]
        mock_curs.fetchall.return_value = [(1, "test")]
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_reader.get_connection", return_value=mock_conn):
            result = oracle_execute_query("SELECT * FROM T WHERE ID = 1")
            assert "1" in result
            assert "test" in result

    def test_grants_table_not_blocked(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.description = [("ID",)]
        mock_curs.fetchall.return_value = [(1,)]
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_reader.get_connection", return_value=mock_conn):
            result = oracle_execute_query("SELECT * FROM GRANTS_TABLE")
            assert "Запрос содержит запрещённые" not in result

    def test_semicolon_blocked(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query
        result = oracle_execute_query("SELECT * FROM T; DROP TABLE T")
        assert "Множественные операторы" in result

    def test_execute_immediate_blocked(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query
        result = oracle_execute_query(
            "SELECT * FROM T WHERE X = (SELECT EXECUTE IMMEDIATE 'DROP TABLE T' FROM DUAL)"
        )
        assert "Запрос содержит запрещённые" in result

    def test_non_select_rejected(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query
        result = oracle_execute_query("INSERT INTO T VALUES (1)")
        assert "только SELECT" in result

    def test_insert_blocked(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query
        result = oracle_execute_query("SELECT * FROM T UNION SELECT * FROM (INSERT INTO T VALUES (1))")
        assert "Запрос содержит запрещённые" in result

    def test_drop_blocked(self, readonly_env):
        _reload_for_reader()
        from data_mcp.tools.oracle_reader import oracle_execute_query
        result = oracle_execute_query("SELECT * FROM T; DROP TABLE T")
        assert "Множественные операторы" in result or "Запрос содержит запрещённые" in result
