"""FEFO allocation and the split of a cart line over batches (``utils/sale/fefo.py``), checked with the workbook's example (no browser).

The workbook sells 60 pieces of A4 from two batches (50 from the one expiring 2026-11-10 at Tk 22.5, 10 from the one expiring 2026-11-30 at
Tk 15.84) plus 5 pieces of A2; the website must end with the same split, because it also takes the earliest expiry first.
"""
from __future__ import annotations

from datetime import date

import pytest

from utils.sale.fefo import Batch, CartLine, ProductInfo, allocate, to_lines
from utils.sale.sale_calc import compute

pytestmark = [pytest.mark.sale, pytest.mark.calc]


def _a4():
    return ProductInfo("A4", 10, 300, 250, [
        Batch("B01", None, 50, 10.0),                              # no expiry: sold last
        Batch("B02", date(2026, 11, 10), 50, 22.5),
        Batch("B05", date(2026, 11, 30), 505, 15.8415841584),
    ])


def test_earliest_expiry_first_and_no_expiry_last():
    taken = allocate(_a4().batches, 60)
    assert [(b.label, q) for b, q in taken] == [("B02", 50), ("B05", 10)]
    assert [(b.label, q) for b, q in allocate(_a4().batches, 600)] == [("B02", 50), ("B05", 505), ("B01", 45)]


def test_not_enough_stock_is_an_error():
    with pytest.raises(ValueError, match="in stock"):
        allocate(_a4().batches, 10_000)


def test_a_sold_out_batch_is_skipped():
    batches = [Batch("X", date(2026, 1, 1), 0, 5.0), Batch("Y", date(2026, 2, 1), 10, 6.0)]
    assert [(b.label, q) for b, q in allocate(batches, 4)] == [("Y", 4)]


def test_the_workbook_sale_through_the_cart():
    products = {"A4": _a4(), "A2": ProductInfo("A2", 5, 250, 230, [Batch("A2-4", None, 50, 40.0)])}
    lines = to_lines(products, [CartLine("A4", pcs=60), CartLine("A2", pcs=5)])
    assert [(ln.product, ln.pcs, ln.cost_per_pc) for ln in lines] == [("A4", 50, 22.5), ("A4", 10, 15.8415841584), ("A2", 5, 40.0)]
    res = compute(lines, customer="Manik", wallet=639, paid=1200)
    assert res.final_price == 2050 and res.customer_due == 211 and res.settlement == "Due & Sale"
    assert res.net_profit == pytest.approx(566.584158416, abs=1e-6) and res.cogs == pytest.approx(1483.415841584, abs=1e-6)


def test_the_special_discount_is_typed_once_per_product():
    products = {"A4": _a4()}
    lines = to_lines(products, [CartLine("A4", pcs=60, discount_pct=10)])
    assert [ln.special for ln in lines] == [0.1, 0.0]
    assert compute(lines).discount_amount == pytest.approx(180)         # 10 % of 60 x 30
    flat = to_lines(products, [CartLine("A4", pcs=60, discount_flat=90)])
    assert compute(flat).discount_amount == pytest.approx(90)
