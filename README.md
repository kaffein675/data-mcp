# data-mcp

MCP-сервер для подключения AI-агентов к источникам данных: **Oracle 10g XE**, **PostgreSQL** и **Kafka**. Инструменты регистрации только для включённых источников — каждый настраивается своими переменными окружения.

## Системные требования

- Python 3.8+ (разработка — 3.14)
- JVM (Java Runtime Environment) — требуется для JayDeBeApi (Oracle и PostgreSQL)
- JDBC drivers — размещаются пользователем:
  - Oracle: `ojdbc8.jar` (или совместимый)
  - PostgreSQL: `postgresql-42.x.x.jar`
- `kafka-python-ng` — ставится автоматически как зависимость (чистый Python, без JVM)

## Установка

```bash
pip install -e .
```

Для разработки с тестами:

```bash
pip install -e ".[test]"
```

## Источники данных

Источник включается автоматически, если заданы **все** его обязательные переменные окружения. partially-настроенный источник отключается с предупреждением (чтобы, например, унаследованный из shell `ORACLE_PASSWORD` не включал Oracle случайно).

### Oracle

| Переменная | Описание |
|---|---|
| `ORACLE_JDBC_JAR` | Путь к ojdbc*.jar |
| `ORACLE_JDBC_URL` | JDBC URL, например `jdbc:oracle:thin:@localhost:1521:xe` |
| `ORACLE_USER` | Логин Oracle |
| `ORACLE_PASSWORD` | Пароль Oracle |

### PostgreSQL

| Переменная | Описание |
|---|---|
| `POSTGRES_JDBC_JAR` | Путь к postgresql-42*.jar |
| `POSTGRES_JDBC_URL` | JDBC URL, например `jdbc:postgresql://localhost:5432/mydb` |
| `POSTGRES_USER` | Логин PostgreSQL |
| `POSTGRES_PASSWORD` | Пароль PostgreSQL |

### Kafka

| Переменная | Описание |
|---|---|
| `KAFKA_BOOTSTRAP_SERVERS` | Адрес брокера, например `localhost:9092` |

## Общие параметры

| Переменная | Обязательная | По умолчанию | Описание |
|---|---|---|---|
| `MCP_MODE` | Нет | `readonly` | Режим работы: `readonly` или `readwrite` |
| `LOG_ENABLED` | Нет | `false` | **Выключатель логов.** `false` — файловые логи и аудит не пишутся вообще |
| `AUDIT_ENABLED` | Нет | `true` | Аудит DML/PLSQL-операций (действует только при `LOG_ENABLED=true`) |
| `AUDIT_LOG_PATH` | Нет | `mcp_audit.log` | Путь к файлу аудита |
| `QUERY_LOG_PATH` | Нет | `mcp_queries.log` | Путь к файлу логов запросов |
| `DEFAULT_ROW_LIMIT` | Нет | `100` | Максимум строк в SELECT-запросах |
| `INSERT_BATCH_SIZE` | Нет | `1000` | Максимум строк за одну вставку |
| `MAX_WRITE_ROWS` | Нет | `10000` | Максимум затронутых строк в UPDATE/DELETE |
| `PLSQL_MAX_OUT_ROWS` | Нет | `100` | Максимум строк вывода PL/SQL |
| `QUERY_TIMEOUT` | Нет | `30` | Таймаут запроса в секундах |
| `TRANSACTION_IDLE_TIMEOUT` | Нет | `300` | Таймаут бездействия транзакции |
| `ALLOW_UNRESTRICTED_SQL` | Нет | `false` | Разрешить `oracle_execute_sql_script` без указания схемы |
| `KAFKA_CONSUME_LIMIT` | Нет | `100` | Максимум сообщений при consume |

## Схемы для записи

| Переменная | Источник | Примечание |
|---|---|---|
| `WRITE_SCHEMAS` | Oracle | Комма-список, приводится к верхнему регистру |
| `POSTGRES_WRITE_SCHEMAS` | PostgreSQL | Комма-список, **регистр важен** (PG чувствителен к регистру схем) |

Обе требуются только в `readwrite`-режиме.

## Инструменты

Имена инструментов префиксованы источником.

### Oracle — чтение

| Инструмент | Описание |
|---|---|
| `oracle_get_schema_info()` | Список схем и таблиц |
| `oracle_describe_table(schema, table)` | Структура таблицы |
| `oracle_execute_query(query, row_limit)` | Выполнение SELECT (ROWNUM-лимиты) |
| `oracle_get_packages(schema)` | Список PL/SQL пакетов |
| `oracle_get_package_info(schema, package)` | Процедуры, функции, параметры |
| `oracle_execute_function(schema, package, function, params)` | Выполнение PL/SQL функции |
| `oracle_get_write_schemas()` | Схемы, доступные для записи |

### Oracle — изменение данных (readwrite)

| Инструмент | Описание |
|---|---|
| `oracle_insert_rows(schema, table, data, dry_run)` | Вставка строк |
| `oracle_update_rows(schema, table, values, where, dry_run)` | Обновление строк |
| `oracle_delete_rows(schema, table, where, dry_run)` | Удаление строк |
| `oracle_execute_package(schema, package, procedure, params, dry_run)` | Выполнение PL/SQL процедуры |
| `oracle_execute_sql_script(sql, schema, dry_run)` | Выполнение PL/SQL блока |
| `oracle_begin_transaction(schema)` / `oracle_commit_transaction()` / `oracle_rollback_transaction()` | Транзакции |

### PostgreSQL — чтение

| Инструмент | Описание |
|---|---|
| `pg_get_schema_info()` | Список схем и таблиц |
| `pg_describe_table(schema, table)` | Структура таблицы |
| `pg_execute_query(query, row_limit)` | Выполнение SELECT (LIMIT) |
| `pg_get_write_schemas()` | Схемы, доступные для записи |

### PostgreSQL — изменение данных (readwrite)

| Инструмент | Описание |
|---|---|
| `pg_insert_rows(schema, table, data, dry_run)` | Вставка строк (multi-VALUES) |
| `pg_update_rows(schema, table, values, where, dry_run)` | Обновление строк |
| `pg_delete_rows(schema, table, where, dry_run)` | Удаление строк |
| `pg_begin_transaction(schema)` / `pg_commit_transaction()` / `pg_rollback_transaction()` | Транзакции |

### Kafka — чтение

| Инструмент | Описание |
|---|---|
| `kafka_list_topics()` | Список топиков и число партиций |
| `kafka_describe_topic(topic)` | Партиции, реплики, лидеры |
| `kafka_consume(topic, limit, partition, from_offset)` | Чтение сообщений (последние N или с офсета) |

### Kafka — запись (readwrite)

| Инструмент | Описание |
|---|---|
| `kafka_produce(topic, messages, dry_run)` | Отправка сообщений (JSON-сериализация key/value) |

Транзакции Oracle и PostgreSQL **независимы** — можно держать активную транзакцию в обеих базах одновременно.

## Примеры

### opencode.json — все источники сразу

```json
{
  "mcp": {
    "data": {
      "type": "local",
      "command": ["data-mcp"],
      "enabled": true,
      "environment": {
        "ORACLE_JDBC_JAR": "/path/to/ojdbc8.jar",
        "ORACLE_JDBC_URL": "jdbc:oracle:thin:@localhost:1521:xe",
        "ORACLE_USER": "myuser",
        "ORACLE_PASSWORD": "mypassword",
        "WRITE_SCHEMAS": "HR,OE",
        "POSTGRES_JDBC_JAR": "/path/to/postgresql-42.7.3.jar",
        "POSTGRES_JDBC_URL": "jdbc:postgresql://localhost:5432/mydb",
        "POSTGRES_USER": "pguser",
        "POSTGRES_PASSWORD": "pgpassword",
        "POSTGRES_WRITE_SCHEMAS": "public",
        "KAFKA_BOOTSTRAP_SERVERS": "localhost:9092",
        "MCP_MODE": "readwrite",
        "LOG_ENABLED": "false"
      }
    }
  }
}
```

### Только Kafka

```json
{
  "mcp": {
    "kafka": {
      "type": "local",
      "command": ["data-mcp"],
      "enabled": true,
      "environment": {
        "KAFKA_BOOTSTRAP_SERVERS": "localhost:9092",
        "MCP_MODE": "readonly"
      }
    }
  }
}
```

### Использование инструментов

```
Вызови pg_get_schema_info(), чтобы увидеть таблицы PostgreSQL.
```
```
pg_execute_query("SELECT * FROM users WHERE status = 'active'", row_limit=50)
```
```
kafka_consume("orders", limit=10)
```
```
kafka_produce("orders", [{"key": "user1", "value": {"event": "created", "id": 42}}])
```

**Транзакция в PostgreSQL (readwrite):**
```
pg_begin_transaction("public")
pg_insert_rows("public", "users", [{"id": 1001, "name": "John"}])
pg_update_rows("public", "users", values={"status": "active"}, where={"id": 1001})
pg_commit_transaction()
```

**Dry-run (без выполнения):**
```
pg_delete_rows("public", "users", where={"id": 5}, dry_run=True)
```

## Безопасность

- **SQL-инъекции:** Все DML-операции используют параметризованные запросы (`?` placeholders). `execute_query` проверяет, что запрос начинается с `SELECT`, не содержит `;` и запрещённых ключевых слов (включая `COPY` для PG).
- **Валидация идентификаторов:** Имена схем/таблиц проверяются по правилам БД (Oracle: 1-30 символов `A-Za-z0-9_$#`; PostgreSQL: 1-63 символа `A-Za-z0-9_`).
- **Лимиты строк:** `MAX_WRITE_ROWS` ограничивает UPDATE/DELETE, `INSERT_BATCH_SIZE` — вставку, `DEFAULT_ROW_LIMIT`/`KAFKA_CONSUME_LIMIT` — чтение.
- **Транзакции:** Автоматический ROLLBACK при ошибке в DML-операции; авто-rollback по `TRANSACTION_IDLE_TIMEOUT`.
- **Аудит:** DML/PLSQL/produce-операции логируются в `mcp_audit.log` — только при `LOG_ENABLED=true` и `AUDIT_ENABLED=true`.
- **Логи по умолчанию выключены:** `LOG_ENABLED=false` — ни один файл не создаётся.
- **Таймауты:** `QUERY_TIMEOUT` прерывает долгие запросы и чтение Kafka.
- **Dry-run:** Любой write-инструмент поддерживает `dry_run=True`.
- **Пулы схем:** Запись разрешена только в схемы из `WRITE_SCHEMAS` / `POSTGRES_WRITE_SCHEMAS`.

## Тестирование

```bash
pip install -e ".[test]"
pytest -v
```

Тесты не требуют реальной БД, JVM или Kafka-брокера: все соединения мокаются.

## FAQ

**Oracle 10g не поддерживает LISTAGG, PIVOT, OFFSET/FETCH?**
Верно. Для конкатенации строк используй `XMLAGG` или `SYS_CONNECT_BY_PATH`. Для пагинации — `ROWNUM`. Для LEFT JOIN — синтаксис `(+)`.

**Почему PostgreSQL через JDBC, а не psycopg2?**
Единый стек с Oracle: один мост Python↔JVM (JayDeBeApi), один стиль конфигурации. Нужен только postgresql JDBC jar.

**Как читать Kafka с начала топика?**
`kafka_consume("topic", from_offset=0)`.

**Зачем `LOG_ENABLED`, если раньше логи всегда писались?**
Чтобы MCP-сервер по умолчанию не создавал файлы логов в рабочей директории клиента. Включается явно: `LOG_ENABLED=true`.