import importlib
import sys

import pytest

from data_mcp.core import sources

from tests.helpers import write_config, oracle_source, pg_source


def _reload_config():
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.schema_pool"])


class TestParseSources:
    """Разбор секции sources: из core.sources.parse_sources."""

    def test_no_sources_section(self):
        found, warnings = sources.parse_sources(None)
        assert found == {}
        assert warnings == []

    def test_oracle_source(self):
        found, warnings = sources.parse_sources({"oracle": oracle_source()})
        assert set(found) == {"oracle"}
        assert found["oracle"]["type"] == "oracle"
        assert found["oracle"]["config"]["url"] == "jdbc:oracle:thin:@localhost:1521:xe"
        assert warnings == []

    def test_name_lowercased(self):
        found, warnings = sources.parse_sources({"Sales": oracle_source()})
        assert "sales" in found
        assert found["sales"]["name"] == "sales"

    def test_multiple_sources_same_type(self):
        found, _ = sources.parse_sources({
            "oracle": oracle_source(),
            "sales": oracle_source(url="jdbc:oracle:thin:@sales"),
        })
        assert set(found) == {"oracle", "sales"}

    def test_partial_source_disabled_with_warning(self):
        found, warnings = sources.parse_sources({
            "sales": {"type": "oracle", "jar": "/fake.jar", "user": "u"},
        })
        assert found == {}
        assert len(warnings) == 1
        assert "url" in warnings[0] and "password" in warnings[0]

    def test_empty_string_field_treated_as_missing(self):
        found, warnings = sources.parse_sources({
            "sales": {"type": "oracle", "jar": "/fake.jar", "url": "  ",
                      "user": "u", "password": "p"},
        })
        assert found == {}
        assert "url" in warnings[0]

    def test_unknown_type_skipped(self):
        found, warnings = sources.parse_sources({
            "db2": {"type": "db2", "url": "jdbc:db2://x"},
        })
        assert found == {}
        assert "db2" in warnings[0]

    def test_unknown_fields_warned(self):
        found, warnings = sources.parse_sources({
            "oracle": {**oracle_source(), "extra_field": 1},
        })
        assert "oracle" in found  # источник работает
        assert any("extra_field" in w for w in warnings)

    def test_non_dict_entry_skipped(self):
        found, warnings = sources.parse_sources({"oracle": "не словарь"})
        assert found == {}
        assert "oracle" in warnings[0]

    def test_sources_not_dict(self):
        found, warnings = sources.parse_sources(["список"])
        assert found == {}
        assert warnings

    def test_values_converted_to_str(self):
        found, _ = sources.parse_sources({
            "oracle": {"type": "oracle", "jar": "/fake.jar",
                       "url": "jdbc:x", "user": 123, "password": 456},
        })
        assert found["oracle"]["config"]["user"] == "123"

    def test_kafka_source(self):
        found, warnings = sources.parse_sources({
            "prod": {"type": "kafka", "bootstrap_servers": "prod:9092"},
        })
        assert found["prod"]["config"]["bootstrap_servers"] == "prod:9092"
        assert warnings == []

    def test_type_case_insensitive(self):
        found, _ = sources.parse_sources({
            "k": {"type": "Kafka", "bootstrap_servers": "x:9092"},
        })
        assert found["k"]["type"] == "kafka"


class TestGetSource:
    """config.get_source(): разрешение источника по имени/типу."""

    def _setup(self, config_file, sources_section):
        write_config(config_file, {
            "mode": "readonly",
            "sources": sources_section,
        })
        _reload_config()
        from data_mcp.core.config import get_source
        return get_source

    def test_get_by_name(self, config_file):
        get_source = self._setup(config_file, {
            "sales": oracle_source(url="jdbc:oracle:thin:@sales"),
        })
        src = get_source("sales")
        assert src["type"] == "oracle"
        assert src["config"]["url"] == "jdbc:oracle:thin:@sales"

    def test_unknown_name_raises_with_list(self, config_file):
        get_source = self._setup(config_file, {
            "kafka": {"type": "kafka", "bootstrap_servers": "localhost:9092"},
        })
        with pytest.raises(RuntimeError, match="kafka"):
            get_source("nope")

    def test_single_of_type(self, config_file):
        get_source = self._setup(config_file, {"oracle": oracle_source()})
        src = get_source(None, "oracle")
        assert src["name"] == "oracle"

    def test_multiple_of_type_requires_name(self, config_file):
        get_source = self._setup(config_file, {
            "a": oracle_source(url="jdbc:x"),
            "b": oracle_source(url="jdbc:y"),
        })
        with pytest.raises(RuntimeError, match="a, b"):
            get_source(None, "oracle")
        assert get_source("a")["config"]["url"] == "jdbc:x"

    def test_type_not_configured(self, config_file):
        get_source = self._setup(config_file, {"oracle": oracle_source()})
        with pytest.raises(RuntimeError):
            get_source(None, "kafka")

    def test_no_name_no_type_raises(self, config_file):
        get_source = self._setup(config_file, {"oracle": oracle_source()})
        with pytest.raises(RuntimeError):
            get_source()