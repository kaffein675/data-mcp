import importlib
import os
import sys
import pytest


def _reload_config():
    """Перезагружает config и зависимости с учётом текущих env vars."""
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.schema_pool"])


class TestMcpModeParsing:
    def test_default_mode_is_readonly(self, readonly_env):
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly
        assert not mcp_mode.can_write

    def test_readwrite_mode_parsed(self, readwrite_env):
        _reload_config()
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readwrite
        assert mcp_mode.can_write

    def test_invalid_mode_exits(self, env_cleanup):
        os.environ["MCP_MODE"] = "invalid"
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@x"
        os.environ["ORACLE_USER"] = "u"
        os.environ["ORACLE_PASSWORD"] = "p"

        with pytest.raises(SystemExit) as exc:
            _reload_config()
        assert exc.value.code == 1

    def test_empty_mode_defaults_to_readonly(self, env_cleanup):
        os.environ["MCP_MODE"] = ""
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@x"
        os.environ["ORACLE_USER"] = "u"
        os.environ["ORACLE_PASSWORD"] = "p"

        _reload_config()
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly


class TestWriteSchemas:
    def test_write_schemas_parsed(self, readwrite_env):
        _reload_config()
        from data_mcp.core.config import WRITE_SCHEMAS
        assert "TESTSCHEMA" in WRITE_SCHEMAS
        assert "OTHERSCHEMA" in WRITE_SCHEMAS

    def test_validate_write_schema_ok(self, readwrite_env):
        _reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("TESTSCHEMA")
        validate_write_schema("testschema")

    def test_validate_write_schema_rejects_bad(self, readwrite_env):
        _reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("BADSCHEMA")

    def test_validate_write_schema_blocks_readonly(self, readonly_env):
        _reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError, match="readonly"):
            validate_write_schema("ANYSCHEMA")


class TestValidateConfig:
    def test_missing_vars_exits(self, env_cleanup):
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        # URL, USER, PASSWORD missing
        with pytest.raises(SystemExit):
            _reload_config()
            from data_mcp.core.config import validate_config
            validate_config()

    def test_readwrite_without_schemas_exits(self, env_cleanup):
        os.environ["MCP_MODE"] = "readwrite"
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@x"
        os.environ["ORACLE_USER"] = "u"
        os.environ["ORACLE_PASSWORD"] = "p"
        # WRITE_SCHEMAS not set

        with pytest.raises(SystemExit):
            _reload_config()
            from data_mcp.core.config import validate_config
            validate_config()

    def test_valid_config_passes(self, readwrite_env):
        _reload_config()
        from data_mcp.core.config import validate_config
        validate_config()


class TestLogging:
    def test_logs_disabled_by_default(self, readonly_env):
        _reload_config()
        from data_mcp.core.config import LOG_ENABLED
        assert LOG_ENABLED is False

    def test_setup_logging_noop_when_disabled(self, readonly_env, tmp_path, monkeypatch):
        """При LOG_ENABLED=false файл логов не создаётся."""
        _reload_config()
        import data_mcp.core.config as config
        log_path = tmp_path / "queries.log"
        monkeypatch.setattr(config, "QUERY_LOG_PATH", str(log_path))
        config.setup_logging()
        assert not log_path.exists()

    def test_setup_logging_creates_file_when_enabled(self, readonly_env, tmp_path, monkeypatch):
        os.environ["LOG_ENABLED"] = "true"
        _reload_config()
        import data_mcp.core.config as config
        log_path = tmp_path / "queries.log"
        monkeypatch.setattr(config, "QUERY_LOG_PATH", str(log_path))
        config.setup_logging()
        assert log_path.exists()

    def test_setup_logging_accepts_true_variants(self, readonly_env):
        for value in ("true", "1", "yes", "TRUE", "Yes"):
            os.environ["LOG_ENABLED"] = value
            _reload_config()
            from data_mcp.core.config import LOG_ENABLED
            assert LOG_ENABLED is True, f"LOG_ENABLED={value!r} should enable logging"


class TestEnvFile:
    """Загрузка конфигурации из env-файла DATA_MCP_ENV."""

    def test_env_file_enables_source(self, env_cleanup, tmp_path):
        env_file = tmp_path / "data-mcp.env"
        env_file.write_text(
            "# Комментарий\n"
            "ORACLE_JDBC_JAR=/fake/ojdbc.jar\n"
            "ORACLE_JDBC_URL=jdbc:oracle:thin:@localhost:1521:xe\n"
            "ORACLE_USER=env_user\n"
            'ORACLE_PASSWORD="env_pass"\n',
            encoding="utf-8",
        )
        os.environ["DATA_MCP_ENV"] = str(env_file)
        _reload_config()
        from data_mcp.core.config import validate_config, USER, PASSWORD
        validate_config()  # не должен упасть
        assert USER == "env_user"
        assert PASSWORD == "env_pass"  # кавычки обрезаны

    def test_real_env_wins_over_file(self, env_cleanup, tmp_path):
        env_file = tmp_path / "data-mcp.env"
        env_file.write_text("ORACLE_USER=from_file\n", encoding="utf-8")
        os.environ["DATA_MCP_ENV"] = str(env_file)
        os.environ["ORACLE_USER"] = "from_env"
        _reload_config()
        from data_mcp.core.config import USER
        assert USER == "from_env"

    def test_missing_env_file_is_not_fatal(self, env_cleanup, tmp_path):
        os.environ["DATA_MCP_ENV"] = str(tmp_path / "nope.env")
        _reload_config()  # не должен упасть
        from data_mcp.core.config import MCP_PORT
        assert MCP_PORT == 8000

    def test_empty_data_mcp_env_is_noop(self, env_cleanup):
        os.environ["DATA_MCP_ENV"] = ""
        _reload_config()  # не должен упасть


class TestServerSettings:
    def test_defaults(self, readonly_env):
        _reload_config()
        from data_mcp.core.config import MCP_HOST, MCP_PORT
        assert MCP_HOST == "127.0.0.1"
        assert MCP_PORT == 8000

    def test_custom_host_port(self, readonly_env):
        os.environ["MCP_HOST"] = "0.0.0.0"
        os.environ["MCP_PORT"] = "9123"
        _reload_config()
        from data_mcp.core.config import MCP_HOST, MCP_PORT
        assert MCP_HOST == "0.0.0.0"
        assert MCP_PORT == 9123

    def test_invalid_port_exits(self, readonly_env):
        os.environ["MCP_PORT"] = "not-a-number"
        with pytest.raises(SystemExit):
            _reload_config()

    def test_port_out_of_range_exits(self, readonly_env):
        os.environ["MCP_PORT"] = "70000"
        with pytest.raises(SystemExit):
            _reload_config()
