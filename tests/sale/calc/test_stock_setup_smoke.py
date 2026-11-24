"""Smoke test of the stock set-up used by the sale calculation checks: one QA product, one purchase of two batches, the batch rows read back.

It creates real data (a product named ``QA SC A4 <tag>`` and a purchase of 12 boxes) in Manik Pharma, like every other Sale test does.
The first run also prints the fields of a ``stock-batches`` row, which the cost-per-piece reader relies on.
"""
from __future__ import annotations

import json
from datetime import date

import allure
import pytest

from tests.sale.calc.stock_setup import BatchSpec, ProductSpec, buy_stock, create_product, product_name, read_batches

pytestmark = [pytest.mark.sale, pytest.mark.regression]

A4 = ProductSpec("A4", qty_in_box=10, retail_box=300, wholesale_box=250, cost_box=200)


@allure.epic("Sale")
@allure.feature("Sale calculation set-up")
def test_create_a_product_and_buy_two_batches(page, pharmacy, run_tag, products_data):
    seed = products_data.get("existing", {})
    name = create_product(page, A4, run_tag, (seed.get("product_types_sample") or ["CAPSULE UPDATED"])[0],
                          (seed.get("companies_sample") or ["ABBOTT LABORATORIES"])[0])
    assert name == product_name("A4", run_tag)
    numbers = buy_stock(page, run_tag, {"A4": A4}, [BatchSpec("A4", 5, 225, date(2027, 1, 10)), BatchSpec("A4", 7, 160, date(2027, 2, 20))])
    rows = read_batches(page, name)
    print("STOCK-BATCHES ROW FIELDS:", json.dumps(rows[0], default=str)[:900])
    by_number = {r.get("batchNo"): r for r in rows}
    assert set(numbers) <= set(by_number), f"batches {numbers} not listed: {list(by_number)}"
    assert sum(float(r["availableQuantity"]) for r in rows) == 120, "12 boxes of 10 pieces expected"
