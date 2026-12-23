#!/bin/zsh
# Установка data-mcp как LaunchAgent: сервер поднимается при логине на маке.
# Использование: scripts/install-launchd.sh [--uninstall]
set -euo pipefail

LABEL="com.anullspace.data-mcp"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_SRC="$REPO_DIR/scripts/com.anullspace.data-mcp.plist"
PLIST_DST="$HOME/Library/LaunchAgents/$LABEL.plist"
CONFIG_DIR="$HOME/.config/data-mcp"
CONFIG_FILE="$CONFIG_DIR/config.yaml"
OLD_ENV_FILE="$CONFIG_DIR/data-mcp.env"
BIN="$HOME/.local/bin/data-mcp"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "--uninstall" ]]; then
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST_DST"
    echo "Агент $LABEL удалён (конфиг $CONFIG_FILE не тронут)."
    exit 0
fi

# Бинарник ставится через pipx (изолированный venv вне репозитория)
if [[ ! -x "$BIN" ]]; then
    if command -v pipx >/dev/null 2>&1; then
        echo "Бинарник не найден — ставлю data-mcp через pipx..."
        pipx install "$REPO_DIR" || { echo "Ошибка: pipx install не удался." >&2; exit 1; }
    else
        echo "Ошибка: нет $BIN и нет pipx." >&2
        echo "Установи бинарник: pipx install $REPO_DIR" >&2
        echo "или pip install pipx && pipx install $REPO_DIR" >&2
        exit 1
    fi
fi

# Конфиг с настройками источников (создаётся один раз, не перезаписывается)
mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG_FILE" ]]; then
    cat > "$CONFIG_FILE" <<'EOF'
# Конфиг data-mcp (YAML). chmod 600 — тут пароли.
# Список настроенных источников агент видит через инструмент list_sources.

server:
  host: 127.0.0.1
  port: 8000

# readonly (по умолчанию) или readwrite
mode: readonly

# Схемы Oracle, доступные для записи (только readwrite; верхний регистр):
#write_schemas:
#  - SCHEMA1

# Схемы PostgreSQL, доступные для записи (регистр важен):
#postgres_write_schemas:
#  - public

# Источники данных. Имя ключа — имя источника для параметра source
# у инструментов. Частично заполненный источник отключается с предупреждением.
sources: {}
#  oracle:                      # дефолтный Oracle
#    type: oracle
#    jar: /path/to/ojdbc8.jar
#    url: jdbc:oracle:thin:@host:1521:xe
#    user: user
#    password: pass
#
#  sales:                       # второй Oracle
#    type: oracle
#    jar: /path/to/ojdbc8.jar
#    url: jdbc:oracle:thin:@host2:1521:xe
#    user: user
#    password: pass
#
#  analytics:                   # PostgreSQL
#    type: postgres
#    jar: /path/to/postgresql.jar
#    url: jdbc:postgresql://host:5432/db
#    user: user
#    password: pass
#
#  prod:                        # второй Kafka-кластер
#    type: kafka
#    bootstrap_servers: prod-host:9092

limits:
  #default_row_limit: 100
  #insert_batch_size: 1000
  #max_write_rows: 10000
  #plsql_max_out_rows: 100
  #query_timeout: 30
  #transaction_idle_timeout: 300
  #kafka_consume_limit: 100

settings:
  #audit_enabled: true
  #audit_log_path: mcp_audit.log
  #log_enabled: false
  #query_log_path: mcp_queries.log
  #allow_unrestricted_sql: false
EOF
    chmod 600 "$CONFIG_FILE"
    echo "Создан шаблон конфига: $CONFIG_FILE"
    if [[ -f "$OLD_ENV_FILE" ]]; then
        echo ""
        echo "Найден старый env-файл: $OLD_ENV_FILE"
        echo "Перенеси настройки из него в $CONFIG_FILE вручную (формат изменился)"
        echo "и перезапусти: $0"
    fi
    echo "Заполни его настройками источников и перезапусти: $0"
    exit 0
fi

# Генерируем plist из шаблона с подстановкой путей
sed -e "s|__BIN__|$BIN|g" -e "s|__HOME__|$HOME|g" "$PLIST_SRC" > "$PLIST_DST"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
# После bootout домен освобождается не мгновенно — bootstrap может
# поймать "Input/output error"; ретраим с паузами.
for attempt in 1 2 3 4 5; do
    if launchctl bootstrap "$DOMAIN" "$PLIST_DST" 2>/dev/null; then
        break
    fi
    if [[ $attempt -eq 5 ]]; then
        echo "Ошибка: не удалось загрузить агент $LABEL." >&2
        echo "Попробуй вручную: launchctl bootstrap $DOMAIN $PLIST_DST" >&2
        exit 1
    fi
    sleep 2
done
launchctl kickstart -k "$DOMAIN/$LABEL"

echo "Агент $LABEL установлен и перезапущен."
echo "Логи: tail -f $HOME/Library/Logs/data-mcp.err.log"
echo "Статус: launchctl print $DOMAIN/$LABEL"