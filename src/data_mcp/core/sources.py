"""
Реестр источников данных.
Источник считается включённым, если заданы ВСЕ его обязательные
переменные окружения. Частичная конфигурация (заданы некоторые,
но не все переменные) — ошибка валидации (см. config.validate_config).
"""
import os
from typing import Dict, List, Set

# Обязательные переменные окружения для каждого источника.
ORACLE_VARS: Dict[str, str] = {
    "jar": "ORACLE_JDBC_JAR",
    "url": "ORACLE_JDBC_URL",
    "user": "ORACLE_USER",
    "password": "ORACLE_PASSWORD",
}

POSTGRES_VARS: Dict[str, str] = {
    "jar": "POSTGRES_JDBC_JAR",
    "url": "POSTGRES_JDBC_URL",
    "user": "POSTGRES_USER",
    "password": "POSTGRES_PASSWORD",
}

KAFKA_VARS: Dict[str, str] = {
    "bootstrap_servers": "KAFKA_BOOTSTRAP_SERVERS",
}

SOURCE_VARS: Dict[str, Dict[str, str]] = {
    "oracle": ORACLE_VARS,
    "postgres": POSTGRES_VARS,
    "kafka": KAFKA_VARS,
}


def _check_source(source: str) -> Dict[str, str]:
    if source not in SOURCE_VARS:
        raise KeyError(f"Неизвестный источник: {source}")
    return SOURCE_VARS[source]


def missing_vars(source: str) -> List[str]:
    """Возвращает список отсутствующих обязательных переменных источника."""
    return [
        name for name in _check_source(source).values()
        if not os.environ.get(name)
    ]


def source_enabled(source: str) -> bool:
    """
    Проверяет, включён ли источник.
    Источник включён, если заданы ВСЕ его обязательные переменные.
    Одиночная переменная (например, унаследованный ORACLE_PASSWORD)
    источник не включает.
    """
    return not missing_vars(source)


def partially_configured(source: str) -> bool:
    """
    True, если заданы некоторые, но не все переменные источника.
    Такой источник — ошибка конфигурации, а не «выключенный».
    """
    names = list(_check_source(source).values())
    return any(os.environ.get(n) for n in names) and not source_enabled(source)


def enabled_sources() -> Set[str]:
    """Множество включённых источников данных (все переменные заданы)."""
    return {name for name in SOURCE_VARS if source_enabled(name)}