"""Hold sale (HS-02..HS-04, HS-06..HS-09): a cart can be parked, listed, resumed exactly and deleted.

The Hold List belongs to the pharmacy, so every test empties it before and after (``holds`` fixture). Lines are TEST PRODUCT at a
typed price; only HS-04 completes a real 1-piece sale. Verified by hand 2026-10-27/11-01 (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

TOL = 0.005


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@pytest.fixture()
def holds(sale):
    """The POS with an empty Hold List; the list is emptied again afterwards."""
    sale.clear_holds()
    yield sale
    try:
        sale.open().clear_holds()
    except Exception:
        pass


def _add(sale, qty, price, discount_pct=None):
    sale.add_line(term(PRODUCT), qty, price=price, discount_pct=discount_pct, named=PRODUCT)


@allure.epic("Sale")
@allure.feature("Hold sale")
class TestHold:

    @allure.story("TC-SALE-HS-02/03: a cart is held without a note, then resumed with its line, quantity, price and discount")
    def test_hold_and_resume_restores_the_cart(self, holds):
        _add(holds, 3, 50, discount_pct=10)
        assert abs(holds.cart_total() - 135.0) < TOL
        assert holds.hold_current() == 1, "one click on Hold Current Sale must create exactly one hold"
        assert holds.cart_count() == 0, "the cart should be empty after Hold"
        holds.resume_hold(0)
        assert holds.hold_count() == 0, "a resumed hold should leave the Hold List"
        assert holds.cart_count() == 1
        assert abs(holds.cart_total() - 135.0) < TOL
        assert "3 pc" in _flat(holds.page.locator("main tbody tr.ant-table-row").first.inner_text())

    @allure.story("TC-SALE-HS-09: Hold Current Sale is disabled for an empty cart")
    def test_hold_disabled_for_empty_cart(self, holds):
        assert holds.cart_count() == 0
        assert holds.page.get_by_role("button", name="Hold Current Sale").is_disabled()

    @allure.story("TC-SALE-HS-04: another sale can be completed while a cart is held, and the held cart is intact afterwards")
    def test_sell_while_held_then_resume(self, holds, checkout):
        _add(holds, 1, 50)
        assert holds.hold_current() == 1
        sell(holds, checkout, qty=1, price=60)
        holds.open()
        assert holds.hold_count() == 1, "completing another sale must not touch the hold"
        holds.resume_hold(0)
        assert holds.cart_count() == 1 and abs(holds.cart_total() - 50.0) < TOL

    @allure.story("TC-SALE-HS-06: deleting a held sale asks for confirmation; 'Keep it' keeps it, 'Yes, delete' removes it")
    def test_delete_held_sale_with_confirmation(self, holds):
        _add(holds, 1, 50)
        assert holds.hold_current() == 1
        holds.delete_hold(0, confirm=False)
        assert holds.hold_count() == 1, "'Keep it' must keep the hold"
        holds.delete_hold(0, confirm=True)
        assert holds.hold_count() == 0

    @allure.story("TC-SALE-HS-07: three holds are listed and each can be resumed on its own")
    def test_multiple_holds_resume_independently(self, holds):
        for qty in (1, 2, 3):
            _add(holds, qty, 50)
            holds.hold_current()
        assert holds.hold_count() == 3
        holds.resume_hold(containing="Tk 100")
        assert holds.hold_count() == 2
        assert holds.cart_count() == 1 and abs(holds.cart_total() - 100.0) < TOL

    @allure.story("TC-SALE-HS-08: holding from the checkout screen returns to the POS and keeps the overall discount")
    def test_hold_from_checkout_keeps_discount(self, holds, checkout):
        _add(holds, 2, 100)
        holds.go_to_checkout()
        checkout.set_overall_discount(10)
        assert holds.hold_current() == 1
        assert holds.page.url.rstrip("/").endswith("/sale"), holds.page.url
        holds.resume_hold(0)
        holds.go_to_checkout()
        checkout.page.wait_for_timeout(2_000)
        assert abs(checkout.summary()["Discount Amount"] - 20.0) < TOL, checkout.summary()
