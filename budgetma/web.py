"""Tableau de bord web : serveur HTTP standard (aucune dépendance) + API JSON."""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .db import connect
from .ledger import BudgetError, Ledger, current_month
from .money import parse_amount

STATIC = Path(__file__).parent / "static"
STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
}
MAX_BODY = 16 * 1024
_TX_PATH = re.compile(r"^/api/transactions/(\d+)$")


class Handler(BaseHTTPRequestHandler):
    server_version = "BudgetMAD/1.0"
    db_path: str = "budget.db"

    # -- utilitaires ---------------------------------------------------
    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    def log_message(self, fmt, *args):  # journal compact sur stderr
        super().log_message(fmt, *args)

    def _ledger(self):
        conn = connect(self.db_path)
        return conn, Ledger(conn)

    # -- GET -----------------------------------------------------------
    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        month = qs.get("month", [current_month()])[0]
        path = url.path

        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        if path == "/health":
            return self._json({"status": "ok"})
        if not path.startswith("/api/"):
            return self._error(404, "Introuvable")

        conn, led = self._ledger()
        try:
            if path == "/api/dashboard":
                return self._json(
                    {
                        "month": month,
                        "summary": led.summary(month),
                        "breakdown": led.breakdown(month),
                        "budgets": led.budget_status(month),
                        "series": led.series(month, 6),
                        "transactions": led.transactions(month=month, limit=200),
                        "categories": led.categories(),
                    }
                )
            if path == "/api/transactions":
                return self._json(led.transactions(month=qs.get("month", [None])[0]))
            if path == "/api/categories":
                return self._json(led.categories())
            return self._error(404, "Introuvable")
        except BudgetError as exc:
            return self._error(400, str(exc))
        finally:
            conn.close()

    def _static(self, name: str) -> None:
        ctype = STATIC_FILES.get(name)
        if ctype is None:
            return self._error(404, "Introuvable")
        self._send(200, (STATIC / name).read_bytes(), ctype)

    # -- POST / DELETE ---------------------------------------------------
    def do_POST(self):  # noqa: N802
        if urlparse(self.path).path != "/api/transactions":
            return self._error(404, "Introuvable")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                return self._error(400, "Corps de requête invalide")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("objet JSON attendu")
        except (ValueError, json.JSONDecodeError):
            return self._error(400, "JSON invalide")

        conn, led = self._ledger()
        try:
            tx_id = led.add_transaction(
                parse_amount(data.get("amount", "")),
                str(data.get("type", "")),
                str(data.get("category", "")),
                data.get("date") or None,
                str(data.get("note", "")),
            )
            return self._json({"id": tx_id}, 201)
        except (BudgetError, ValueError) as exc:
            return self._error(400, str(exc))
        finally:
            conn.close()

    def do_DELETE(self):  # noqa: N802
        m = _TX_PATH.match(urlparse(self.path).path)
        if not m:
            return self._error(404, "Introuvable")
        conn, led = self._ledger()
        try:
            led.delete_transaction(int(m.group(1)))
            return self._json({"deleted": int(m.group(1))})
        except BudgetError as exc:
            return self._error(404, str(exc))
        finally:
            conn.close()


def make_server(db_path: str, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    conn = connect(db_path)  # crée la base si besoin
    Ledger(conn).ensure_default_categories()
    conn.close()
    handler = type("BoundHandler", (Handler,), {"db_path": db_path})
    return ThreadingHTTPServer((host, port), handler)


def serve(db_path: str, host: str = "127.0.0.1", port: int = 8000) -> None:
    server = make_server(db_path, host, port)
    print(f"Tableau de bord : http://{host}:{server.server_address[1]}  (Ctrl+C pour arrêter)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt.")
    finally:
        server.server_close()
