"""
MCP-сервер для подключения к источникам данных через JDBC (JayDeBeApi)
и kafka-python-ng. Работает как постоянный HTTP-сервер (streamable-http)
на 127.0.0.1:<port> — один инстанс на все MCP-сессии, JVM греется один раз.

Поддерживает режимы: readonly (default) и readwrite.
JDBC driver должен быть размещён пользователем и указан в конфиге (поле jar).
Инструменты регистрируются только для включённых источников (см. core.sources).
"""
import socket
import sys
import warnings

# jaydebeapi/jpype шумят deprecation-предупреждениями при импорте и первом
# подключении — в лог launchd это спам. JPypeDeprecationWarning наследуется
# от FutureWarning, поэтому фильтруем по тексту сообщения, а не по классу.
warnings.filterwarnings("ignore", message=r"jpype\..*deprecated.*")
warnings.filterwarnings("ignore", message=r".*invalid escape sequence.*",
                        category=SyntaxWarning)

from data_mcp.core.config import validate_config, setup_logging, MCP_HOST, MCP_PORT
from data_mcp.core.app import mcp


def _register_tools():
    """
    Регистрирует инструменты только для включённых источников.
    Регистрация происходит через side-effect импорт модулей (@mcp.tool()).
    Возвращает множество типов включённых источников.
    """
    from data_mcp.core.config import SOURCES

    # list_sources доступен всегда — агент видит, что настроено.
    from data_mcp.tools import source_tools  # noqa: F401

    types = {src["type"] for src in SOURCES.values()}

    if "oracle" in types:
        from data_mcp.tools import oracle_reader, oracle_dml, oracle_plsql  # noqa: F401

    if "postgres" in types:
        from data_mcp.tools import pg_reader, pg_dml  # noqa: F401

    if "kafka" in types:
        from data_mcp.tools import kafka_tools  # noqa: F401

    return types


def check_port_available(host: str, port: int) -> socket.socket:
    """
    Пытается bind'нуть порт. Возвращает готовый сокет (передан uvicorn),
    либо завершает процесс с внятной ошибкой, если порт занят.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    # SO_REUSEADDR: TIME_WAIT-соединения от прошлого инстанса не должны
    # мешать заняттию порта при быстром рестарте.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError as e:
        sock.close()
        print(
            f"Ошибка: не удалось занять {host}:{port} ({e}).\n"
            f"Вероятно, сервер data-mcp уже запущен. Проверьте:\n"
            f"  launchctl print gui/$(id -u)/com.anullspace.data-mcp\n"
            f"  lsof -iTCP:{port} -sTCP:LISTEN\n"
            f"Остановить старый инстанс: launchctl kickstart -k gui/$(id -u)/com.anullspace.data-mcp\n"
            f"Или задайте другой порт через server.port в конфиге.",
            file=sys.stderr,
        )
        sys.exit(1)
    sock.listen(128)
    return sock


def main():
    setup_logging()
    validate_config()
    types = _register_tools()
    if "oracle" in types:
        from data_mcp.tools import oracle_plsql
        oracle_plsql._init_db_objects()

    sock = check_port_available(MCP_HOST, MCP_PORT)
    from data_mcp.core.config import SOURCES
    print(
        f"data-mcp: HTTP-сервер на http://{MCP_HOST}:{MCP_PORT}/mcp "
        f"(режим={mcp_mode_name()}, источники={', '.join(sorted(SOURCES)) or 'нет'})",
        file=sys.stderr,
    )
    # access_log выключен: MCP-клиенты постоянно держат сессии, и каждый
    # keepalive-запрос забивал бы лог launchd; баннер тоже не нужен —
    # свой баннер старта печатается выше.
    mcp.run(
        transport="http",
        host=MCP_HOST,
        port=MCP_PORT,
        sockets=[sock],
        show_banner=False,
        uvicorn_config={"access_log": False},
    )


def mcp_mode_name() -> str:
    """Имя текущего режима для баннера старта."""
    from data_mcp.core.config import mcp_mode
    return mcp_mode.value


if __name__ == "__main__":
    main()