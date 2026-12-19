import io
from datetime import date

import pytest

from budgetma.ledger import BudgetError, shift_month


def test_shift_month():
    assert shift_month("2026-01", -1) == "2025-12"
    assert shift_month("2026-12", 1) == "2027-01"
    assert shift_month("2026-05", -17) == "2024-12"


def test_categories(ledger):
    assert {c["name"] for c in ledger.categories("income")} == {"Salaire", "Freelance"}
    with pytest.raises(BudgetError):
        ledger.add_category("salaire", "income")  # doublon insensible à la casse
    with pytest.raises(BudgetError):
        ledger.add_category("", "income")
    with pytest.raises(BudgetError):
        ledger.add_category("X", "autre")


def test_add_and_list(ledger):
    ledger.add_transaction(850000, "income", "Salaire", "2026-03-01")
    ledger.add_transaction(4990, "expense", "Alimentation", "2026-03-02", "Marché")
    rows = ledger.transactions(month="2026-03")
    assert [r["category"] for r in rows] == ["Alimentation", "Salaire"]
    assert ledger.transactions(month="2026-04") == []
    assert ledger.transactions(category="Salaire")[0]["amount_cents"] == 850000


@pytest.mark.parametrize(
    "args",
    [
        (0, "expense", "Loyer", "2026-03-01"),
        (-5, "expense", "Loyer", "2026-03-01"),
        (100, "expense", "Salaire", "2026-03-01"),   # mauvais type de catégorie
        (100, "expense", "Inconnue", "2026-03-01"),
        (100, "expense", "Loyer", "2026-02-30"),     # date impossible
        (100, "bizarre", "Loyer", "2026-03-01"),
    ],
)
def test_add_rejects_invalid(ledger, args):
    with pytest.raises(BudgetError):
        ledger.add_transaction(*args)


def test_delete(ledger):
    tx = ledger.add_transaction(1000, "expense", "Transport", "2026-03-05")
    ledger.delete_transaction(tx)
    assert ledger.transactions() == []
    with pytest.raises(BudgetError):
        ledger.delete_transaction(tx)


def test_sql_injection_is_inert(ledger):
    ledger.add_transaction(100, "expense", "Loyer", "2026-03-01", "x'); DROP TABLE transactions;--")
    assert len(ledger.transactions()) == 1
    assert ledger.transactions(category="Loyer' OR '1'='1") == []


def test_summary_and_breakdown(ledger):
    ledger.add_transaction(1000000, "income", "Salaire", "2026-03-01")
    ledger.add_transaction(300000, "expense", "Loyer", "2026-03-02")
    ledger.add_transaction(100000, "expense", "Alimentation", "2026-03-10")
    s = ledger.summary("2026-03")
    assert (s["income_cents"], s["expense_cents"], s["balance_cents"]) == (1000000, 400000, 600000)
    assert s["savings_rate"] == 60.0
    assert [b["category"] for b in ledger.breakdown("2026-03")] == ["Loyer", "Alimentation"]
    assert ledger.breakdown("2026-03")[0]["share"] == 75.0
    empty = ledger.summary("2025-01")
    assert empty["savings_rate"] is None and empty["balance_cents"] == 0


def test_budget_states(ledger):
    for cat, limit in [("Alimentation", 100000), ("Transport", 100000), ("Loisirs", 100000)]:
        ledger.set_budget(cat, "2026-03", limit)
    ledger.add_transaction(50000, "expense", "Alimentation", "2026-03-03")   # 50 %
    ledger.add_transaction(85000, "expense", "Transport", "2026-03-03")      # 85 %
    ledger.add_transaction(120000, "expense", "Loisirs", "2026-03-03")       # 120 %
    ledger.add_transaction(999999, "expense", "Loisirs", "2026-04-03")       # autre mois
    states = {b["category"]: b["state"] for b in ledger.budget_status("2026-03")}
    assert states == {"Alimentation": "ok", "Transport": "warning", "Loisirs": "over"}
    loisirs = next(b for b in ledger.budget_status("2026-03") if b["category"] == "Loisirs")
    assert loisirs["remaining_cents"] == -20000


def test_budget_update_and_rules(ledger):
    ledger.set_budget("Loyer", "2026-03", 100)
    ledger.set_budget("Loyer", "2026-03", 200)
    assert ledger.budget_status("2026-03")[0]["limit_cents"] == 200
    with pytest.raises(BudgetError):
        ledger.set_budget("Salaire", "2026-03", 100)
    with pytest.raises(BudgetError):
        ledger.set_budget("Loyer", "2026-13", 100)


def test_series_has_every_month(ledger):
    ledger.add_transaction(1000, "expense", "Transport", "2026-01-15")
    series = ledger.series("2026-03", 4)
    assert [s["month"] for s in series] == ["2025-12", "2026-01", "2026-02", "2026-03"]
    assert series[1]["expense_cents"] == 1000


def test_csv_roundtrip(ledger):
    ledger.add_transaction(123450, "income", "Salaire", "2026-03-01", "Mars, net")
    ledger.add_transaction(4990, "expense", "Santé", "2026-03-04", 'Pharmacie "Atlas"')
    buf = io.StringIO()
    assert ledger.export_csv(buf) == 2

    from budgetma.db import connect
    from budgetma.ledger import Ledger

    conn = connect(":memory:")
    other = Ledger(conn)
    assert other.import_csv(io.StringIO(buf.getvalue())) == 2
    got = other.transactions()
    conn.close()
    assert {(t["date"], t["amount_cents"], t["note"]) for t in got} == {
        ("2026-03-01", 123450, "Mars, net"),
        ("2026-03-04", 4990, 'Pharmacie "Atlas"'),
    }


def test_csv_import_is_atomic(ledger):
    bad = "date,type,category,amount,note\n2026-03-01,expense,Loyer,100,ok\n2026-03-02,expense,Loyer,abc,mauvais\n"
    with pytest.raises(BudgetError, match="Ligne 3"):
        ledger.import_csv(io.StringIO(bad))
    assert ledger.transactions() == []
    with pytest.raises(BudgetError, match="Colonnes manquantes"):
        ledger.import_csv(io.StringIO("a,b\n1,2\n"))


def test_seed_demo_is_deterministic_and_balanced(ledger):
    n = ledger.seed_demo(today=date(2026, 6, 20), months=3)
    assert n > 30
    s = ledger.summary("2026-05")
    assert s["income_cents"] >= 850000 and s["expense_cents"] > 0
    assert len(ledger.budget_status("2026-06")) == 4
