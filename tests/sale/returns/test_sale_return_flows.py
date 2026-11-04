"""Sale Return flows not covered by test_sale_return.py: entry, partial return, line discount, stock restore, double click,
refund method for a registered customer (RT-01, 05, 08, 10, 16, 17).

Each test first completes a real 1-3 piece sale of TEST PRODUCT and returns from the top Sale Record row.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

CUSTOMER = "Manik Hossain"


def _open_return(sale_record, sale_return):
    return sale_return.open_from_record(sale_record.open(), 0)


def _stock(sale) -> float:
    """TEST PRODUCT pieces in the POS dropdown (Stock Qty must be ON)."""
    for text in sale.product_options(term(PRODUCT)):
        if PRODUCT.lower() in text.lower():
            m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*\|\s*pcs", text)
            assert m, f"no stock figure in the option: {text!r}"
            return float(m.group(1).replace(",", ""))
    raise AssertionError(f"{PRODUCT} not offered in the POS dropdown")


@allure.epic("Sale")
@allure.feature("Sale Return")
class TestSaleReturnFlows:

    @allure.story("TC-SALE-RT-01: /sale-return opened directly is empty; from Sale Record it loads the sale")
    def test_entry_points(self, sale, checkout, sale_record, sale_return, default_config):
        sale_return.page.goto(sale_return.ROUTE)
        sale_return.page.wait_for_timeout(4_000)
        assert "No sale selected" in sale_return.page.locator("main").inner_text()
        sell(sale, checkout, qty=1)
        _open_return(sale_record, sale_return)
        assert sale_return.qty_inputs.count() >= 1, "the sale was not pre-loaded from Sale Record"
        assert "saleId=" in sale_return.page.url

    @allure.story("TC-SALE-RT-05: after a partial return only the rest of the line can be returned")
    def test_partial_return_then_rest(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2)                                  # Tk 100
        _open_return(sale_record, sale_return)
        sale_return.set_return_qty(0, 1)
        assert sale_return.refund_preview() == pytest.approx(50.0)
        sale_return.go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"first return failed: {status} {body[:200]}"
        # the return document is now the newest row (it cannot itself be returned); the original sale is the next row
        sale_return.open_from_record(sale_record.open(), 1)
        sale_return.set_return_qty(0, 1)
        assert sale_return.refund_preview() == pytest.approx(50.0), "the remaining piece should refund Tk 50"
        sale_return.go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"returning the remaining piece failed: {status} {body[:200]}"

    @allure.story("TC-SALE-RT-08: a line discount is used in the refund (2 pcs at Tk 50, 10 % off: 1 pc = Tk 45)")
    def test_line_discount_in_refund(self, sale, checkout, sale_record, sale_return, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 2, price=50, discount_pct=10, named=PRODUCT)
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        _open_return(sale_record, sale_return)
        sale_return.set_return_qty(0, 2)
        assert sale_return.refund_preview() == pytest.approx(90.0), "returning the whole discounted line must refund Tk 90"

    @allure.story("TC-SALE-RT-10: returned pieces go back to stock")
    def test_return_restores_stock(self, sale, checkout, sale_record, sale_return, default_config):
        default_config.apply({"stockQty": True})
        before = _stock(sale.open())
        sell(sale, checkout, qty=2)
        assert _stock(sale.open()) == before - 2, "the sale did not take 2 pcs from stock"
        _open_return(sale_record, sale_return)
        sale_return.set_return_qty(0, 2).go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"return failed: {status} {body[:200]}"
        assert _stock(sale.open()) == before, "the returned pieces were not added back to stock"

    @allure.story("TC-SALE-RT-16: double-clicking Complete Sale Return sends one request")
    @allure.issue("BUG-SALE-057")
    def test_double_click_sends_one_return(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2)
        _open_return(sale_record, sale_return)
        sale_return.set_return_qty(0, 1).go_to_return_checkout()
        statuses = sale_return.complete_double_click()
        assert len(statuses) == 1, f"a double click sent {len(statuses)} return requests: {statuses}"

    @allure.story("TC-SALE-RT-17: a registered customer's return offers Cash or reduce-balance as the refund method")
    @allure.issue("BUG-SALE-059")
    def test_registered_customer_refund_method_choice(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2, customer=CUSTOMER)
        _open_return(sale_record, sale_return)
        sale_return.set_return_qty(0, 1).go_to_return_checkout()
        text = sale_return.page.locator("[role=dialog]:visible").last.inner_text()
        assert re.search(r"\bcash\b", text, re.I), f"no Cash refund option in the Return Checkout: {text[:400]!r}"
