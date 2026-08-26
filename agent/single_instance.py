"""Single-instance guard.

A device must run exactly one agent, or it would upload duplicate telemetry
and poll for the same commands twice. Launching the application a second time
must therefore not start a second agent — it should raise the window of the
instance that is already running.

Implemented with QLocalServer/QLocalSocket (a named pipe on Windows, a unix
socket elsewhere): the first instance listens, later instances connect, send
"show", and exit.
"""

from PySide6.QtCore import QObject, Signal

SERVER_NAME = "wIoT-OS-Agent-single-instance"
_CONNECT_TIMEOUT_MS = 500

# QtNetwork pulls in system libraries (Kerberos/GSSAPI on Linux) that trimmed
# images may not ship. Single-instance protection is a safeguard, not a core
# function, so a missing QtNetwork degrades it instead of blocking startup.
try:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    AVAILABLE = True
    UNAVAILABLE_REASON = ""
except ImportError as _exc:  # pragma: no cover - depends on the host image
    QLocalServer = QLocalSocket = None
    AVAILABLE = False
    UNAVAILABLE_REASON = str(_exc)


class SingleInstance(QObject):
    """Owns the listening socket; emits `activated` when another launch asks
    this instance to show itself."""

    activated = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server: QLocalServer | None = None

    @staticmethod
    def notify_existing() -> bool:
        """True if another instance answered and was asked to show itself."""
        if not AVAILABLE:
            return False
        socket = QLocalSocket()
        socket.connectToServer(SERVER_NAME)
        if not socket.waitForConnected(_CONNECT_TIMEOUT_MS):
            return False
        socket.write(b"show")
        socket.flush()
        socket.waitForBytesWritten(_CONNECT_TIMEOUT_MS)
        socket.disconnectFromServer()
        return True

    def listen(self) -> bool:
        """Claim the name for this process."""
        if not AVAILABLE:
            return False
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)

        if not self._server.listen(SERVER_NAME):
            # A previous run that was killed can leave the socket file behind
            # on Unix; removing a stale name is safe because notify_existing()
            # already proved nobody is answering on it.
            QLocalServer.removeServer(SERVER_NAME)
            if not self._server.listen(SERVER_NAME):
                return False
        return True

    def _on_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: self._read(socket))
        socket.disconnected.connect(socket.deleteLater)

    def _read(self, socket: QLocalSocket) -> None:
        if bytes(socket.readAll()).strip() == b"show":
            self.activated.emit()

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
