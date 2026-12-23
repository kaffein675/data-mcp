"""Общие хелперы тестов: фейковый JAR и запись YAML-конфигов."""
import importlib
import os
import sys
import tempfile

import yaml

_fake_jar_path = None

# До срабатывания фикстуры config_file: DATA_MCP_CONFIG указывает на
# несуществующий файл, чтобы конфиг при импорте не читал реальный
# ~/.config/data-mcp/config.yaml пользователя.
os.environ.setdefault("DATA_MCP_CONFIG", "/nonexistent/data-mcp-test-config.yaml")


def fake_jar() -> str:
    """
    Реальный (пустой) файл вместо JDBC-драйвера:
    обёртки соединений проверяют существование JAR на диске.
    """
    global _fake_jar_path
    if _fake_jar_path is None or not os.path.isfile(_fake_jar_path):
        fd, path = tempfile.mkstemp(suffix=".jar", prefix="data_mcp_fake_")
        os.close(fd)
        _fake_jar_path = path
    return _fake_jar_path


def oracle_source(url: str = "jdbc:oracle:thin:@localhost:1521:xe",
                  user: str = "test_user", password: str = "test_pass") -> dict:
    """Блок Oracle-источника для тестовых конфигов."""
    return {
        "type": "oracle",
        "jar": fake_jar(),
        "url": url,
        "user": user,
        "password": password,
    }


def pg_source(url: str = "jdbc:postgresql://localhost:5432/testdb",
              user: str = "pg_user", password: str = "pg_pass") -> dict:
    """Блок PostgreSQL-источника для тестовых конфигов."""
    return {
        "type": "postgres",
        "jar": fake_jar(),
        "url": url,
        "user": user,
        "password": password,
    }


def write_config(path, data: dict) -> None:
    """Записывает тестовый YAML-конфиг."""
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def reload_config():
    """Перезагружает config и schema_pool с учётом текущего файла."""
    for m in ("data_mcp.core.config", "data_mcp.db.schema_pool"):
        if m in sys.modules:
            importlib.reload(sys.modules[m])