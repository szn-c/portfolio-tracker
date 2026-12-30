import json

import pytest
from fastapi.testclient import TestClient

from portfel import phone as phone_module
from portfel.app import create_app
from portfel.phone import CODE_LENGTH, PhoneAccess, is_home_address

ADDRESS = "192.168.1.20"
PROTECTED = ["/api/state", "/api/portfolio", "/api/limits", "/api/ops", "/api/month?key=2026-01", "/api/instruments", "/api/backup", "/api/phone"]


@pytest.fixture
def access(tmp_path):
    return PhoneAccess(tmp_path / "telefon.json", ADDRESS, 8420)


@pytest.fixture
def app(tmp_path, access):
    return create_app(tmp_path, background_jobs=False, phone=access)


def device(app, ip="192.168.1.50"):
    return TestClient(app, base_url=f"http://{ADDRESS}:8420", client=(ip, 5000))


def computer(app):
    return TestClient(app, base_url="http://127.0.0.1:8420", client=("127.0.0.1", 5000))


@pytest.mark.parametrize("path", PROTECTED)
def test_phone_without_code_sees_nothing(app, path):
    assert device(app).get(path).status_code == 401


def test_every_api_route_needs_the_code(app):
    client = device(app)
    routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/") and r.path != "/api/login"]
    assert len(routes) > 15
    for route in routes:
        path = route.path.replace("{account_id}", "1").replace("{op_id}", "1").replace("{symbol}", "X")
        for method in route.methods:
            assert client.request(method, path).status_code == 401, (method, path)


def test_forged_headers_do_not_help(app):
    headers = {"X-Forwarded-For": "127.0.0.1", "Forwarded": "for=127.0.0.1", "X-Real-IP": "127.0.0.1"}
    assert device(app).get("/api/state", headers=headers).status_code == 401
    assert device(app).get("/api/state", headers={"Host": "127.0.0.1"}).status_code == 401
    assert device(app).get("/api/state", headers={"Host": "zla.example"}).status_code in (400, 401)
    assert device(app).get("/api/state", headers={"Cookie": "portfel_telefon=zmyslony"}).status_code == 401


def test_login_and_limits_of_remote_access(app, access):
    client = device(app)
    assert client.get("/").status_code == 200  # sama strona nie zawiera danych
    response = client.post("/api/login", json={"code": f" {access.shown_code.lower()} "})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    state = client.get("/api/state").json()
    assert state["remote"] and state["watch_dir"] == state["program"]["data"] == state["settings"]["watch_dir"] == ""
    assert client.get("/api/portfolio").status_code == 200
    assert client.get("/api/backup").status_code == 403
    assert client.get("/api/phone").status_code == 403
    assert client.post("/api/phone/reset").status_code == 403
    assert client.put("/api/settings", json={"watch_dir": "/"}).status_code == 403
    assert client.post("/api/login", json={"code": access.code}, headers={"origin": "http://zla.example"}).status_code == 403


def test_computer_needs_no_code_and_can_revoke(app, access):
    pc, remote = computer(app), device(app)
    assert pc.get("/api/state").json()["remote"] is False
    remote.post("/api/login", json={"code": access.code})
    old = access.code
    info = pc.post("/api/phone/reset").json()
    assert info["code"].replace("-", "") != old and info["qr"]["path"].startswith("M")
    assert remote.get("/api/state").status_code == 401


def test_guessing_is_slowed_down(app, access, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(phone_module.time, "monotonic", lambda: now[0])
    client = device(app)
    codes = [client.post("/api/login", json={"code": "ZLYKOD22"}).status_code for _ in range(5)]
    assert codes == [401, 401, 401, 401, 429]
    assert client.post("/api/login", json={"code": access.code}).status_code == 429
    assert device(app, "192.168.1.51").post("/api/login", json={"code": access.code}).status_code == 200
    now[0] += 61
    assert client.post("/api/login", json={"code": access.code}).status_code == 200


def test_code_survives_restart(tmp_path, access):
    again = PhoneAccess(tmp_path / "telefon.json", ADDRESS, 8420)
    assert again.code == access.code and again.valid(access.token())
    assert len(access.code) == CODE_LENGTH
    (tmp_path / "telefon.json").write_text(json.dumps({"code": 1}))
    assert PhoneAccess(tmp_path / "telefon.json", ADDRESS, 8420).code != access.code


def test_phone_mode_is_off_by_default(tmp_path):
    client = TestClient(create_app(tmp_path, background_jobs=False))
    assert client.get("/api/phone").json()["on"] is False
    assert client.post("/api/login", json={"code": "x"}).status_code == 404


@pytest.mark.parametrize("address, expected", [
    ("192.168.0.5", True), ("10.1.2.3", True), ("172.20.1.1", True), ("172.32.0.1", False),
    ("8.8.8.8", False), ("127.0.0.1", False), ("169.254.1.1", False), ("100.64.0.1", False), ("x", False),
])
def test_only_home_networks(address, expected):
    assert is_home_address(address) is expected
