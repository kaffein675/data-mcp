import importlib
import logging
import os
import sys
import threading
import time
from unittest.mock import patch

import pytest

from tests.helpers import write_config, oracle_source


def _reload_security():
    """Перезагружает security модуль с новым конфигом."""
    if "data_mcp.core.config" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.config"])
    if "data_mcp.core.security" in sys.modules:
        importlib.reload(sys.modules["data_mcp.core.security"])


class TestValidateIdentifier:
    def setup_method(self):
        _reload_security()

    def test_valid_identifiers(self):
        from data_mcp.core.security import validate_identifier
        # Should not raise
        validate_identifier("USER", "name")
        validate_identifier("EMP_1", "name")
        validate_identifier("A$B", "name")
        validate_identifier("a", "name")
        validate_identifier("A" * 30, "name")

    def test_invalid_start_with_number(self):
        from data_mcp.core.security import validate_identifier
        with pytest.raises(ValueError):
            validate_identifier("1BAD", "name")

    def test_invalid_sql_injection(self):
        from data_mcp.core.security import validate_identifier
        with pytest.raises(ValueError):
            validate_identifier("DROP TABLE", "name")

    def test_invalid_empty_string(self):
        from data_mcp.core.security import validate_identifier
        with pytest.raises(ValueError):
            validate_identifier("", "name")

    def test_invalid_too_long(self):
        from data_mcp.core.security import validate_identifier
        with pytest.raises(ValueError):
            validate_identifier("A" * 31, "name")

    def test_invalid_special_chars(self):
        from data_mcp.core.security import validate_identifier
        with pytest.raises(ValueError):
            validate_identifier("SCHEMA;DROP", "name")


class TestSanitizeParams:
    def setup_method(self):
        _reload_security()

    def test_hides_password(self):
        from data_mcp.core.security import _sanitize_params
        result = _sanitize_params({"password": "secret", "id": 1})
        assert "****" in result
        assert "secret" not in result

    def test_hides_passwd(self):
        from data_mcp.core.security import _sanitize_params
        result = _sanitize_params({"passwd": "secret", "id": 1})
        assert "****" in result

    def test_hides_secret(self):
        from data_mcp.core.security import _sanitize_params
        result = _sanitize_params({"my_secret": "x", "id": 1})
        assert "****" in result

    def test_normal_params(self):
        from data_mcp.core.security import _sanitize_params
        result = _sanitize_params({"id": 1, "name": "test"})
        assert "1" in result
        assert "test" in result


class TestAuditDecorator:
    def test_audit_enabled_logs(self, config_file):
        write_config(config_file, {
            "mode": "readwrite",
            "write_schemas": ["TESTSCHEMA"],
            "settings": {"log_enabled": True, "audit_enabled": True},
            "sources": {"oracle": oracle_source()},
        })
        _reload_security()
        from data_mcp.core.security import audit_action, _audit_logger

        @audit_action
        def dummy():
            return "ok"

        with patch.object(_audit_logger, "info") as mock_info:
            result = dummy()
            assert result == "ok"
            calls = [c[0][0] for c in mock_info.call_args_list]
            assert any("[START]" in c for c in calls)
            assert any("[OK]" in c for c in calls)

    def test_audit_disabled_is_noop(self, config_file):
        write_config(config_file, {
            "mode": "readonly",
            "settings": {"log_enabled": True, "audit_enabled": False},
            "sources": {"oracle": oracle_source()},
        })
        _reload_security()
        from data_mcp.core.security import audit_action

        @audit_action
        def dummy():
            return "ok"

        result = dummy()
        assert result == "ok"

    def test_logs_disabled_makes_audit_noop(self, config_file):
        """log_enabled=false (default) — аудит не пишется даже при audit_enabled=true."""
        write_config(config_file, {
            "mode": "readonly",
            "settings": {"audit_enabled": True},
            "sources": {"oracle": oracle_source()},
        })
        # Снимаем хендлеры от предыдущих тестов (logger — синглтон logging)
        stale = logging.getLogger("mcp_audit")
        for h in list(stale.handlers):
            stale.removeHandler(h)
            try:
                h.close()
            except Exception:
                pass
        _reload_security()
        from data_mcp.core.security import audit_action, _audit_logger

        @audit_action
        def dummy():
            return "ok"

        # Декоратор должен вернуть исходную функцию (no-op).
        assert audit_action(dummy) is dummy
        # И не должно быть файловых хендлеров аудита.
        file_handlers = [
            h for h in _audit_logger.handlers
            if isinstance(h, logging.FileHandler)
        ]
        assert not file_handlers

    def test_audit_handler_not_created_when_logs_disabled(self, config_file, tmp_path):
        """При выключенных логах файл аудита не создаётся."""
        audit_path = tmp_path / "audit.log"
        write_config(config_file, {
            "mode": "readonly",
            "settings": {"audit_log_path": str(audit_path)},
            "sources": {"oracle": oracle_source()},
        })
        _reload_security()
        assert not audit_path.exists()


class TestQueryTimeout:
    def test_success(self, readwrite_env):
        _reload_security()
        from data_mcp.core.security import query_timeout

        @query_timeout
        def fast():
            return 42

        assert fast() == 42

    def test_timeout_exceeded(self, readwrite_env, write_cfg):
        write_cfg({
            "mode": "readwrite",
            "write_schemas": ["TESTSCHEMA"],
            "limits": {"query_timeout": 1},
            "sources": {"oracle": oracle_source()},
        })
        _reload_security()
        from data_mcp.core.security import query_timeout, QueryTimeoutError

        @query_timeout
        def slow():
            time.sleep(3)
            return 42

        with pytest.raises(QueryTimeoutError):
            slow()

    def test_timeout_worker_join_called(self, readwrite_env, write_cfg):
        write_cfg({
            "mode": "readwrite",
            "write_schemas": ["TESTSCHEMA"],
            "limits": {"query_timeout": 1},
            "sources": {"oracle": oracle_source()},
        })
        _reload_security()
        from data_mcp.core.security import query_timeout, QueryTimeoutError

        @query_timeout
        def slow():
            time.sleep(3)
            return 42

        with pytest.raises(QueryTimeoutError):
            slow()

        import threading
        live = threading.enumerate()
        names = [t.name for t in live if not t.daemon and t is not threading.current_thread()]
        assert not any("Thread" in n for n in names), f"Зомби-потоки: {names}"


class TestDryRunResult:
    def setup_method(self):
        _reload_security()

    def test_format(self):
        from data_mcp.core.security import dry_run_result
        result = dry_run_result("INSERT", "INSERT INTO T VALUES (?)", [1])
        assert "DRY RUN" in result
        assert "INSERT" in result
        assert "INSERT INTO T VALUES (?)" in result
        assert "[1]" in result
