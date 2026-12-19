"""Montants en dirhams, stockés en centimes (entiers) pour éviter les erreurs de float."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

CURRENCY = "MAD"


def parse_amount(text: str | int | float | Decimal) -> int:
    """Convertit « 1 234,50 » ou « 1234.5 » en centimes (123450).

    Refuse les montants nuls, négatifs, non numériques ou avec plus de 2 décimales.
    """
    raw = str(text).strip().upper().replace(CURRENCY, "")
    raw = raw.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValueError(f"Montant invalide : {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"Montant invalide : {text!r}")
    if value <= 0:
        raise ValueError("Le montant doit être strictement positif")
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("Le montant ne peut avoir que 2 décimales au maximum")
    if value > Decimal("1000000000"):
        raise ValueError("Montant trop élevé")
    return int(value * 100)


def format_mad(cents: int, with_currency: bool = True) -> str:
    """Formate des centimes : 123450 -> « 1 234,50 MAD »."""
    sign = "-" if cents < 0 else ""
    cents = abs(int(cents))
    whole = f"{cents // 100:,}".replace(",", " ")
    text = f"{sign}{whole},{cents % 100:02d}"
    return f"{text} {CURRENCY}" if with_currency else text
