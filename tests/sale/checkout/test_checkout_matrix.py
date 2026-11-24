"""Walk-in sale matrix: line (inline) discount x general discount x payment, in Retail and Wholesale mode.

Every case completes a real walk-in sale of TEST PRODUCT (2 pcs at a typed price of Tk 100 = Tk 200, so the typed price differs from
the product's list price), then compares the checkout summary and the sale response with the expected figures, and Sale Details with
the typed price. The general (overall) discount must not apply to a line that already has its own discount (SRS): with a single discounted line the app
switches the box off ("Not available"). The mixed case, a discounted and a plain line, is BUG-SALE-037 in test_checkout_bug_regression.py.
Payment: exact; less than the Final Price (a walk-in settles with 'Less & Sale', the bill is cut to what was paid); more than the
Final Price ('Profit & Sale': the extra is treated as profit of the sale - status Paid, Due 0, never an Advance).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import json
import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

QTY, PRICE = 2, 100          # Tk 200 before discounts

# id, line discount (value, unit), general discount (value, unit), expected Final Price, bug
DISCOUNTS = [
    ("none", None, None, 200, None),
    ("line-pct", (10, "%"), None, 180, None),
    ("line-flat", (30, "Tk"), None, 170, None),
    ("general-pct", None, (10, "%"), 180, None),
    ("general-flat", None, (25, "Tk"), 175, None),
    ("line-pct+general-pct", (10, "%"), (10, "%"), 180, None),      # every item has its own discount: the general discount is switched off
    ("line-flat+general-flat", (30, "Tk"), (25, "Tk"), 170, None),
]


def _to_checkout(sale, checkout, line, general):
    sale.open()
    kw = {}
    if line and line[1] == "%":
        kw["discount_pct"] = line[0]
    if line and line[1] == "Tk":
        kw["discount_flat"] = line[0]
    sale.add_line(term(PRODUCT), QTY, price=PRICE, named=PRODUCT, **kw)
    sale.go_to_checkout()
    if general and line:
        # the only line already has its own discount, so the general discount must not apply: the app switches the box off
        box = sale.page.get_by_placeholder("Not available")
        assert box.count() and box.first.is_disabled(), "the general discount stayed usable although every item has its own discount"
        assert "applies only to items without one" in sale.page.locator("main").inner_text()
    elif general:
        checkout.set_overall_discount(general[0], unit=general[1])


def _details(sale_record) -> str:
    return re.sub(r"\s+", " ", sale_record.open().open_details(0).details_text())


@allure.epic("Sale")
@allure.feature("Checkout matrix")
class TestWalkInDiscountMatrix:

    @allure.story("TC-SALE-CK-33: walk-in sale, exact payment - every line / general discount combination gives the expected Final Price")
    @pytest.mark.parametrize("line,general,final,bug", [pytest.param(l, g, f, b, id=i) for i, l, g, f, b in DISCOUNTS])
    def test_discount_combinations_exact_payment(self, sale, checkout, sale_record, default_config, line, general, final, bug):
        if bug:
            allure.dynamic.issue(bug)
        _to_checkout(sale, checkout, line, general)
        summary = checkout.summary()
        assert summary["Final Price"] == pytest.approx(final, abs=0.01), f"screen Final Price {summary['Final Price']}, expected {final} ({summary})"
        assert summary["Total Paid"] == pytest.approx(final, abs=0.01) and summary["Due"] == 0
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["finalPrice"], body["paidAmount"], body["dueAmount"], body["paymentStatus"]) == (final, final, 0, "PAID"), body
        assert f"Sale/pc Tk {PRICE:.2f}" in _details(sale_record), "the typed sale price is not what Sale Details shows"

    @allure.story("TC-SALE-CK-34: walk-in pays LESS than the Final Price after a discount - 'Less & Sale' cuts the bill to the payment")
    @pytest.mark.parametrize("line,general,final", [((10, "%"), None, 180), (None, (25, "Tk"), 175)], ids=["line-pct", "general-flat"])
    def test_less_payment_after_discount(self, sale, checkout, default_config, line, general, final):
        _to_checkout(sale, checkout, line, general)
        paid = final - 30
        checkout.set_paid(paid)
        status, _ = checkout.complete_once()
        assert status is None, "a request was sent for a short payment without asking how to settle it"
        status, raw = checkout.settle("Less & Sale")
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["finalPrice"], body["paidAmount"], body["dueAmount"], body["paymentStatus"]) == (paid, paid, 0, "PAID"), body

    @allure.story("TC-SALE-CK-35: walk-in pays MORE than the Final Price after a discount - 'Profit & Sale' treats the extra as profit: Overpaid, Due 0, no Advance")
    @allure.issue("BUG-SALE-008")
    @pytest.mark.parametrize("line,general,final", [((10, "%"), None, 180), (None, (25, "Tk"), 175)], ids=["line-pct", "general-flat"])
    def test_more_payment_after_discount(self, sale, checkout, default_config, line, general, final):
        _to_checkout(sale, checkout, line, general)
        paid = final + 20
        checkout.set_paid(paid)
        status, _ = checkout.complete_once()
        assert status is None, "a request was sent for an overpayment without asking what to do with the extra"
        status, raw = checkout.settle("Profit & Sale")
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["finalPrice"], body["dueAmount"]) == (final, 0), body
        # product owner (2026-11-23): a walk-in overpayment settled as Profit & Sale is Overpaid, never an Advance
        assert body["paymentStatus"] == "OVERPAID", f"the extra Tk 20 must be profit, not an advance: payment status {body['paymentStatus']!r} ({body})"


@allure.epic("Sale")
@allure.feature("Checkout matrix")
class TestWholesaleSale:

    @allure.story("TC-SALE-CK-36: a Wholesale-mode sale of pieces with a typed price and a 10 % line discount completes with the right figures")
    def test_wholesale_piece_sale_with_discount(self, sale, checkout, sale_record, default_config):
        default_config.apply({"retail": False})
        _to_checkout(sale, checkout, (10, "%"), None)
        assert checkout.summary()["Final Price"] == pytest.approx(180.0, abs=0.01)
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["finalPrice"], body["paidAmount"], body["dueAmount"]) == (180, 180, 0), body
        assert f"Sale/pc Tk {PRICE:.2f}" in _details(sale_record)

    @allure.story("TC-SALE-CK-37: a Wholesale-mode sale of one box at a typed box price and a Tk 50 line discount completes with the right figures")
    def test_wholesale_box_sale_with_flat_discount(self, sale, checkout, default_config):
        default_config.apply({"retail": False})
        sale.open()
        sale.add_line(term(PRODUCT), 1, unit="box", price=500, discount_flat=50, named=PRODUCT)
        sale.go_to_checkout()
        assert checkout.summary()["Final Price"] == pytest.approx(450.0, abs=0.01)
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["finalPrice"], body["paidAmount"], body["dueAmount"]) == (450, 450, 0), body
