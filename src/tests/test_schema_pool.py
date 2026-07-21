import importlib
import os
import sys
import pytest


def _reload_modules():
    """Перезагружает config и schema_pool."""
    if "jdbc_oracle_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.core.config"])
    if "jdbc_oracle_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["jdbc_oracle_mcp.db.schema_pool"])


class TestFormatWriteSchemas:
    def test_readonly_mode(self, readonly_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "readonly" in result.lower()

    def test_readwrite_with_schemas(self, readwrite_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "TESTSCHEMA" in result
        assert "OTHERSCHEMA" in result

    def test_readwrite_no_schemas(self, env_cleanup):
        os.environ["MCP_MODE"] = "readwrite"
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@x"
        os.environ["ORACLE_USER"] = "u"
        os.environ["ORACLE_PASSWORD"] = "p"
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "не задан" in result


class TestValidateWriteSchema:
    def test_allowed_schema(self, readwrite_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("TESTSCHEMA")

    def test_denied_schema(self, readwrite_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("BADSCHEMA")

    def test_readonly_mode_denied(self, readonly_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("TESTSCHEMA")

    def test_case_insensitive(self, readwrite_env):
        _reload_modules()
        from jdbc_oracle_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("testschema")
