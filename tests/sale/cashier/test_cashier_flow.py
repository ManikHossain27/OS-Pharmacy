"""Separate Cashier flow (SRS 6): a salesperson sends the sale to the queue, the cashier approves it at /cashier.

Tests count the queue before and after, so leftovers in the queue do not matter; every test that queues a sale approves it
again (Complete Sale) so the queue is left as it was found. Cases that need a non-owner login (CA-08) stay blocked.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md, CA-xx).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

PRICE = 50


def _send(sale, checkout, qty: int = 2) -> None:
    """Sell ``qty`` pcs with Separate Cashier ON: the sale goes to the queue instead of completing."""
    sale.open()
    sale.add_line(term(PRODUCT), qty, price=PRICE, named=PRODUCT)
    sale.go_to_checkout()
    status, body = checkout.complete_once()
    assert status is not None and status < 300, f"sending the sale to the cashier failed: {status} {body[:200]}"


def _stock(sale) -> float:
    for text in sale.product_options(term(PRODUCT)):
        if PRODUCT.lower() in text.lower():
            m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*\|\s*pcs", text)
            assert m, f"no stock figure in the option: {text!r}"
            return float(m.group(1).replace(",", ""))
    raise AssertionError(f"{PRODUCT} not offered in the POS dropdown")


@allure.epic("Sale")
@allure.feature("Cashier")
class TestCashier:

    @allure.story("TC-SALE-CA-01: a sale sent to the queue shows in the queue and is not yet Paid in Sale Record")
    @allure.issue("BUG-SALE-021")
    def test_sent_sale_is_queued_not_paid(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        before = cashier.open().queue_count()
        _send(sale, checkout)
        try:
            assert cashier.open().queue_count() == before + 1, "the queue did not grow by one"
            top = sale_record.open().top_row()
            assert top.status != "Paid", f"a sale still waiting for the cashier is already {top.status!r} in Sale Record ({top.raw})"
        finally:
            cashier.open().complete()

    @allure.story("TC-SALE-CA-02: Complete Sale approves the queued sale, the queue shrinks and Sale Record shows it Paid")
    def test_approve_completes_sale(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        before = cashier.open().queue_count()
        _send(sale, checkout)
        assert cashier.open().queue_count() == before + 1
        sale_id = cashier.open_sale_id()
        toast = cashier.complete()
        assert "checked out" in toast.lower(), f"approval failed: {toast!r}"
        assert cashier.open().queue_count() == before, "the approved sale is still in the queue"
        top = sale_record.open().top_row()
        assert top.status == "Paid" and top.bill == pytest.approx(100.0), top.raw
        if sale_id:
            assert top.sale_id == sale_id, f"top Sale Record row {top.sale_id} is not the approved sale {sale_id}"

    @allure.story("TC-SALE-CA-07: stock is deducted as soon as the sale enters the queue")
    def test_stock_deducted_when_queued(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True, "stockQty": True})
        before = _stock(sale.open())
        _send(sale, checkout, qty=2)
        try:
            assert _stock(sale.open()) == before - 2, "the queued sale did not take its 2 pcs out of stock"
        finally:
            cashier.open().complete()

    @allure.story("TC-SALE-CA-09: /cashier opens, empty, while Separate Cashier is OFF")
    def test_queue_page_opens_when_feature_off(self, cashier, default_config):
        cashier.open()
        assert "queue is empty" in cashier.page.locator("main").inner_text().lower()

    @allure.story("TC-SALE-CA-10: a queued sale can still be approved after Separate Cashier is switched OFF")
    def test_queued_sale_survives_switching_off(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        before = cashier.open().queue_count()
        _send(sale, checkout)
        sale_config.apply({"separateCashier": False})
        assert cashier.open().queue_count() == before + 1, "the queued sale disappeared when the switch was turned OFF"
        toast = cashier.complete()
        assert "checked out" in toast.lower(), f"approval after switching OFF failed: {toast!r}"

    @allure.story("TC-SALE-CA-06: the cashier can reject / cancel a queued sale")
    @allure.issue("BUG-SALE-060")
    def test_queue_offers_reject(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        try:
            cashier.open()
            names = cashier.page.locator("main button:visible").all_inner_texts()
            assert any(re.search(r"reject|cancel|decline", n, re.I) for n in names), f"no reject / cancel action, buttons: {names}"
        finally:
            cashier.open().complete()

    @allure.story("TC-SALE-CA-12: the cashier changes the quantity of a queued sale through Edit Items; the approved sale has the new "
                  "quantity and total")
    def test_cashier_can_edit_quantity(self, sale, checkout, cashier, sale_record, sale_config):
        from pages.sale.sale_checkout_page import SaleCheckoutPage
        from pages.sale.sale_page import SalePage

        sale_config.apply({"separateCashier": True})
        _send(sale, checkout, qty=1)                                     # 1 pc at Tk PRICE goes to the queue
        page = cashier.page
        try:
            sale_id = cashier.open().open_sale_id()
            page.get_by_role("button", name="Edit Items").click()        # opens 'Edit Sale #SALE_...', the POS cart of that sale
            page.get_by_text(re.compile(r"Edit Sale")).first.wait_for(state="visible", timeout=60_000)
            edit = SalePage(page)
            page.locator("main tbody tr.ant-table-row").first.locator("td").last.locator("div:has(> svg), svg").first.click()
            edit.qty_input.wait_for(state="visible", timeout=15_000)
            page.wait_for_timeout(1_500)
            edit.qty_input.fill("3")
            page.get_by_role("button", name=re.compile("Save Changes|Add to Cart")).first.click()
            page.wait_for_timeout(2_500)
            assert edit.cart_total() == pytest.approx(3 * PRICE), f"the edited cart shows Tk {edit.cart_total():g}"
            page.get_by_role("button", name="Go to Sale Checkout").click()
            page.wait_for_url("**/sale/edit/checkout/**", timeout=60_000)
            edit_checkout = SaleCheckoutPage(page)
            edit_checkout.set_paid(3 * PRICE)                            # the paid amount keeps the old Tk PRICE until changed
            with page.expect_response(lambda r: r.request.method == "PUT" and "/sales/update/" in r.url, timeout=60_000) as info:
                page.get_by_role("button", name="Update Sale").click()
            assert info.value.status < 300, f"Update Sale failed: {info.value.status} {info.value.text()[:200]}"
            cashier.open().complete()
            row = next((r for r in sale_record.open().all_rows() if sale_id in r.raw), None)
            assert row and row.bill == pytest.approx(3 * PRICE), f"the approved sale {sale_id} should be 3 pcs, Tk {3 * PRICE}: {row.raw if row else 'not found'}"
        finally:
            queue = cashier.open()
            while queue.queue_count():                                     # leave the queue empty for the other tests
                queue.complete()
                queue = cashier.open()

    @allure.story("TC-SALE-CA-13: approving a queued sale produces the receipt")
    @allure.issue("BUG-SALE-050")
    def test_approval_generates_receipt(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        cashier.open()
        pdfs: list[str] = []
        cashier.page.on("response", lambda r: pdfs.append(r.url) if "pdf" in (r.headers.get("content-type") or "") else None)
        cashier.complete()
        cashier.page.wait_for_timeout(8_000)
        assert pdfs or cashier.page.locator("iframe").count(), "approval produced no receipt (no PDF response, no print iframe)"
