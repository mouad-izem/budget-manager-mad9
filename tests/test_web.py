import json
import threading
import urllib.error
import urllib.request

import pytest

from budgetma.web import make_server


@pytest.fixture
def base(tmp_path):
    server = make_server(str(tmp_path / "w.db"), "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def call(url, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_pages_and_security_headers(base):
    status, headers, body = call(base + "/")
    assert status == 200 and b"Budget MAD" in body
    assert headers["Content-Security-Policy"] == "default-src 'self'"
    assert call(base + "/static/app.js")[0] == 200
    assert call(base + "/health")[0] == 200
    assert call(base + "/static/../db.py")[0] == 404
    assert call(base + "/static/%2e%2e/ledger.py")[0] == 404
    assert call(base + "/nope")[0] == 404


def test_create_list_delete(base):
    status, _, body = call(base + "/api/transactions", "POST",
                           {"type": "expense", "category": "Loyer", "amount": "2 500,50", "date": "2026-03-02"})
    assert status == 201
    tx_id = json.loads(body)["id"]

    status, _, body = call(base + "/api/dashboard?month=2026-03")
    data = json.loads(body)
    assert status == 200 and data["summary"]["expense_cents"] == 250050
    assert data["transactions"][0]["id"] == tx_id

    assert call(base + f"/api/transactions/{tx_id}", "DELETE")[0] == 200
    assert call(base + f"/api/transactions/{tx_id}", "DELETE")[0] == 404


def test_unknown_category_is_400(base):
    status, _, body = call(base + "/api/transactions", "POST",
                           {"type": "expense", "category": "Inexistante", "amount": "5"})
    assert status == 400 and "inconnue" in json.loads(body)["error"]


@pytest.mark.parametrize("payload", [
    {"type": "expense", "category": "Loyer", "amount": "-5"},
    {"type": "expense", "category": "Loyer", "amount": "abc"},
    {"type": "expense", "category": "Loyer", "amount": "5", "date": "pas-une-date"},
    [],
])
def test_bad_payloads_are_400(base, payload):
    assert call(base + "/api/transactions", "POST", payload)[0] == 400


def test_bad_month_is_400(base):
    assert call(base + "/api/dashboard?month=2026-99")[0] == 400
    assert call(base + "/api/dashboard?month=%27%20OR%201%3D1--")[0] == 400
