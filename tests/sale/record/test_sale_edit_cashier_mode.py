"""Sale Edit with Separate Cashier ON (product-owner answer 16), SR-40..SR-44, and the below-cost rule on edited lines (SC-37, SC-41).

Answer 16: with Cashier Mode ON a user with Sale Edit permission may add / remove products, change quantities and apply discounts,
but may NOT change the paid amount in Edit Sale Checkout: the earlier payment stays and is shown as 'Customer Paid' with its method
(Cash, Card, MFS...). Only the Cashier changes the paid amount, on the Cashier screen.
"""
from __future__ import annotations

import re

import allure
import pytest

from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json
from pages.settings.sale_config_page import TOGGLES
from tests.sale.conftest import PRODUCT, PRODUCT_2, PRODUCT_2_PRICE
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _queue_and_approve(sale, checkout, cashier, qty=2, price=50, method="CASH") -> int:
    """A walk-in sale sent to the cashier queue and approved there; returns the sale id."""
    sale.open()
    sale.clear_cart()
    sale.add_line(term(PRODUCT), qty, price=price, named=PRODUCT)
    sale.go_to_checkout()
    if method != "CASH":
        checkout.set_tender(0, method)
    checkout.set_paid(qty * price)
    status, body = checkout.complete_once()
    assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
    pk = body_json(body)["id"]
    queue = cashier.open()
    assert queue.queue_count(), "the sale did not reach the cashier queue"
    queue.complete()
    return pk


def _empty_queue(cashier) -> None:
    queue = cashier.open()
    while queue.queue_count():
        queue.complete()
        queue = cashier.open()


@pytest.fixture()
def cashier_on(sale_config, cashier):
    sale_config.apply({**{t: False for t in TOGGLES}, "retail": True, "separateCashier": True})
    yield
    _empty_queue(cashier)


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


@allure.epic("Sale")
@allure.feature("Sale Edit - Cashier Mode")
class TestSaleEditCashierOn:

    @allure.story("TC-SALE-SR-40: Cashier Mode ON - Edit Sale lets the user change a quantity, add and remove a product and apply a "
                  "line discount; Update Sale saves the new items (TEST PRODUCT 4 pcs less 50 % = Tk 100, the amount already paid)")
    def test_edit_items_allowed(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        pk = _queue_and_approve(sale, checkout, cashier)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=4, discount_pct=50)                       # Tk 100: equal to the paid amount, no settlement needed
        edit.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        assert edit.line_count() == 2, "the second product was not added"
        idx = next(i for i in range(edit.line_count()) if PRODUCT_2.lower() in edit.rows().nth(i).inner_text().lower())
        edit.remove_line(idx)
        assert edit.line_count() == 1, "the added product could not be removed"
        edit.to_checkout()
        status, body = edit.update()
        assert status is not None and status < 300, f"Update Sale failed: {status} {body[:300]}"
        after = api.sale(pk)
        items = [(i["productName"], i["qty"]) for i in after["items"]]
        assert items == [(PRODUCT, 4)] and after["finalPrice"] == pytest.approx(100), f"items {items}, final {after['finalPrice']}"

    @allure.story("TC-SALE-SR-41: Cashier Mode ON - the Customer Paid amount cannot be edited in Edit Sale Checkout")
    def test_paid_box_locked(self, sale, checkout, cashier, sale_record, edit, cashier_on):
        _queue_and_approve(sale, checkout, cashier)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        assert not edit.paid_box_editable(), "the Customer Paid box is editable in Edit Sale Checkout with Cashier Mode ON"

    @allure.story("TC-SALE-SR-42: Cashier Mode ON - Edit Sale Checkout shows the earlier payment as 'Customer Paid' with its method")
    @pytest.mark.parametrize("method", ["CASH", "CARD"])
    def test_customer_paid_and_method_shown(self, sale, checkout, cashier, sale_record, edit, cashier_on, method):
        _queue_and_approve(sale, checkout, cashier, method=method)
        edit.open_from_record(sale_record.open())
        edit.to_checkout()
        text = edit.checkout_text()
        box = edit.page.get_by_placeholder("Enter paid amount").first
        shown = box.input_value() if box.count() else ""
        assert "Customer Paid" in text, "no 'Customer Paid' on the Edit Sale Checkout"
        assert re.search(r"\b100(\.00)?\b", shown + " " + text.split("Customer Paid", 1)[1][:120]), \
            f"the earlier Tk 100 is not shown as Customer Paid: {text.split('Customer Paid', 1)[1][:120]!r} / box {shown!r}"
        assert method in text.split("Customer Paid", 1)[1][:160].upper(), \
            f"the payment method {method} is not shown with Customer Paid: {text.split('Customer Paid', 1)[1][:160]!r}"

    @allure.story("TC-SALE-SR-43: Cashier Mode ON - an edit that raises the bill (2 -> 3 pcs) keeps the earlier payment (paid Tk 100, CASH)")
    def test_paid_amount_kept(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        pk = _queue_and_approve(sale, checkout, cashier)
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        status, body = edit.update(settle=("Due & Sale",))              # never 'Less & Sale': that would discount the rest away
        assert status is not None and status < 300,             f"the edit could not be saved with the paid amount kept (the rest left for the cashier): {status} {body[:300]}"
        after = api.sale(pk)
        paid = lambda s: [(p["paymentMethod"]["name"], p["amount"]) for p in s["payments"] if not p.get("cancelled")]   # noqa: E731
        assert after["paidAmount"] == pytest.approx(100) and paid(after) == paid(before), \
            f"payments {paid(before)} -> {paid(after)}, paid {after['paidAmount']}"

    @allure.story("TC-SALE-SR-44: Cashier Mode ON - after an edit raises the bill the Cashier screen offers the sale and the cashier "
                  "collects the rest (paid 100 -> 150)")
    def test_cashier_collects_after_edit(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        pk = _queue_and_approve(sale, checkout, cashier)
        number = api.sale(pk)["saleNumber"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        status, body = edit.update(settle=("Due & Sale",))
        assert status is not None and status < 300, f"the edit was not saved: {status} {body[:300]}"
        queue = cashier.open()
        assert number in queue.page.locator("main").inner_text(), f"the edited sale {number} is not on the Cashier screen (queue {queue.queue_count()})"
        queue.page.get_by_placeholder("Enter paid amount").first.fill("150")
        queue.page.wait_for_timeout(1_000)
        queue.complete()
        assert api.sale(pk)["paidAmount"] == pytest.approx(150)


@allure.epic("Sale")
@allure.feature("Sale Edit - below cost")
class TestEditBelowCost:

    @allure.story("TC-SALE-SC-37: Allow Loss Sale OFF - editing a POS cart line to a 100 % discount cannot take the sale below cost")
    def test_pos_line_edit_below_cost(self, sale, checkout, default_config):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        SaleEditPage(sale.page).edit_line(0, discount_pct=100)
        if sale.checkout_blocked():
            return
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status >= 400 and "cost" in body.lower(), f"a 100 % discount line was sold: {status} {body[:200]}"

    @allure.story("TC-SALE-SC-41: Allow Loss Sale OFF, Cashier ON - Edit Items in the cashier drawer cannot take a queued sale below cost")
    def test_cashier_edit_items_below_cost(self, sale, checkout, cashier, sale_record, api, cashier_on):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(50)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        page = cashier.open().page
        page.get_by_role("button", name="Edit Items").click()
        page.get_by_text(re.compile(r"Edit Sale")).first.wait_for(state="visible", timeout=60_000)
        edit = SaleEditPage(page)
        edit.rows().first.wait_for(state="visible", timeout=60_000)
        page.wait_for_timeout(2_000)
        edit.edit_line(0, discount_pct=100)
        if not edit.save_blocked():
            edit.to_checkout().set_paid(0)
            status, body = edit.update()
            assert status is None or status >= 400, f"the queued sale was updated to a 100 % discount: {status} {body[:200]}"
        assert api.sale(pk)["finalPrice"] == pytest.approx(50), "the queued sale went below cost"
