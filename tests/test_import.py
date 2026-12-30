import io
import json
import zipfile
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from portfel import quotes
from portfel.app import create_app
from portfel.xtb import XtbFormatError, classify, parse_file, parse_number, parse_time


def workbook(*sheets):
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


CASH = [
    [None, 101, "IKE deposit", "02.01.2025 09:00:00", "Wpłata", None, 5000],
    [None, 102, "Stocks/ETF purchase", "02.01.2025 09:05:00", "OPEN BUY 10 @ 120.50", "CDR.PL", -1205],
    [None, 103, "Stocks/ETF purchase", "03.01.2025 10:00:00", "OPEN BUY 0.5/1.5 @ 400.00", "MSFT.US", -820.5],
    [None, 104, "Stocks/ETF sale", "10.02.2025 10:00:00", "CLOSE BUY 4/10 @ 150.00", "CDR.PL", 600],
    [None, 105, "DIVIDENT", "11.02.2025 10:00:00", "MSFT.US USD 0.83/ SHR", "MSFT.US", 1.6],
    [None, 106, "Withholding tax", "11.02.2025 10:00:00", "MSFT.US USD WHT 15%", "MSFT.US", -0.24],
    [None, 107, "Free-funds Interest", "12.02.2025 10:00:00", "", None, 2.5],
    [None, 108, "Free-funds Interest Tax", "12.02.2025 10:00:00", "", None, -0.48],
]
LEGACY = workbook(
    ("CLOSED POSITION HISTORY", [
        [None, "Position", "Symbol", "Type", "Volume", "Open time", "Open price", "Close time", "Close price", "Gross P/L"],
        [None, 1, "CDR.PL", "BUY", 4, "02.01.2025 09:05:00", 120.5, "10.02.2025 10:00:00", 150, 118],
    ]),
    ("OPEN POSITION 11022025", [
        [None, "Position", "Symbol", "Type", "Volume", "Open time", "Open price", "Market price"],
        [None, 1, "CDR.PL", "BUY", 6, "02.01.2025 09:05:00", 120.5, 150],
        [None, 2, "MSFT.US", "BUY", 0.5, "03.01.2025 10:00:00", 400, 410],
    ]),
    ("CASH OPERATION HISTORY", [
        [None, "Name and surname", None, "Account", "Currency"],
        [None, "Jan Kowalski", None, 51234567, "PLN"],
        [],
        [None, "ID", "Type", "Time", "Comment", "Symbol", "Amount"],
        *CASH,
        [None, None, "Total", None, None, None, 3577.88],
    ]),
)
MODERN = workbook(
    ("Cash Operations", [
        ["Type", "Ticker", "Instrument", "Time", "Amount", "ID", "Comment", "Product"],
        *[[r[2], r[5], "CD Projekt" if r[5] == "CDR.PL" else None, r[3], r[6], r[1], r[4], "IKE"] for r in CASH],
    ]),
)


def report_2026(number, currency_title, product, cash, positions):
    """Układ eksportu z końca 2026 r. Liczby i numery są zmyślone."""
    head = lambda title: [["Account number", number], [title, ""], ["Date from (UTC)", datetime(2006, 1, 1)],
                          ["Date to (UTC)", datetime(2026, 12, 24, 12, 0)]]
    return workbook(
        ("Closed Positions", [*head("Closed Positions"),
            ["Instrument", "Ticker", "Category", "Type", "Volume", "Open Price", "Open Time (UTC)", "Close Price", "Close Time (UTC)", "Position ID", "Comment"],
            ["CD Projekt", "CDR.PL", "STOCK", "BUY", 1, 5.5, datetime(2026, 11, 2), 6, datetime(2026, 11, 9), 902.0, ""],
            ["Nowa", "NEW.PL", "STOCK", "BUY", 1, 0.001, datetime(2026, 11, 5), 20, datetime(2026, 11, 6), 903.0, "CDR.PL spinoff"]] if product == "IKE" else [["x"]]),
        ("Cash Operations", [*head("Cash Operations"),
            ["Type", "Instrument", "Ticker", "Category", "Time", "Amount", "ID", "Comment", "Product", "Position ID"],
            *[[*row[:8], product, row[8] if len(row) > 8 else ""] for row in cash],
            ["Total", None, None, None, None, 0]]),
        ("Open Positions", [["Account number", "50000001"], ["Open Positions", ""],
            ["Data as of report generated", datetime(2026, 12, 24, 12, 0)], ["Product", "Metric", "Amount", "Currency"],
            [product, "Open position value", 100, ""], [],
            ["Product", "Instrument/Position", "Ticker", "Category", "Type", "Volume", "Value", "Current price", "Open price", "Open time (UTC)"],
            *[[product, *row] for row in positions]]),
    )


ZIP_2026 = io.BytesIO()
with zipfile.ZipFile(ZIP_2026, "w") as archive:
    day = datetime(2026, 11, 2, 10, 0)
    archive.writestr("50000001/PLN_50000001_2006-01-01_2026-12-24.xlsx", report_2026("50000001", "PLN", "My Trades", [
        ("Deposit", "", "", "", day, 300.0, "1", "BLIK deposit"),
        ("IKE deposit", "", "", "", day, -300.0, "2", "Transfer out operation on account with id 50000001"),
    ], []))
    archive.writestr("50000001/IKE_50000002_2006-01-01_2026-12-24.xlsx", report_2026("50000002", "", "IKE", [
        ("IKE deposit", "", "", "", day, 300.0, "3", "Transfer in operation on account with id 50000002"),
        ("Stock purchase", "CD Projekt", "CDR.PL", "STOCK", day, -50.0, "4", "OPEN BUY CDR.PL 10 @ 5.00", "901"),
        ("Stock purchase", "CD Projekt", "CDR.PL", "STOCK", day, -5.5, "5", "OPEN BUY 1/1.5 @ 5.50", "902"),
        ("Stocks/ETF sale", "CD Projekt", "CDR.PL", "STOCK", datetime(2026, 11, 9, 9, 0), 6.0, "6", "CLOSE BUY CDR.PL 1/3 @ 6.00", "902"),
        ("Stocks/ETF sale", "Nowa", "NEW.PL", "STOCK", datetime(2026, 11, 6, 9, 0), 20.0, "9", "CLOSE BUY 1 @ 20.00", "903"),
        ("Dividend from foreign company on PL market", "CD Projekt", "CDR.PL", "STOCK", datetime(2026, 11, 10), 2.0, "7", "CDR.PL USD 0.35/ SHR"),
        ("Tax from dividend from foreign company on PL market", "CD Projekt", "CDR.PL", "STOCK", datetime(2026, 11, 10), -0.3, "8", "CDR.PL PLN TFCPLM 15%"),
    ], [
        ("CD Projekt", "CDR.PL", "STOCK", "", 10, 70.0, "", 5.0, ""),
        ("901", "CDR.PL", "", "BUY", 6, 42.0, 7, 5.0, day),
        ("901b", "CDR.PL", "", "BUY", 4, 28.0, 7, 5.0, day),
    ]))


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, background_jobs=False)) as test_client:
        yield test_client


def send(client, name, content, **data):
    response = client.post("/api/import", files={"file": (name, content)}, data=data)
    if response.is_success and not name.endswith(".zip"):
        response._content = json.dumps(response.json()["reports"][0]).encode()
    return response


def test_legacy_layout():
    parsed = parse_file("raport.xlsx", LEGACY)
    assert (parsed.account_number, parsed.currency, parsed.account_type) == ("51234567", "PLN", "ike")
    assert [op.kind for op in parsed.ops] == [
        "deposit", "buy", "buy", "sell", "dividend", "tax", "interest", "interest_tax",
    ]
    assert (parsed.ops[1].qty, parsed.ops[1].price, parsed.ops[1].amount) == (10, 120.5, -1205)
    assert parsed.ops[2].qty == 0.5 and parsed.ops[3].qty == 4
    assert parsed.ops[0].ts == "2025-01-02 09:00:00"
    assert parsed.open_volumes == {"CDR.PL": 6, "MSFT.US": 0.5}
    assert parsed.warnings == []
    assert "Kowalski" not in repr(parsed)


def test_modern_layout_uses_file_name():
    parsed = parse_file("PLN_51234567_2025-01-01_2025-12-31.xlsx", MODERN)
    assert (parsed.account_number, parsed.currency) == ("51234567", "PLN")
    assert parsed.names == {"CDR.PL": "CD Projekt"}
    assert [op.ext_key for op in parsed.ops] == [op.ext_key for op in parse_file("x", LEGACY).ops]


@pytest.mark.parametrize("name, expected", [
    ("EUR_12345_2026-01-01_2026-12-31.xlsx", ("12345", "EUR")),
    ("PLN_51234567_2025-01-01_2025-12-31 (1).xlsx", ("51234567", "PLN")),
    ("account_1234567_pl_xlsx_2005-12-31_2025-01-01.xlsx", ("1234567", None)),
    ("IKE_54000000_2006-01-01_2026-12-24.xlsx", ("54000000", None)),
    ("raport 20250101.xlsx", (None, None)),
])
def test_account_from_file_name(name, expected):
    parsed = parse_file(name, MODERN)
    assert (parsed.account_number, parsed.currency) == expected


def test_oki_account_is_recognised(client):
    report = send(client, "OKI_50000009_2027-01-01_2027-12-31.xlsx", MODERN).json()
    assert report["account"] == "OKI"
    assert client.get("/api/state").json()["accounts"][0]["type"] == "oki"
    assert client.get("/api/limits").json()["oki"]["has_account"]


def test_unknown_rows_are_reported_not_lost():
    content = workbook(("Arkusz", [
        ["ID", "Type", "Time", "Comment", "Symbol", "Amount"],
        [1, "Nowość XTB", "2025-01-02 10:00:00", "", None, 12],
        [2, "deposit", "wczoraj", "", None, 100],
        [3, "Stocks/ETF purchase", "2025-01-02 10:00:00", "bez ilości", "CDR.PL", -50],
    ]))
    parsed = parse_file("x.xlsx", content)
    assert [op.kind for op in parsed.ops] == ["other", "buy"]
    assert len(parsed.warnings) == 3
    assert any("Wiersz 3" in w for w in parsed.warnings)


def test_wrong_file():
    with pytest.raises(XtbFormatError, match="operacji gotówkowych"):
        parse_file("x.xlsx", workbook(("Budżet", [["a", "b"], [1, 2]])))
    with pytest.raises(XtbFormatError, match="otworzyć"):
        parse_file("x.xlsx", b"to nie jest Excel")


def test_csv():
    text = "ID;Type;Time;Comment;Symbol;Amount\n1;Dividend;02/01/2025 10:00:00;;PZU.PL;1 234,56\n"
    parsed = parse_file("x.csv", text.encode())
    assert parsed.ops[0].amount == 1234.56 and parsed.ops[0].ts == "2025-01-02 10:00:00"


@pytest.mark.parametrize("text, value", [
    ("1 234,56", 1234.56), ("1,234.56", 1234.56), ("1.234,56", 1234.56), ("-0.5", -0.5), (3, 3.0), ("", None), ("x", None),
])
def test_parse_number(text, value):
    assert parse_number(text) == value


def test_parse_time_accepts_excel_serial_and_suffixes():
    assert parse_time(45659.375) == "2025-01-02 09:00:00"
    assert parse_time("2025-01-02 09:00:00.123 UTC") == "2025-01-02 09:00:00"


@pytest.mark.parametrize("name, kind", [
    ("IKZE deposit", "deposit"), ("Withdrawal", "withdrawal"), ("Withholding Tax", "tax"), ("Subaccount Transfer", "transfer"),
    ("Stock purchase", "buy"), ("Stock sale", "sell"), ("SEC fee", "fee"), ("close trade", "result"), ("swap", "fee"),
    ("Podatek od dywidendy", "tax"), ("Dywidenda", "dividend"), ("Odsetki od wolnych środków", "interest"),
])
def test_classify(name, kind):
    assert classify(name) == kind


def test_import_twice_adds_nothing(client):
    first = send(client, "a.xlsx", LEGACY).json()
    assert (first["added"], first["skipped"], first["warnings"]) == (8, 0, [])
    second = send(client, "PLN_51234567.xlsx", MODERN).json()
    assert (second["added"], second["skipped"]) == (0, 8)
    account = client.get("/api/state").json()["accounts"]
    assert [(a["type"], a["ops"]) for a in account] == [("ike", 8)]


def test_zip_with_all_accounts(client):
    result = send(client, "50000001_2006-01-01_2026-12-24.zip", ZIP_2026.getvalue()).json()
    assert result["failures"] == [] and [r["warnings"] for r in result["reports"]] == [[], []]
    accounts = client.get("/api/state").json()["accounts"]
    assert [(a["number"], a["type"], a["currency"]) for a in accounts] == [
        ("50000001", "zwykly", "PLN"), ("50000002", "ike", "PLN"),
    ]
    data = client.get("/api/portfolio").json()
    position = data["positions"][0]
    assert (position["symbol"], position["name"], position["asset_class"], position["qty"]) == ("CDR.PL", "CD Projekt", "Akcje", 10)
    assert position["price"] == 7  # kurs z raportu, dopóki nie ma notowań z Yahoo
    # Przelew na IKE nie jest drugą wpłatą.
    assert data["summary"]["net_deposits"] == 300
    assert data["summary"]["value"] == pytest.approx(300 - 55.5 + 6 + 20 + 1.7 + 10 * 7)
    # Sprzedana jest droższa, wskazana pozycja 902, a nie najstarsza 901.
    assert position["cost"] == 50
    # Akcja z wydzielenia nie kosztowała nic, więc cała sprzedaż jest zyskiem.
    assert data["summary"]["realised"] == pytest.approx(0.5 + 20) and data["oversold"] == []
    assert client.get("/api/limits").json()["kinds"]["ike"]["years"][0]["paid"] == 300
    again = send(client, "x.zip", ZIP_2026.getvalue()).json()["reports"]
    assert [r["added"] for r in again] == [0, 0]


def test_bad_zip(client):
    assert send(client, "x.zip", b"nie zip").status_code == 422
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    assert "nie ma plików" in send(client, "x.zip", empty.getvalue()).json()["detail"]


def test_missing_history_is_flagged(client):
    rows = [["ID", "Type", "Time", "Comment", "Symbol", "Amount"], [1, "deposit", "2025-01-02", "", None, 10]]
    positions = [["Symbol", "Type", "Volume", "Open price"], ["CDR.PL", "BUY", 3, 100]]
    report = send(client, "PLN_51234567.xlsx", workbook(("Cash", rows), ("Open", positions))).json()
    assert any("XTB pokazuje 3 szt." in w for w in report["warnings"])


def test_file_without_account_number_needs_choice(client):
    assert send(client, "raport.xlsx", MODERN).status_code == 409
    account = client.post("/api/accounts", json={"name": "Moje IKE", "type": "ike"}).json()["id"]
    assert send(client, "raport.xlsx", MODERN, account_id=account).json()["added"] == 8


def test_portfolio_and_limits(client):
    send(client, "a.xlsx", LEGACY)
    data = client.get("/api/portfolio").json()
    cash = sum(r[6] for r in CASH)
    assert data["summary"]["cash"] == pytest.approx(cash)
    # Bez notowań wycena opiera się na ostatniej transakcji.
    assert data["summary"]["value"] == pytest.approx(cash + 6 * 150 + 0.5 * 1641)
    assert {p["symbol"]: p["quoted"] for p in data["positions"]} == {"CDR.PL": False, "MSFT.US": False}
    s = data["summary"]
    parts = ("net_deposits", "unrealised", "realised", "dividends", "interest", "taxes", "fees", "other", "fx")
    assert sum(s[p] for p in parts) == pytest.approx(s["value"])
    years = client.get("/api/limits").json()["kinds"]["ike"]["years"]
    assert {"year": 2025, "paid": 5000, "limit": 26019} in years


def test_manual_operation_signs_and_delete(client):
    account = client.post("/api/accounts", json={"name": "Test", "type": "zwykly"}).json()["id"]
    body = {"account_id": account, "day": "2025-01-02", "kind": "buy", "symbol": "cdr.pl", "qty": 2, "amount": 200}
    op = client.post("/api/ops", json=body).json()["id"]
    row = client.get("/api/ops").json()["rows"][0]
    assert (row["amount"], row["symbol"]) == (-200, "CDR.PL")
    assert client.post("/api/ops", json={**body, "qty": None}).status_code == 422
    assert client.delete(f"/api/ops/{op}").status_code == 200
    assert client.get("/api/portfolio").json() == {"empty": True}


def test_type_rule_applies_to_future_imports(client):
    def content(op_id):
        return workbook(("Cash", [
            ["ID", "Type", "Time", "Comment", "Symbol", "Amount"],
            [op_id, "Nowość XTB", "2025-01-02 10:00:00", "", None, 12],
        ]))
    assert send(client, "PLN_51234567.xlsx", content(1)).json()["warnings"]
    op = client.get("/api/ops").json()["rows"][0]["id"]
    client.put(f"/api/ops/{op}/kind", json={"kind": "interest", "whole_type": True})
    assert send(client, "PLN_51234567.xlsx", content(2)).json()["warnings"] == []
    assert {r["kind"] for r in client.get("/api/ops").json()["rows"]} == {"interest"}


def test_other_origin_is_rejected(client):
    assert client.post("/api/quotes/refresh", headers={"origin": "https://zla.example"}).status_code == 403
    assert client.get("/api/state", headers={"host": "zla.example"}).status_code == 400


def test_static_files_have_proper_types(client):
    types = {name: client.get(name).headers["content-type"].split(";")[0] for name in ("/main.js", "/app.css", "/icon.svg")}
    assert types == {"/main.js": "text/javascript", "/app.css": "text/css", "/icon.svg": "image/svg+xml"}


def test_folder_watcher(tmp_path):
    app = create_app(tmp_path, background_jobs=False)
    (tmp_path / "import" / "raport.xlsx").write_bytes(LEGACY)
    (tmp_path / "import" / "inny.xlsx").write_bytes(workbook(("x", [["a"]])))
    watcher = app.state.watcher
    assert watcher.scan() == 0  # pierwszy przebieg sprawdza, czy plik już się nie zmienia
    assert watcher.scan() == 1
    assert watcher.scan() == 0
    with app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM ops").fetchone()[0] == 8
        statuses = {r[0]: r[1] for r in conn.execute("SELECT file_name, status FROM imports")}
    assert statuses == {"raport.xlsx": "ok", "inny.xlsx": "pominiety"}
    (tmp_path / "import" / "xtb.zip").write_bytes(ZIP_2026.getvalue())
    assert [watcher.scan(), watcher.scan(), watcher.scan()] == [0, 1, 0]


def yahoo_payload(currency="PLN", closes=(100.0, None, 102.0), splits=None):
    return {"chart": {"error": None, "result": [{
        "meta": {"currency": currency, "gmtoffset": 3600, "instrumentType": "EQUITY", "longName": "Spółka SA",
                 "regularMarketPrice": 103.0, "regularMarketTime": 1736154000},
        "timestamp": [1735804800, 1735891200, 1736150400],
        "indicators": {"quote": [{"close": list(closes)}]},
        "events": {"splits": splits or {}},
    }]}}


def test_yahoo_parsing():
    parsed = quotes.parse_yahoo(yahoo_payload())
    assert parsed.closes == [("2025-01-02", 100.0), ("2025-01-06", 103.0)]
    assert (parsed.name, parsed.asset_class) == ("Spółka SA", "Akcje")
    pence = quotes.parse_yahoo(yahoo_payload("GBp", splits={"1": {"date": 1735804800, "numerator": 10, "denominator": 1}}))
    assert pence.currency == "GBP" and pence.closes[0][1] == pytest.approx(1.0)
    assert pence.splits == [("2025-01-02", 10.0)]


def test_symbols():
    pairs = {"CDR.PL": "CDR.WA", "AAPL.US": "AAPL", "BRK.B.US": "BRK-B", "VWCE.DE": "VWCE.DE", "VOD.UK": "VOD.L"}
    assert {s: quotes.yahoo_symbol(s) for s in pairs} == pairs


def test_updater_fetches_prices_and_currencies(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        if "nbp" in request.url.host:
            return httpx.Response(200, json={"rates": [{"effectiveDate": "2025-01-02", "mid": 4.1}]})
        if request.url.path.endswith("CDR.WA"):
            return httpx.Response(200, json=yahoo_payload())
        if request.url.path.endswith("MSFT"):
            return httpx.Response(200, json=yahoo_payload("USD"))
        return httpx.Response(404)

    app = create_app(tmp_path, background_jobs=False)
    app.state.updater.client = httpx.Client(transport=httpx.MockTransport(handler))
    with TestClient(app) as client:
        send(client, "a.xlsx", LEGACY)
        status = app.state.updater.refresh()
        assert [e.split(":")[0] for e in status["errors"]] == ["VWCE.DE"]
        positions = {p["symbol"]: p for p in client.get("/api/portfolio").json()["positions"]}
    assert positions["CDR.PL"]["price"] == 103
    assert positions["MSFT.US"]["value"] == pytest.approx(0.5 * 103 * 4.1)
