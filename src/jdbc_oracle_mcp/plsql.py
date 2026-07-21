"""
PL/SQL инструменты для Oracle: пакеты, процедуры, функции.
"""
import re
import logging
from typing import Any, Dict, List, Optional

import jaydebeapi

from jdbc_oracle_mcp.app import mcp
from jdbc_oracle_mcp.config import (
    JDBC_JAR,
    JDBC_URL,
    USER,
    PASSWORD,
    register_write_tool,
)
from jdbc_oracle_mcp.schema_pool import validate_write_schema

logger = logging.getLogger(__name__)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]{0,29}$")


# ==================== ВСПОМОГАТЕЛЬНЫЕ ====================

def _validate_identifier(name: str, label: str = "Имя") -> None:
    """Проверяет, что имя соответствует правилам Oracle."""
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(
            f"Недопустимый идентификатор '{name}'. "
            f"{label} должен содержать 1-30 символов, начинаться с буквы."
        )


def _get_plsql_connection(autocommit: bool = True):
    """Создает JDBC-соединение для PL/SQL операций."""
    props = {
        "user": USER,
        "password": PASSWORD,
        "oracle.jdbc.timezoneAsRegion": "false",
    }
    conn = jaydebeapi.connect(
        "oracle.jdbc.OracleDriver",
        JDBC_URL,
        props,
        JDBC_JAR,
    )
    conn.autocommit = autocommit
    return conn


def _format_table(columns: list, rows: list) -> str:
    """Форматирует результат в Markdown-таблицу."""
    if not rows:
        return "*Результат пуст*"

    header = "| " + " | ".join(str(c) for c in columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    data_rows = [
        "| " + " | ".join(
            str(cell) if cell is not None else "NULL" for cell in row
        ) + " |"
        for row in rows
    ]
    return "\n".join([header, separator] + data_rows)


# ==================== ИНСТРУМЕНТЫ ====================

@mcp.tool()
def get_packages(schema: Optional[str] = None) -> str:
    """
    Возвращает список PL/SQL пакетов в указанной схеме (или всех доступных).

    Args:
        schema: Имя схемы. Если не указано — ищет во всех доступных схемах.
    """
    conn = _get_plsql_connection()
    try:
        curs = conn.cursor()

        if schema:
            _validate_identifier(schema, "Схема")
            curs.execute("""
                SELECT OWNER, OBJECT_NAME, STATUS
                FROM ALL_OBJECTS
                WHERE OBJECT_TYPE = 'PACKAGE'
                  AND OWNER = :schema
                ORDER BY OWNER, OBJECT_NAME
            """, [schema.upper()])
        else:
            curs.execute("""
                SELECT OWNER, OBJECT_NAME, STATUS
                FROM ALL_OBJECTS
                WHERE OBJECT_TYPE = 'PACKAGE'
                  AND OWNER NOT IN (
                      'SYS','SYSTEM','DBSNMP','OUTLN','XDB',
                      'WMSYS','CTXSYS','MDSYS','FLOWS_FILES','APEX_PUBLIC_USER',
                      'ORDSYS','ORDPLUGINS','SI_INFORMTN_SCHEMA'
                  )
                ORDER BY OWNER, OBJECT_NAME
            """)

        packages = curs.fetchall()
        curs.close()

        if not packages:
            scope = f"в схеме {schema.upper()}" if schema else "в доступных схемах"
            return f"PL/SQL пакеты не найдены {scope}."

        result = f"# PL/SQL пакеты ({len(packages)} найдено)\n\n"
        result += _format_table(["Схема", "Пакет", "Статус"], packages)

        return result
    except Exception as e:
        logger.error(f"get_packages error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def get_package_info(schema: str, package: str) -> str:
    """
    Возвращает информацию о PL/SQL пакете: процедуры, функции и их параметры.

    Args:
        schema: Имя схемы
        package: Имя пакета
    """
    _validate_identifier(schema, "Схема")
    _validate_identifier(package, "Пакет")

    conn = _get_plsql_connection()
    try:
        curs = conn.cursor()

        # Проверка существования пакета
        curs.execute("""
            SELECT COUNT(*) FROM ALL_OBJECTS
            WHERE OBJECT_TYPE = 'PACKAGE'
              AND OWNER = :schema AND OBJECT_NAME = :pkg
        """, [schema.upper(), package.upper()])
        if curs.fetchone()[0] == 0:
            return f"Пакет {schema.upper()}.{package.upper()} не найден."

        # Подпрограммы через ALL_ARGUMENTS (работает в Oracle 10g)
        curs.execute("""
            SELECT OBJECT_NAME, ARGUMENT_NAME, DATA_TYPE, IN_OUT, DATA_LENGTH
            FROM ALL_ARGUMENTS
            WHERE OWNER = :schema AND PACKAGE_NAME = :pkg
            ORDER BY OBJECT_NAME, POSITION
        """, [schema.upper(), package.upper()])
        args = curs.fetchall()

        if not args:
            return (
                f"# Пакет {schema.upper()}.{package.upper()}\n\n"
                f"Пакет существует, но информация о подпрограммах недоступна "
                f"(нет прав на ALL_ARGUMENTS или пакет пуст)."
            )

        # Группировка по подпрограмме
        subs_info: Dict[str, Dict] = {}
        for obj_name, arg_name, arg_type, in_out, arg_len in args:
            if obj_name not in subs_info:
                subs_info[obj_name] = {
                    "type": "FUNCTION" if arg_name is None and in_out is None else "PROCEDURE",
                    "params": []
                }
            # arg_name=None + in_out=None = возвращаемое значение функции
            if arg_name is not None:
                subs_info[obj_name]["params"].append({
                    "name": arg_name,
                    "type": f"{arg_type}({arg_len})" if arg_len and arg_type and "CHAR" in arg_type.upper() else (arg_type or "UNKNOWN"),
                    "direction": in_out or "IN"
                })
                if in_out is None and arg_name is None:
                    subs_info[obj_name]["type"] = "FUNCTION"

        result = f"# Пакет {schema.upper()}.{package.upper()}\n\n"
        result += f"## Подпрограммы ({len(subs_info)})\n\n"

        for sub_name, info in sorted(subs_info.items()):
            result += f"### {sub_name} ({info['type']})\n\n"
            if info["params"]:
                result += "| Параметр | Тип | Направление |\n"
                result += "| --- | --- | --- |\n"
                for p in info["params"]:
                    result += f"| {p['name']} | {p['type']} | {p['direction']} |\n"
                result += "\n"

        return result

    except Exception as e:
        logger.error(f"get_package_info error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@register_write_tool(mcp)
def execute_package(schema: str, package: str, procedure: str, params: Optional[Dict[str, Any]] = None) -> str:
    """
    Выполняет процедуру PL/SQL пакета.

    ВАЖНО: Только в readwrite режиме. Схема должна быть в WRITE_SCHEMAS.
    OUT-параметры возвращаются через DBMS_OUTPUT (префикс OUT_).

    Args:
        schema: Имя схемы
        package: Имя пакета
        procedure: Имя процедуры
        params: Словарь IN-параметров. Пример: {"P_ID": 1, "P_NAME": "Test"}
    """
    _validate_identifier(schema, "Схема")
    _validate_identifier(package, "Пакет")
    _validate_identifier(procedure, "Процедура")
    validate_write_schema(schema)

    sch = schema.upper()
    pkg = package.upper()
    proc = procedure.upper()

    conn = _get_plsql_connection(autocommit=False)
    try:
        curs = conn.cursor()
        curs.execute("BEGIN DBMS_OUTPUT.ENABLE(1000000); END;")

        if params:
            # Получаем сигнатуру процедуры
            curs.execute("""
                SELECT ARGUMENT_NAME, DATA_TYPE, IN_OUT
                FROM ALL_ARGUMENTS
                WHERE OWNER = :schema
                  AND PACKAGE_NAME = :pkg
                  AND OBJECT_NAME = :proc
                  AND ARGUMENT_NAME IS NOT NULL
                ORDER BY POSITION
            """, [sch, pkg, proc])
            sig_args = curs.fetchall()

            if not sig_args:
                # Процедура без параметров или сигнатура недоступна
                curs.execute(f"BEGIN {sch}.{pkg}.{proc}(); END;")
            else:
                # Строим PL/SQL блок
                # IN параметры биндим через ?
                # OUT параметры объявляем как переменные + выводим через DBMS_OUTPUT
                decl_lines = []
                call_args = []
                bind_values = []
                out_param_names = []

                for arg_name, arg_type, in_out in sig_args:
                    var = f"v_{arg_name}"
                    if in_out == "OUT":
                        safe_type = arg_type if arg_type else "VARCHAR2(4000)"
                        decl_lines.append(f"  {var} {safe_type};")
                        call_args.append(var)
                        out_param_names.append((arg_name, var))
                    else:
                        # IN или INOUT
                        val = params.get(arg_name)
                        if val is None:
                            raise ValueError(f"Отсутствует значение для параметра '{arg_name}'.")
                        call_args.append("?")
                        bind_values.append(val)

                call = ", ".join(call_args)

                # Вывод OUT параметров через DBMS_OUTPUT
                out_lines_plsql = []
                for arg_name, var in out_param_names:
                    out_lines_plsql.append(
                        f"  BEGIN DBMS_OUTPUT.PUT_LINE('OUT_{arg_name}=' || "
                        f"TO_CHAR({var})); EXCEPTION WHEN OTHERS THEN "
                        f"DBMS_OUTPUT.PUT_LINE('OUT_{arg_name}=<<error>>'); END;"
                    )

                out_block = "\n".join(out_lines_plsql)

                plsql = f"BEGIN\n"
                if decl_lines:
                    plsql += "\n".join(decl_lines) + "\n"
                plsql += f"  {sch}.{pkg}.{proc}({call});\n"
                if out_block:
                    plsql += out_block + "\n"
                plsql += "END;"

                curs.execute(plsql, bind_values)

        else:
            curs.execute(f"BEGIN {sch}.{pkg}.{proc}(); END;")

        conn.commit()

        # Читаем DBMS_OUTPUT через временную таблицу
        out_results = _fetch_dbms_output(curs)
        curs.close()

        result = f"Процедура {sch}.{pkg}.{proc} выполнена успешно."
        if out_results:
            result += "\n\n## OUT-параметры:\n"
            for line in out_results:
                if line.startswith("OUT_"):
                    key, _, value = line.partition("=")
                    result += f"- `{key[4:]}`: **{value}**\n"
                else:
                    result += f"`{line}`\n"

        logger.info(f"execute_package: {schema}.{package}.{procedure}")
        return result

    except Exception as e:
        conn.rollback()
        logger.error(f"execute_package error: {e}")
        raise RuntimeError(f"Ошибка выполнения процедуры: {e}")
    finally:
        conn.close()


def _fetch_dbms_output(curs) -> List[str]:
    """
    Считывает DBMS_OUTPUT через временную таблицу.
    JayDeBeApi не поддерживает OUT-параметры напрямую.
    """
    lines = []
    try:
        try:
            curs.execute("""
                CREATE GLOBAL TEMPORARY TABLE mcp_dbms_spool (
                    line_num NUMBER,
                    line_text VARCHAR2(4000)
                ) ON COMMIT DELETE ROWS
            """)
        except Exception:
            pass

        curs.execute("DELETE FROM mcp_dbms_spool")

        curs.execute("""
            BEGIN
                FOR i IN 1..100 LOOP
                    DECLARE
                        l_line VARCHAR2(4000);
                        l_status INTEGER;
                    BEGIN
                        DBMS_OUTPUT.GET_LINE(l_line, l_status);
                        IF l_status != 0 THEN
                            EXIT;
                        END IF;
                        INSERT INTO mcp_dbms_spool VALUES (i, l_line);
                    END;
                END LOOP;
            END;
        """)

        curs.execute("SELECT line_text FROM mcp_dbms_spool ORDER BY line_num")
        rows = curs.fetchall()
        lines = [row[0] for row in rows if row[0]]
    except Exception as e:
        logger.warning(f"_fetch_dbms_output error: {e}")

    return lines


@mcp.tool()
def execute_function(schema: str, package: str, function: str, params: Optional[Dict[str, Any]] = None) -> str:
    """
    Выполняет функцию PL/SQL пакета и возвращает результат.

    Args:
        schema: Имя схемы
        package: Имя пакета
        function: Имя функции
        params: Словарь IN-параметров. Пример: {"P_ID": 1}
    """
    _validate_identifier(schema, "Схема")
    _validate_identifier(package, "Пакет")
    _validate_identifier(function, "Функция")

    conn = _get_plsql_connection()
    try:
        curs = conn.cursor()

        if params:
            # Получаем сигнатуру функции
            curs.execute("""
                SELECT ARGUMENT_NAME, DATA_TYPE
                FROM ALL_ARGUMENTS
                WHERE OWNER = :schema
                  AND PACKAGE_NAME = :pkg
                  AND OBJECT_NAME = :fn
                  AND IN_OUT = 'IN'
                ORDER BY POSITION
            """, [schema.upper(), package.upper(), function.upper()])
            sig_args = curs.fetchall()

            if not sig_args:
                raise ValueError(
                    f"Функция {schema}.{package}.{function} не найдена "
                    f"или не имеет IN-параметров."
                )

            call_args = ["?" for _ in sig_args]
            bind_values = []
            for arg_name, _arg_type in sig_args:
                val = params.get(arg_name)
                if val is None:
                    raise ValueError(f"Отсутствует значение для параметра '{arg_name}'.")
                bind_values.append(val)

            sql = (
                f"SELECT {schema.upper()}.{package.upper()}.{function.upper()}"
                f"({', '.join(call_args)}) FROM DUAL"
            )
            curs.execute(sql, bind_values)
        else:
            sql = (
                f"SELECT {schema.upper()}.{package.upper()}.{function.upper()}()"
                f" FROM DUAL"
            )
            curs.execute(sql)

        row = curs.fetchone()
        curs.close()

        value = row[0] if row else None
        result = f"Функция {schema.upper()}.{package.upper()}.{function.upper()} вернула: **{value}**"
        logger.info(f"execute_function: {schema}.{package}.{function} -> {value}")
        return result

    except Exception as e:
        logger.error(f"execute_function error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@register_write_tool(mcp)
def execute_sql_script(sql: str) -> str:
    """
    Выполняет многострочный PL/SQL блок.

    ВАЖНО: Только в readwrite режиме.
    Поддерживает BEGIN...END; блоки, DML-операции, DBMS_OUTPUT.

    Args:
        sql: PL/SQL код. Пример: "BEGIN MY_PKG.MY_PROC(1); END;"
    """
    sql = sql.strip().rstrip(";")

    if not sql:
        return "SQL-скрипт пуст."

    conn = _get_plsql_connection(autocommit=False)
    try:
        curs = conn.cursor()
        curs.execute("BEGIN DBMS_OUTPUT.ENABLE(1000000); END;")

        curs.execute(sql)
        conn.commit()

        rowcount = curs.rowcount if hasattr(curs, 'rowcount') else -1

        # Читаем DBMS_OUTPUT
        out_lines = _fetch_dbms_output(curs)
        curs.close()

        result = "PL/SQL блок выполнен успешно."
        if rowcount >= 0:
            result += f" Затронуто строк: {rowcount}."

        if out_lines:
            result += "\n\n## DBMS_OUTPUT:\n"
            for line in out_lines:
                result += f"`{line}`\n"

        logger.info(f"execute_sql_script executed, rowcount={rowcount}")
        return result

    except Exception as e:
        conn.rollback()
        logger.error(f"execute_sql_script error: {e}")
        raise RuntimeError(f"Ошибка выполнения PL/SQL: {e}")
    finally:
        conn.close()
