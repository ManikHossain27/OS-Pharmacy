"""POS cart behaviour (no sale is completed): initial state, adding lines, line discounts, totals, delete and persistence.

Verified by hand 2026-10-27 (docs/SALE_MANAGEMENT.md, PC-01, PC-06, PC-11, PC-16, PC-17, PC-18).
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.conftest import PRODUCT, PRODUCT_2, PRODUCT_2_PRICE
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

TOL = 0.005


@allure.epic("Sale")
@allure.feature("POS cart")
class TestPosCart:

    @allure.story("TC-SALE-PC-01: an empty POS shows an empty cart with Hold and Checkout disabled")
    def test_initial_state(self, sale):
        assert sale.cart_count() == 0
        assert "Cart is empty" in sale.page.locator("main").inner_text()
        assert sale.cart_total() == 0.0
        assert sale.page.get_by_role("button", name="Hold Current Sale").is_disabled()
        assert sale.page.get_by_role("button", name="Go to Sale Checkout").is_disabled()

    @allure.story("TC-SALE-PC-06: a valid line is added and the cart total is quantity x price")
    def test_add_valid_line(self, sale):
        sale.add_line(term(PRODUCT), 3, price=50, named=PRODUCT)
        assert sale.cart_count() == 1
        assert abs(sale.cart_total() - 150.0) < TOL

    @allure.story("TC-SALE-PC-11: a % line discount lowers the line and the cart total")
    def test_line_discount_percent(self, sale):
        sale.add_line(term(PRODUCT), 2, price=100, discount_pct=10, named=PRODUCT)
        assert abs(sale.cart_total() - 180.0) < TOL

    @allure.story("TC-SALE-PC-17: the cart total is the sum of all lines")
    def test_multi_line_total(self, sale):
        if not sale.product_options(term(PRODUCT_2)):
            pytest.skip(f"second product {PRODUCT_2!r} not found - set QA_SALE_PRODUCT_2")
        sale.add_line(term(PRODUCT), 2, price=100, named=PRODUCT)
        sale.add_line(term(PRODUCT_2), 3, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        assert sale.cart_count() == 2
        assert abs(sale.cart_total() - (200 + 3 * PRODUCT_2_PRICE)) < TOL

    @allure.story("TC-SALE-PC-16: deleting a line removes it and the total returns to zero")
    def test_delete_line(self, sale):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        assert sale.cart_count() == 1
        sale.clear_cart()
        assert sale.cart_count() == 0
        assert sale.cart_total() == 0.0

    @allure.story("TC-SALE-PC-18: the cart survives a page reload")
    def test_cart_persists_across_reload(self, sale):
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.page.reload()
        sale.product_input.wait_for(state="attached", timeout=120_000)
        sale.page.wait_for_timeout(2_500)
        assert sale.cart_count() == 1, "the cart was lost on reload"
        assert abs(sale.cart_total() - 100.0) < TOL
