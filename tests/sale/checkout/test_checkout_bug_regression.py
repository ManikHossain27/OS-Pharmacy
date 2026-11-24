"""Regression tests for the High / Medium Sale bugs found on 2026-10-27 (docs/SALE_MANAGEMENT.md, BUG-SALE-0xx).

Each test asserts the CORRECT behaviour, so it fails while the bug exists (the repo's convention: ``allure.issue`` names the bug)
and turns green when it is fixed. Sales completed here are real; they sell 1-2 pieces of the configured product.
"""
from __future__ import annotations

import math

import json

import allure
import pytest

from tests.sale.conftest import BELOW_COST_PRICE, PRODUCT, PRODUCT_2, PRODUCT_2_PRICE

pytestmark = [pytest.mark.sale, pytest.mark.regression]

LOSS_LINE_DISCOUNT_PCT = 50   # TC-SALE-SC-16: a line discount large enough to take the price far below cost
PRICE = 50          # typed per-piece sale price; well above the product's batch cost
TOL = 0.005


def _term(name: str) -> str:
    return name.lower()


@allure.epic("Sale")
@allure.feature("Sale Checkout")
class TestCheckoutRegression:

    @allure.story("TC-SALE-CK-06 / TC-SALE-IV-10 / BUG-SALE-037: the overall discount (% or flat Tk) excludes line-discounted items "
                  "(answer 2)")
    @allure.issue("BUG-SALE-037")
    @pytest.mark.parametrize("overall,unit", [(10, "%"), (50, "Tk")], ids=["overall-10pct", "overall-50tk"])
    @pytest.mark.parametrize("line_first", [False, True], ids=["plain-first", "line-discounted-first"])
    def test_overall_discount_excludes_line_discounted_items(self, sale, checkout, default_config, overall, unit, line_first):
        if not sale.product_options(_term(PRODUCT_2)):
            pytest.skip(f"second product {PRODUCT_2!r} not found - set QA_SALE_PRODUCT_2")
        sale.open()

        def plain():                                                                     # no line discount: gets the overall discount
            sale.add_line(_term(PRODUCT_2), 2, price=PRODUCT_2_PRICE, named=PRODUCT_2)

        def lined():                                                                     # line discount 10 %: excluded
            sale.add_line(_term(PRODUCT), 2, price=PRICE, discount_pct=10, named=PRODUCT)

        for add in ((lined, plain) if line_first else (plain, lined)):                  # both orders of adding the two products
            add()
        assert sale.cart_count() == 2, f"expected 2 cart lines, got {sale.cart_count()}"
        sale.go_to_checkout()
        checkout.set_overall_discount(overall, unit=unit)
        s = checkout.summary()
        plain, lined = 2 * PRODUCT_2_PRICE, round(2 * PRICE * 0.9, 2)
        general = round(plain * overall / 100, 2) if unit == "%" else float(overall)
        assert abs(s["Discount Amount"] - general) < TOL and abs(s["Final Price"] - round(plain + lined - general)) <= 1, (
            f"overall {overall} {unit} must apply only to the Tk {plain:g} line without a line discount: expected General Discount "
            f"Tk {general:g}, Final about Tk {plain + lined - general:g} (the 10 %-discounted line stays Tk {lined:g}); summary={s}")

    @allure.story("TC-SALE-CK-46 / BUG-SALE-083: the paid amount the checkout fills in (Customer Paid = Final Price) is sent with the sale "
                  "- a walk-in sale completed without typing it is saved as Paid, not as a Due")
    @allure.issue("BUG-SALE-083")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_prefilled_paid_is_sent(self, sale, checkout, default_config):
        sale.add_line(_term(PRODUCT), 1, price=PRICE, named=PRODUCT)
        sent = {}
        checkout.page.on("request", lambda r: sent.update(body=r.post_data) if r.method == "POST" and "/sales/create/" in r.url else None)
        sale.go_to_checkout()                                       # no wait: a quick cashier clicks Complete Sale at once - 0.4 s after
        shown = checkout.paid_input.input_value()                   # opening no payment is sent, after 3 s it is (2026-11-23)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"sale failed: {status} {body[:200]}"
        saved = json.loads(body)
        payments = json.loads(sent.get("body") or "{}").get("payments")
        assert saved.get("paymentStatus") == "PAID" and not saved.get("dueAmount"), (
            f"Complete Sale clicked as soon as the checkout opened: Customer Paid showed {shown!r} (Due Tk 0) but the request carried "
            f"payments={payments}; the walk-in sale was saved as {saved.get('paymentStatus')} with Due Tk {saved.get('dueAmount')}")

    @allure.story("TC-SALE-CK-25 / TC-SALE-IV-12 / TC-SALE-NF-06 / BUG-SALE-022: double-clicking Complete Sale creates one sale")
    @allure.issue("BUG-SALE-022")
    def test_double_click_complete_creates_one_sale(self, sale, checkout, default_config):
        sale.add_line(_term(PRODUCT), 1, price=PRICE, named=PRODUCT)
        sale.go_to_checkout()
        statuses = checkout.complete_double_click()
        created = [s for s in statuses if s < 300]
        assert len(created) == 1, f"{len(created)} sales created by one double click: {statuses}"

    @allure.story("TC-SALE-SC-16 / BUG-SALE-023: Allow Loss Sale OFF also blocks a net price below cost reached through a line discount")
    @allure.issue("BUG-SALE-023")
    def test_line_discount_cannot_take_price_below_cost(self, sale, checkout, default_config):
        # control: a plain below-cost price (BELOW_COST_PRICE, under the batch cost) is blocked at checkout
        # control: a plain below-cost price (BELOW_COST_PRICE, under the batch cost) is blocked - in the cart (Go to Sale Checkout
        # disabled) or at Complete Sale (400 "below cost")
        sale.add_line(_term(PRODUCT), 1, price=BELOW_COST_PRICE, named=PRODUCT)
        if not sale.checkout_blocked():
            sale.go_to_checkout()
            status, body = checkout.complete_once()
            if status is not None and status < 300:
                pytest.skip(f"control sale at Tk {BELOW_COST_PRICE:g} was accepted - the product's cost is below that or Allow Loss Sale is ON")
            assert status == 400 and "below cost" in body.lower(), f"control not blocked as expected: {status} {body[:200]}"
        # a price just above the purchase price that a 50 % line discount takes well below it must be blocked as well
        sale.open().clear_cart()
        cost = sale.last_purchase_per_piece(_term(PRODUCT), named=PRODUCT)
        price = math.ceil(cost * 1.05 * 100) / 100                     # above cost; less 50 % it is about half the cost
        sale.open()
        sale.add_line(_term(PRODUCT), 1, price=price, discount_pct=LOSS_LINE_DISCOUNT_PCT, named=PRODUCT)
        assert sale.cart_count() == 1, f"the line at Tk {price:g} (cost Tk {cost:g}) was refused before its discount was applied"
        if sale.checkout_blocked():                                    # blocked in the cart
            return
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        if status is not None and status < 300 and json.loads(body).get("approximateProfit", 0) >= 0:
            pytest.skip(f"Tk {price:g} less {LOSS_LINE_DISCOUNT_PCT} % was still at or above the batch cost the server uses (profit "
                        f"{json.loads(body).get('approximateProfit')}): the case did not reach a loss")
        assert status == 400, f"a line discount bypassed the loss-sale rule: {status} {body[:200]}"

    @allure.story("TC-SALE-NF-03 / BUG-SALE-040: the server rejects a walk-in shortfall that carries no settlement choice")
    @allure.issue("BUG-SALE-040")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_server_rejects_walk_in_shortfall_without_settlement(self, sale, checkout, default_config):
        sale.add_line(_term(PRODUCT), 1, price=PRICE, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(PRICE)                                    # typed, so the request carries a payment row (see test_prefilled_paid_is_sent)

        def short_pay(route):
            body = json.loads(route.request.post_data)
            assert body.get("settlementType") in (None, ""), "the test expects no settlement choice in the request"
            assert body.get("payments"), f"the sale request carries no payment row: {body.get('payments')}"
            body["payments"][0]["amount"] = 1                       # pay Tk 1 of Tk 50, as a walk-in, with no settlement
            route.continue_(post_data=json.dumps(body))

        sale.page.route("**/sales/create/**", short_pay)
        try:
            status, body = checkout.complete_once()
        finally:
            try:
                sale.page.unroute("**/sales/create/**", short_pay)
            except Exception:
                pass                                                # the route is gone with the page when the request failed
        if status is not None and status < 300:                     # accepted: only right if the server settled it as Less & Sale itself
            sale_body = json.loads(body)
            saved = {k: sale_body.get(k) for k in ("finalPrice", "paidAmount", "dueAmount", "paymentStatus", "settlementType")}
            assert not sale_body.get("dueAmount") and str(sale_body.get("paymentStatus", "")).upper() != "DUE", (
                f"a walk-in sale paid Tk 1 of Tk {PRICE} with no settlement choice was saved with a Due (status {status}): {saved}")
            return
        assert status is not None and status >= 400, f"no response for the short-paid walk-in sale: {status} {body[:200]}"
