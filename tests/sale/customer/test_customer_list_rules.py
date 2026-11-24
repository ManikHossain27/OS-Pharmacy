"""Customer List cases not covered by test_customer_flows.py / test_customer_loyalty.py (CU-11, 14, 15, 16, 18, 20, 21, 22).

Reads the list through URL parameters (``size``, ``page``, ``balanceFilter=DUE|ADVANCE``, ``searchKey``). New customers are
named ``QA CU ... <run_tag>``. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today
(docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from pages.sale.customer_page import unique_phone

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _pay(customers, name: str, amount, method: str = "CASH", ptype: str | None = None):
    customers.open().search(name)
    customers.open_payment_form(name).fill_payment(amount, method, ptype)
    return customers.confirm_payment()


@allure.epic("Sale")
@allure.feature("Customer")
class TestCustomerList:

    @allure.story("TC-SALE-CU-15: the Due and Advance tabs list only those customers and their counts equal the tab badges")
    def test_balance_tabs(self, customers):
        customers.open()
        due, advance = customers.chip_count("Due"), customers.chip_count("Advance")
        customers.click_chip("Due")
        assert customers.footer_total() == due, f"Due tab says {due}, list says {customers.footer_total()}"
        texts = customers.page.locator("main tbody tr.ant-table-row").all_inner_texts()
        assert all("Due" in t for t in texts), "a non-Due customer is listed under the Due tab"
        customers.click_chip("Advance")
        assert customers.footer_total() == advance
        texts = customers.page.locator("main tbody tr.ant-table-row").all_inner_texts()
        assert all("Advance" in t for t in texts), "a non-Advance customer is listed under the Advance tab"

    @allure.story("TC-SALE-CU-15: Reset Filters / the All tab bring the full list back")
    def test_all_tab_restores_list(self, customers):
        customers.open()
        total = customers.chip_count("All")
        customers.click_chip("Due").click_chip("All")
        assert customers.footer_total() == total

    @allure.story("TC-SALE-CU-16: page sizes 10 / 20 / 50, pages do not overlap and the last page holds the rest")
    @allure.issue("BUG-SALE-065")
    def test_paging(self, customers):
        customers.open_list(size=10, page_no=1)
        total = customers.footer_total()
        if total < 21:
            pytest.skip(f"only {total} customers; paging needs at least 21")
        p1 = customers.row_phones()
        p2 = customers.open_list(size=10, page_no=2).row_phones()
        assert len(p1) == 10 and len(p2) == 10 and not set(p1) & set(p2), (
            f"pages 1 and 2 overlap or are not full: page 1 has {len(p1)} rows, page 2 has {len(p2)}, shared {sorted(set(p1) & set(p2))}, total {total}")
        assert customers.open_list(size=20, page_no=1).row_phones() == p1 + p2, "20 per page must equal pages 1 and 2 at 10"
        assert len(customers.open_list(size=50, page_no=1).row_phones()) == min(50, total)
        last = (total + 9) // 10
        assert len(customers.open_list(size=10, page_no=last).row_phones()) == total - (last - 1) * 10

    @allure.story("TC-SALE-CU-14: an unknown search lists nothing and a '%' search does not crash the list")
    @allure.issue("BUG-SALE-013")
    def test_search_unknown_and_percent(self, customers):
        customers.open().search("zzzqq9nomatch")
        assert customers.page.locator("main tbody tr.ant-table-row").count() == 0
        errors: list[str] = []
        customers.page.on("pageerror", lambda e: errors.append(str(e)))
        customers.page.goto(f"{customers.ROUTE}?searchKey=%25")
        customers.page.wait_for_timeout(6_000)
        assert not errors, f"searching '%' raised: {errors[:2]}"
        assert customers.add_btn.is_visible(), "the Customer List is not usable after searching '%'"

    @allure.story("TC-SALE-CU-11: a Due Payment Date in the past is rejected or flagged")
    @allure.issue("BUG-SALE-036")
    def test_past_due_date(self, customers, run_tag):
        name = f"QA CU Past {run_tag}"
        customers.open().open_add_form().fill_add_form(name, unique_phone(), balance=100, balance_type="Due")
        box = customers.page.get_by_placeholder("Due payment date")
        box.click()
        box.fill("2020-01-01")
        customers.page.keyboard.press("Enter")
        customers.page.wait_for_timeout(600)
        status, body, text = customers.submit_add_form()
        if status is not None and status < 300:
            sent = re.search(r'"duePaymentDate":(\d+)', body)          # epoch ms; 1577815200000 = 2020-01-01
            assert sent and int(sent.group(1)) < 1_600_000_000_000, f"set-up: the past date was not sent: {body[:300]}"
        assert status is None or status >= 400 or text, f"a Due Payment Date in 2020 was saved without a warning (status {status}, sent {body[:200]})"
        if status is None or status >= 400:
            assert "phone" not in text.lower(), f"rejected for the phone number, not the date: {text}"


@allure.epic("Sale")
@allure.feature("Customer payments")
class TestCustomerPayments:

    @allure.story("TC-SALE-CU-18: Due 500 paid 200 then 300 goes 300 -> 0 and both payments are listed")
    def test_two_payments_clear_the_due(self, customers, run_tag):
        name = f"QA CU Pay2 {run_tag}"
        customers.open().create(name, balance=500, balance_type="Due")
        for amount, left in ((200, 300), (300, 0)):
            status, _, text = _pay(customers, name, amount)
            assert status is not None and status < 300, text
            assert customers.record(name)["balance"] == left
        history = customers.history_text(name)
        assert re.search(r"Total Payments Recorded\s*2", history), " ".join(history.split())[:300]

    @allure.story("TC-SALE-CU-18: paying more than the Due is blocked or becomes an Advance, the money is not lost")
    def test_overpayment(self, customers, run_tag):
        name = f"QA CU Over {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        status, _, text = _pay(customers, name, 150)
        balance = customers.record(name)["balance"]
        assert (status is None or status >= 400) and balance == 100 or balance == -50, \
            f"Tk 150 against a Tk 100 Due: status {status}, balance {balance} ({text})"

    @allure.story("TC-SALE-CU-21: Cash, Card and MFS payments are all recorded in Payment History")
    def test_payment_history_lists_each_tender(self, customers, run_tag):
        name = f"QA CU Hist {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        for amount, method in ((10, "CASH"), (20, "CARD"), (30, "MFS")):
            status, _, text = _pay(customers, name, amount, method)
            assert status is not None and status < 300, f"{method} payment failed: {text}"
        history = " ".join(customers.history_text(name).split())
        assert re.search(r"Total Payments Recorded\s*3", history), history[:300]
        for amount in ("Tk 10", "Tk 20", "Tk 30"):
            assert amount in history, f"{amount} missing from the history: {history[:400]}"
        assert customers.record(name)["balance"] == 40

    @allure.story("TC-SALE-CU-22: a Bad Debts write-off clears the Due and is listed as Bad Debts")
    def test_bad_debt_write_off(self, customers, run_tag):
        name = f"QA CU Bad2 {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        status, _, text = _pay(customers, name, 100, ptype="Bad Debts")
        assert status is not None and status < 300, text
        assert customers.record(name)["balance"] == 0
        assert "Bad Debts" in customers.history_text(name)

    @allure.story("TC-SALE-CU-20: the Customer Ledger of a new customer starts from that customer's own opening balance")
    @allure.issue("BUG-SALE-007")
    def test_ledger_opening_balance(self, customers, run_tag):
        name = f"QA CU Ledger {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        status, _, text = _pay(customers, name, 30)
        assert status is not None and status < 300, text
        ledger = " ".join(customers.ledger_text(name).split())
        assert re.search(r"Opening Balance Tk 100 Dr", ledger), f"ledger does not start at the customer's Due Tk 100: {ledger[:300]}"
        assert "Tk 30" in ledger and "Total Records 1" not in ledger.replace("Total Records 7", ""), ledger[:300]


@allure.epic("Sale")
@allure.feature("Customer")
class TestCustomerTiles:

    @allure.story("TC-SALE-CU-01: the Customer List tiles and tabs are present and agree with each other")
    def test_tiles_and_tabs(self, customers):
        customers.open()
        text = re.sub(r"\s+", " ", customers.page.locator("main").inner_text())
        for label in ("Total Customers", "Active", "Loyalty Program Customers", "Due", "Advance", "Add New Customer"):
            assert label in text, f"{label!r} missing"
        total = int(re.search(r"Total Customers (\d+)", text).group(1))
        assert total == customers.chip_count("All")
        due_tile = int(re.search(r"Due \((\d+)\)", text).group(1))
        assert due_tile == customers.chip_count("Due")
        adv_tile = int(re.search(r"Advance \((\d+)\)", text).group(1))
        assert adv_tile == customers.chip_count("Advance")
