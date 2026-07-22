from unittest.mock import MagicMock, patch

import pytest


class TestFormatTable:
    def test_basic(self):
        from jdbc_oracle_mcp.core.utils import format_table
        result = format_table(["A", "B"], [(1, 2), (3, 4)])
        assert "| A | B |" in result
        assert "| 1 | 2 |" in result
        assert "| 3 | 4 |" in result

    def test_empty(self):
        from jdbc_oracle_mcp.core.utils import format_table
        result = format_table(["A", "B"], [])
        assert "Результат пуст" in result

    def test_null_values(self):
        from jdbc_oracle_mcp.core.utils import format_table
        result = format_table(["A", "B"], [(1, None)])
        assert "NULL" in result


class TestApplyRowLimit:
    def test_adds_wrapper(self):
        from jdbc_oracle_mcp.core.utils import apply_row_limit
        result = apply_row_limit("SELECT * FROM T", 10)
        assert "ROWNUM" in result
        assert "SELECT * FROM (SELECT * FROM T)" in result

    def test_skips_existing(self):
        from jdbc_oracle_mcp.core.utils import apply_row_limit
        result = apply_row_limit("SELECT * FROM T WHERE ROWNUM <= 5", 10)
        assert result == "SELECT * FROM T WHERE ROWNUM <= 5"

    def test_skips_existing_case_insensitive(self):
        from jdbc_oracle_mcp.core.utils import apply_row_limit
        result = apply_row_limit("select * from t where rownum <= 5", 10)
        assert result == "select * from t where rownum <= 5"

    def test_rownum_in_comment_skips(self):
        from jdbc_oracle_mcp.core.utils import apply_row_limit
        result = apply_row_limit("SELECT * FROM T -- используем ROWNUM", 10)
        assert result == "SELECT * FROM T -- используем ROWNUM"

    def test_rownum_in_string_skips(self):
        from jdbc_oracle_mcp.core.utils import apply_row_limit
        result = apply_row_limit("SELECT 'ROWNUM' FROM DUAL", 10)
        assert result == "SELECT 'ROWNUM' FROM DUAL"


class TestTableExists:
    @patch("jdbc_oracle_mcp.db.connection.jaydebeapi")
    def test_exists_true(self, mock_jdbc):
        from jdbc_oracle_mcp.core.utils import table_exists
        mock_conn = MagicMock()
        mock_jdbc.connect.return_value = mock_conn
        mock_conn.cursor().fetchone.return_value = (1,)

        assert table_exists(mock_conn, "SCHEMA", "TABLE") is True

    @patch("jdbc_oracle_mcp.db.connection.jaydebeapi")
    def test_exists_false(self, mock_jdbc):
        from jdbc_oracle_mcp.core.utils import table_exists
        mock_conn = MagicMock()
        mock_jdbc.connect.return_value = mock_conn
        mock_conn.cursor().fetchone.return_value = (0,)

        assert table_exists(mock_conn, "SCHEMA", "TABLE") is False


class TestGetColumns:
    @patch("jdbc_oracle_mcp.db.connection.jaydebeapi")
    def test_returns_columns(self, mock_jdbc):
        from jdbc_oracle_mcp.core.utils import get_columns
        mock_conn = MagicMock()
        mock_jdbc.connect.return_value = mock_conn
        mock_conn.cursor().fetchall.return_value = [("ID",), ("NAME",), ("STATUS",)]

        result = get_columns(mock_conn, "SCHEMA", "TABLE")
        assert result == ["ID", "NAME", "STATUS"]

    @patch("jdbc_oracle_mcp.db.connection.jaydebeapi")
    def test_empty_columns(self, mock_jdbc):
        from jdbc_oracle_mcp.core.utils import get_columns
        mock_conn = MagicMock()
        mock_jdbc.connect.return_value = mock_conn
        mock_conn.cursor().fetchall.return_value = []

        result = get_columns(mock_conn, "SCHEMA", "TABLE")
        assert result == []
