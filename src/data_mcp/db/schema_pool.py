"""
Пулы схем для записи.
Определяют, в какие схемы разрешено выполнять DML-операции.
Отдельный пул для Oracle (write_schemas) и PostgreSQL (postgres_write_schemas)
в YAML-конфиге.
"""
from data_mcp.core.config import mcp_mode, WRITE_SCHEMAS, POSTGRES_WRITE_SCHEMAS


def format_write_schemas() -> str:
    """Форматирует список схем для записи в Markdown."""
    if not mcp_mode.can_write:
        return (
            "Сервер работает в режиме **readonly**. "
            "Запись в схемы не разрешена.\n\n"
            "Для включения записи установите `mode: readwrite` "
            "и задайте `write_schemas` в конфиге."
        )

    if not WRITE_SCHEMAS:
        return "Режим readwrite активен, но write_schemas не задан в конфиге."

    lines = ["# Схемы, доступные для записи\n"]
    for schema in sorted(WRITE_SCHEMAS):
        lines.append(f"- `{schema}`")
    lines.append(f"\n**Всего:** {len(WRITE_SCHEMAS)} схем(а)")
    return "\n".join(lines)


def validate_write_schema(schema: str) -> None:
    """
    Проверяет, разрешена ли запись в указанную схему Oracle.
    Бросает ValueError, если нет.
    """
    if not mcp_mode.can_write:
        raise ValueError(
            "Сервер в режиме readonly. Запись не разрешена. "
            "Установите mode: readwrite в конфиге."
        )
    if schema.upper() not in WRITE_SCHEMAS:
        allowed = ", ".join(sorted(WRITE_SCHEMAS))
        raise ValueError(
            f"Схема '{schema}' не в списке разрешённых для записи. "
            f"Допустимые: {allowed}"
        )


# ==================== PostgreSQL ====================


def format_pg_write_schemas() -> str:
    """Форматирует список схем PostgreSQL для записи в Markdown."""
    if not mcp_mode.can_write:
        return (
            "Сервер работает в режиме **readonly**. "
            "Запись в схемы не разрешена.\n\n"
            "Для включения записи установите `mode: readwrite` "
            "и задайте `postgres_write_schemas` в конфиге."
        )

    if not POSTGRES_WRITE_SCHEMAS:
        return (
            "Режим readwrite активен, но postgres_write_schemas "
            "не задан в конфиге."
        )

    lines = ["# Схемы PostgreSQL, доступные для записи\n"]
    for schema in sorted(POSTGRES_WRITE_SCHEMAS):
        lines.append(f"- `{schema}`")
    lines.append(f"\n**Всего:** {len(POSTGRES_WRITE_SCHEMAS)} схем(а)")
    return "\n".join(lines)


def validate_pg_write_schema(schema: str) -> None:
    """
    Проверяет, разрешена ли запись в указанную схему PostgreSQL.
    Регистр важен (PostgreSQL чувствителен к регистру схем).
    Бросает ValueError, если нет.
    """
    if not mcp_mode.can_write:
        raise ValueError(
            "Сервер в режиме readonly. Запись не разрешена. "
            "Установите mode: readwrite в конфиге."
        )
    if schema not in POSTGRES_WRITE_SCHEMAS:
        allowed = ", ".join(sorted(POSTGRES_WRITE_SCHEMAS))
        raise ValueError(
            f"Схема '{schema}' не в списке разрешённых для записи. "
            f"Допустимые: {allowed}"
        )
