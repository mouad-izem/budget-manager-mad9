import pytest

from budgetma.db import connect
from budgetma.ledger import Ledger


@pytest.fixture
def ledger():
    conn = connect(":memory:")
    led = Ledger(conn)
    led.ensure_default_categories()
    yield led
    conn.close()
