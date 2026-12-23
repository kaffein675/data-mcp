import importlib
import os
import sys
from unittest.mock import patch, MagicMock

import pytest

from tests.helpers import write_config, oracle_source, pg_source


def _reload_for_pg():
    """Перезагружает все зависимости PostgreSQL-модулей."""
    mods = [
        "data_mcp.core.config",
        "data_mcp.db.schema_pool",
        "data_mcp.db.postgres",
        "data_mcp.core.security",
        "data_mcp.core.app",
        "data_mcp.tools.pg_reader",
        "data_mcp.tools.pg_dml",
    ]
    for m in mods:
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestPgConnection:
    def test_connect_uses_postgres_driver(self, pg_env):
        _reload_for_pg()
        from data_mcp.db.postgres import get_connection
        from tests.conftest import fake_jar

        mock_conn = MagicMock()
        with patch("data_mcp.db.connection.jaydebeapi.connect", return_value=mock_conn) as mock_connect:
            conn = get_connection()

        assert conn is mock_conn
        args = mock_connect.call_args[0]
        assert args[0] == "org.postgresql.Driver"
        assert args[1] == "jdbc:postgresql://localhost:5432/testdb"
        assert args[2]["user"] == "pg_user"
        assert args[2]["password"] == "pg_pass"
        assert args[3] == fake_jar()

    def test_autocommit_param(self, pg_env):
        _reload_for_pg()
        from data_mcp.db.postgres import get_connection

        mock_conn = MagicMock()
        with patch("data_mcp.db.connection.jaydebeapi.connect", return_value=mock_conn):
            get_connection(autocommit=False)

        assert mock_conn.autocommit is False


class TestPgRowLimit:
    def test_wraps_with_limit(self):
        from data_mcp.db.postgres import apply_row_limit
        result = apply_row_limit("SELECT * FROM t", 10)
        assert "LIMIT 10" in result
        assert "SELECT * FROM (SELECT * FROM t)" in result

    def test_limit_applies_to_cte(self):
        from data_mcp.db.postgres import apply_row_limit
        result = apply_row_limit("WITH x AS (SELECT 1) SELECT * FROM x", 5)
        assert "LIMIT 5" in result


class TestPgMeta:
    def test_table_exists_true(self):
        from data_mcp.db.postgres import table_exists
        conn = MagicMock()
        conn.cursor().fetchone.return_value = (1,)
        assert table_exists(conn, "public", "users") is True

    def test_table_exists_false(self):
        from data_mcp.db.postgres import table_exists
        conn = MagicMock()
        conn.cursor().fetchone.return_value = (0,)
        assert table_exists(conn, "public", "missing") is False

    def test_get_columns(self):
        from data_mcp.db.postgres import get_columns
        conn = MagicMock()
        conn.cursor().fetchall.return_value = [("id",), ("name",)]
        assert get_columns(conn, "public", "users") == ["id", "name"]


class TestPgIdentifierValidation:
    def test_valid_names(self):
        from data_mcp.core.security import validate_pg_identifier
        validate_pg_identifier("public", "Схема")
        validate_pg_identifier("my_table", "Таблица")
        validate_pg_identifier("_tmp", "Таблица")
        validate_pg_identifier("a" * 63, "Таблица")

    def test_starts_with_digit_rejected(self):
        from data_mcp.core.security import validate_pg_identifier
        with pytest.raises(ValueError):
            validate_pg_identifier("1table", "Таблица")

    def test_too_long_rejected(self):
        from data_mcp.core.security import validate_pg_identifier
        with pytest.raises(ValueError):
            validate_pg_identifier("a" * 64, "Таблица")

    def test_injection_rejected(self):
        from data_mcp.core.security import validate_pg_identifier
        with pytest.raises(ValueError):
            validate_pg_identifier("public; DROP TABLE x", "Схема")

    def test_dollar_rejected(self):
        """$ допустим в Oracle, но не в правилах PG-идентификаторов."""
        from data_mcp.core.security import validate_pg_identifier
        with pytest.raises(ValueError):
            validate_pg_identifier("my$table", "Таблица")


class TestPgWriteSchemas:
    def test_validate_ok(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.db.schema_pool import validate_pg_write_schema
        validate_pg_write_schema("public")
        validate_pg_write_schema("analytics")

    def test_case_matters(self, pg_readwrite_env):
        """PG-схемы чувствительны к регистру: PUBLIC != public."""
        _reload_for_pg()
        from data_mcp.db.schema_pool import validate_pg_write_schema
        with pytest.raises(ValueError):
            validate_pg_write_schema("PUBLIC")

    def test_rejects_unknown(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.db.schema_pool import validate_pg_write_schema
        with pytest.raises(ValueError, match="не в списке"):
            validate_pg_write_schema("secret")

    def test_blocks_readonly(self, pg_env):
        _reload_for_pg()
        from data_mcp.db.schema_pool import validate_pg_write_schema
        with pytest.raises(ValueError, match="readonly"):
            validate_pg_write_schema("public")

    def test_format_readonly(self, pg_env):
        _reload_for_pg()
        from data_mcp.db.schema_pool import format_pg_write_schemas
        result = format_pg_write_schemas()
        assert "readonly" in result
        assert "postgres_write_schemas" in result

    def test_format_readwrite(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.db.schema_pool import format_pg_write_schemas
        result = format_pg_write_schemas()
        assert "public" in result
        assert "analytics" in result


class TestPgExecuteQuery:
    def test_normal_select(self, pg_env):
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.description = [("id",), ("name",)]
        mock_curs.fetchall.return_value = [(1, "test")]
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_reader.get_connection", return_value=mock_conn):
            result = pg_execute_query("SELECT * FROM users WHERE id = 1")
            assert "1" in result
            assert "test" in result

    def test_non_select_rejected(self, pg_env):
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query
        result = pg_execute_query("UPDATE users SET name = 'x'")
        assert "только SELECT" in result

    def test_semicolon_blocked(self, pg_env):
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query
        result = pg_execute_query("SELECT * FROM t; DROP TABLE t")
        assert "Множественные операторы" in result

    def test_copy_blocked(self, pg_env):
        """COPY — опасная операция PostgreSQL, должна блокироваться."""
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query
        result = pg_execute_query("SELECT COPY FROM pg_catalog.pg_file")
        assert "запрещённые" in result

    def test_dangerous_subquery_blocked(self, pg_env):
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query
        result = pg_execute_query(
            "SELECT * FROM t WHERE EXISTS (DELETE FROM t RETURNING *)"
        )
        assert "запрещённые" in result

    def test_row_limit_applied(self, pg_env):
        _reload_for_pg()
        from data_mcp.tools.pg_reader import pg_execute_query

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.description = [("id",)]
        mock_curs.fetchall.return_value = []
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_reader.get_connection", return_value=mock_conn):
            pg_execute_query("SELECT * FROM t", row_limit=7)
            executed_sql = mock_curs.execute.call_args[0][0]
            assert "LIMIT 7" in executed_sql


class TestPgInsertRows:
    def test_insert_single_row(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "name"]):
                    result = pg_insert_rows(
                        "public", "users", [{"id": 1, "name": "Test"}]
                    )
                    assert "Вставлено" in result
                    mock_conn.commit.assert_called_once()

    def test_insert_case_insensitive_columns(self, pg_readwrite_env):
        """Колонки можно передавать в любом регистре."""
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "name"]):
                    result = pg_insert_rows(
                        "public", "users", [{"ID": 1, "NAME": "Test"}]
                    )
                    assert "Вставлено" in result
                    sql = mock_curs.execute.call_args[0][0]
                    # SQL использует реальные имена колонок из каталога
                    assert "id, name" in sql

    def test_insert_batch_multi_values(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 2
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "name"]):
                    result = pg_insert_rows(
                        "public", "users",
                        [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}],
                    )
                    assert "Вставлено" in result
                    sql = mock_curs.execute.call_args[0][0]
                    # Множественная вставка: VALUES (?, ?), (?, ?)
                    assert sql.count("VALUES") == 1
                    assert sql.count("(?, ?)") == 2

    def test_insert_unknown_column(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = MagicMock()

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id"]):
                    with pytest.raises(RuntimeError, match="Колонка"):
                        pg_insert_rows("public", "users", [{"unknown": 1}])

    def test_insert_dry_run(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows

        with patch("data_mcp.tools.pg_dml.get_connection"):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "name"]):
                    result = pg_insert_rows(
                        "public", "users",
                        [{"id": 1, "name": "Test"}],
                        dry_run=True,
                    )
                    assert "DRY RUN" in result
                    assert "INSERT INTO" in result

    def test_insert_empty_data(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows
        result = pg_insert_rows("public", "users", [])
        assert "Нет данных" in result

    def test_insert_rejects_unlisted_schema(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_insert_rows
        with patch("data_mcp.tools.pg_dml.get_connection"):
            with pytest.raises(RuntimeError, match="не в списке"):
                pg_insert_rows("secret", "users", [{"id": 1}])


class TestPgUpdateDelete:
    def test_update_basic(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_update_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "status"]):
                    result = pg_update_rows(
                        "public", "users",
                        values={"status": "active"},
                        where={"id": 1},
                    )
                    assert "Обновлено" in result

    def test_update_no_where(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_update_rows
        with pytest.raises(ValueError):
            pg_update_rows("public", "users", values={"status": "x"}, where={})

    def test_delete_basic(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_delete_rows

        mock_conn = MagicMock()
        mock_curs = MagicMock()
        mock_curs.rowcount = 1
        mock_conn.cursor.return_value = mock_curs

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id"]):
                    result = pg_delete_rows("public", "users", where={"id": 1})
                    assert "Удалено" in result

    def test_delete_dry_run(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_delete_rows

        with patch("data_mcp.tools.pg_dml.get_connection"):
            with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
                with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id"]):
                    result = pg_delete_rows(
                        "public", "users", where={"id": 1}, dry_run=True
                    )
                    assert "DRY RUN" in result


class TestPgTransactions:
    def test_begin_commit_cycle(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.db.transaction import get_active_connection
        from data_mcp.tools.pg_dml import (
            pg_begin_transaction,
            pg_commit_transaction,
        )

        mock_conn = MagicMock()
        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            result = pg_begin_transaction("public")
            assert "Транзакция начата" in result
            assert get_active_connection("postgres") is mock_conn

            result = pg_commit_transaction()
            assert "зафиксирована" in result
            assert get_active_connection("postgres") is None

        mock_conn.commit.assert_called_once()

    def test_begin_invalid_schema(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.tools.pg_dml import pg_begin_transaction
        with pytest.raises(ValueError):
            pg_begin_transaction("secret")

    def test_insert_uses_active_transaction(self, pg_readwrite_env):
        _reload_for_pg()
        from data_mcp.db.transaction import get_active_connection, clear_transaction
        from data_mcp.tools.pg_dml import pg_begin_transaction, pg_insert_rows

        mock_conn = MagicMock()
        with patch("data_mcp.tools.pg_dml.get_connection", return_value=mock_conn):
            pg_begin_transaction("public")

        assert get_active_connection("postgres") is mock_conn

        with patch("data_mcp.tools.pg_dml.table_exists", return_value=True):
            with patch("data_mcp.tools.pg_dml.get_columns", return_value=["id", "name"]):
                result = pg_insert_rows("public", "users", [{"id": 1, "name": "T"}])
                assert "Вставлено" in result

        # Внутри транзакции автокоммита нет
        mock_conn.commit.assert_not_called()
        clear_transaction("postgres")

    def test_oracle_and_pg_transactions_isolated(self, config_file):
        """Транзакции Oracle и PostgreSQL независимы."""
        write_config(config_file, {
            "mode": "readwrite",
            "write_schemas": ["TESTSCHEMA"],
            "postgres_write_schemas": ["public"],
            "sources": {"oracle": oracle_source(), "postgres": pg_source()},
        })
        _reload_for_pg()
        from data_mcp.db.transaction import (
            get_active_connection,
            clear_transaction,
        )
        from data_mcp.tools.pg_dml import pg_begin_transaction
        from data_mcp.tools.oracle_dml import oracle_begin_transaction

        pg_conn = MagicMock()
        ora_conn = MagicMock()

        with patch("data_mcp.tools.pg_dml.get_connection", return_value=pg_conn):
            pg_begin_transaction("public")
        with patch("data_mcp.tools.oracle_dml.get_connection", return_value=ora_conn):
            oracle_begin_transaction("TESTSCHEMA")

        assert get_active_connection("postgres") is pg_conn
        assert get_active_connection("oracle") is ora_conn

        # Откат одной транзакции не влияет на другую
        from data_mcp.db.transaction import rollback_transaction
        rollback_transaction("postgres")
        assert get_active_connection("postgres") is None
        assert get_active_connection("oracle") is ora_conn
        clear_transaction("oracle")