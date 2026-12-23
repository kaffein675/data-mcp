import importlib
import os
import sys
from unittest.mock import patch, MagicMock
import pytest

from tests.helpers import write_config, oracle_source, pg_source


def _reload_for_plsql():
    """Перезагружает все зависимости PL/SQL."""
    mods = [
        "data_mcp.core.config",
        "data_mcp.db.schema_pool",
        "data_mcp.db.connection",
        "data_mcp.core.security",
        "data_mcp.core.utils",
        "data_mcp.core.app",
        "data_mcp.tools.oracle_plsql",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestGetPackages:
    def test_returns_packages(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_get_packages

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = [
            ("SCHEMA1", "PKG_A", "VALID"),
            ("SCHEMA1", "PKG_B", "VALID"),
        ]
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_get_packages("SCHEMA1")
            assert "PKG_A" in result
            assert "PKG_B" in result


class TestGetPackageInfo:
    def test_returns_info(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_get_package_info

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchone.return_value = (1,)
        mock_curs.fetchall.return_value = [
            ("PROC_A", "P_ID", "NUMBER", "IN", 10),
        ]
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_get_package_info("SCHEMA1", "PKG_A")
            assert "PROC_A" in result


class TestExecutePackage:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_package

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_execute_package("TESTSCHEMA", "PKG", "PROC")
            assert "выполнена" in result.lower() or "Выполнена" in result

    def test_execute_dry_run(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_package

        with patch("data_mcp.tools.oracle_plsql.get_connection"):
            result = oracle_execute_package(
                "TESTSCHEMA", "PKG", "PROC",
                dry_run=True,
            )
            assert "DRY RUN" in result


class TestExecuteFunction:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_function

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchone.return_value = ("result_value",)
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_execute_function("SCHEMA1", "PKG", "FN")
            assert "result_value" in result


class TestExecuteSqlScript:
    def test_execute_basic(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_execute_sql_script("BEGIN NULL; END;", schema="TESTSCHEMA")
            assert "выполнен" in result.lower() or "Выполн" in result

    def test_execute_dry_run(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script
        result = oracle_execute_sql_script("BEGIN NULL; END;", dry_run=True)
        assert "DRY RUN" in result

    def test_empty_script(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script
        result = oracle_execute_sql_script("")
        assert "пуст" in result.lower()

    def test_execute_without_schema_rejects(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script
        with pytest.raises(ValueError, match="schema обязателен"):
            oracle_execute_sql_script("BEGIN NULL; END;")

    def test_execute_with_valid_schema_succeeds(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_execute_sql_script("BEGIN NULL; END;", schema="TESTSCHEMA")
            assert "выполнен" in result.lower() or "Выполн" in result

    def test_execute_with_invalid_schema_rejects(self, readwrite_env):
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script
        with pytest.raises(ValueError, match="не в списке"):
            oracle_execute_sql_script("BEGIN NULL; END;", schema="BADSCHEMA")

    def test_execute_without_schema_allowed_when_unrestricted(self, readwrite_env, write_cfg):
        write_cfg({
            "mode": "readwrite",
            "write_schemas": ["TESTSCHEMA"],
            "settings": {"allow_unrestricted_sql": True},
            "sources": {"oracle": oracle_source()},
        })
        _reload_for_plsql()
        from data_mcp.tools.oracle_plsql import oracle_execute_sql_script

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.fetchall.return_value = []
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.oracle_plsql.get_connection", return_value=mock_conn):
            result = oracle_execute_sql_script("BEGIN NULL; END;")
            assert "выполнен" in result.lower() or "Выполн" in result
