import importlib
import os
import sys
import pytest


def _reload_config():
    """Перезагружает config и зависимости с учётом текущих env vars."""
    if "jdbc_oracle_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.core.config"])
    if "jdbc_oracle_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.db.schema_pool"])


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

    def test_validate_write_schema_ok(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("TESTSCHEMA")
        validate_write_schema("testschema")

    def test_validate_write_schema_rejects_bad(self, readwrite_env):
        _reload_config()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("BADSCHEMA")

    def test_validate_write_schema_blocks_readonly(self, readonly_env):
        _reload_config()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError, match="readonly"):
            validate_write_schema("ANYSCHEMA")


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
