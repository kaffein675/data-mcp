"""
Реестр источников данных.

Источник считается включённым, если заданы ВСЕ его обязательные переменные.
Поддерживаются именованные инстансы одного типа:

    ORACLE_JDBC_URL=...                  # дефолтный Oracle (источник "oracle")
    ORACLE_TRCARD_JDBC_URL=...           # именованный Oracle (источник "trcard")
    POSTGRES_MAIN_JDBC_URL=...           # именованный PostgreSQL (источник "main")
    KAFKA_PROD_BOOTSTRAP_SERVERS=...     # именованный Kafka (источник "prod")

Правило разбора: переменная вида <ТИП>_<ХВОСТ>, где <ХВОСТ> заканчивается
известным полем (JDBC_JAR / JDBC_URL / USER / PASSWORD / BOOTSTRAP_SERVERS).
То, что между <ТИП>_ и полем — имя источника; если пусто — дефолтный.
Ключевое слово DEFAULT явно обозначает дефолтный источник
(ORACLE_DEFAULT_JDBC_URL эквивалентен ORACLE_JDBC_URL).

Частичная конфигурация (заданы некоторые переменные, но не все) —
предупреждение, источник отключается (см. config.validate_config).
"""
import os
import re
from typing import Dict, List, Optional, Set

# Поля по типам источников.
ORACLE_FIELDS: Dict[str, str] = {
    "jar": "JDBC_JAR",
    "url": "JDBC_URL",
    "user": "USER",
    "password": "PASSWORD",
}

POSTGRES_FIELDS: Dict[str, str] = {
    "jar": "JDBC_JAR",
    "url": "JDBC_URL",
    "user": "USER",
    "password": "PASSWORD",
}

KAFKA_FIELDS: Dict[str, str] = {
    "bootstrap_servers": "BOOTSTRAP_SERVERS",
}

# Тип -> (префикс переменной, поля).
SOURCE_TYPES: Dict[str, tuple] = {
    "oracle": ("ORACLE", ORACLE_FIELDS),
    "postgres": ("POSTGRES", POSTGRES_FIELDS),
    "kafka": ("KAFKA", KAFKA_FIELDS),
}

# Обратная совместимость: старая схема SOURCE_VARS (дефолтные источники).
SOURCE_VARS: Dict[str, Dict[str, str]] = {
    "oracle": {k: f"ORACLE_{v}" for k, v in ORACLE_FIELDS.items()},
    "postgres": {k: f"POSTGRES_{v}" for k, v in POSTGRES_FIELDS.items()},
    "kafka": {k: f"KAFKA_{v}" for k, v in KAFKA_FIELDS.items()},
}

DEFAULT_NAME = ""  # пустое имя — дефолтный источник типа
_RESERVED = "default"  # ORACLE_DEFAULT_JDBC_URL эквивалентен ORACLE_JDBC_URL


def _var_name(type_name: str, instance: str, field_key: str) -> str:
    """Полное имя переменной окружения для поля источника."""
    prefix, fields = SOURCE_TYPES[type_name]
    suffix = fields[field_key]
    if not instance or instance == _RESERVED:
        return f"{prefix}_{suffix}"
    return f"{prefix}_{instance}_{suffix}"


def _parse_var(var: str, type_name: str) -> Optional[tuple]:
    """
    Разбирает переменную окружения в (instance_name, field_key) или None.
    Пример: ORACLE_TRCARD_JDBC_URL -> ("trcard", "url").
    """
    prefix, fields = SOURCE_TYPES[type_name]
    if not var.startswith(f"{prefix}_"):
        return None
    tail = var[len(prefix) + 1:]
    # Ищем самое длинное известное поле в конце — поля не перекрываются.
    for field_key, suffix in sorted(fields.items(), key=lambda kv: -len(kv[1])):
        if tail == suffix:
            return ("", field_key)
        if tail.endswith(f"_{suffix}"):
            instance = tail[: -(len(suffix) + 1)]
            if instance and re.fullmatch(r"[A-Za-z0-9_]+", instance):
                return (instance.lower(), field_key)
    return None


def discover_sources() -> Dict[str, Dict]:
    """
    Собирает включённые источники из os.environ.
    Возвращает {имя: {"type": ..., "name": ..., "config": {field: value},
    "vars": {field: переменная}}}.
    Имя дефолтного источника — имя типа ("oracle", "postgres", "kafka").
    """
    found: Dict[str, Dict] = {}
    for type_name, (prefix, fields) in SOURCE_TYPES.items():
        # group: instance -> {field_key: (var, value)}
        groups: Dict[str, Dict[str, tuple]] = {}
        for var, value in os.environ.items():
            parsed = _parse_var(var, type_name)
            if parsed is None or not value:
                continue
            instance, field_key = parsed
            groups.setdefault(instance, {})[field_key] = (var, value)

        for instance, fields_map in groups.items():
            required = set(fields)
            if set(fields_map) != required:
                # Частичная конфигурация — источник отключается (предупреждение
                # выдаст validate_config через missing_vars).
                continue
            config = {k: v for k, (v_var, v) in fields_map.items()}
            name = instance if instance else type_name
            # Именованный инстанс с именем DEFAULT становится дефолтным.
            if instance == _RESERVED:
                name = type_name
            found[name] = {
                "type": type_name,
                "name": name,
                "config": config,
                "vars": {k: v_var for k, (v_var, _) in fields_map.items()},
            }
    return found


def sources_of_type(type_name: str) -> Dict[str, Dict]:
    """Включённые источники одного типа: {"oracle": ..., "trcard": ...}."""
    return {
        name: src
        for name, src in discover_sources().items()
        if src["type"] == type_name
    }


def enabled_source_names() -> Set[str]:
    """Множество имён всех включённых источников."""
    return set(discover_sources())


# ==================== Старый API (дефолтные источники) ====================


def _check_source(source: str) -> Dict[str, str]:
    if source not in SOURCE_VARS:
        raise KeyError(f"Неизвестный источник: {source}")
    return SOURCE_VARS[source]


def missing_vars(source: str) -> List[str]:
    """Список отсутствующих обязательных переменных дефолтного источника."""
    return [
        name for name in _check_source(source).values()
        if not os.environ.get(name)
    ]


def source_enabled(source: str) -> bool:
    """Включён ли дефолтный источник типа (все переменные заданы)."""
    return not missing_vars(source)


def partially_configured(source: str) -> bool:
    """True, если заданы некоторые, но не все переменные дефолтного источника."""
    names = list(_check_source(source).values())
    return any(os.environ.get(n) for n in names) and not source_enabled(source)


def enabled_sources() -> Set[str]:
    """Множество включённых дефолтных источников (старый API)."""
    return {name for name in SOURCE_VARS if source_enabled(name)}


def missing_vars_for(instance: str) -> List[str]:
    """
    Отсутствующие переменные для источника с данным именем.
    instance — имя источника ("oracle", "trcard"); для дефолтного — имя типа.
    Пустой список — источник включён или не существует.
    """
    # Дефолтный источник: имя совпадает с типом.
    if instance in SOURCE_VARS:
        return missing_vars(instance)
    # Именованный источник: имя вида "sales" — ищем его переменные по всем типам.
    # Переменные окружения conventionally в верхнем регистре.
    instance = instance.upper()
    for type_name, (prefix, fields) in SOURCE_TYPES.items():
        var_names = [
            f"{prefix}_{instance}_{suffix}" for suffix in fields.values()
        ]
        if any(os.environ.get(v) for v in var_names):
            return [v for v in var_names if not os.environ.get(v)]
    return []