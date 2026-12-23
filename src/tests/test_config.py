import os
import sys

import pytest

from tests.helpers import write_config, reload_config, oracle_source


class TestMcpModeParsing:
    def test_default_mode_is_readonly(self, readonly_env):
        reload_config()
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly
        assert not mcp_mode.can_write

    def test_readwrite_mode_parsed(self, readwrite_env):
        reload_config()
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readwrite
        assert mcp_mode.can_write

    def test_invalid_mode_exits(self, config_file):
        write_config(config_file, {
            "mode": "invalid",
            "sources": {"oracle": oracle_source()},
        })
        with pytest.raises(SystemExit) as exc:
            reload_config()
        assert exc.value.code == 1

    def test_empty_mode_defaults_to_readonly(self, config_file):
        write_config(config_file, {
            "mode": "",
            "sources": {"oracle": oracle_source()},
        })
        reload_config()
        from data_mcp.core.config import mcp_mode, McpMode
        assert mcp_mode == McpMode.readonly


class TestWriteSchemas:
    def test_write_schemas_parsed(self, readwrite_env):
        reload_config()
        from data_mcp.core.config import WRITE_SCHEMAS
        assert "TESTSCHEMA" in WRITE_SCHEMAS
        assert "OTHERSCHEMA" in WRITE_SCHEMAS

    def test_write_schemas_uppercased(self, config_file):
        write_config(config_file, {
            "mode": "readwrite",
            "write_schemas": ["lower_schema"],
            "sources": {"oracle": oracle_source()},
        })
        reload_config()
        from data_mcp.core.config import WRITE_SCHEMAS
        assert "LOWER_SCHEMA" in WRITE_SCHEMAS

    def test_validate_write_schema_ok(self, readwrite_env):
        reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        validate_write_schema("TESTSCHEMA")
        validate_write_schema("testschema")

    def test_validate_write_schema_rejects_bad(self, readwrite_env):
        reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError):
            validate_write_schema("BADSCHEMA")

    def test_validate_write_schema_blocks_readonly(self, readonly_env):
        reload_config()
        from data_mcp.db.schema_pool import validate_write_schema
        with pytest.raises(ValueError, match="readonly"):
            validate_write_schema("ANYSCHEMA")


class TestConfigFile:
    """Загрузка YAML-конфига."""

    def test_yaml_config_enables_source(self, config_file):
        write_config(config_file, {"sources": {"oracle": oracle_source(
            user="cfg_user", password="cfg_pass")}})
        reload_config()
        from data_mcp.core.config import get_source, validate_config
        validate_config()  # не должен упасть
        src = get_source("oracle")
        assert src["config"]["user"] == "cfg_user"
        assert src["config"]["password"] == "cfg_pass"

    def test_missing_config_file_is_not_fatal(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DATA_MCP_CONFIG", str(tmp_path / "nope.yaml"))
        reload_config()  # не должен упасть
        from data_mcp.core.config import MCP_PORT
        assert MCP_PORT == 8000

    def test_broken_yaml_exits(self, config_file):
        config_file.write_text("sources: [unclosed", encoding="utf-8")
        with pytest.raises(SystemExit):
            reload_config()

    def test_non_dict_yaml_exits(self, config_file):
        config_file.write_text("- one\n- two\n", encoding="utf-8")
        with pytest.raises(SystemExit):
            reload_config()

    def test_unknown_section_warns(self, config_file, capsys):
        write_config(config_file, {"sources": {"oracle": oracle_source()},
                                   "unknow_section": {}})
        reload_config()
        captured = capsys.readouterr()
        assert "unknow_section" in captured.err

    def test_data_mcp_config_env_selects_file(self, tmp_path, monkeypatch):
        alt = tmp_path / "alt.yaml"
        write_config(alt, {"server": {"port": 9999},
                           "sources": {"oracle": oracle_source()}})
        monkeypatch.setenv("DATA_MCP_CONFIG", str(alt))
        reload_config()
        from data_mcp.core.config import MCP_PORT
        assert MCP_PORT == 9999


class TestLimits:
    def test_defaults(self, readonly_env):
        reload_config()
        from data_mcp.core.config import DEFAULT_ROW_LIMIT, QUERY_TIMEOUT
        assert DEFAULT_ROW_LIMIT == 100
        assert QUERY_TIMEOUT == 30

    def test_custom_limits(self, config_file):
        write_config(config_file, {
            "limits": {"default_row_limit": 500, "query_timeout": 5},
            "sources": {"oracle": oracle_source()},
        })
        reload_config()
        from data_mcp.core.config import DEFAULT_ROW_LIMIT, QUERY_TIMEOUT
        assert DEFAULT_ROW_LIMIT == 500
        assert QUERY_TIMEOUT == 5

    def test_bad_limit_exits(self, config_file):
        write_config(config_file, {"limits": {"query_timeout": "abc"}})
        with pytest.raises(SystemExit):
            reload_config()


class TestLogging:
    def test_logs_disabled_by_default(self, readonly_env):
        reload_config()
        from data_mcp.core.config import LOG_ENABLED
        assert LOG_ENABLED is False

    def test_setup_logging_noop_when_disabled(self, readonly_env, tmp_path, monkeypatch):
        """При log_enabled=false файл логов не создаётся."""
        reload_config()
        import data_mcp.core.config as config
        log_path = tmp_path / "queries.log"
        monkeypatch.setattr(config, "QUERY_LOG_PATH", str(log_path))
        config.setup_logging()
        assert not log_path.exists()

    def test_setup_logging_creates_file_when_enabled(self, config_file, tmp_path, monkeypatch):
        write_config(config_file, {
            "settings": {"log_enabled": True},
            "sources": {"oracle": oracle_source()},
        })
        reload_config()
        import data_mcp.core.config as config
        log_path = tmp_path / "queries.log"
        monkeypatch.setattr(config, "QUERY_LOG_PATH", str(log_path))
        config.setup_logging()
        assert log_path.exists()

    def test_settings_accept_bool(self, config_file):
        write_config(config_file, {"settings": {"log_enabled": True,
                                                "audit_enabled": False}})
        reload_config()
        from data_mcp.core.config import LOG_ENABLED, AUDIT_ENABLED
        assert LOG_ENABLED is True
        assert AUDIT_ENABLED is False


class TestValidateConfig:
    def test_no_sources_exits(self, config_file):
        # Конфиг без секции sources
        with pytest.raises(SystemExit):
            reload_config()
            from data_mcp.core.config import validate_config
            validate_config()

    def test_readwrite_without_schemas_exits(self, config_file):
        write_config(config_file, {
            "mode": "readwrite",
            "sources": {"oracle": oracle_source()},
        })
        with pytest.raises(SystemExit):
            reload_config()
            from data_mcp.core.config import validate_config
            validate_config()

    def test_valid_config_passes(self, readwrite_env):
        reload_config()
        from data_mcp.core.config import validate_config
        validate_config()


class TestServerSettings:
    def test_defaults(self, readonly_env):
        reload_config()
        from data_mcp.core.config import MCP_HOST, MCP_PORT
        assert MCP_HOST == "127.0.0.1"
        assert MCP_PORT == 8000

    def test_custom_host_port(self, config_file):
        write_config(config_file, {
            "server": {"host": "0.0.0.0", "port": 9123},
            "sources": {"oracle": oracle_source()},
        })
        reload_config()
        from data_mcp.core.config import MCP_HOST, MCP_PORT
        assert MCP_HOST == "0.0.0.0"
        assert MCP_PORT == 9123

    def test_invalid_port_exits(self, config_file):
        write_config(config_file, {"server": {"port": "not-a-number"}})
        with pytest.raises(SystemExit):
            reload_config()

    def test_port_out_of_range_exits(self, config_file):
        write_config(config_file, {"server": {"port": 70000}})
        with pytest.raises(SystemExit):
            reload_config()