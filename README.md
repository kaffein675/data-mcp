# data-mcp

MCP-сервер для подключения AI-агентов к источникам данных: **Oracle 10g XE**, **PostgreSQL** и **Kafka**. Инструменты регистрации только для включённых источников; настройки — в YAML-конфиге.

## Системные требования

- Python 3.8+ (разработка — 3.14)
- JVM (Java Runtime Environment) — требуется для JayDeBeApi (Oracle и PostgreSQL)
- JDBC drivers — размещаются пользователем:
  - Oracle: `ojdbc8.jar` (или совместимый)
  - PostgreSQL: `postgresql-42.x.x.jar`
- `kafka-python-ng` — ставится автоматически как зависимость (чистый Python, без JVM)

## Установка

### Бинарник через pipx (рекомендуется)

Изолированный venv вне репозитория, бинарник в `~/.local/bin/data-mcp`:

```bash
pipx install .
```

Обновление после изменений кода (из корня репозитория):

```bash
pipx install --force . && scripts/install-launchd.sh
```

### Из исходников (разработка)

```bash
pip install -e ".[test]"
```

## Режим сервера (рекомендуется)

По умолчанию data-mcp — **постоянный HTTP-сервер** (streamable-http) на `127.0.0.1:8000/mcp`.
Один инстанс обслуживает все MCP-сессии: JVM с JDBC-драйверами греется один раз
(~100 МБ платятся один раз, а не на каждую сессию клиента).

### Конфигурация

Все настройки — в YAML-файле `~/.config/data-mcp/config.yaml`
(путь можно переопределить переменной окружения `DATA_MCP_CONFIG`):

```yaml
server:
  host: 127.0.0.1
  port: 8000

mode: readonly            # readonly (по умолчанию) или readwrite

write_schemas:            # схемы Oracle для записи (readwrite; верхний регистр)
  - TRCARD

postgres_write_schemas:   # схемы PostgreSQL (регистр важен)
  - public

sources:
  oracle:                 # имя ключа = имя источника для параметра source
    type: oracle
    jar: /path/to/ojdbc8.jar
    url: jdbc:oracle:thin:@host:1521:xe
    user: user
    password: pass

  sales:                  # второй Oracle
    type: oracle
    jar: /path/to/ojdbc8.jar
    url: jdbc:oracle:thin:@host2:1521:xe
    user: user
    password: pass

  analytics:              # PostgreSQL
    type: postgres
    jar: /path/to/postgresql.jar
    url: jdbc:postgresql://host:5432/db
    user: user
    password: pass

  prod:                   # второй Kafka-кластер
    type: kafka
    bootstrap_servers: prod-host:9092

limits:
  #default_row_limit: 100
  #insert_batch_size: 1000
  #max_write_rows: 10000
  #plsql_max_out_rows: 100
  #query_timeout: 30
  #transaction_idle_timeout: 300
  #kafka_consume_limit: 100

settings:
  #log_enabled: false          # выключатель логов и аудита
  #audit_enabled: true
  #audit_log_path: mcp_audit.log
  #query_log_path: mcp_queries.log
  #allow_unrestricted_sql: false
```

Файл содержит пароли — держите `chmod 600`. Источник с неполным набором полей
отключается с предупреждением при старте (сервер не падает).

### Запуск вручную

```bash
data-mcp                                      # конфиг по умолчанию
DATA_MCP_CONFIG=/path/to/config.yaml data-mcp
```

### Автозапуск через launchd (при логине на маке)

```bash
scripts/install-launchd.sh
```

Скрипт:
1. Если нет `~/.local/bin/data-mcp` — ставит пакет через `pipx install .` (нужен pipx; `brew install pipx`).
2. Создаёт шаблон конфига `~/.config/data-mcp/config.yaml` (chmod 600) — **заполни его** настройками источников и запусти скрипт ещё раз.
3. Устанавливает LaunchAgent `com.anullspace.data-mcp` (`RunAtLoad` + `KeepAlive`) — сервер поднимается при логине и перезапускается при падении. Plist указывает на `~/.local/bin/data-mcp`, репозиторий для работы не нужен.
4. Логи: `~/Library/Logs/data-mcp.{out,err}.log`.

Управление:

```bash
launchctl print gui/$(id -u)/com.anullspace.data-mcp   # статус
launchctl kickstart -k gui/$(id -u)/com.anullspace.data-mcp  # рестарт
scripts/install-launchd.sh --uninstall                 # удалить
```

> Нюанс launchd: user-агент стартует при **логине** пользователя, а не при включении мака до логина.

### Подключение клиентов

В конфиге MCP-клиента укажи URL вместо команды:

```json
{
  "mcp": {
    "data": {
      "type": "remote",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Сервер слушает только `127.0.0.1` — снаружи недоступен, авторизация не требуется.
Для другого адреса/порта: `server.host` / `server.port` в конфиге.

### Ошибки

- Порт занят — при старте выводится понятная ошибка с командами `lsof`/`launchctl` для поиска и остановки старого инстанса.
- Нет JAR / БД недоступна / Kafka не отвечает — инструмент вернёт сообщение с причиной и подсказкой, какие поля источника в конфиге проверить (`jar`, `url`, `user`, `password`).
- Ни один источник не настроен — сервер не стартует с примером секции `sources`.

## Источники данных

Источник включается, если в его блоке заданы **все** обязательные поля:
`jar`, `url`, `user`, `password` — для Oracle/PostgreSQL; `bootstrap_servers` — для Kafka.
Частично заполненный источник отключается с предупреждением.

Имя источника — ключ блока в `sources:` (приводится к нижнему регистру).
Можно настроить **несколько Oracle, несколько PostgreSQL и несколько Kafka-кластеров** одновременно.

**Как агент выбирает источник:**

- Инструмент `list_sources` возвращает все настроенные источники (имя, тип, адрес — без паролей).
- У большинства инструментов есть параметр `source`: передайте имя (`source="sales"`).
- Если источник типа один — `source` не нужен.
- Если источников типа несколько, а `source` не передан — инструмент вернёт список доступных имён.
- Транзакции изолированы по источнику: `source="sales"` и дефолтный Oracle могут держать активные транзакции параллельно.

## Инструменты

Имена инструментов префиксованы источником.
У инструментов Oracle/PostgreSQL/Kafka есть необязательный параметр `source` — имя источника
(см. раздел «Несколько баз и кластеров одного типа»); если источник типа один, его можно не указывать.

### Общие

| Инструмент | Описание |
|---|---|
| `list_sources()` | Все настроенные источники: имя, тип, адрес (без паролей) |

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
В серверном режиме транзакции изолированы по MCP-сессиям: каждая сессия клиента видит только свои транзакции.

## Примеры

### opencode.json — подключение к серверу

```json
{
  "mcp": {
    "data": {
      "type": "remote",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

Настройки источников задаются на стороне сервера (конфиг `~/.config/data-mcp/config.yaml`),
а не в конфиге клиента.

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
- **Лимиты строк:** `limits.max_write_rows` ограничивает UPDATE/DELETE, `insert_batch_size` — вставку, `default_row_limit`/`kafka_consume_limit` — чтение.
- **Транзакции:** Автоматический ROLLBACK при ошибке в DML-операции; авто-rollback по `transaction_idle_timeout`. В серверном режиме состояние транзакций изолировано по MCP-сессиям — параллельные клиенты не видят и не рвут транзакции друг друга.
- **Аудит:** DML/PLSQL/produce-операции логируются в файл аудита — только при `log_enabled: true` и `audit_enabled: true`.
- **Логи по умолчанию выключены:** `log_enabled: false` — ни один файл не создаётся.
- **Таймауты:** `query_timeout` прерывает долгие запросы и чтение Kafka.
- **Dry-run:** Любой write-инструмент поддерживает `dry_run=True`.
- **Пулы схем:** Запись разрешена только в схемы из `write_schemas` / `postgres_write_schemas`.

## Тестирование

```bash
pip install -e ".[test]"
pytest -v
```

Тесты не требуют реальной БД, JVM или Kafka-брокера: все соединения мокаются.

## FAQ

**Почему сервер, а не запуск на каждую MCP-сессию?**
JVM с JDBC-драйверами стоит ~100 МБ. При per-сессийном запуске каждая сессия клиента платила эту память заново. Постоянный сервер платит один раз и греет JVM заранее.

**Oracle 10g не поддерживает LISTAGG, PIVOT, OFFSET/FETCH?**
Верно. Для конкатенации строк используй `XMLAGG` или `SYS_CONNECT_BY_PATH`. Для пагинации — `ROWNUM`. Для LEFT JOIN — синтаксис `(+)`.

**Почему PostgreSQL через JDBC, а не psycopg2?**
Единый стек с Oracle: один мост Python↔JVM (JayDeBeApi), один стиль конфигурации. Нужен только postgresql JDBC jar.

**Как читать Kafka с начала топика?**
`kafka_consume("topic", from_offset=0)`.

**Зачем `log_enabled`, если раньше логи всегда писались?**
Чтобы MCP-сервер по умолчанию не создавал файлы логов в рабочей директории клиента. Включается явно: `settings.log_enabled: true`.