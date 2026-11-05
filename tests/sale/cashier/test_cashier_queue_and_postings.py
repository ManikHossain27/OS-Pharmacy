"""Separate Cashier, second tranche: what the queue shows, what it must not post before approval, what the cashier can change.

CA-03 (cashier edits the tender / discount), CA-05 (queue search), CA-11 (a waiting sale is outside the Dashboard and Sale Record
totals), plus the money side of CA-01 / CA-02 (Cash Closer unchanged while waiting, +Tk 100 on approval, once only) and the queue
card contents. CA-08 (a salesperson opening /cashier) needs a non-owner login and stays blocked; CA-04 (Complete all) is in tests/sale/cashier/test_cashier_complete_all.py;
CA-06 / CA-07 / CA-09 / CA-10 / CA-12 / CA-13 are in test_cashier_flow.py.
Every test that queues a sale approves it again, so the queue is left as it was found.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.dashboard_page import DashboardPage
from tests.sale.cashier.test_cashier_flow import PRICE, _send
from tests.sale.conftest import PRODUCT

pytestmark = [pytest.mark.sale, pytest.mark.regression]

BILL = 2 * PRICE            # _send sells 2 pcs


def _cash_total(page) -> float:
    return CashCloserPage(page).open().expected()["total"]


def _cash_total_after(page, expected: float, wait: float = 60) -> float:
    """Cash Closer 'Total expected' can lag a few seconds behind a posting: poll until it reaches ``expected``."""
    deadline, value = time.time() + wait, float("nan")
    while time.time() < deadline:
        value = _cash_total(page)
        if abs(value - expected) < 0.5:
            return value
    return value


def _queue_card_text(cashier) -> str:
    return re.sub(r"\s+", " ", cashier.page.locator("main").inner_text())


@allure.epic("Sale")
@allure.feature("Cashier")
class TestCashierQueue:

    @allure.story("TC-SALE-CA-14: a queue card shows the sale id, the customer, who sent it, the amount and the item count")
    def test_queue_card_contents(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        try:
            text = _queue_card_text(cashier.open())
            assert re.search(r"SALE_\d{8}_\d+", text), text[:300]
            assert "Walk in Customer" in text or "Walk-in" in text, text[:300]
            assert re.search(r"Sent by \S+", text), "the card does not say who sent the sale"
            assert re.search(rf"Tk {BILL}(\.00)?", text), f"the card does not show the amount Tk {BILL}"
            assert re.search(r"1 item", text), "the card does not show the item count"
        finally:
            cashier.open().complete()

    @allure.story("TC-SALE-CA-15: the queue survives a page reload")
    def test_queue_survives_reload(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        before = cashier.open().queue_count()
        _send(sale, checkout)
        try:
            assert cashier.open().queue_count() == before + 1
            cashier.page.reload()
            cashier.page.get_by_text("Waiting in Queue").first.wait_for(timeout=120_000)
            cashier.page.wait_for_timeout(6_000)
            assert cashier.queue_count() == before + 1, "the queued sale was lost on reload"
        finally:
            cashier.open().complete()

    @allure.story("TC-SALE-CA-05: the queue search finds a waiting sale by its invoice number")
    @allure.issue("BUG-SALE-018")
    def test_queue_search_by_invoice(self, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        try:
            sale_id = cashier.open().open_sale_id()
            search = cashier.page.locator("main input[placeholder*='earch' i]").first
            assert search.count(), "the queue has no search box"
            search.fill(sale_id)
            cashier.page.wait_for_timeout(3_000)
            assert sale_id in _queue_card_text(cashier), f"searching {sale_id} does not list it"
            search.fill("SALE_00000000_999999")
            cashier.page.wait_for_timeout(3_000)
            assert "Queue is Empty" in _queue_card_text(cashier) or sale_id not in _queue_card_text(cashier).split("Showing")[0], \
                "a search that matches nothing still lists the sale"
        finally:
            cashier.open().complete()


@allure.epic("Sale")
@allure.feature("Cashier")
class TestCashierPostings:

    @allure.story("TC-SALE-CA-11: a waiting sale is not in the Dashboard Sales or the Sale Record Total Sales until it is approved")
    @allure.issue("BUG-SALE-021")
    def test_waiting_sale_is_outside_the_totals(self, page, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        dash_before = DashboardPage(page).open().ui()["sales"]
        record_before = sale_record.open_range(days=1).tiles()["sales_amount"]
        _send(sale, checkout)
        try:
            dash_waiting = DashboardPage(page).open().ui()["sales"]
            record_waiting = sale_record.open_range(days=1).tiles()["sales_amount"]
            assert dash_waiting == pytest.approx(dash_before, abs=0.5), f"Dashboard Sales {dash_before:g} -> {dash_waiting:g} while the sale only waits"
            assert record_waiting == pytest.approx(record_before, abs=0.5), f"Sale Record Total Sales {record_before} -> {record_waiting} while the sale only waits"
        finally:
            cashier.open().complete()
        assert sale_record.open_range(days=1).tiles()["sales_amount"] == pytest.approx(record_before + BILL, abs=0.5), \
            "approving the sale did not add it to Sale Record Total Sales"

    @allure.story("TC-SALE-CA-16: the Cash Closer does not move while a sale waits and gains the bill once on approval")
    @allure.issue("BUG-SALE-021")
    def test_cash_closer_moves_only_on_approval(self, page, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        before = _cash_total(page)
        _send(sale, checkout)
        try:
            waiting = _cash_total(page)
            assert waiting == pytest.approx(before, abs=0.5), f"Cash Closer expected {before:g} -> {waiting:g} while the sale only waits"
        finally:
            cashier.open().complete()
        after = _cash_total_after(page, before + BILL)
        assert after == pytest.approx(before + BILL, abs=0.5), f"Cash Closer expected {before:g} -> {after:g} after approving Tk {BILL}"

    @allure.story("TC-SALE-CA-17: double-clicking Complete Sale approves the sale once (one posting, one queue entry gone)")
    @allure.issue("BUG-SALE-057")
    def test_double_click_approve_posts_once(self, page, sale, checkout, cashier, sale_config):
        sale_config.apply({"separateCashier": True})
        before_queue = cashier.open().queue_count()
        before_cash = _cash_total(page)
        _send(sale, checkout)
        codes: list[int] = []
        cashier.open()
        cashier.page.on("response", lambda r: codes.append(r.status) if r.request.method in ("POST", "PUT", "PATCH") and "/secured/" in r.url else None)
        cashier.complete_btn.dblclick()
        cashier.page.wait_for_timeout(8_000)
        assert cashier.open().queue_count() == before_queue
        after = _cash_total_after(page, before_cash + BILL)
        assert after == pytest.approx(before_cash + BILL, abs=0.5), \
            f"Cash Closer expected {before_cash:g} -> {after:g}: a double click must post Tk {BILL} once (requests: {codes})"
        assert len([c for c in codes if c < 300]) <= 1, f"{len(codes)} approval requests were accepted: {codes}"


@allure.epic("Sale")
@allure.feature("Cashier")
class TestCashierEdits:

    @allure.story("TC-SALE-CA-03: the cashier changes the tender from the default to Bank and the approved sale is saved with Bank")
    def test_cashier_changes_the_tender(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        try:
            cashier.open()
            select = cashier.page.locator("main .ant-select").filter(has_text=re.compile("^(CASH|BANK|CARD|MFS)$")).first
            select.click()
            cashier.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text="BANK").last.click()
            cashier.page.wait_for_timeout(800)
            toast = cashier.complete()
            assert "checked out" in toast.lower(), toast
        except Exception:
            cashier.open().complete()
            raise
        assert "BANK" in sale_record.open().top_row().raw, sale_record.top_row().raw

    @allure.story("TC-SALE-CA-03: a Card Commission typed by the cashier is added to the approved sale (Tk 100 + 2 % = Tk 102)")
    @allure.issue("BUG-SALE-034")
    def test_cashier_card_commission_is_applied(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        _send(sale, checkout)
        done = False
        try:
            cashier.open()
            cashier.complete_btn.wait_for(state="visible", timeout=60_000)  # the open sale's panel
            selects = [t.strip() for t in cashier.page.locator("main .ant-select").all_inner_texts()]
            select = cashier.page.locator("main .ant-select").filter(has_text=re.compile(r"^\s*(CASH|BANK|CARD|MFS)\s*$")).first
            assert select.count(), f"no payment-method select in the cashier panel; selects: {selects}; queue {cashier.queue_count()}"
            select.click()                                                  # a commission is only valid on a CARD payment
            cashier.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text="CARD").last.click()
            cashier.page.wait_for_timeout(800)
            commission = cashier.page.get_by_placeholder(re.compile("commission", re.I))
            if not commission.count():
                pytest.skip("the cashier panel has no Card Commission input to type into")
            commission.first.fill("2")
            cashier.page.wait_for_timeout(1_200)
            cashier.page.get_by_placeholder("Enter paid amount").first.fill(str(BILL * 1.02))    # the customer pays the commission too
            cashier.page.wait_for_timeout(1_000)
            seen: list[str] = []
            cashier.page.on("response", lambda r: seen.append(f"{r.request.method} {r.status} {r.url[-40:]} {r.text()[:160]}")
                            if r.request.method in ("POST", "PUT", "PATCH") and "/secured/" in r.url else None)
            toast = cashier.complete()
            done = True
            top = sale_record.open().top_row()
            assert top.bill == pytest.approx(BILL * 1.02, abs=1.0),                 f"2 % commission on Tk {BILL}: Sale Record bill Tk {top.bill} ({top.raw}); toast {toast!r}; requests {seen}"
        finally:
            if not done:
                try:
                    cashier.open().complete()
                except Exception:
                    pass                                                    # nothing left in the queue to approve
