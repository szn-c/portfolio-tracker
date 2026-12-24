import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from portfel import __version__
from portfel.__main__ import port_open, same_program


@pytest.fixture
def other_program():
    """Udaje inne okno programu; odpowiedź ustawia test."""
    answers = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(answers).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, answers
    server.shutdown()


def test_older_version_is_not_mistaken_for_this_one(other_program, tmp_path):
    port, answers = other_program
    url = f"http://127.0.0.1:{port}"
    assert port_open(port)
    answers["watch_dir"] = "C:/stary/dane/import"  # tak odpowiada wersja 0.1
    assert not same_program(url, tmp_path)
    answers["program"] = {"version": __version__, "data": str(tmp_path / "inny")}
    assert not same_program(url, tmp_path)
    answers["program"] = {"version": __version__, "data": str(tmp_path.resolve())}
    assert same_program(url, tmp_path)
