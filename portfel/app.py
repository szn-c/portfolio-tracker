"""Lokalny serwer: API i pliki interfejsu.

Domyślnie dostępny wyłącznie na tym komputerze. W trybie na telefon wpuszcza też urządzenia
z sieci domowej, ale dopiero po podaniu kodu.
"""

from __future__ import annotations

import json
import mimetypes
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import __version__, background, limits, portfolio, taxes
from .db import DEFAULT_SETTINGS, Database, get_settings, set_setting
from .importer import AccountNeeded, FolderWatcher, import_file, unpack
from .phone import COOKIE, COOKIE_AGE, PhoneAccess
from .quotes import BENCHMARKS, QuoteUpdater, yahoo_symbol
from .xtb import KINDS, TRADE, XtbFormatError, parse_number

STATIC = Path(__file__).parent / "static"
# Rejestr Windows potrafi opisać .js jako zwykły tekst, a przeglądarka odrzuca wtedy skrypty.
for extension, mime in ((".js", "text/javascript"), (".css", "text/css"), (".svg", "image/svg+xml"),
                        (".webmanifest", "application/manifest+json")):
    mimetypes.add_type(mime, extension)
MAX_UPLOAD = 30 * 1024 * 1024
OUTGOING = {"buy", "withdrawal", "tax", "interest_tax", "fee"}
INCOMING = {"sell", "deposit", "transfer_in", "dividend", "interest"}
LOCAL = {"127.0.0.1", "::1"}
Kind = Literal[tuple(KINDS)]  # type: ignore[valid-type]


class AccountBody(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    type: Literal["ike", "ikze", "oki", "zwykly"]
    number: str | None = Field(default=None, max_length=20)
    currency: str = Field(default="PLN", pattern="^[A-Z]{3}$")


class OpBody(BaseModel):
    account_id: int
    day: date
    kind: Kind
    symbol: str | None = Field(default=None, max_length=30)
    qty: float | None = None
    amount: float = 0
    comment: str = Field(default="", max_length=300)

    @field_validator("symbol")
    @classmethod
    def clean_symbol(cls, value: str | None) -> str | None:
        return value.strip().upper() or None if value else None


class KindBody(BaseModel):
    kind: Kind
    whole_type: bool = False


class BackgroundBody(BaseModel):
    autostart: bool | None = None
    phone: bool | None = None


class LoginBody(BaseModel):
    code: str = Field(max_length=40)


class ExemptBody(BaseModel):
    exempt: bool


class PriceBody(BaseModel):
    day: date
    close: float = Field(gt=0)


class InstrumentBody(BaseModel):
    quote_symbol: str | None = Field(default=None, max_length=30)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")


def create_app(data_dir: Path, *, demo: bool = False, background_jobs: bool = True, phone: PhoneAccess | None = None,
               in_background: bool = False, start_args: list[str] | None = None) -> FastAPI:
    db = Database(data_dir / "portfel.db")
    inbox = data_dir / "import"
    inbox.mkdir(parents=True, exist_ok=True)
    updater = QuoteUpdater(db)
    refresh = (lambda: None) if demo else updater.request
    watcher = FolderWatcher(db, inbox, on_import=refresh)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if background_jobs and not demo:
            updater.start()
            watcher.start()
        yield
        watcher.stop.set()

    app = FastAPI(title="Portfel", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.db, app.state.updater, app.state.watcher = db, updater, watcher

    # Strony otwarte w tej samej przeglądarce nie mogą czytać ani zmieniać danych portfela.
    def known_host(request: Request) -> bool:
        host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
        # Adres dla telefonu może się zmienić w trakcie działania.
        return host in ("127.0.0.1", "localhost", "testserver") or bool(phone and phone.address and host == phone.address)

    app.state.quit = lambda: None
    app.state.listener = None

    def is_remote(request: Request) -> bool:
        """Czy pyta inne urządzenie. Liczy się adres połączenia, nie nagłówki, które można podrobić."""
        return phone is not None and (request.client is None or request.client.host not in LOCAL)

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        if not known_host(request):
            return JSONResponse({"detail": "Nieznany adres."}, 400)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and origin:
            if urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Żądanie z innej strony odrzucone."}, 403)
        path = request.url.path
        if is_remote(request) and path.startswith("/api/") and path != "/api/login":
            if not phone.valid(request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "Podaj kod dostępu."}, 401)
            # Rzeczy, które dotyczą samego komputera albo całej bazy naraz, zostają na komputerze.
            if path in ("/api/backup", "/api/phone", "/api/phone/reset", "/api/background", "/api/quit"):
                return JSONResponse({"detail": "To można zrobić tylko na komputerze."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.post("/api/login")
    def login(body: LoginBody, request: Request) -> JSONResponse:
        if phone is None:
            raise HTTPException(404, "Tryb na telefon jest wyłączony.")
        client = request.client.host if request.client else ""
        token = phone.login(client, body.code)
        if token is None:
            wait = phone.wait_seconds(client)
            raise HTTPException(*((429, f"Za dużo prób. Spróbuj za {wait} s.") if wait else (401, "Ten kod jest nieprawidłowy.")))
        response = JSONResponse({"ok": True})
        response.set_cookie(COOKIE, token, max_age=COOKIE_AGE, httponly=True, samesite="strict", path="/")
        return response

    @app.get("/api/phone")
    def phone_info() -> dict:
        on = phone is not None and phone.enabled
        return {"on": on, "background": in_background, **(phone.describe() if on else {})}

    @app.post("/api/phone/reset")
    def phone_reset() -> dict:
        if phone is None:
            raise HTTPException(404, "Tryb na telefon jest wyłączony.")
        phone.reset()
        return {"on": True, **phone.describe()}

    def background_state() -> dict:
        return {
            "running": in_background,
            "supported": background.SUPPORTED,
            "autostart": background.autostart_command() is not None,
            "phone": phone is not None and phone.enabled,
        }

    @app.get("/api/background")
    def get_background() -> dict:
        return background_state()

    @app.put("/api/background")
    def put_background(body: BackgroundBody) -> dict:
        if body.autostart is not None:
            if not background.SUPPORTED:
                raise HTTPException(409, "Autostart działa tylko na Windows.")
            try:
                background.set_autostart(body.autostart, start_args or [])
            except (OSError, ValueError) as error:
                raise HTTPException(409, f"Nie udało się zmienić autostartu. {error}") from error
        if body.phone is not None and phone is not None and in_background:
            with db.connect() as conn:
                set_setting(conn, "phone_in_background", "1" if body.phone else "0")
            phone.enabled = body.phone
            if app.state.listener:
                app.state.listener.check()
        return background_state()

    @app.post("/api/quit")
    def quit_program() -> dict:
        if not in_background:
            raise HTTPException(409, "Program działa w oknie. Zamknij to okno, żeby go wyłączyć.")
        app.state.quit()
        return {"ok": True}

    @app.get("/api/state")
    def state(request: Request) -> dict:
        remote = is_remote(request)
        with db.connect() as conn:
            accounts = [
                dict(r)
                for r in conn.execute(
                    """SELECT a.*, COUNT(o.id) AS ops, MIN(o.ts) AS first, MAX(o.ts) AS last
                       FROM accounts a LEFT JOIN ops o ON o.account_id = a.id GROUP BY a.id ORDER BY a.id"""
                )
            ]
            imports = [
                {**dict(r), "report": json.loads(r["report"])}
                for r in conn.execute("SELECT * FROM imports ORDER BY imported_at DESC, id DESC LIMIT 30")
            ]
            settings = get_settings(conn)
            version = conn.execute(
                "SELECT (SELECT COUNT(*) FROM ops), (SELECT MAX(imported_at) FROM imports)"
            ).fetchone()
        return {
            "demo": demo,
            "remote": remote,
            "program": {
                "version": __version__,
                "data": "" if remote else str(data_dir.resolve()),
                "phone": phone is not None and phone.enabled,
                "background": in_background,
            },
            "accounts": accounts,
            "imports": imports,
            "settings": {**settings, "watch_dir": ""} if remote else settings,
            "kinds": KINDS,
            "benchmarks": BENCHMARKS,
            "watch_dir": "" if remote else str(watcher.directory().resolve()),
            "quotes": updater.status,
            "version": f"{version[0]}|{version[1]}|{updater.status['finished_at']}",
        }

    @app.get("/api/portfolio")
    def get_portfolio(scope: str = "all", range: str = "MAX") -> dict:
        with db.connect() as conn:
            return portfolio.build(conn, scope, range, date.today())

    @app.get("/api/limits")
    def get_limits() -> dict:
        with db.connect() as conn:
            today = date.today()
            return {
                **limits.usage(conn, get_settings(conn), today),
                "exits": taxes.exits(conn, today),
                "oki": taxes.oki(conn, today),
            }

    @app.get("/api/month")
    def get_month(key: str, scope: str = "all") -> list[dict]:
        with db.connect() as conn:
            return portfolio.month(conn, scope, key, date.today())

    @app.post("/api/import")
    def post_import(file: UploadFile, account_id: int | None = Form(default=None)) -> dict:
        content = file.file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise HTTPException(413, "Plik jest większy niż 30 MB.")
        reports, failures = [], []
        try:
            files = unpack(file.filename or "plik.xlsx", content)
            for name, data in files:
                try:
                    with db.connect() as conn:
                        reports.append(import_file(conn, name, data, account_id))
                except (AccountNeeded, XtbFormatError) as error:
                    if len(files) == 1:
                        raise
                    failures.append(f"{name}: {error}")
        except AccountNeeded as error:
            raise HTTPException(409, str(error)) from error
        except XtbFormatError as error:
            raise HTTPException(422, str(error)) from error
        refresh()
        return {"reports": reports, "failures": failures}

    # Rachunki

    @app.post("/api/accounts")
    def add_account(body: AccountBody) -> dict:
        with db.connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT INTO accounts (number, name, type, currency) VALUES (?, ?, ?, ?)",
                    (body.number or None, body.name, body.type, body.currency),
                )
            except sqlite3.IntegrityError as error:
                raise HTTPException(409, "Rachunek o tym numerze już istnieje.") from error
        return {"id": cursor.lastrowid}

    @app.put("/api/accounts/{account_id}")
    def edit_account(account_id: int, body: AccountBody) -> dict:
        with db.connect() as conn:
            found = conn.execute(
                "UPDATE accounts SET name = ?, type = ? WHERE id = ?", (body.name, body.type, account_id)
            ).rowcount
        if not found:
            raise HTTPException(404, "Nie ma takiego rachunku.")
        return {"ok": True}

    @app.delete("/api/accounts/{account_id}")
    def delete_account(account_id: int) -> dict:
        with db.connect() as conn:
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        return {"ok": True}

    # Operacje

    @app.get("/api/ops")
    def list_ops(scope: str = "all", kind: str = "", q: str = "", limit: int = 200, offset: int = 0) -> dict:
        where, args = ["1 = 1"], []
        if scope != "all":
            where.append("o.account_id = ?")
            args.append(scope)
        if kind:
            where.append("o.kind = ?")
            args.append(kind)
        if q:
            where.append("(o.symbol LIKE ? OR i.name LIKE ? OR o.comment LIKE ? OR o.raw_type LIKE ?)")
            args += [f"%{q}%"] * 4
        base = f"""FROM ops o JOIN accounts a ON a.id = o.account_id
                   LEFT JOIN instruments i ON i.symbol = o.symbol WHERE {' AND '.join(where)}"""
        with db.connect() as conn:
            total = conn.execute(f"SELECT COUNT(*) {base}", args).fetchone()[0]
            rows = conn.execute(
                f"""SELECT o.*, a.name AS account, a.currency AS currency, i.name AS name {base}
                    ORDER BY o.ts DESC, o.id DESC LIMIT ? OFFSET ?""",
                [*args, min(limit, 1000), offset],
            )
            return {"total": total, "rows": [dict(r) for r in rows]}

    @app.post("/api/ops")
    def add_op(body: OpBody) -> dict:
        if body.kind in ("buy", "sell", "shares") and not (body.symbol and body.qty):
            raise HTTPException(422, "Podaj symbol i liczbę sztuk.")
        if body.kind in ("buy", "sell") and (body.qty or 0) < 0:
            raise HTTPException(422, "Liczba sztuk musi być dodatnia.")
        amount = body.amount
        if body.kind in OUTGOING:
            amount = -abs(amount)
        elif body.kind in INCOMING:
            amount = abs(amount)
        price = None
        with db.connect() as conn:
            if not conn.execute("SELECT 1 FROM accounts WHERE id = ?", (body.account_id,)).fetchone():
                raise HTTPException(404, "Nie ma takiego rachunku.")
            cursor = conn.execute(
                """INSERT INTO ops (account_id, source, ts, raw_type, kind, symbol, qty, price, amount, comment)
                   VALUES (?, 'reczna', ?, 'Dodana ręcznie', ?, ?, ?, ?, ?, ?)""",
                (body.account_id, f"{body.day} 12:00:00", body.kind, body.symbol, body.qty, price, amount,
                 body.comment),
            )
            if body.symbol:
                conn.execute("INSERT OR IGNORE INTO instruments (symbol) VALUES (?)", (body.symbol,))
        refresh()
        return {"id": cursor.lastrowid}

    @app.put("/api/ops/{op_id}/kind")
    def change_kind(op_id: int, body: KindBody) -> dict:
        with db.connect() as conn:
            op = conn.execute("SELECT * FROM ops WHERE id = ?", (op_id,)).fetchone()
            if op is None:
                raise HTTPException(404, "Nie ma takiej operacji.")
            targets = [op]
            if body.whole_type and op["source"] == "xtb":
                targets = conn.execute("SELECT * FROM ops WHERE raw_type = ?", (op["raw_type"],)).fetchall()
                conn.execute(
                    "INSERT OR REPLACE INTO type_rules (raw_type, kind) VALUES (?, ?)", (op["raw_type"], body.kind)
                )
            for row in targets:
                qty, price = row["qty"], row["price"]
                trade = TRADE.search(row["comment"])
                if body.kind in ("buy", "sell") and not qty and trade:
                    qty, price = parse_number(trade.group(3)), parse_number(trade.group(4))
                conn.execute(
                    "UPDATE ops SET kind = ?, qty = ?, price = ? WHERE id = ?", (body.kind, qty, price, row["id"])
                )
        return {"changed": len(targets)}

    @app.delete("/api/ops/{op_id}")
    def delete_op(op_id: int) -> dict:
        with db.connect() as conn:
            if not conn.execute("DELETE FROM ops WHERE id = ? AND source = 'reczna'", (op_id,)).rowcount:
                raise HTTPException(409, "Usunąć można tylko operacje dodane ręcznie.")
        return {"ok": True}

    # Kursy i ustawienia

    @app.post("/api/quotes/refresh")
    def refresh_quotes() -> dict:
        if demo:
            raise HTTPException(409, "W wersji demonstracyjnej kursy są zmyślone i się nie odświeżają.")
        updater.request()
        return updater.status

    @app.get("/api/instruments")
    def list_instruments() -> list[dict]:
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT i.*, MAX(p.date) AS last_day FROM instruments i
                   LEFT JOIN prices p ON p.symbol = i.symbol
                   WHERE i.symbol IN (SELECT symbol FROM ops) GROUP BY i.symbol ORDER BY i.symbol"""
            )
            return [{**dict(r), "default_quote": yahoo_symbol(r["symbol"])} for r in rows]

    @app.put("/api/instruments/{symbol}")
    def edit_instrument(symbol: str, body: InstrumentBody) -> dict:
        with db.connect() as conn:
            current = conn.execute("SELECT * FROM instruments WHERE symbol = ?", (symbol,)).fetchone()
            if current is None:
                raise HTTPException(404, "Nie ma takiego instrumentu.")
            quote = (body.quote_symbol or "").strip().upper() or None
            if quote != current["quote_symbol"]:
                conn.execute("DELETE FROM prices WHERE symbol = ? AND source = 'rynek'", (symbol,))
                conn.execute("DELETE FROM splits WHERE symbol = ?", (symbol,))
            conn.execute(
                "UPDATE instruments SET quote_symbol = ?, currency = COALESCE(?, currency), error = NULL "
                "WHERE symbol = ?",
                (quote, body.currency, symbol),
            )
        refresh()
        return {"ok": True}

    @app.put("/api/instruments/{symbol}/oki")
    def set_exempt(symbol: str, body: ExemptBody) -> dict:
        with db.connect() as conn:
            conn.execute("UPDATE instruments SET oki_exempt = ? WHERE symbol = ?", (int(body.exempt), symbol))
        return {"ok": True}

    @app.post("/api/instruments/{symbol}/price")
    def manual_price(symbol: str, body: PriceBody) -> dict:
        with db.connect() as conn:
            if not conn.execute("SELECT 1 FROM instruments WHERE symbol = ?", (symbol,)).fetchone():
                raise HTTPException(404, "Nie ma takiego instrumentu.")
            conn.execute(
                "INSERT OR REPLACE INTO prices (symbol, date, close, source) VALUES (?, ?, ?, 'reczna')",
                (symbol, body.day.isoformat(), body.close),
            )
        return {"ok": True}

    @app.put("/api/settings")
    def put_settings(body: dict[str, str], request: Request) -> dict:
        if "watch_dir" in body and is_remote(request):
            raise HTTPException(403, "Folder można zmienić tylko na komputerze.")
        unknown = body.keys() - DEFAULT_SETTINGS.keys()
        if unknown:
            raise HTTPException(422, f"Nieznane ustawienie: {', '.join(sorted(unknown))}")
        for key in ("risk_free", "ikze_tax_rate"):
            if key in body:
                number = parse_number(body[key])
                if number is None or not 0 <= number <= 100:
                    raise HTTPException(422, "Podaj procent od 0 do 100.")
                body[key] = str(number)
        if body.get("scale_income", "").strip():
            number = parse_number(body["scale_income"])
            if number is None or number < 0:
                raise HTTPException(422, "Dochód wpisz jako kwotę, np. 85000.")
            body["scale_income"] = str(number)
        if body.get("watch_dir") and not Path(body["watch_dir"]).expanduser().is_dir():
            raise HTTPException(422, "Nie ma takiego folderu na tym komputerze.")
        if "benchmark" in body:
            body["benchmark"] = body["benchmark"].strip().upper() or DEFAULT_SETTINGS["benchmark"]
        with db.connect() as conn:
            for key, value in body.items():
                set_setting(conn, key, value.strip())
        if "benchmark" in body:
            refresh()
        return {"ok": True}

    @app.get("/api/backup")
    def backup() -> FileResponse:
        target = data_dir / "kopia.db"
        target.unlink(missing_ok=True)
        with db.connect() as conn:
            conn.execute("VACUUM INTO ?", (str(target),))
        return FileResponse(target, filename=f"portfel-{datetime.now():%Y-%m-%d}.db")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/", StaticFiles(directory=STATIC), name="static")
    return app
