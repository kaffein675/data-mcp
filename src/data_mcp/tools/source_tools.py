"""
Инструмент list_sources: список настроенных источников данных.
Агент вызывает его, чтобы понять, куда можно ходить.
"""
from data_mcp.core.app import mcp


@mcp.tool()
def list_sources() -> str:
    """
    Возвращает список всех настроенных источников данных (Oracle, PostgreSQL, Kafka).
    Вызывай этот инструмент в начале работы, чтобы понять, какие базы и кластеры доступны
    и какие имена передавать в параметре source инструментов.
    """
    from data_mcp.core.config import SOURCES

    if not SOURCES:
        return (
            "Источники не настроены. Задай переменные в env-файле сервера "
            "(DATA_MCP_ENV) и перезапусти сервер."
        )

    type_labels = {"oracle": "Oracle", "postgres": "PostgreSQL", "kafka": "Kafka"}
    lines = ["# Настроенные источники данных\n"]
    lines += ["| Источник | Тип | Адрес |", "| --- | --- | --- |"]
    for name in sorted(SOURCES):
        src = SOURCES[name]
        cfg = src["config"]
        # Показываем адрес, но без учётных данных.
        address = cfg.get("url") or cfg.get("bootstrap_servers") or "—"
        lines.append(f"| `{name}` | {type_labels.get(src['type'], src['type'])} | {address} |")

    lines.append(
        "\nПередавай имя источника в параметре `source` инструментов "
        "(например, `oracle_execute_query` с `source=\"trcard\"`). "
        "Если источник типа один — `source` можно не указывать."
    )
    return "\n".join(lines)