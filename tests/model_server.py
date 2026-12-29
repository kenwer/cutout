"""A server on this computer with a small file in place of the cutout model, or other content."""

import hashlib
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from ssl import SSLContext
from threading import Event, Thread

from cutout.core.model_file import ModelVersion
from cutout.core.model_installer import ModelInstaller

CONTENT = bytes(range(256)) * 4000
SHA256 = hashlib.sha256(CONTENT).hexdigest()


def model_at(url: str) -> ModelVersion:
    """Describe the small file."""
    return ModelVersion(url, len(CONTENT), SHA256)


def no_installer() -> ModelInstaller:
    """Return an installer for tests that do not install a model."""
    return ModelInstaller(model_at("http://127.0.0.1:1/"), Path("/does not exist"))


class ModelServer:
    """Answers every request with the content, unless a test changes how."""

    def __init__(self, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}/model.onnx"
        self.content = CONTENT
        self.status = 200
        self.headers: dict[str, str] = {}
        # Whether the connection is closed after half of the content
        self.cut = False
        # The second half is only sent when this is set, or not even the headers
        self.go_on = Event()
        self.go_on.set()
        self.hangs_at_start = False
        # The headers of each request, and its first line
        self.requests: list[dict[str, str]] = []
        self.request_lines: list[str] = []

    def answer(self, handler: BaseHTTPRequestHandler) -> None:
        self.requests.append(dict(handler.headers))
        self.request_lines.append(handler.requestline)
        if self.hangs_at_start:
            self.go_on.wait(30)
        handler.send_response(self.status)
        headers = {"Content-Length": str(len(self.content))} | self.headers
        for name, value in headers.items():
            if value:
                handler.send_header(name, value)
        handler.end_headers()
        half = len(self.content) // 2
        handler.wfile.write(self.content[:half])
        handler.wfile.flush()
        self.go_on.wait(30)
        if not self.cut:
            handler.wfile.write(self.content[half:])


@contextmanager
def run_server(tls: SSLContext | None = None) -> Generator[ModelServer]:
    """Run a server until the end of the block."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            try:
                model_server.answer(self)
            except ConnectionError:
                # The app has canceled.
                self.close_connection = True

        def log_message(self, format: str, *args: object) -> None:
            pass

    class Server(ThreadingHTTPServer):
        def handle_error(self, request: object, client_address: object) -> None:
            pass

    server = Server(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    if tls:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    model_server = ModelServer(server.server_port)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield model_server
    finally:
        model_server.go_on.set()
        server.shutdown()
        server.server_close()
        thread.join()
