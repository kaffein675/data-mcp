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
# Oracle:
#ORACLE_JDBC_JAR=/path/to/ojdbc8.jar
#ORACLE_JDBC_URL=jdbc:oracle:thin:@host:1521:SID
#ORACLE_USER=user
#ORACLE_PASSWORD=pass
#
# PostgreSQL:
#POSTGRES_JDBC_JAR=/path/to/postgresql.jar
#POSTGRES_JDBC_URL=jdbc:postgresql://host:5432/db
#POSTGRES_USER=user
#POSTGRES_PASSWORD=pass
#
# Kafka:
#KAFKA_BOOTSTRAP_SERVERS=localhost:9092
#
# Режим записи (по умолчанию readonly):
#MCP_MODE=readwrite
#WRITE_SCHEMAS=SCHEMA1,SCHEMA2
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