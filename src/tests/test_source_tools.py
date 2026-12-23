"""Тесты инструмента list_sources."""
import importlib
import os
import sys


def _reload_config():
    for m in ("data_mcp.core.config", "data_mcp.db.schema_pool"):
        if m in sys.modules:
            importlib.reload(sys.modules[m])


class TestListSources:
    def test_lists_named_and_default(self, env_cleanup):
        os.environ.update({
            "ORACLE_JDBC_JAR": "/fake.jar",
            "ORACLE_JDBC_URL": "jdbc:oracle:thin:@default",
            "ORACLE_USER": "u",
            "ORACLE_PASSWORD": "p",
            "ORACLE_SALES_JDBC_JAR": "/fake.jar",
            "ORACLE_SALES_JDBC_URL": "jdbc:oracle:thin:@sales",
            "ORACLE_SALES_USER": "u",
            "ORACLE_SALES_PASSWORD": "p",
            "KAFKA_BOOTSTRAP_SERVERS": "localhost:9092",
        })
        _reload_config()
        from data_mcp.tools.source_tools import list_sources
        result = list_sources()
        assert "`oracle`" in result
        assert "`sales`" in result
        assert "`kafka`" in result
        # Учётные данные не светятся
        assert "PASSWORD" not in result

    def test_no_sources(self, env_cleanup):
        _reload_config()
        from data_mcp.tools.source_tools import list_sources
        result = list_sources()
        assert "Источники не настроены" in result