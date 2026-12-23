"""
PL/SQL инструменты для Oracle: пакеты, процедуры, функции.
"""
import logging
from typing import Any, Dict, List, Optional

from data_mcp.core.app import mcp
from data_mcp.core.config import register_write_tool
from data_mcp.db.connection import get_connection
from data_mcp.core.utils import format_table
from data_mcp.db.schema_pool import validate_write_schema
from data_mcp.core.security import (
    validate_identifier,
    audit_action,
    query_timeout,
    dry_run_result,
)

logger = logging.getLogger(__name__)


# ==================== ИНСТРУМЕНТЫ ====================

@mcp.tool()
def oracle_get_packages(schema: Optional[str] = None, source: Optional[str] = None) -> str:
    """
    Возвращает список PL/SQL пакетов в указанной схеме (или всех доступных).

    Args:
        schema: Имя схемы. Если не указано — ищет во всех доступных схемах.
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    conn = get_connection(source)
    try:
        curs = conn.cursor()

        if schema:
            validate_identifier(schema, "Схема")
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
        result +=     format_table(["Схема", "Пакет", "Статус"], packages)

        return result
    except Exception as e:
        logger.error(f"oracle_get_packages error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@mcp.tool()
def oracle_get_package_info(schema: str, package: str, source: Optional[str] = None) -> str:
    """
    Возвращает информацию о PL/SQL пакете: процедуры, функции и их параметры.

    Args:
        schema: Имя схемы
        package: Имя пакета
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    validate_identifier(schema, "Схема")
    validate_identifier(package, "Пакет")

    conn = get_connection(source)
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
            if arg_name is not None:
                subs_info[obj_name]["params"].append({
                    "name": arg_name,
                    "type": f"{arg_type}({arg_len})" if arg_len and arg_type and "CHAR" in arg_type.upper() else (arg_type or "UNKNOWN"),
                    "direction": in_out or "IN"
                })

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
        logger.error(f"oracle_get_package_info error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@register_write_tool(mcp)
@audit_action
@query_timeout
def oracle_execute_package(
    schema: str,
    package: str,
    procedure: str,
    params: Optional[Dict[str, Any]] = None,
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Выполняет процедуру PL/SQL пакета.

    ВАЖНО: Только в readwrite режиме. Схема должна быть в write_schemas.
    OUT-параметры возвращаются через DBMS_OUTPUT (префикс OUT_).

    Args:
        schema: Имя схемы
        package: Имя пакета
        procedure: Имя процедуры
        params: Словарь IN-параметров. Пример: {"P_ID": 1, "P_NAME": "Test"}
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    validate_identifier(schema, "Схема")
    validate_identifier(package, "Пакет")
    validate_identifier(procedure, "Процедура")
    validate_write_schema(schema)

    sch = schema.upper()
    pkg = package.upper()
    proc = procedure.upper()

    conn = get_connection(source, autocommit=False)
    try:
        curs = conn.cursor()
        curs.execute("BEGIN DBMS_OUTPUT.ENABLE(1000000); END;")

        plsql = None
        bind_values = []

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
                plsql = f"BEGIN {sch}.{pkg}.{proc}(); END;"
            else:
                decl_lines = []
                call_args = []
                out_param_names = []

                for arg_name, arg_type, in_out in sig_args:
                    var = f"v_{arg_name}"
                    if in_out == "OUT":
                        safe_type = arg_type if arg_type else "VARCHAR2(4000)"
                        decl_lines.append(f"  {var} {safe_type};")
                        call_args.append(var)
                        out_param_names.append((arg_name, var))
                    else:
                        val = params.get(arg_name)
                        if val is None:
                            raise ValueError(f"Отсутствует значение для параметра '{arg_name}'.")
                        call_args.append("?")
                        bind_values.append(val)

                call = ", ".join(call_args)

                out_lines_plsql = []
                for arg_name, var in out_param_names:
                    out_lines_plsql.append(
                        f"  BEGIN DBMS_OUTPUT.PUT_LINE('OUT_{arg_name}=' || "
                        f"TO_CHAR({var})); EXCEPTION WHEN OTHERS THEN "
                        f"DBMS_OUTPUT.PUT_LINE('OUT_{arg_name}=<<error>>'); END;"
                    )

                out_block = "\n".join(out_lines_plsql)

                plsql = "BEGIN\n"
                if decl_lines:
                    plsql += "\n".join(decl_lines) + "\n"
                plsql += f"  {sch}.{pkg}.{proc}({call});\n"
                if out_block:
                    plsql += out_block + "\n"
                plsql += "END;"
        else:
            plsql = f"BEGIN {sch}.{pkg}.{proc}(); END;"

        if dry_run:
            return dry_run_result("EXECUTE_PACKAGE", plsql, bind_values if bind_values else "нет")

        if bind_values:
            curs.execute(plsql, bind_values)
        else:
            curs.execute(plsql)

        conn.commit()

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

        logger.info(f"oracle_execute_package: {schema}.{package}.{procedure}")
        return result

    except Exception as e:
        conn.rollback()
        logger.error(f"oracle_execute_package error: {e}")
        raise RuntimeError(f"Ошибка выполнения процедуры: {e}")
    finally:
        conn.close()


def _ensure_spool_table(conn) -> None:
    """
    Гарантирует существование GTT для DBMS_OUTPUT.
    Вызывается один раз при старте сервера.
    """
    curs = conn.cursor()
    try:
        curs.execute("""
            SELECT COUNT(*) FROM ALL_TABLES
            WHERE TABLE_NAME = 'MCP_DBMS_SPOOL'
        """)
        if curs.fetchone()[0] == 0:
            curs.execute("""
                CREATE GLOBAL TEMPORARY TABLE mcp_dbms_spool (
                    line_num NUMBER,
                    line_text VARCHAR2(4000)
                ) ON COMMIT DELETE ROWS
            """)
            logger.info("MCP_DBMS_SPOOL GTT created")
    except Exception as e:
        logger.warning(f"_ensure_spool_table error: {e}")
    finally:
        curs.close()
        conn.close()


def _init_db_objects():
    """Инициализирует БД-объекты при старте сервера."""
    try:
        conn = get_connection()
        _ensure_spool_table(conn)
        logger.info("DB objects initialized")
    except Exception as e:
        logger.warning(f"DB init failed (will retry on first use): {e}")


def _fetch_dbms_output(curs) -> List[str]:
    """
    Считывает DBMS_OUTPUT через временную таблицу.
    JayDeBeApi не поддерживает OUT-параметры напрямую.
    """
    lines = []
    try:
        curs.execute("DELETE FROM mcp_dbms_spool")

        curs.execute("""
            BEGIN
                DECLARE
                    l_line VARCHAR2(4000);
                    l_status INTEGER;
                BEGIN
                    FOR i IN 1..100 LOOP
                        DBMS_OUTPUT.GET_LINE(l_line, l_status);
                        IF l_status != 0 THEN
                            EXIT;
                        END IF;
                        INSERT INTO mcp_dbms_spool VALUES (i, l_line);
                    END LOOP;
                END;
            END;
        """)

        curs.execute("SELECT line_text FROM mcp_dbms_spool ORDER BY line_num")
        rows = curs.fetchall()
        lines = [row[0] for row in rows if row[0]]
    except Exception as e:
        logger.warning(f"_fetch_dbms_output error: {e}")

    return lines


@mcp.tool()
def oracle_execute_function(
    schema: str,
    package: str,
    function: str,
    params: Optional[Dict[str, Any]] = None,
    source: Optional[str] = None,
) -> str:
    """
    Выполняет функцию PL/SQL пакета и возвращает результат.

    Args:
        schema: Имя схемы
        package: Имя пакета
        function: Имя функции
        params: Словарь IN-параметров. Пример: {"P_ID": 1}
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    validate_identifier(schema, "Схема")
    validate_identifier(package, "Пакет")
    validate_identifier(function, "Функция")

    conn = get_connection(source)
    try:
        curs = conn.cursor()

        if params:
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
        logger.info(f"oracle_execute_function: {schema}.{package}.{function} -> {value}")
        return result

    except Exception as e:
        logger.error(f"oracle_execute_function error: {e}")
        return f"Ошибка: {e}"
    finally:
        conn.close()


@register_write_tool(mcp)
@audit_action
@query_timeout
def oracle_execute_sql_script(
    sql: str,
    schema: Optional[str] = None,
    dry_run: bool = False,
    source: Optional[str] = None,
) -> str:
    """
    Выполняет многострочный PL/SQL блок.

    ВАЖНО: Только в readwrite режиме.
    Требует указания schema (схема должна быть в write_schemas),
    либо allow_unrestricted_sql: true в конфиге.
    Поддерживает BEGIN...END; блоки, DML-операции, DBMS_OUTPUT.

    Args:
        sql: PL/SQL код. Пример: "BEGIN MY_PKG.MY_PROC(1); END;"
        schema: Разрешённая схема для записи. Обязателен, если ALLOW_UNRESTRICTED_SQL=false.
        dry_run: Если True — показывает SQL без выполнения
        source: Имя источника Oracle (см. list_sources). По умолчанию — единственный настроенный.
    """
    sql = sql.strip().rstrip(";")

    if not sql:
        return "SQL-скрипт пуст."

    if dry_run:
        return dry_run_result("EXECUTE_SQL_SCRIPT", sql, "нет")

    if schema:
        validate_write_schema(schema)
    else:
        from data_mcp.core.config import ALLOW_UNRESTRICTED_SQL
        if not ALLOW_UNRESTRICTED_SQL:
            raise ValueError(
                "Параметр schema обязателен для oracle_execute_sql_script. "
                "Установите ALLOW_UNRESTRICTED_SQL=true для обхода."
            )

    conn = get_connection(source, autocommit=False)
    try:
        curs = conn.cursor()
        curs.execute("BEGIN DBMS_OUTPUT.ENABLE(1000000); END;")

        curs.execute(sql)
        conn.commit()

        rowcount = curs.rowcount if hasattr(curs, 'rowcount') else -1

        out_lines = _fetch_dbms_output(curs)
        curs.close()

        result = "PL/SQL блок выполнен успешно."
        if rowcount >= 0:
            result += f" Затронуто строк: {rowcount}."

        if out_lines:
            result += "\n\n## DBMS_OUTPUT:\n"
            for line in out_lines:
                result += f"`{line}`\n"

        logger.info(f"oracle_execute_sql_script executed, rowcount={rowcount}")
        return result

    except Exception as e:
        conn.rollback()
        logger.error(f"oracle_execute_sql_script error: {e}")
        raise RuntimeError(f"Ошибка выполнения PL/SQL: {e}")
    finally:
        conn.close()
