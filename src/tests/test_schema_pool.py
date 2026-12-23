import importlib
import os
import sys

import pytest

from tests.helpers import write_config, oracle_source


def _reload_modules():
    """Перезагружает config и schema_pool."""
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.schema_pool"])


class TestFormatWriteSchemas:
    def test_readonly_mode(self, readonly_env):
        _reload_modules()
        from data_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "readonly" in result.lower()

    def test_readwrite_with_schemas(self, readwrite_env):
        _reload_modules()
        from data_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "TESTSCHEMA" in result
        assert "OTHERSCHEMA" in result

    def test_readwrite_no_schemas(self, config_file):
        write_config(config_file, {
            "mode": "readwrite",
            "sources": {"oracle": {
                "type": "oracle", "jar": "/fake.jar",
                "url": "jdbc:oracle:thin:@x", "user": "u", "password": "p",
            }},
        })
        _reload_modules()
        from data_mcp.db.schema_pool import format_write_schemas
        result = format_write_schemas()
        assert "не задан" in result


class TestValidateWriteSchema:
    def test_allowed_schema(self, readwrite_env):
        _reload_modules()
        from data_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("TESTSCHEMA")

    def test_denied_schema(self, readwrite_env):
        _reload_modules()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("BADSCHEMA")

    def test_readonly_mode_denied(self, readonly_env):
        _reload_modules()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("TESTSCHEMA")

    def test_case_insensitive(self, readwrite_env):
        _reload_modules()
        from data_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("testschema")
