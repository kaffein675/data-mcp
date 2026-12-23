"""Тесты HTTP-серверной обвязки data-mcp."""
import socket

import pytest


class TestCheckPortAvailable:
    def test_free_port_returns_socket(self):
        from data_mcp.core.server import check_port_available

        # Находим свободный порт
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()

        sock = check_port_available("127.0.0.1", port)
        try:
            assert sock.fileno() != -1
        finally:
            sock.close()

    def test_busy_port_exits_with_message(self, capsys):
        from data_mcp.core.server import check_port_available

        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        port = blocker.getsockname()[1]
        try:
            with pytest.raises(SystemExit) as exc:
                check_port_available("127.0.0.1", port)
            assert exc.value.code == 1
            err = capsys.readouterr().err
            assert "занят" in err or "не удалось занять" in err
            assert str(port) in err
            assert "server.port" in err
        finally:
            blocker.close()