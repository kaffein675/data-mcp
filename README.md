# JdbcOracleMcp

MCP-сервер для подключения AI-агентов к Oracle 10g XE через JDBC (JayDeBeApi). Предоставляет инструменты для чтения схемы, выполнения запросов, изменения данных и работы с PL/SQL пакетами.

## Системные требования

- Python 3.14+
- JVM (Java Runtime Environment) — требуется для JayDeBeApi
- Oracle JDBC driver (ojdbc8.jar или совместимый)

## Установка

```bash
pip install -e .
```

Для разработки с тестами:

```bash
pip install -e ".[test]"
```

## Конфигурация

Все параметры задаются через переменные окружения:

| Переменная | Обязательная | По умолчанию | Описание |
|---|---|---|---|
| `ORACLE_JDBC_JAR` | Да | — | Путь к ojdbc*.jar |
| `ORACLE_JDBC_URL` | Да | — | JDBC URL, например `jdbc:oracle:thin:@localhost:1521:xe` |
| `ORACLE_USER` | Да | — | Логин Oracle |
| `ORACLE_PASSWORD` | Да | — | Пароль Oracle |
| `MCP_MODE` | Нет | `readonly` | Режим работы: `readonly` или `readwrite` |
| `WRITE_SCHEMAS` | Нет | — | Комма-разделённый список схем для записи (требуется в `readwrite` режиме) |
| `DEFAULT_ROW_LIMIT` | Нет | `100` | Максимум строк в SELECT-запросах |
| `INSERT_BATCH_SIZE` | Нет | `1000` | Максимум строк за одну вставку |
| `MAX_WRITE_ROWS` | Нет | `10000` | Максимум затронутых строк в UPDATE/DELETE |
| `PLSQL_MAX_OUT_ROWS` | Нет | `100` | Максимум строк вывода PL/SQL |
| `QUERY_TIMEOUT` | Нет | `30` | Таймаут запроса в секундах |
| `AUDIT_ENABLED` | Нет | `true` | Включить аудит (`true`/`false`) |
| `AUDIT_LOG_PATH` | Нет | `mcp_audit.log` | Путь к файлу аудита |
| `QUERY_LOG_PATH` | Нет | `mcp_queries.log` | Путь к файлу логов запросов |
| `ALLOW_UNRESTRICTED_SQL` | Нет | `false` | Разрешить `execute_sql_script` без указания схемы |

## Режимы работы

### Readonly (по умолчанию)

Доступны только инструменты чтения: `get_schema_info`, `describe_table`, `execute_query`, `get_packages`, `get_package_info`, `execute_function`. DML-инструменты не регистрируются.

### Readwrite

Включает все инструменты, включая DML (`insert_rows`, `update_rows`, `delete_rows`, `execute_package`, `execute_sql_script`) и управление транзакциями. Требует установки `WRITE_SCHEMAS`.

## Инструменты

### Чтение

| Инструмент | Описание |
|---|---|
| `get_schema_info()` | Список схем и таблиц в БД |
| `describe_table(schema, table_name)` | Структура таблицы: колонки, типы, nullable |
| `execute_query(query, row_limit)` | Выполнение SELECT-запроса |
| `get_packages(schema)` | Список PL/SQL пакетов |
| `get_package_info(schema, package)` | Процедуры, функции и параметры пакета |
| `execute_function(schema, package, function, params)` | Выполнение PL/SQL функции |
| `get_write_schemas()` | Список схем, доступных для записи |

### Изменение данных (readwrite)

| Инструмент | Описание |
|---|---|
| `insert_rows(schema, table, data, dry_run)` | Вставка строк |
| `update_rows(schema, table, values, where, dry_run)` | Обновление строк |
| `delete_rows(schema, table, where, dry_run)` | Удаление строк |
| `execute_package(schema, package, procedure, params, dry_run)` | Выполнение PL/SQL процедуры |
| `execute_sql_script(sql, schema, dry_run)` | Выполнение PL/SQL блока (требует валидную schema) |

### Транзакции (readwrite)

| Инструмент | Описание |
|---|---|
| `begin_transaction(schema)` | Начало транзакции |
| `commit_transaction()` | Фиксация транзакции |
| `rollback_transaction()` | Отмена транзакции |

## Примеры

### opencode.json

```json
{
  "mcp": {
    "oracle": {
      "type": "local",
      "command": ["jdbc-oracle-mcp"],
      "enabled": true,
      "environment": {
        "ORACLE_JDBC_JAR": "/path/to/ojdbc8.jar",
        "ORACLE_JDBC_URL": "jdbc:oracle:thin:@localhost:1521:xe",
        "ORACLE_USER": "myuser",
        "ORACLE_PASSWORD": "mypassword",
        "MCP_MODE": "readonly"
      }
    }
  }
}
```

### Readwrite режим

```json
{
  "mcp": {
    "oracle": {
      "type": "local",
      "command": ["jdbc-oracle-mcp"],
      "enabled": true,
      "environment": {
        "ORACLE_JDBC_JAR": "/path/to/ojdbc8.jar",
        "ORACLE_JDBC_URL": "jdbc:oracle:thin:@localhost:1521:xe",
        "ORACLE_USER": "myuser",
        "ORACLE_PASSWORD": "mypassword",
        "MCP_MODE": "readwrite",
        "WRITE_SCHEMAS": "HR,OE"
      }
    }
  }
}
```

### Использование инструментов

**Получить список таблиц:**
```
Вызови get_schema_info(), чтобы увидеть доступные таблицы.
```

**Описать таблицу:**
```
describe_table("HR", "EMPLOYEES")
```

**Выполнить запрос:**
```
execute_query("SELECT * FROM HR.EMPLOYEES WHERE DEPARTMENT_ID = 10", row_limit=50)
```

**Вставить данные (readwrite):**
```
insert_rows("HR", "EMPLOYEES", [
  {"EMPLOYEE_ID": 1001, "FIRST_NAME": "John", "LAST_NAME": "Doe"}
])
```

**С транзакцией:**
```
begin_transaction("HR")
insert_rows("HR", "EMPLOYEES", [{"EMPLOYEE_ID": 1001, "FIRST_NAME": "John", "LAST_NAME": "Doe"}])
update_rows("HR", "EMPLOYEES", {"STATUS": "ACTIVE"}, where={"EMPLOYEE_ID": 1001})
commit_transaction()
```

**Dry-run (без выполнения):**
```
update_rows("HR", "EMPLOYEES", {"STATUS": "ACTIVE"}, where={"DEPARTMENT_ID": 10}, dry_run=True)
```

**Выполнить PL/SQL процедуру:**
```
execute_package("HR", "HR_API", "CREATE_EMPLOYEE", {"P_FIRST_NAME": "John", "P_LAST_NAME": "Doe"})
```

## Безопасность

- **SQL-инъекции:** Все DML-операции используют параметризованные запросы (`?` placeholders). В `execute_query` проверяется, что запрос начинается с `SELECT` и не содержит запрещённых ключевых слов.
- **Лимиты строк:** `MAX_WRITE_ROWS` ограничивает количество затронутых строк в UPDATE/DELETE. `INSERT_BATCH_SIZE` ограничивает размер одной вставки.
- **Транзакции:** Автоматический ROLLBACK при ошибке в DML-операции.
- **Аудит:** Все DML/PLSQL-операции логируются в `mcp_audit.log` (время, функция, параметры, результат).
- **Таймауты:** Запрос, превысивший `QUERY_TIMEOUT` секунд, прерывается.
- **Dry-run:** Любой DML-инструмент поддерживает `dry_run=True` для предпросмотра SQL без выполнения.
- **Валидация имён:** Схема, таблица, пакет и процедура проверяются по шаблону Oracle: 1-30 символов, начинаются с буквы, допускают `A-Z`, `0-9`, `_`, `$`, `#`.
- **execute_sql_script валидация:** Требует явного параметра `schema` из `WRITE_SCHEMAS`. Обход только через `ALLOW_UNRESTRICTED_SQL=true`.

## Тестирование

```bash
pip install -e ".[test]"
pytest -v
```

## FAQ

**Oracle 10g не поддерживает LISTAGG, PIVOT, OFFSET/FETCH?**
Верно. Для конкатенации строк используй `XMLAGG` или `SYS_CONNECT_BY_PATH`. Для пагинации — `ROWNUM`. Для LEFT JOIN — синтаксис `(+)`.

**Можно ли использовать CTE (WITH ... AS)?**
Да, Oracle 10g поддерживает CTE.

**Почему нужен JVM?**
JayDeBeApi — мост между Python и Java JDBC. Oracle JDBC driver написан на Java.
