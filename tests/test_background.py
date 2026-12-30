import socket
import time
import types
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from portfel import background
from portfel.app import create_app
from portfel.background import HomeListener
from portfel.phone import PhoneAccess


class FakeRegistry(types.SimpleNamespace):
    """Tyle winreg, ile używa program."""

    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self):
        super().__init__(data={})

    def _key(self, path):
        registry = self

        class Key(dict):
            def __enter__(self):
                return registry.data[path]

            def __exit__(self, *_):
                return False

        return Key()

    def OpenKey(self, _root, path, *_):
        if path not in self.data:
            raise FileNotFoundError(path)
        return self._key(path)

    def CreateKey(self, _root, path):
        self.data.setdefault(path, {})
        return self._key(path)

    def SetValueEx(self, key, name, _reserved, _kind, value):
        key[name] = value

    def QueryValueEx(self, key, name):
        if name not in key:
            raise FileNotFoundError(name)
        return key[name], 1

    def DeleteValue(self, key, name):
        if name not in key:
            raise FileNotFoundError(name)
        del key[name]


@pytest.fixture
def registry(monkeypatch):
    fake = FakeRegistry()
    monkeypatch.setattr(background, "SUPPORTED", True)
    monkeypatch.setattr(background, "_winreg", lambda: fake)
    return fake


def test_autostart_on_and_off(registry):
    assert background.autostart_command() is None
    background.set_autostart(False, [])  # nic do usunięcia, bez błędu
    background.set_autostart(True, ["--port=9000"])
    line = background.autostart_command()
    assert "pythonw.exe" in line and "portfel-w-tle.pyw" in line and line.endswith("--port=9000")
    background.set_autostart(False, [])
    assert background.autostart_command() is None


def test_disabled_in_task_manager_counts_as_off(registry):
    background.set_autostart(True, [])
    registry.data[background.APPROVED] = {"Portfel": b"\x03" + bytes(11)}
    assert background.autostart_command() is None
    background.set_autostart(True, [])  # ponowne włączenie zdejmuje blokadę
    assert background.autostart_command()


def test_too_long_path_is_explained(registry):
    with pytest.raises(ValueError, match="za długa"):
        background.set_autostart(True, ["--dane=" + "x" * 260])


def test_api_in_background(tmp_path, registry):
    phone = PhoneAccess(tmp_path / "telefon.json", "192.168.1.20", 8420)
    app = create_app(tmp_path, background_jobs=False, phone=phone, in_background=True)
    stopped = []
    app.state.quit = lambda: stopped.append(True)
    pc = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1))
    assert pc.get("/api/background").json() == {"running": True, "supported": True, "autostart": False, "phone": True}
    assert pc.put("/api/background", json={"autostart": True}).json()["autostart"]
    assert pc.put("/api/background", json={"phone": False}).json()["phone"] is False
    assert pc.get("/api/phone").json() == {"on": False, "background": True}
    assert pc.get("/api/state").json()["settings"]["phone_in_background"] == "0"
    assert pc.post("/api/quit", headers={"origin": "http://zla.example"}).status_code == 403 and not stopped
    assert pc.post("/api/quit").status_code == 200 and stopped


def test_phone_cannot_stop_the_program(tmp_path):
    phone = PhoneAccess(tmp_path / "telefon.json", "192.168.1.20", 8420)
    app = create_app(tmp_path, background_jobs=False, phone=phone, in_background=True)
    client = TestClient(app, base_url="http://192.168.1.20", client=("192.168.1.5", 1))
    client.post("/api/login", json={"code": phone.code})
    assert client.get("/api/state").status_code == 200
    assert client.post("/api/quit").status_code == client.put("/api/background", json={"phone": False}).status_code == 403


def test_window_mode_does_not_quit_from_the_page(tmp_path):
    client = TestClient(create_app(tmp_path, background_jobs=False))
    assert client.post("/api/quit").status_code == 409


def test_listener_follows_the_network(tmp_path):
    """Brak sieci po starcie, potem adres, zmiana adresu i wyłączenie dostępu."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    phone = PhoneAccess(tmp_path / "telefon.json", None, port)
    app = create_app(tmp_path, background_jobs=False, phone=phone, in_background=True)
    address = [None]
    listener = HomeListener(app, phone, lambda: address[0])

    def status(host):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(50):
            try:
                return opener.open(f"http://{host}:{port}/app.css", timeout=1).status
            except urllib.error.HTTPError as error:
                return error.code
            except OSError:
                time.sleep(0.05)
        return None

    listener.check()
    assert phone.address is None and phone.describe()["qr"] is None
    address[0] = "127.0.0.2"
    listener.check()
    assert status("127.0.0.2") == 200
    first = listener._server
    listener.check()
    assert listener._server is first  # bez zmian w sieci nic nie restartuje
    address[0] = "127.0.0.3"
    listener.check()
    assert status("127.0.0.3") == 200
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.2", port), timeout=0.5)
    phone.enabled = False
    listener.check()
    assert phone.address is None
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.3", port), timeout=0.5)
    listener.stop()
