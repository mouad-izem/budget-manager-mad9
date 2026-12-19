import pytest

from budgetma.money import format_mad, parse_amount


@pytest.mark.parametrize(
    "text,cents",
    [("1250", 125000), ("49,90", 4990), ("49.9", 4990), ("1 234,50", 123450),
     ("1\u202f234,50 MAD", 123450), ("0,01", 1), (12, 1200)],
)
def test_parse_ok(text, cents):
    assert parse_amount(text) == cents


@pytest.mark.parametrize("bad", ["", "abc", "0", "-5", "1,234", "nan", "inf", "1e12", "10000000000"])
def test_parse_rejects(bad):
    with pytest.raises(ValueError):
        parse_amount(bad)


def test_format():
    assert format_mad(123450) == "1 234,50 MAD"
    assert format_mad(5, with_currency=False) == "0,05"
    assert format_mad(-100000) == "-1 000,00 MAD"
    assert format_mad(0) == "0,00 MAD"
