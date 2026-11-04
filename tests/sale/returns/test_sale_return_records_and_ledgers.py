"""Sale Return cases that need other screens: search, Return Record, profit, Cash Closer and the Customer Ledger
(RT-02, 09, 11, 12, 13, 15, 18).

Each test completes a real 1-2 piece sale of TEST PRODUCT (walk-in, or a fresh registered customer) and returns part of it.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _return_top(sale_record, sale_return, qty: int = 1, index: int = 0) -> None:
    sale_return.open_from_record(sale_record.open(), index)
    sale_return.set_return_qty(0, qty).go_to_return_checkout()
    status, body = sale_return.complete_once()
    assert status is not None and status < 300, f"set-up return failed: {status} {body[:200]}"


def _expected_total(page) -> float:
    """'Total expected' of today's Cash Closer (all accounts)."""
    page.goto("/accounts/cash-closer")
    page.get_by_text("Total expected").first.wait_for(timeout=120_000)
    page.wait_for_timeout(4_000)
    m = re.search(r"Total expected\s*(-?)\s*Tk\s*([\d,]+(?:\.\d+)?)", page.locator("main").inner_text())
    assert m, "Total expected not found on the Cash Closer page"
    value = float(m.group(2).replace(",", ""))
    return -value if m.group(1) else value


def _expected_after(page, before: float, change: float, waits: int = 6) -> float:
    """Cash Closer total expected, re-read every 20 s (up to ``waits`` times) until it has moved by ``change``: tells a refund
    that is posted late from one that is never posted."""
    import time
    started = time.time()
    value = _expected_total(page)
    for _ in range(waits):
        if value == pytest.approx(before + change):
            break
        page.wait_for_timeout(20_000)
        value = _expected_total(page)
    print(f"CASH-CLOSER-LAG: total expected {before:g} -> {value:g} after {time.time() - started:.0f}s of reading")
    return value


@allure.epic("Sale")
@allure.feature("Sale Return")
class TestSaleReturnMore:

    @allure.story("TC-SALE-RT-02: the return search finds a walk-in sale by its invoice number; an unknown text finds none")
    @allure.issue("BUG-SALE-018")
    def test_search_finds_invoice(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=1)
        invoice = sale_record.open().top_row().sale_id
        options = sale_return.search_options(invoice)
        assert any(invoice in o for o in options), f"{invoice} not offered by the return search: {options}"
        assert sale_return.search_options("zzzqq9nomatch") == [], "an unknown text should offer nothing"

    @allure.story("TC-SALE-RT-09: a sale settled with 'Less & Sale' refunds the reduced price (Tk 40 a piece, not 50)")
    def test_less_adjustment_in_refund(self, sale, checkout, sale_record, sale_return, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)       # Tk 100
        sale.go_to_checkout()
        checkout.set_paid(80)
        checkout.complete_btn.click()
        status, body = checkout.settle("Less & Sale / Discount")
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        sale_return.open_from_record(sale_record.open(), 0)
        sale_return.set_return_qty(0, 1)
        assert sale_return.refund_preview() == pytest.approx(40.0), "the Tk 20 less must be shared over the pieces: 40 each"

    @allure.story("TC-SALE-RT-11: a return takes the returned units' profit out of the Sale Record Total Profit")
    def test_return_reduces_profit_tile(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2, price=60)
        before = sale_record.open_range(days=1).tiles()["profit"]
        _return_top(sale_record, sale_return, qty=1)
        after = sale_record.open_range(days=1).tiles()["profit"]
        assert before is not None and after is not None and after < before, f"Total Profit {before} -> {after} after a return"

    @allure.story("TC-SALE-RT-13: a walk-in refund lowers today's expected Cash Closer total by the refund")
    @allure.issue("BUG-SALE-009")
    def test_walk_in_refund_in_cash_closer(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2)                                    # Tk 100
        before = _expected_total(sale.page)
        _return_top(sale_record, sale_return, qty=1)                   # Tk 50 back
        after = _expected_after(sale.page, before, -50)
        assert after == pytest.approx(before - 50), f"Cash Closer total expected {before} -> {after} after a Tk 50 refund"

    @allure.story("TC-SALE-RT-12: a registered customer's cash refund lowers today's expected Cash Closer total")
    @allure.issue("BUG-SALE-009")
    def test_registered_refund_in_cash_closer(self, customers, sale, checkout, sale_record, sale_return, run_tag, default_config):
        name = f"QA RT Cash {run_tag}"
        customers.open().create(name)
        sell(sale, checkout, qty=2, customer=name)                     # Tk 100
        before = _expected_total(sale.page)
        _return_top(sale_record, sale_return, qty=1)
        after = _expected_after(sale.page, before, -50)
        assert after == pytest.approx(before - 50), f"Cash Closer total expected {before} -> {after} after a Tk 50 refund"

    @allure.story("TC-SALE-RT-15: Sale Return Record lists the return with its amount and its own return id")
    @allure.issue("BUG-SALE-011")
    def test_return_record_lists_return(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2)
        _return_top(sale_record, sale_return, qty=1)
        page = sale_return.page
        page.goto("/sale-return-record")
        rows = page.locator("main tbody tr.ant-table-row")
        rows.first.wait_for(state="visible", timeout=120_000)
        page.wait_for_timeout(2_000)
        top = " ".join(rows.first.inner_text().split())
        assert "Walk-in Customer" in top and "1 item" in top and "Tk 50.00" in top, f"top return row: {top}"
        assert not top.lstrip("#").startswith("SALE_"), f"the return carries a SALE id: {top}"

    @allure.story("TC-SALE-RT-18: a sale and its return appear in the registered customer's ledger")
    @allure.issue("BUG-SALE-007")
    def test_ledger_shows_sale_and_return(self, customers, sale, checkout, sale_record, sale_return, run_tag, default_config):
        name = f"QA RT Ledger {run_tag}"
        customers.open().create(name)
        sell(sale, checkout, qty=2, customer=name)
        invoice = sale_record.open().top_row().sale_id
        _return_top(sale_record, sale_return, qty=1)
        ledger = customers.ledger_text(name)
        assert invoice in ledger, f"the sale {invoice} is not in the ledger of {name}: {' '.join(ledger.split())[:400]}"
        assert re.search(r"return", ledger, re.I), "no return line in the ledger"
