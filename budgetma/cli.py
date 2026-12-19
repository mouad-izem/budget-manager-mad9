"""Interface en ligne de commande : `budget <commande>`."""

from __future__ import annotations

import argparse
import sys

from . import __version__
from .db import connect, default_db_path
from .ledger import BudgetError, Ledger, current_month, describe_budget
from .money import format_mad, parse_amount

STATE_ICON = {"ok": "OK ", "warning": "!! ", "over": "XX "}


def _table(headers: list[str], rows: list[list[str]], right: set[int] | None = None) -> str:
    right = right or set()
    columns = list(zip(headers, *rows, strict=True))
    widths = [max(len(str(x)) for x in col) for col in columns]

    def fmt(cells):
        return "  ".join(
            str(c).rjust(w) if i in right else str(c).ljust(w)
            for i, (c, w) in enumerate(zip(cells, widths, strict=True))
        ).rstrip()

    lines = [fmt(headers), "  ".join("-" * w for w in widths)]
    lines += [fmt(r) for r in rows]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="budget", description="Gestionnaire de budget personnel en dirhams (MAD)."
    )
    p.add_argument("--db", default=None, help=f"fichier SQLite (défaut : {default_db_path()})")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="crée la base et les catégories par défaut")
    s = sub.add_parser("seed", help="ajoute des données de démonstration fictives")
    s.add_argument("--months", type=int, default=4)

    for name, kind in (("income", "revenu"), ("expense", "dépense")):
        s = sub.add_parser(name, help=f"enregistre un(e) {kind}")
        s.add_argument("amount", help="montant en MAD, ex. 1250 ou 49,90")
        s.add_argument("category")
        s.add_argument("-d", "--date", help="AAAA-MM-JJ (défaut : aujourd'hui)")
        s.add_argument("-n", "--note", default="")

    s = sub.add_parser("list", help="liste les transactions")
    s.add_argument("-m", "--month", help="AAAA-MM")
    s.add_argument("-c", "--category")
    s.add_argument("-t", "--type", choices=["income", "expense"])
    s.add_argument("-l", "--limit", type=int, default=50)

    s = sub.add_parser("delete", help="supprime une transaction")
    s.add_argument("id", type=int)

    s = sub.add_parser("category", help="gère les catégories")
    cs = s.add_subparsers(dest="action", required=True)
    cs.add_parser("list")
    a = cs.add_parser("add")
    a.add_argument("name")
    a.add_argument("type", choices=["income", "expense"])

    s = sub.add_parser("budget", help="gère les budgets mensuels")
    bs = s.add_subparsers(dest="action", required=True)
    a = bs.add_parser("set", help="fixe un plafond mensuel")
    a.add_argument("category")
    a.add_argument("amount")
    a.add_argument("-m", "--month", default=None, help="AAAA-MM (défaut : mois courant)")
    a = bs.add_parser("status", help="état des budgets du mois")
    a.add_argument("-m", "--month", default=None)

    s = sub.add_parser("summary", help="bilan du mois")
    s.add_argument("-m", "--month", default=None)

    s = sub.add_parser("export", help="exporte en CSV (sortie standard par défaut)")
    s.add_argument("-o", "--output")
    s.add_argument("-m", "--month")

    s = sub.add_parser("import", help="importe un CSV (date,type,category,amount,note)")
    s.add_argument("file")

    s = sub.add_parser("serve", help="lance le tableau de bord web")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    return p


def run(args: argparse.Namespace, out=None) -> int:
    out = out or sys.stdout
    def say(text: str = "") -> None:
        print(text, file=out)

    if args.command == "serve":
        from .web import serve

        serve(args.db or default_db_path(), args.host, args.port)
        return 0

    conn = connect(args.db)
    try:
        led = Ledger(conn)
        cmd = args.command
        month = getattr(args, "month", None)

        if cmd == "init":
            led.ensure_default_categories()
            say(f"Base prête : {args.db or default_db_path()}")
        elif cmd == "seed":
            n = led.seed_demo(months=max(1, min(args.months, 12)))
            say(f"{n} transactions de démonstration ajoutées.")
        elif cmd in ("income", "expense"):
            led.ensure_default_categories()
            tx = led.add_transaction(
                parse_amount(args.amount), cmd, args.category, args.date, args.note
            )
            say(f"#{tx} enregistré : {format_mad(parse_amount(args.amount))} — {args.category}")
        elif cmd == "list":
            rows = led.transactions(month, args.category, args.type, args.limit)
            if not rows:
                say("Aucune transaction.")
            else:
                say(
                    _table(
                        ["ID", "Date", "Type", "Catégorie", "Montant", "Note"],
                        [
                            [
                                t["id"],
                                t["date"],
                                "+" if t["kind"] == "income" else "-",
                                t["category"],
                                format_mad(
                                    t["amount_cents"] * (1 if t["kind"] == "income" else -1),
                                    False,
                                ),
                                t["note"],
                            ]
                            for t in rows
                        ],
                        right={0, 4},
                    )
                )
        elif cmd == "delete":
            led.delete_transaction(args.id)
            say(f"Transaction #{args.id} supprimée.")
        elif cmd == "category":
            if args.action == "add":
                led.add_category(args.name, args.type)
                say(f"Catégorie « {args.name} » ajoutée.")
            else:
                cats = [[c["name"], c["kind"]] for c in led.categories()]
                say(_table(["Catégorie", "Type"], cats))
        elif cmd == "budget":
            month = month or current_month()
            if args.action == "set":
                led.set_budget(args.category, month, parse_amount(args.amount))
                say(f"Budget {args.category} {month} : {format_mad(parse_amount(args.amount))}")
            else:
                status = led.budget_status(month)
                if not status:
                    say(f"Aucun budget défini pour {month}.")
                for b in status:
                    say(STATE_ICON[b["state"]] + describe_budget(b))
        elif cmd == "summary":
            month = month or current_month()
            s = led.summary(month)
            say(f"Bilan {month}")
            say(f"  Revenus   : {format_mad(s['income_cents']):>18}")
            say(f"  Dépenses  : {format_mad(s['expense_cents']):>18}")
            say(f"  Solde     : {format_mad(s['balance_cents']):>18}")
            if s["savings_rate"] is not None:
                say(f"  Épargne   : {s['savings_rate']:>16} %")
            for row in led.breakdown(month):
                amount = format_mad(row["total_cents"])
                say(f"    {row['category']:<16}{amount:>16}  {row['share']:>5} %")
        elif cmd == "export":
            if args.output:
                with open(args.output, "w", newline="", encoding="utf-8") as fh:
                    n = led.export_csv(fh, month)
                say(f"{n} transactions exportées vers {args.output}")
            else:
                led.export_csv(out, month)
        elif cmd == "import":
            with open(args.file, newline="", encoding="utf-8-sig") as fh:
                n = led.import_csv(fh)
            say(f"{n} transactions importées.")
        return 0
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (BudgetError, ValueError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
