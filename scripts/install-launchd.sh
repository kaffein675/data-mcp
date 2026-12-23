#!/bin/zsh
# Установка data-mcp как LaunchAgent: сервер поднимается при логине на маке.
# Использование: scripts/install-launchd.sh [--uninstall]
set -euo pipefail

LABEL="com.anullspace.data-mcp"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_SRC="$REPO_DIR/scripts/com.anullspace.data-mcp.plist"
PLIST_DST="$HOME/Library/LaunchAgents/$LABEL.plist"
ENV_FILE="$HOME/.config/data-mcp/data-mcp.env"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "--uninstall" ]]; then
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST_DST"
    echo "Агент $LABEL удалён (env-файл $ENV_FILE не тронут)."
    exit 0
fi

if [[ ! -x "$REPO_DIR/.venv/bin/data-mcp" ]]; then
    echo "Ошибка: нет .venv/bin/data-mcp в $REPO_DIR." >&2
    echo "Установи зависимости: cd $REPO_DIR && .venv/bin/pip install -e '.[test]'" >&2
    exit 1
fi

# Env-файл с настройками источников (создаётся один раз, не перезаписывается)
mkdir -p "$(dirname "$ENV_FILE")"
if [[ ! -f "$ENV_FILE" ]]; then
    cat > "$ENV_FILE" <<'EOF'
# Настройки data-mcp (KEY=VALUE). Реальные переменные окружения имеют приоритет.
#
# Источники: дефолтный (без имени) и именованные инстансы одного типа.
# Именованный: ORACLE_<ИМЯ>_<ПОЛЕ>, например ORACLE_SALES_JDBC_URL.
# Список источников доступен агенту через инструмент list_sources.
#
# Oracle (дефолтный):
#ORACLE_JDBC_JAR=/path/to/ojdbc8.jar
#ORACLE_JDBC_URL=jdbc:oracle:thin:@host:1521:SID
#ORACLE_USER=user
#ORACLE_PASSWORD=pass
#
# Oracle (второй инстанс, имя SALES):
#ORACLE_SALES_JDBC_JAR=/path/to/ojdbc8.jar
#ORACLE_SALES_JDBC_URL=jdbc:oracle:thin:@host2:1521:SID
#ORACLE_SALES_USER=user
#ORACLE_SALES_PASSWORD=pass
#
# PostgreSQL (дефолтный):
#POSTGRES_JDBC_JAR=/path/to/postgresql.jar
#POSTGRES_JDBC_URL=jdbc:postgresql://host:5432/db
#POSTGRES_USER=user
#POSTGRES_PASSWORD=pass
#
# PostgreSQL (второй инстанс, имя ANALYTICS):
#POSTGRES_ANALYTICS_JDBC_JAR=/path/to/postgresql.jar
#POSTGRES_ANALYTICS_JDBC_URL=jdbc:postgresql://host2:5432/db
#POSTGRES_ANALYTICS_USER=user
#POSTGRES_ANALYTICS_PASSWORD=pass
#
# Kafka (дефолтный):
#KAFKA_BOOTSTRAP_SERVERS=localhost:9092
#
# Kafka (второй кластер, имя PROD):
#KAFKA_PROD_BOOTSTRAP_SERVERS=prod-host:9092
#
# Лимит сообщений на один consume:
#KAFKA_CONSUME_LIMIT=100
#
# Режим записи (по умолчанию readonly):
#MCP_MODE=readwrite
#WRITE_SCHEMAS=SCHEMA1,SCHEMA2
#POSTGRES_WRITE_SCHEMAS=public
#
# Адрес сервера (по умолчанию 127.0.0.1:8000):
#MCP_HOST=127.0.0.1
#MCP_PORT=8000
EOF
    chmod 600 "$ENV_FILE"
    echo "Создан шаблон env-файла: $ENV_FILE"
    echo "Заполни его настройками источников и перезапусти: $0"
    exit 0
fi

# Генерируем plist из шаблона с подстановкой путей
sed -e "s|__REPO_DIR__|$REPO_DIR|g" -e "s|__HOME__|$HOME|g" "$PLIST_SRC" > "$PLIST_DST"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST_DST"
launchctl kickstart -k "$DOMAIN/$LABEL"

echo "Агент $LABEL установлен и перезапущен."
echo "Логи: tail -f $HOME/Library/Logs/data-mcp.err.log"
echo "Статус: launchctl print $DOMAIN/$LABEL"