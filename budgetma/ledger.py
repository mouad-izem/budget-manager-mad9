"""Logique métier : catégories, transactions, budgets, rapports, import/export CSV."""

from __future__ import annotations

import csv
import random
import re
import sqlite3
from datetime import date
from typing import IO

from .money import format_mad, parse_amount

KINDS = ("income", "expense")
CSV_FIELDS = ["date", "type", "category", "amount", "note"]
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
WARNING_RATIO = 0.8

DEFAULT_CATEGORIES = [
    ("Salaire", "income"),
    ("Freelance", "income"),
    ("Loyer", "expense"),
    ("Alimentation", "expense"),
    ("Transport", "expense"),
    ("Factures", "expense"),
    ("Santé", "expense"),
    ("Loisirs", "expense"),
    ("Éducation", "expense"),
]


class BudgetError(ValueError):
    """Erreur de saisie ou de règle métier (message lisible par l'utilisateur)."""


def check_month(month: str) -> str:
    if not isinstance(month, str) or not _MONTH_RE.match(month):
        raise BudgetError(f"Mois invalide : {month!r} (format attendu AAAA-MM)")
    return month


def check_date(value: str) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise BudgetError(f"Date invalide : {value!r} (format attendu AAAA-MM-JJ)") from None


def current_month() -> str:
    return date.today().strftime("%Y-%m")


def shift_month(month: str, delta: int) -> str:
    year, mon = int(month[:4]), int(month[5:])
    index = year * 12 + (mon - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


class Ledger:
    """Façade sur la base SQLite. Chaque méthode valide ses entrées."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- catégories -------------------------------------------------
    def add_category(self, name: str, kind: str) -> int:
        name = (name or "").strip()
        if not name or len(name) > 50:
            raise BudgetError("Le nom de catégorie doit faire entre 1 et 50 caractères")
        if kind not in KINDS:
            raise BudgetError("Le type doit être 'income' ou 'expense'")
        try:
            with self.conn:
                cur = self.conn.execute(
                    "INSERT INTO categories(name, kind) VALUES (?, ?)", (name, kind)
                )
        except sqlite3.IntegrityError:
            raise BudgetError(f"La catégorie « {name} » existe déjà") from None
        return int(cur.lastrowid)

    def categories(self, kind: str | None = None) -> list[dict]:
        sql, args = "SELECT id, name, kind FROM categories", ()
        if kind:
            sql, args = sql + " WHERE kind = ?", (kind,)
        rows = self.conn.execute(sql + " ORDER BY kind DESC, name", args)
        return [dict(r) for r in rows]

    def _category(self, name: str) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT id, name, kind FROM categories WHERE name = ?", ((name or "").strip(),)
        ).fetchone()
        if row is None:
            raise BudgetError(f"Catégorie inconnue : « {name} »")
        return row

    def ensure_default_categories(self) -> None:
        for name, kind in DEFAULT_CATEGORIES:
            self.conn.execute(
                "INSERT OR IGNORE INTO categories(name, kind) VALUES (?, ?)", (name, kind)
            )
        self.conn.commit()

    # ---- transactions -----------------------------------------------
    def add_transaction(
        self,
        amount_cents: int,
        kind: str,
        category: str,
        on: str | None = None,
        note: str = "",
    ) -> int:
        with self.conn:
            return self._insert_transaction(amount_cents, kind, category, on, note)

    def _insert_transaction(self, amount_cents, kind, category, on, note) -> int:
        if kind not in KINDS:
            raise BudgetError("Le type doit être 'income' ou 'expense'")
        if not isinstance(amount_cents, int) or amount_cents <= 0:
            raise BudgetError("Le montant doit être un entier de centimes positif")
        cat = self._category(category)
        if cat["kind"] != kind:
            raise BudgetError(f"La catégorie « {cat['name']} » est de type {cat['kind']}")
        day = check_date(on or date.today().isoformat())
        note = (note or "").strip()[:200]
        cur = self.conn.execute(
            "INSERT INTO transactions(date, amount_cents, kind, category_id, note)"
            " VALUES (?, ?, ?, ?, ?)",
            (day, amount_cents, kind, cat["id"], note),
        )
        return int(cur.lastrowid)

    def transactions(
        self,
        month: str | None = None,
        category: str | None = None,
        kind: str | None = None,
        limit: int = 1000,
    ) -> list[dict]:
        sql = (
            "SELECT t.id, t.date, t.kind, t.amount_cents, c.name AS category, t.note"
            " FROM transactions t JOIN categories c ON c.id = t.category_id WHERE 1=1"
        )
        args: list = []
        if month:
            sql += " AND substr(t.date, 1, 7) = ?"
            args.append(check_month(month))
        if category:
            sql += " AND c.name = ?"
            args.append(category)
        if kind:
            sql += " AND t.kind = ?"
            args.append(kind)
        sql += " ORDER BY t.date DESC, t.id DESC LIMIT ?"
        args.append(max(1, min(int(limit), 10000)))
        return [dict(r) for r in self.conn.execute(sql, args)]

    def delete_transaction(self, tx_id: int) -> None:
        with self.conn:
            cur = self.conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        if cur.rowcount == 0:
            raise BudgetError(f"Transaction #{tx_id} introuvable")

    # ---- budgets ----------------------------------------------------
    def set_budget(self, category: str, month: str, limit_cents: int) -> None:
        check_month(month)
        cat = self._category(category)
        if cat["kind"] != "expense":
            raise BudgetError("Un budget ne peut être défini que sur une catégorie de dépense")
        if limit_cents <= 0:
            raise BudgetError("Le plafond doit être positif")
        with self.conn:
            self.conn.execute(
                "INSERT INTO budgets(category_id, month, limit_cents) VALUES (?, ?, ?)"
                " ON CONFLICT(category_id, month) DO UPDATE SET limit_cents = excluded.limit_cents",
                (cat["id"], month, limit_cents),
            )

    def budget_status(self, month: str) -> list[dict]:
        check_month(month)
        rows = self.conn.execute(
            """
            SELECT c.name AS category, b.limit_cents,
                   COALESCE((SELECT SUM(t.amount_cents) FROM transactions t
                             WHERE t.category_id = b.category_id AND t.kind = 'expense'
                               AND substr(t.date, 1, 7) = b.month), 0) AS spent_cents
            FROM budgets b JOIN categories c ON c.id = b.category_id
            WHERE b.month = ? ORDER BY c.name
            """,
            (month,),
        )
        result = []
        for r in rows:
            limit, spent = r["limit_cents"], r["spent_cents"]
            ratio = spent / limit
            state = "over" if spent > limit else "warning" if ratio >= WARNING_RATIO else "ok"
            result.append(
                {
                    "category": r["category"],
                    "limit_cents": limit,
                    "spent_cents": spent,
                    "remaining_cents": limit - spent,
                    "percent": round(ratio * 100, 1),
                    "state": state,
                }
            )
        return result

    # ---- rapports ---------------------------------------------------
    def summary(self, month: str) -> dict:
        check_month(month)
        row = self.conn.execute(
            """
            SELECT COALESCE(SUM(CASE WHEN kind='income'  THEN amount_cents END), 0) AS income,
                   COALESCE(SUM(CASE WHEN kind='expense' THEN amount_cents END), 0) AS expense,
                   COUNT(*) AS count
            FROM transactions WHERE substr(date, 1, 7) = ?
            """,
            (month,),
        ).fetchone()
        income, expense = row["income"], row["expense"]
        return {
            "month": month,
            "income_cents": income,
            "expense_cents": expense,
            "balance_cents": income - expense,
            "savings_rate": round((income - expense) / income * 100, 1) if income else None,
            "count": row["count"],
        }

    def breakdown(self, month: str) -> list[dict]:
        check_month(month)
        rows = self.conn.execute(
            """
            SELECT c.name AS category, SUM(t.amount_cents) AS total_cents
            FROM transactions t JOIN categories c ON c.id = t.category_id
            WHERE t.kind = 'expense' AND substr(t.date, 1, 7) = ?
            GROUP BY c.id ORDER BY total_cents DESC, c.name
            """,
            (month,),
        ).fetchall()
        total = sum(r["total_cents"] for r in rows)
        return [
            {
                "category": r["category"],
                "total_cents": r["total_cents"],
                "share": round(r["total_cents"] / total * 100, 1) if total else 0.0,
            }
            for r in rows
        ]

    def series(self, end_month: str, months: int = 6) -> list[dict]:
        check_month(end_month)
        months = max(1, min(int(months), 36))
        wanted = [shift_month(end_month, -i) for i in range(months - 1, -1, -1)]
        return [self.summary(m) for m in wanted]

    # ---- CSV --------------------------------------------------------
    def export_csv(self, fh: IO[str], month: str | None = None) -> int:
        writer = csv.writer(fh)
        writer.writerow(CSV_FIELDS)
        rows = self.transactions(month=month, limit=10000)
        for t in reversed(rows):
            writer.writerow(
                [t["date"], t["kind"], t["category"], f"{t['amount_cents'] / 100:.2f}", t["note"]]
            )
        return len(rows)

    def import_csv(self, fh: IO[str]) -> int:
        """Importe un CSV (date,type,category,amount,note). Tout ou rien."""
        reader = csv.DictReader(fh)
        missing = set(CSV_FIELDS[:4]) - set(reader.fieldnames or [])
        if missing:
            raise BudgetError(f"Colonnes manquantes : {', '.join(sorted(missing))}")
        count = 0
        self.conn.commit()
        self.conn.execute("BEGIN")
        try:
            for line, row in enumerate(reader, start=2):
                try:
                    kind = (row["type"] or "").strip().lower()
                    cat_name = (row["category"] or "").strip()
                    if cat_name and not self.conn.execute(
                        "SELECT 1 FROM categories WHERE name = ?", (cat_name,)
                    ).fetchone():
                        if kind not in KINDS:
                            raise BudgetError("type invalide")
                        self.conn.execute(
                            "INSERT INTO categories(name, kind) VALUES (?, ?)", (cat_name, kind)
                        )
                    self._insert_transaction(
                        parse_amount(row["amount"]),
                        kind,
                        cat_name,
                        row["date"],
                        row.get("note") or "",
                    )
                except (BudgetError, ValueError) as exc:
                    raise BudgetError(f"Ligne {line} : {exc}") from None
                count += 1
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return count

    # ---- données de démonstration -----------------------------------
    def seed_demo(self, today: date | None = None, months: int = 4) -> int:
        """Génère des données réalistes mais fictives (déterministes)."""
        today = today or date.today()
        rng = random.Random(42)
        self.ensure_default_categories()
        count = 0
        first = date(today.year, today.month, 1)
        for back in range(months - 1, -1, -1):
            month = shift_month(first.strftime("%Y-%m"), -back)
            y, m = int(month[:4]), int(month[5:])
            last_day = today.day if back == 0 else 28

            def day(d: int, y=y, m=m, last_day=last_day) -> str:
                return date(y, m, max(1, min(d, last_day))).isoformat()

            fixed = [
                (1, "income", "Salaire", 850000, "Salaire mensuel"),
                (2, "expense", "Loyer", 250000, "Loyer appartement"),
                (5, "expense", "Factures", rng.randint(38000, 52000), "Eau, électricité, internet"),
            ]
            if rng.random() < 0.6:
                fixed.append((15, "income", "Freelance", rng.randint(80000, 220000), "Mission"))
            for d, kind, cat, cents, note in fixed:
                if d <= last_day:
                    self.add_transaction(cents, kind, cat, day(d), note)
                    count += 1
            for _ in range(rng.randint(10, 14)):
                cat, lo, hi = rng.choice(
                    [
                        ("Alimentation", 4000, 45000),
                        ("Alimentation", 4000, 45000),
                        ("Transport", 1000, 15000),
                        ("Loisirs", 5000, 35000),
                        ("Santé", 5000, 30000),
                        ("Éducation", 10000, 40000),
                    ]
                )
                self.add_transaction(
                    rng.randrange(lo, hi, 50), "expense", cat, day(rng.randint(1, 28)), ""
                )
                count += 1
            for cat, limit in [
                ("Alimentation", 300000),
                ("Transport", 80000),
                ("Loisirs", 100000),
                ("Santé", 60000),
            ]:
                self.set_budget(cat, month, limit)
        return count


def describe_budget(b: dict) -> str:
    return (
        f"{b['category']}: {format_mad(b['spent_cents'])} / {format_mad(b['limit_cents'])}"
        f" ({b['percent']} %)"
    )


__all__ = [
    "BudgetError",
    "Ledger",
    "check_date",
    "check_month",
    "current_month",
    "shift_month",
]
