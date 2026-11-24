"""Checkout oracle tests: the figures on the checkout screen and in the saved sale follow the SRS formulas.

Final Price = Total Price - Discount + Round Off (rounded to the nearest taka, product-owner answer 1). Each test completes a real
walk-in sale of TEST PRODUCT at a typed price and compares the screen summary and the sale response (``totalPrice``,
``discountAmount``, ``roundOffAmount``, ``finalPrice``, ``paidAmount``, ``dueAmount``, ``paymentStatus``) with the expected numbers.
Verified by hand 2026-10-27..11-01 (docs/SALE_MANAGEMENT.md, CK-02..CK-09).
"""
from __future__ import annotations

import json

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

TOL = 0.005


def _open_checkout(sale, qty, price, discount_pct=None):
    sale.open()
    sale.add_line(term(PRODUCT), qty, price=price, discount_pct=discount_pct, named=PRODUCT)
    sale.go_to_checkout()


def _body(raw: str) -> dict:
    return json.loads(raw)


@allure.epic("Sale")
@allure.feature("Checkout oracle")
class TestCheckoutOracle:

    @allure.story("TC-SALE-CK-02: a walk-in sale paid in full completes with no Due")
    def test_walk_in_exact_payment(self, sale, checkout, default_config):
        _open_checkout(sale, 1, 50)
        s = checkout.summary()
        assert (s["Total Price"], s["Final Price"], s["Total Paid"], s["Due"]) == (50.0, 50.0, 50.0, 0.0), s
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        b = _body(raw)
        assert (b["finalPrice"], b["paidAmount"], b["dueAmount"], b["paymentStatus"]) == (50, 50, 0, "PAID")

    @allure.story("TC-SALE-CK-03: an overall discount in % comes off the total")
    def test_overall_discount_percent(self, sale, checkout, default_config):
        _open_checkout(sale, 2, 100)
        checkout.set_overall_discount(10)
        s = checkout.summary()
        assert abs(s["Discount Amount"] - 20.0) < TOL and abs(s["Final Price"] - 180.0) < TOL, s
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        b = _body(raw)
        assert (b["totalPrice"], b["discountAmount"], b["finalPrice"]) == (200, 20, 180)

    @allure.story("TC-SALE-CK-04: an overall discount in Tk comes off the total")
    def test_overall_discount_flat(self, sale, checkout, default_config):
        _open_checkout(sale, 1, 100)
        checkout.set_overall_discount(15, unit="Tk")
        s = checkout.summary()
        assert abs(s["Discount Amount"] - 15.0) < TOL and abs(s["Final Price"] - 85.0) < TOL, s
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        b = _body(raw)
        assert (b["discountAmount"], b["finalPrice"], b["dueAmount"]) == (15, 85, 0)

    @allure.story("TC-SALE-CK-07: Final Price is rounded to the nearest taka and the difference is the Round Off")
    def test_round_off_to_nearest_taka(self, sale, checkout, default_config):
        _open_checkout(sale, 1, 33.4)
        s = checkout.summary()
        assert abs(s["Round Off"] - (-0.40)) < TOL and abs(s["Final Price"] - 33.0) < TOL, s
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        b = _body(raw)
        assert abs(b["roundOffAmount"] - (-0.40)) < TOL and b["finalPrice"] == 33

    @allure.story("TC-SALE-CK-08: Final Price = Total Price - Discount + Round Off, and is a whole taka")
    def test_final_price_formula(self, sale, checkout, default_config):
        _open_checkout(sale, 1, 33.4)
        checkout.set_overall_discount(10)
        s = checkout.summary()
        assert abs(s["Discount Amount"] - 3.34) < TOL, s
        assert abs(s["Final Price"] - (s["Total Price"] - s["Discount Amount"] + s["Round Off"])) < TOL, s
        assert s["Final Price"] == round(s["Final Price"]), f"Final Price is not a whole taka: {s}"
        assert s["Final Price"] == 30.0, s

    @allure.story("TC-SALE-CK-09: a walk-in who pays less settles the shortfall as 'Less & Sale' and the bill is cut to what was paid")
    def test_walk_in_underpay_less_and_sale(self, sale, checkout, default_config):
        _open_checkout(sale, 1, 50)
        checkout.set_paid(40)
        status, _ = checkout.complete_once()
        assert status is None, "no settlement dialog: a request was sent for a short payment"
        status, raw = checkout.settle("Less & Sale")
        assert status == 201, f"{status} {raw[:200]}"
        b = _body(raw)
        assert (b["totalPrice"], b["finalPrice"], b["paidAmount"], b["dueAmount"], b["paymentStatus"]) == (50, 40, 40, 0, "PAID")
        # the waived Tk 10 is recorded as the settlement type (older builds booked it as discountAmount = 10)
        assert b.get("settlementType") == "LESS" or b["discountAmount"] == 10, f"the shortfall is not recorded: {b.get('settlementType')!r}, discountAmount {b['discountAmount']}"
