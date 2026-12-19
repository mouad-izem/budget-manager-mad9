from budgetma.cli import main


def run(db, *args):
    return main(["--db", str(db), *args])


def test_full_flow(tmp_path, capsys):
    db = tmp_path / "t.db"
    assert run(db, "init") == 0
    assert run(db, "income", "10 000", "Salaire", "-d", "2026-03-01") == 0
    assert run(db, "expense", "2500,50", "Loyer", "-d", "2026-03-02", "-n", "Mars") == 0
    assert run(db, "budget", "set", "Loyer", "3000", "-m", "2026-03") == 0
    capsys.readouterr()

    assert run(db, "summary", "-m", "2026-03") == 0
    out = capsys.readouterr().out
    assert "10 000,00 MAD" in out and "2 500,50 MAD" in out and "7 499,50 MAD" in out

    assert run(db, "budget", "status", "-m", "2026-03") == 0
    assert "83.4 %" in capsys.readouterr().out

    assert run(db, "list", "-m", "2026-03") == 0
    assert "Loyer" in capsys.readouterr().out

    out_csv = tmp_path / "out.csv"
    assert run(db, "export", "-o", str(out_csv)) == 0
    assert out_csv.read_text(encoding="utf-8").startswith("date,type,category,amount,note")

    db2 = tmp_path / "t2.db"
    assert run(db2, "import", str(out_csv)) == 0
    assert "2 transactions importées" in capsys.readouterr().out.splitlines()[-1]


def test_errors_exit_nonzero(tmp_path, capsys):
    db = tmp_path / "e.db"
    assert run(db, "expense", "abc", "Loyer") == 1
    assert run(db, "expense", "10", "Inconnue") == 1
    assert run(db, "expense", "10", "Salaire") == 1
    assert run(db, "delete", "99") == 1
    assert run(db, "import", str(tmp_path / "absent.csv")) == 1
    assert "Erreur" in capsys.readouterr().err
