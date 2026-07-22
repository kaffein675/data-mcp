import importlib
import sys
from unittest.mock import patch, MagicMock
import pytest


def _reload_for_plsql():
    """Перезагружает все зависимости PL/SQL."""
    mods = [
        "jdbc_oracle_mcp.core.config",
        "jdbc_oracle_mcp.db.schema_pool",
        "jdbc_oracle_mcp.db.connection",
        "jdbc_oracle_mcp.core.security",
        "jdbc_oracle_mcp.core.utils",
        "jdbc_oracle_mcp.core.app",
        "jdbc_oracle_mcp.tools.plsql",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestGetPackages:
    def test_returns_packages(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import get_packages

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = [
            ("SCHEMA1", "PKG_A", "VALID"),
            ("SCHEMA1", "PKG_B", "VALID"),
        ]
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = get_packages("SCHEMA1")
            assert "PKG_A" in result
            assert "PKG_B" in result


class TestGetPackageInfo:
    def test_returns_info(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import get_package_info

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchone.return_value = (1,)
        mock_curs.fetchall.return_value = [
            ("PROC_A", "P_ID", "NUMBER", "IN", 10),
        ]
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = get_package_info("SCHEMA1", "PKG_A")
            assert "PROC_A" in result


class TestExecutePackage:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_package

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = execute_package("TESTSCHEMA", "PKG", "PROC")
            assert "выполнена" in result.lower() or "Выполнена" in result

    def test_execute_dry_run(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_package

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection"):
            result = execute_package(
                "TESTSCHEMA", "PKG", "PROC",
                dry_run=True,
            )
            assert "DRY RUN" in result


class TestExecuteFunction:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_function

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchone.return_value = ("result_value",)
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = execute_function("SCHEMA1", "PKG", "FN")
            assert "result_value" in result


class TestExecuteSqlScript:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = execute_sql_script("BEGIN NULL; END;", schema="TESTSCHEMA")
            assert "выполнен" in result.lower() or "Выполн" in result

    def test_execute_dry_run(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script
        result = execute_sql_script("BEGIN NULL; END;", dry_run=True)
        assert "DRY RUN" in result

    def test_empty_script(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script
        result = execute_sql_script("")
        assert "пуст" in result.lower()

    def test_execute_without_schema_rejects(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script
        with pytest.raises(ValueError, match="schema обязателен"):
            execute_sql_script("BEGIN NULL; END;")

    def test_execute_with_valid_schema_succeeds(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = execute_sql_script("BEGIN NULL; END;", schema="TESTSCHEMA")
            assert "выполнен" in result.lower() or "Выполн" in result

    def test_execute_with_invalid_schema_rejects(self, readwrite_env):
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script
        with pytest.raises(ValueError, match="не в списке"):
            execute_sql_script("BEGIN NULL; END;", schema="BADSCHEMA")

    def test_execute_without_schema_allowed_when_env_true(self, readwrite_env):
        import os
        os.environ["ALLOW_UNRESTRICTED_SQL"] = "true"
        _reload_for_plsql()
        from jdbc_oracle_mcp.tools.plsql import execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("jdbc_oracle_mcp.tools.plsql.get_connection", return_value=mock_conn):
            result = execute_sql_script("BEGIN NULL; END;")
            assert "выполнен" in result.lower() or "Выполн" in result
