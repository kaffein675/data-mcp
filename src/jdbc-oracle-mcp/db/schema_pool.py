"""
Пул схем для записи.
Определяет, в какие схемы разрешено выполнять DML-операции.
"""
from jdbc_oracle_mcp.core.config import mcp_mode, WRITE_SCHEMAS


def format_write_schemas() -> str:
    """Форматирует список схем для записи в Markdown."""
    if not mcp_mode.can_write:
        return (
            "Сервер работает в режиме **readonly**. "
            "Запись в схемы не разрешена.\n\n"
            "Для включения записи установите `MCP_MODE=readwrite` "
            "и задайте `WRITE_SCHEMAS`."
        )

    if not WRITE_SCHEMAS:
        return "Режим readwrite активен, но WRITE_SCHEMAS не задан."

    lines = ["# Схемы, доступные для записи\n"]
    for schema in sorted(WRITE_SCHEMAS):
        lines.append(f"- `{schema}`")
    lines.append(f"\n**Всего:** {len(WRITE_SCHEMAS)} схем(а)")
    return "\n".join(lines)


def validate_write_schema(schema: str) -> None:
    """
    Проверяет, разрешена ли запись в указанную схему.
    Бросает ValueError, если нет.
    """
    if not mcp_mode.can_write:
        raise ValueError(
            "Сервер в режиме readonly. Запись не разрешена. "
            "Установите MCP_MODE=readwrite."
        )
    if schema.upper() not in WRITE_SCHEMAS:
        allowed = ", ".join(sorted(WRITE_SCHEMAS))
        raise ValueError(
            f"Схема '{schema}' не в списке разрешённых для записи. "
            f"Допустимые: {allowed}"
        )
