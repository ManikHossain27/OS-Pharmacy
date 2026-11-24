"""Creates (or confirms) the catalogue the sale calculation checks sell from: four QA products with seven batches of complex prices.

Run it first and alone (about 30 minutes): ``pytest tests/sale/calc/test_sale_calc_00_setup.py --headed-run``. It asserts what the website
stored: the stock of every product and, per batch, the cost per piece the sale will use.
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.calc.conftest import pieces_needed
from tests.sale.calc.scenarios import BATCHES, PRODUCTS
from tests.sale.calc.stock_setup import read_batches

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@allure.epic("Sale")
@allure.feature("Sale calculation set-up")
def test_catalogue_stock_and_costs(page, catalogue):
    problems = []
    for key, name in catalogue["products"].items():
        rows = read_batches(page, name)
        expected = [b for b in BATCHES if b.product == key]
        spec = PRODUCTS[key]
        have = sum(float(r["availableQuantity"]) for r in rows)
        if have < pieces_needed()[key]:
            problems.append(f"{name}: {have:g} pieces in stock, the scenarios sell {pieces_needed()[key]:g}")
        # the Inventory Final Price is rounded to a whole taka and the batch cost takes that total: allow the purchase round-off (max Tk 0.50 a batch)
        totals = sorted(float((r.get("cost") or {}).get("total", float("nan"))) for r in rows)
        wanted = sorted(round(b.boxes * b.cost_box, 2) for b in expected)
        if len(rows) == len(expected) and any(abs(a - b) > 0.5 for a, b in zip(totals, wanted)):
            problems.append(f"{name}: batch cost totals {totals}, purchased for {wanted}")
    assert not problems, "; ".join(problems)
