"""Тесты инструмента list_sources."""
from tests.helpers import write_config, oracle_source, pg_source


def _reload_config():
    import importlib
    import sys
    for m in ("data_mcp.core.config", "data_mcp.db.schema_pool"):
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestListSources:
    def test_lists_named_and_default(self, config_file):
        write_config(config_file, {
            "mode": "readonly",
            "sources": {
                "oracle": oracle_source(),
                "sales": oracle_source(url="jdbc:oracle:thin:@sales"),
                "kafka": {"type": "kafka", "bootstrap_servers": "localhost:9092"},
            },
        })
        _reload_config()
        from data_mcp.tools.source_tools import list_sources
        result = list_sources()
        assert "`oracle`" in result
        assert "`sales`" in result
        assert "`kafka`" in result
        # Учётные данные не светятся
        assert "test_pass" not in result

    def test_no_sources(self, config_file):
        write_config(config_file, {"mode": "readonly"})
        _reload_config()
        from data_mcp.tools.source_tools import list_sources
        result = list_sources()
        assert "Источники не настроены" in result