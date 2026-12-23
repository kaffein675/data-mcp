"""
Разбор секции `sources:` YAML-конфига.

Каждый источник — блок с обязательным полем `type` и полями по типу:

    sources:
      oracle:                 # имя источника (кейс не важен)
        type: oracle
        jar: /path/ojdbc8.jar
        url: jdbc:oracle:thin:@host:1521:xe
        user: user
        password: pass
      prod:
        type: kafka
        bootstrap_servers: prod-host:9092

Частично заполненный источник (не все обязательные поля) —
предупреждение, источник отключается (см. config.validate_config).
"""
from typing import Dict, List, Tuple

# Тип -> обязательные поля блока источника.
SOURCE_TYPES: Dict[str, Tuple[str, ...]] = {
    "oracle": ("jar", "url", "user", "password"),
    "postgres": ("jar", "url", "user", "password"),
    "kafka": ("bootstrap_servers",),
}


def parse_sources(raw) -> Tuple[Dict[str, Dict], List[str]]:
    """
    Разбирает секцию `sources:` YAML-конфига.

    raw — значение ключа `sources` (dict или None).
    Возвращает (sources, warnings):
        sources: {имя: {"type": ..., "name": ..., "config": {field: value}}},
                 имя — ключ блока в нижнем регистре, значения полей — str.
        warnings — список предупреждений (частичные/неизвестные источники),
                   уже человекочитаемых; печатает их validate_config.
    """
    warnings: List[str] = []
    sources: Dict[str, Dict] = {}
    if raw is None:
        return sources, warnings
    if not isinstance(raw, dict):
        warnings.append(
            "sources: ожидается словарь источников, получено "
            f"{type(raw).__name__} — секция проигнорирована."
        )
        return sources, warnings

    for name, entry in raw.items():
        key = str(name).strip().lower()
        if not key:
            warnings.append("sources: пустое имя источника — пропущено.")
            continue
        if not isinstance(entry, dict):
            warnings.append(
                f"Источник '{key}': ожидается блок с полями, "
                f"получено {type(entry).__name__} — пропущен."
            )
            continue

        type_name = str(entry.get("type", "")).strip().lower()
        if type_name not in SOURCE_TYPES:
            warnings.append(
                f"Источник '{key}': неизвестный type={entry.get('type')!r} "
                f"(допустимы: {', '.join(sorted(SOURCE_TYPES))}) — пропущен."
            )
            continue

        fields = SOURCE_TYPES[type_name]
        config = {}
        for field in fields:
            value = entry.get(field)
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            config[field] = str(value).strip()

        extra = sorted(set(entry) - set(fields) - {"type"})
        if extra:
            warnings.append(
                f"Источник '{key}': неизвестные поля {', '.join(extra)} "
                f"— проигнорированы."
            )

        missing = [f for f in fields if f not in config]
        if missing:
            warnings.append(
                f"Источник '{key}' настроен неполностью "
                f"(не заданы поля: {', '.join(missing)}) — источник отключён."
            )
            continue

        sources[key] = {"type": type_name, "name": key, "config": config}

    return sources, warnings