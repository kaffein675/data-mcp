"""
JDBC-соединение с Oracle.
Единая точка создания соединений с внятными ошибками конфигурации.
Поддержка именованных инстансов Oracle (параметр source).
"""
import os

import jaydebeapi

from data_mcp.core.config import (
    JDBC_JAR, JDBC_URL, USER, PASSWORD, get_source,
)


def _connect(driver: str, jar: str, url: str, props: dict, source_name: str, prefix: str):
    """
    Общая обёртка над jaydebeapi.connect для Oracle и PostgreSQL.
    Превращает типовые сбои (нет JAR, JVM не стартовала, БД недоступна)
    в понятные сообщения с подсказкой, какие переменные проверить.
    prefix — префикс переменных окружения источника (ORACLE / POSTGRES).
    """
    if not jar:
        raise RuntimeError(
            f"Не задан путь к JDBC-драйверу {source_name}: "
            f"укажите переменную окружения {prefix}_JDBC_JAR."
        )
    if not os.path.isfile(os.path.expanduser(jar)):
        raise RuntimeError(
            f"JDBC-драйвер {source_name} не найден: {jar!r}. "
            f"Проверьте переменную {prefix}_JDBC_JAR."
        )
    try:
        conn = jaydebeapi.connect(driver, url, props, jar)
    except Exception as e:
        msg = str(e)
        if "ClassNotFoundException" in msg or "No suitable driver" in msg:
            hint = (
                f"в JAR-файле {jar!r} нет драйвера {driver} — "
                f"скачайте соответствующий драйвер."
            )
        elif "ORA-" in msg or "Connection refused" in msg or "IOException" in msg:
            hint = (
                f"БД недоступна или неверные учётные данные. "
                f"Проверьте {prefix}_JDBC_URL, {prefix}_USER, {prefix}_PASSWORD "
                f"и доступность сервера."
            )
        elif "Could not find or load main class" in msg or "JAVA" in msg.upper():
            hint = "проблема с запуском JVM — проверьте установку Java."
        else:
            hint = (
                f"проверьте конфигурацию {source_name}: "
                f"JAR, URL, USER, PASSWORD."
            )
        raise RuntimeError(f"Ошибка подключения к {source_name}: {msg}\n{hint}") from e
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
        if of_type:
            source = of_type[0]

    if source is None:
        # Ни именованных, ни дефолтного — плоский путь даст внятную ошибку _connect.
        props = {
            "user": USER,
            "password": PASSWORD,
            "oracle.jdbc.timezoneAsRegion": "false",
        }
        conn = _connect(
            "oracle.jdbc.OracleDriver", JDBC_JAR, JDBC_URL, props, "Oracle", "ORACLE"
        )
    else:
        src = get_source(source)
        cfg = src["config"]
        props = {
            "user": cfg["user"],
            "password": cfg["password"],
            "oracle.jdbc.timezoneAsRegion": "false",
        }
        prefix = src["vars"]["jar"].rsplit("_JDBC_JAR", 1)[0]
        label = "Oracle" if src["name"] == "oracle" else f"Oracle '{src['name']}'"
        conn = _connect(
            "oracle.jdbc.OracleDriver",
            cfg["jar"], cfg["url"], props, label, prefix,
        )
    conn.autocommit = autocommit
    return conn