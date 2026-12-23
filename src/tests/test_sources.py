import importlib
import os
import sys

import pytest

from data_mcp.core import sources


def _reload_config():
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.db.schema_pool" in sys.modules:
        importlib.reload(sys.modules["data_mcp.db.schema_pool"])


class TestSourceEnabled:
    def test_no_sources_by_default(self, env_cleanup):
        assert sources.enabled_sources() == set()

    def test_oracle_enabled_when_all_vars_set(self, env_cleanup):
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_JDBC_URL"] = "jdbc:oracle:thin:@x"
        os.environ["ORACLE_USER"] = "u"
        os.environ["ORACLE_PASSWORD"] = "p"
        assert sources.source_enabled("oracle")
        assert "oracle" in sources.enabled_sources()

    def test_single_var_does_not_enable(self, env_cleanup):
        """Одиночная переменная (унаследованная) не включает источник."""
        os.environ["ORACLE_PASSWORD"] = "inherited"
        assert not sources.source_enabled("oracle")
        assert sources.partially_configured("oracle")

    def test_postgres_enabled_when_all_vars_set(self, env_cleanup):
        os.environ["POSTGRES_JDBC_JAR"] = "/fake.jar"
        os.environ["POSTGRES_JDBC_URL"] = "jdbc:postgresql://x"
        os.environ["POSTGRES_USER"] = "u"
        os.environ["POSTGRES_PASSWORD"] = "p"
        assert sources.source_enabled("postgres")

    def test_kafka_enabled_by_single_var(self, env_cleanup):
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"
        assert sources.source_enabled("kafka")
        assert "kafka" in sources.enabled_sources()

    def test_multiple_sources(self, env_cleanup):
        os.environ.update({
            "ORACLE_JDBC_JAR": "/fake.jar",
            "ORACLE_JDBC_URL": "jdbc:oracle:thin:@x",
            "ORACLE_USER": "u",
            "ORACLE_PASSWORD": "p",
            "KAFKA_BOOTSTRAP_SERVERS": "localhost:9092",
        })
        assert sources.enabled_sources() == {"oracle", "kafka"}

    def test_unknown_source_raises(self, env_cleanup):
        with pytest.raises(KeyError):
            sources.source_enabled("mysql")

    def test_empty_string_var_not_counted(self, env_cleanup):
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = ""
        assert not sources.source_enabled("kafka")
        assert not sources.partially_configured("kafka")


class TestPartiallyConfigured:
    def test_partial_oracle(self, env_cleanup):
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_USER"] = "u"
        assert sources.partially_configured("oracle")
        assert not sources.source_enabled("oracle")

    def test_full_config_is_not_partial(self, readonly_env):
        assert not sources.partially_configured("oracle")

    def test_unknown_source_raises(self, env_cleanup):
        with pytest.raises(KeyError):
            sources.partially_configured("mongodb")


class TestMissingVars:
    def test_all_present(self, readonly_env):
        assert sources.missing_vars("oracle") == []

    def test_partial_config(self, env_cleanup):
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        os.environ["ORACLE_USER"] = "u"
        missing = sources.missing_vars("oracle")
        assert "ORACLE_JDBC_URL" in missing
        assert "ORACLE_PASSWORD" in missing
        assert "ORACLE_JDBC_JAR" not in missing

    def test_kafka_single_var(self, env_cleanup):
        assert sources.missing_vars("kafka") == ["KAFKA_BOOTSTRAP_SERVERS"]
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"
        assert sources.missing_vars("kafka") == []

    def test_unknown_source_raises(self, env_cleanup):
        with pytest.raises(KeyError):
            sources.missing_vars("mongodb")


class TestValidateConfigSources:
    def test_no_sources_exits(self, env_cleanup):
        _reload_config()
        from data_mcp.core.config import validate_config
        with pytest.raises(SystemExit):
            validate_config()

    def test_partial_source_warns_and_disables(self, env_cleanup, capsys):
        """Частичная конфигурация — предупреждение, источник отключён,
        но если есть другой полный источник — сервер не падает."""
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"  # только JAR
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"
        _reload_config()
        from data_mcp.core.config import validate_config
        validate_config()  # не должен падать
        captured = capsys.readouterr()
        assert "Предупреждение" in captured.err
        assert "oracle" in captured.err

    def test_partial_only_exits(self, env_cleanup):
        """Если есть только частично настроенный источник — сервер не стартует."""
        os.environ["ORACLE_JDBC_JAR"] = "/fake.jar"
        _reload_config()
        from data_mcp.core.config import validate_config
        with pytest.raises(SystemExit):
            validate_config()

    def test_kafka_only_passes(self, env_cleanup):
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"
        _reload_config()
        from data_mcp.core.config import validate_config
        validate_config()

    def test_inherited_oracle_password_does_not_block_kafka(self, env_cleanup, capsys):
        """Реальный кейс: ORACLE_PASSWORD унаследован из окружения,
        настроена только Kafka — сервер должен стартовать."""
        os.environ["ORACLE_PASSWORD"] = "inherited-from-shell"
        os.environ["KAFKA_BOOTSTRAP_SERVERS"] = "localhost:9092"
        _reload_config()
        from data_mcp.core.config import validate_config
        validate_config()
        captured = capsys.readouterr()
        assert "Предупреждение" in captured.err

    def test_postgres_only_readwrite_without_schemas_passes(self, env_cleanup):
        """WRITE_SCHEMAS требуется только для Oracle, не для PostgreSQL."""
        os.environ["MCP_MODE"] = "readwrite"
        os.environ["POSTGRES_JDBC_JAR"] = "/fake/postgresql.jar"
        os.environ["POSTGRES_JDBC_URL"] = "jdbc:postgresql://x"
        os.environ["POSTGRES_USER"] = "u"
        os.environ["POSTGRES_PASSWORD"] = "p"
        _reload_config()
        from data_mcp.core.config import validate_config
        validate_config()

    def test_oracle_readwrite_without_schemas_exits(self, readwrite_env):
        os.environ.pop("WRITE_SCHEMAS")
        _reload_config()
        from data_mcp.core.config import validate_config
        with pytest.raises(SystemExit):
            validate_config()