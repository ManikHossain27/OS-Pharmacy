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

    @allure.story("TC-SALE-CA-12: the cashier can change the quantity of a queued sale")
    @allure.issue("BUG-SALE-045")
    def test_cashier_can_edit_quantity(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        try:
            cashier.open()
            qty_controls = cashier.page.locator("main input[placeholder*='uantity' i], main input[placeholder*='qty' i], main #qty")
            assert qty_controls.count() > 0, "the cashier panel has no quantity control"
        finally:
            cashier.open().complete()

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
