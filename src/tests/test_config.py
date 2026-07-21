import importlib
import os
import sys
import pytest


def _reload_config():
    """Перезагружает config с учётом текущих env vars."""
    if "jdbc_oracle_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.core.config"])


class TestMcpModeParsing:
    def test_default_mode_is_readonly(self, readonly_env):
        from jdbc_oracle_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly
        assert not mcp_mode.can_write

    def test_readwrite_mode_parsed(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.core.config import mcp_mode, McpMode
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
        from jdbc_oracle_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly


class TestWriteSchemas:
    def test_write_schemas_parsed(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.core.config import WRITE_SCHEMAS
        assert "TESTSCHEMA" in WRITE_SCHEMAS
        assert "OTHERSCHEMA" in WRITE_SCHEMAS

    def test_is_schema_writable_in_readwrite(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.core.config import is_schema_writable
        assert is_schema_writable("TESTSCHEMA") is True
        assert is_schema_writable("TESTSCHEMA".lower()) is True
        assert is_schema_writable("BADSCHEMA") is False

    def test_readonly_blocks_write(self, readonly_env):
        _reload_config()
        from jdbc_oracle_mcp.core.config import is_schema_writable
        assert is_schema_writable("ANYSCHEMA") is False


class TestValidateConfig:
    def test_missing_vars_exits(self, env_cleanup):
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        # URL, USER, PASSWORD missing
        with pytest.raises(SystemExit):
            _reload_config()
            from jdbc_oracle_mcp.core.config import validate_config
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
            from jdbc_oracle_mcp.core.config import validate_config
            validate_config()

    def test_valid_config_passes(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.core.config import validate_config
        validate_config()
