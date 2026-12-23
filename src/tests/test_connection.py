"""Тесты внятных ошибок соединений (db.connection._connect)."""
from unittest.mock import patch

import pytest


class TestJdbcErrorWrapping:
    def test_missing_jar(self, env_cleanup):
        from data_mcp.db.connection import _connect
        with pytest.raises(RuntimeError, match="поле jar"):
            _connect("oracle.jdbc.OracleDriver", "", "jdbc:x", {}, "Oracle",
                     "источник 'oracle'")

    def test_missing_jar_file(self, env_cleanup, tmp_path):
        from data_mcp.db.connection import _connect
        missing = str(tmp_path / "no_such_driver.jar")
        with pytest.raises(RuntimeError, match="не найден"):
            _connect("oracle.jdbc.OracleDriver", missing, "jdbc:x", {}, "Oracle",
                     "источник 'oracle'")

    def test_connect_error_mentions_fields(self, env_cleanup, tmp_path):
        from data_mcp.db.connection import _connect
        jar = tmp_path / "d.jar"
        jar.write_text("")
        with patch("jaydebeapi.connect", side_effect=Exception("ORA-12541: TNS:no listener")):
            with pytest.raises(RuntimeError, match="url, user, password"):
                _connect("oracle.jdbc.OracleDriver", str(jar), "jdbc:x", {}, "Oracle",
                         "источник 'oracle'")

    def test_connect_error_unknown(self, env_cleanup, tmp_path):
        from data_mcp.db.connection import _connect
        jar = tmp_path / "d.jar"
        jar.write_text("")
        with patch("jaydebeapi.connect", side_effect=Exception("что-то странное")):
            with pytest.raises(RuntimeError, match="проверьте конфигурацию Oracle"):
                _connect("oracle.jdbc.OracleDriver", str(jar), "jdbc:x", {}, "Oracle",
                         "источник 'oracle'")

    def test_hint_includes_source_name(self, env_cleanup, tmp_path):
        """Подсказка в ошибке упоминает имя источника из конфига."""
        from data_mcp.db.connection import _connect
        jar = tmp_path / "pg.jar"
        jar.write_text("")
        with patch("jaydebeapi.connect", side_effect=Exception("Connection refused")):
            with pytest.raises(RuntimeError, match="sales"):
                _connect("org.postgresql.Driver", str(jar), "jdbc:x", {},
                         "PostgreSQL 'sales'", "источник 'sales'")