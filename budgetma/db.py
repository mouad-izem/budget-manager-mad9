"""Connexion SQLite et schéma de la base."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DEFAULT_DB = "budget.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    kind  TEXT NOT NULL CHECK (kind IN ('income', 'expense'))
);

CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY,
    date         TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    kind         TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    note         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_tx_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category_id);

CREATE TABLE IF NOT EXISTS budgets (
    category_id  INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    month        TEXT NOT NULL,
    limit_cents  INTEGER NOT NULL CHECK (limit_cents > 0),
    PRIMARY KEY (category_id, month)
);
"""


def default_db_path() -> str:
    return os.environ.get("BUDGET_DB", DEFAULT_DB)


def connect(path: str | os.PathLike | None = None) -> sqlite3.Connection:
    """Ouvre la base (la crée si besoin) avec clés étrangères activées."""
    path = str(path or default_db_path())
    if path != ":memory:":
        Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
