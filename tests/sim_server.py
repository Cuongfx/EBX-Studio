"""A simulated tester behind a TCP port, reachable as a pyserial URL.

Like a COM port it serves one connection at a time, so separate processes can
be tested without hardware."""

import contextlib
import socket
import threading

from ebx_studio.device.profiles import EBC_X0510A
from ebx_studio.device.sim_cell import SimCell
from ebx_studio.device.simulator import SimulatedTester


class SimServer:
    def __init__(self):
        self.tester = SimulatedTester(EBC_X0510A, [SimCell() for _ in range(8)])
        self._lock = threading.Lock()
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"socket://127.0.0.1:{self._listener.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def output_on(self, channel=0):
        with self._lock:
            self.tester._advance()
            return self.tester._channels[channel].active

    def close(self):
        self._listener.close()

    def _serve(self):
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                return
            with connection, contextlib.suppress(OSError, EOFError):
                while True:
                    head = _read(connection, 4)
                    request = head + _read(connection, head[3] + 2)
                    with self._lock:
                        reply = self.tester.respond(request)
                    connection.sendall(reply)


def _read(connection, size):
    data = b""
    while len(data) < size:
        part = connection.recv(size - len(data))
        if not part:
            raise EOFError
        data += part
    return data
