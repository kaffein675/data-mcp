"""
JDBC-соединение с Oracle.
Единая точка создания соединений с внятными ошибками конфигурации.
Поддержка нескольких источников Oracle (параметр source, см. config.yaml).
"""
import os

import jaydebeapi

from data_mcp.core.config import get_source


def _connect(driver: str, jar: str, url: str, props: dict, source_name: str, hint: str):
    """
    Общая обёртка над jaydebeapi.connect для Oracle и PostgreSQL.
    Превращает типовые сбои (нет JAR, JVM не стартовала, БД недоступна)
    в понятные сообщения.
    hint — подсказка, какие поля источника в конфиге проверить.
    """
    if not jar:
        raise RuntimeError(
            f"Не задан путь к JDBC-драйверу {source_name}: "
            f"укажите поле jar в конфиге ({hint})."
        )
    if not os.path.isfile(os.path.expanduser(jar)):
        raise RuntimeError(
            f"JDBC-драйвер {source_name} не найден: {jar!r}. "
            f"Проверьте поле jar в конфиге ({hint})."
        )
    try:
        conn = jaydebeapi.connect(driver, url, props, jar)
    except Exception as e:
        msg = str(e)
        if "ClassNotFoundException" in msg or "No suitable driver" in msg:
            hint_detail = (
                f"в JAR-файле {jar!r} нет драйвера {driver} — "
                f"скачайте соответствующий драйвер."
            )
        elif "ORA-" in msg or "Connection refused" in msg or "IOException" in msg:
            hint_detail = (
                f"БД недоступна или неверные учётные данные. "
                f"Проверьте поля url, user, password в конфиге ({hint}) "
                f"и доступность сервера."
            )
        elif "Could not find or load main class" in msg or "JAVA" in msg.upper():
            hint_detail = "проблема с запуском JVM — проверьте установку Java."
        else:
            hint_detail = (
                f"проверьте конфигурацию {source_name}: "
                f"jar, url, user, password."
            )
        raise RuntimeError(f"Ошибка подключения к {source_name}: {msg}\n{hint_detail}") from e
    return conn


def get_connection(source: str = None, autocommit: bool = True) -> jaydebeapi.Connection:
    """
    Создаёт JDBC-соединение с Oracle.
    source — имя источника; None — единственный настроенный Oracle.
    Если источников типа несколько, а source не передан —
    ошибка со списком имён (агент должен выбрать явно, см. list_sources).
    """
    from data_mcp.core.config import SOURCES

    if source is None:
        of_type = sorted(n for n, s in SOURCES.items() if s["type"] == "oracle")
        if len(of_type) > 1:
            raise RuntimeError(
                f"Настроено несколько источников Oracle: {', '.join(of_type)}. "
                f"Укажите параметр source явно (список источников — у инструмента list_sources)."
            )
        if not of_type:
            raise RuntimeError(
                "Источник Oracle не настроен. Добавьте блок с type: oracle "
                "в секцию sources конфига (см. list_sources)."
            )
        source = of_type[0]

    src = get_source(source)
    cfg = src["config"]
    props = {
        "user": cfg["user"],
        "password": cfg["password"],
        "oracle.jdbc.timezoneAsRegion": "false",
    }
    label = "Oracle" if src["name"] == "oracle" else f"Oracle '{src['name']}'"
    hint = f"источник '{src['name']}'"
    conn = _connect(
        "oracle.jdbc.OracleDriver",
        cfg["jar"], cfg["url"], props, label, hint,
    )
    conn.autocommit = autocommit
    return conn