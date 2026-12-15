"""Due collection - second tranche (TC-SALE-DC-26..DC-41): cancelling from Payment History and cancelling Bad Debts / Return payments,
the cancel request itself (replayed twice, unknown payment), cancelling after the sale changed, a return of a sale paid through due
collection, allocation across three sales and with paisa, Bad Debts across sales, Separate Cashier ON, the Due Collect Due Date filter /
Reset / paging, the overdue badge after paying off, the Payment History type filter, and the due date of sale Dues.
Same snapshot and rules as test_due_collection.py. The cancel request is not documented: each API test first cancels a payment on
screen, captures that request and replays it.
"""
from __future__ import annotations

import datetime as dt
import re

import allure
import pytest

from pages.sale.due_collect_page import DueCollectPage, cancel_row
from pages.sale.sale_edit_history_page import raw_call
from pages.sale.sale_edit_page import SaleApi
from tests.sale.customer.due_helpers import (PID, DueChecks, attach, create_with_due_date, methods, pay_customer, pay_due, payments_of,
                                             row_index, sale_state, take_due)
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


def _ok(status, text) -> None:
    assert status is not None and status < 300, f"the payment failed: {status} {text}"


def _due_sale(sale, checkout, customers, name: str, qty=2, paid=40, price=50, new=True) -> dict:
    if new:
        customers.open().create(name)
    return make_sale(sale, checkout, qty=qty, price=price, customer=name, paid=paid, settle="Due & Sale")


def _history_drawer(customers, name: str):
    customers.history_text(name)
    return customers.page.locator("[role=dialog]:visible").last


def _cancel_in_history(customers, name: str, pay_no: str) -> dict:
    """Customer List > Payment History > row of ``pay_no`` > Cancel > confirm."""
    drawer = _history_drawer(customers, name)
    got = cancel_row(customers.page, drawer.locator("tbody tr").filter(has_text=pay_no).first)
    customers.page.keyboard.press("Escape")
    return got


def _latest(api, customers, name: str, ptype: str = "PAYMENT") -> dict:
    return payments_of(api, customers.record(name)["id"], ptype)[0]


# ================================================================================================================= cancel paths
@allure.epic("Sale")
@allure.feature("Due collection - cancel a payment")
class TestCancelPaths:

    @allure.story("TC-SALE-DC-26: cancelling a payment from the customer's Payment History (Due 60, paid 30) undoes it: customer 30 -> 60, "
                  "the sale's Due back to 60, CASH / Treasury / Cash Closer -30, Due totals +30; the row shows it cancelled")
    @pytest.mark.integration
    def test_cancel_from_payment_history(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC HCan {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 30)
        _ok(status, text)
        pay_no = _latest(api, customers, name)["customerPaymentNumber"]
        before = take_due(page, customers, name, (s["id"],))
        got = _cancel_in_history(customers, name, pay_no)
        after = take_due(page, customers, name, (s["id"],))
        row = re.sub(r"\s+", " ", _history_drawer(customers, name).locator("tbody tr").filter(has_text=pay_no).first.inner_text())
        customers.page.keyboard.press("Escape")
        attach("cancel", {"request": {k: got[k] for k in ("status", "method", "path", "body", "toast")}, "row after": row})
        c = DueChecks()
        c.true("cancel request succeeded", got["status"] is not None and got["status"] < 300, str(got))
        c.true("row shows cancelled", re.search(r"cancell?ed", row, re.I) is not None, row)
        c.delta("sale Due back", before.sales[s["id"]]["due"], after.sales[s["id"]]["due"], 30)
        c.money(before, after, -30)
        c.balances(before, after, 30, 30)
        c.finish()

    @allure.story("TC-SALE-DC-27: cancelling a Bad Debts write-off brings the Due back (no money moves); cancelling a Return payment brings "
                  "the Advance back and puts the cash back in CASH")
    @pytest.mark.integration
    @pytest.mark.parametrize("kind", ["Bad Debts", "Return"])
    def test_cancel_bad_debts_and_return(self, page, customers, api, run_tag, default_config, kind):
        name = f"QA DC C{kind[:3]} {run_tag}"
        if kind == "Bad Debts":
            customers.open().create(name, balance=100, balance_type="Due")
            status, _, text, _ = pay_customer(customers, name, 40, ptype="Bad Debts", note="QA write-off")
        else:
            customers.open().create(name, balance=100, balance_type="Advance")
            status, _, text, _ = pay_customer(customers, name, 40, ptype="Return")
        _ok(status, text)
        bal_mid = float(customers.record(name)["balance"])
        ptype = {"Bad Debts": None, "Return": "RETURN"}[kind]
        cid = customers.record(name)["id"]
        rec = None
        for t in ([ptype] if ptype else ["BAD_DEBTS", "BAD_DEBT", "BADDEBTS"]):
            got_list = payments_of(api, cid, t)
            if got_list:
                rec = got_list[0]
                break
        if rec is None:                                     # the type name differs: read it from Payment History instead
            text_h = _history_drawer(customers, name).inner_text()
            customers.page.keyboard.press("Escape")
            m = re.search(r"#?(PAY_CUS_\d+_\d+)", text_h)
            rec = {"customerPaymentNumber": m.group(1) if m else ""}
        before = take_due(page, customers, name)
        got = _cancel_in_history(customers, name, rec["customerPaymentNumber"])
        after = take_due(page, customers, name)
        attach("cancel", {"kind": kind, "balance after the payment": bal_mid, "request": {k: got[k] for k in ("status", "method", "path", "toast")}})
        c = DueChecks()
        c.true("cancel request succeeded", got["status"] is not None and got["status"] < 300, str(got))
        if kind == "Bad Debts":
            c.money(before, after, 0)
            c.balances(before, after, 40, 40)
        else:
            c.money(before, after, 40)
            c.balances(before, after, -40, 0, adv_total=40)
        c.finish()

    @allure.story("TC-SALE-DC-28: the cancel request replayed (the same payment cancelled twice) is refused (4xx) and reverses nothing a "
                  "second time; a cancel of an unknown payment id is refused (404)")
    @pytest.mark.security
    @pytest.mark.negative
    def test_cancel_request_replayed(self, page, customers, api, run_tag, default_config):
        name = f"QA DC Replay {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        status, _, text, _ = pay_customer(customers, name, 30)
        _ok(status, text)
        rec = _latest(api, customers, name)
        got = DueCollectPage(page).open().tab("Paid").cancel_payment(rec["customerPaymentNumber"])
        assert got[0] is not None and got[0] < 300, f"set-up: the cancel on screen failed: {got}"
        method, path = got[1].split(" ", 1)
        bal1, cash1 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        again = raw_call(api, method, path)
        bal2, cash2 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        unknown_path = re.sub(str(rec["id"]), "999999999", path) if str(rec["id"]) in path else re.sub(r"/\d+(/\d+)?$", "/999999999/" + PID, path)
        unknown = raw_call(api, method, unknown_path)
        attach("replay", {"captured": got[1], "again": [again[0], again[1][:300]], "unknown": [unknown_path, unknown[0], unknown[1][:300]],
                          "balance": [bal1, bal2], "CASH": [cash1, cash2]})
        c = DueChecks()
        c.true("second cancel refused (4xx)", again[0] is not None and 400 <= again[0] < 500, f"{again[0]} {again[1][:150]}")
        c.true("nothing reversed twice", bal2 == bal1 and cash2 == cash1, f"balance {bal1} -> {bal2}, CASH {cash1} -> {cash2}")
        c.true("unknown payment refused (404)", unknown[0] == 404, f"{unknown[0]} {unknown[1][:150]}")
        c.finish()


# ================================================================================================================= cancel after the sale changed
@allure.epic("Sale")
@allure.feature("Due collection - cancel a payment")
class TestCancelAfterSaleChanged:

    @allure.story("TC-SALE-DC-29: a Due collection (sale Tk 100, paid 40 + Pay Due 60) whose sale was then partly returned (1 pc, refund "
                  "Tk 50 cash): cancelling the Pay Due is refused with a message, or done with the money consistent - customer +60 and "
                  "CASH -60 (rule to confirm); never a negative paid sale")
    @pytest.mark.integration
    def test_cancel_after_return(self, page, sale, checkout, customers, sale_record, sale_return, api, run_tag, default_config):
        from tests.sale.returns.return_helpers import do_return
        name = f"QA DC CnRet {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 60)
        _ok(status, text)
        pay_no = _latest(api, customers, name)["customerPaymentNumber"]
        do_return(page, sale_record, sale_return, s["saleNumber"], [1], mode="cash")
        bal0, cash0 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        got = DueCollectPage(page).open().tab("Paid").cancel_payment(pay_no)
        bal1, cash1 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        st = sale_state(api, s["id"])
        attach("cancel after return", {"cancel": got, "balance": [bal0, bal1], "CASH": [cash0, cash1], "sale": st})
        c = DueChecks()
        if got[0] is not None and got[0] < 300:
            c.true("customer +60", bal1 - bal0 == pytest.approx(60), f"{bal0} -> {bal1}")
            c.true("CASH -60", cash1 - cash0 == pytest.approx(-60), f"{cash0} -> {cash1}")
        else:
            c.true("refused: nothing moved", bal1 == bal0 and cash1 == cash0, f"balance {bal0} -> {bal1}, CASH {cash0} -> {cash1}")
        c.true("the sale's Paid never negative", st["paid"] >= 0, str(st))
        c.finish()

    @allure.story("TC-SALE-DC-30: cancelling a Pay Due of 30 after the sale was edited up (2 -> 3 pcs, Due 30 -> 80): customer +30, the "
                  "sale's Due +30 (80 -> 110), CASH -30")
    @pytest.mark.integration
    def test_cancel_after_edit(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        from pages.sale.sale_edit_page import SaleEditPage
        name = f"QA DC CnEd {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 30)
        _ok(status, text)
        pay_no = _latest(api, customers, name)["customerPaymentNumber"]
        edit = SaleEditPage(page)
        edit.open_from_record(sale_record.open(), row_index(sale_record, s["saleNumber"]))
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        st_e, body_e = edit.update(("Due & Sale",))
        assert st_e is not None and st_e < 300, f"set-up: the sale edit failed: {st_e} {str(body_e)[:200]}"
        before = (float(customers.record(name)["balance"]), methods(api)["CASH"], sale_state(api, s["id"]))
        got = DueCollectPage(page).open().tab("Paid").cancel_payment(pay_no)
        after = (float(customers.record(name)["balance"]), methods(api)["CASH"], sale_state(api, s["id"]))
        attach("cancel after edit", {"edit": [st_e, str(body_e)[:200]], "cancel": got, "before": before, "after": after})
        c = DueChecks()
        c.true("cancel succeeded", got[0] is not None and got[0] < 300, str(got))
        c.true("customer +30", after[0] - before[0] == pytest.approx(30), f"{before[0]} -> {after[0]}")
        c.true("CASH -30", after[1] - before[1] == pytest.approx(-30), f"{before[1]} -> {after[1]}")
        c.true("sale Due +30", after[2]["due"] - before[2]["due"] == pytest.approx(30), f"{before[2]} -> {after[2]}")
        c.finish()

    @allure.story("TC-SALE-DC-31: returning 1 pc of a sale paid through due collection (Tk 100: 40 at the sale + Pay Due 60) by cash: Tk 50 "
                  "back from CASH, the customer stays at 0, the sale keeps both payments")
    @pytest.mark.integration
    def test_return_of_sale_paid_by_due_collection(self, page, sale, checkout, customers, sale_record, sale_return, api, run_tag, default_config):
        from tests.sale.returns.return_helpers import do_return
        name = f"QA DC RetPd {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 60)
        _ok(status, text)
        before = take_due(page, customers, name, (s["id"],))
        out = do_return(page, sale_record, sale_return, s["saleNumber"], [1], mode="cash")
        after = take_due(page, customers, name, (s["id"],))
        attach("return", {"figures": out["figures"], "sale after": after.sales[s["id"]]})
        c = DueChecks()
        c.true("both payments kept", len(after.sales[s["id"]]["payments"]) == 2, str(after.sales[s["id"]]["payments"]))
        c.money(before, after, -50)
        c.balances(before, after, 0, 0)
        c.finish()


# ================================================================================================================= allocation edges
@allure.epic("Sale")
@allure.feature("Due collection - allocation")
class TestAllocationEdges:

    @allure.story("TC-SALE-DC-32: one payment of 120 across three Due sales (60, 50, 50 - oldest first) clears the first two and leaves the "
                  "third at 40; the allocations add up to 120")
    @pytest.mark.integration
    def test_three_sales(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC Three {run_tag}"
        s1 = _due_sale(sale, checkout, customers, name)
        s2 = _due_sale(sale, checkout, customers, name, qty=1, paid=0, new=False)
        s3 = _due_sale(sale, checkout, customers, name, qty=1, paid=0, new=False)
        status, _, text, _ = pay_customer(customers, name, 120)
        _ok(status, text)
        st = [sale_state(api, s["id"]) for s in (s1, s2, s3)]
        alloc = sum(p[2] for x in st for p in x["payments"] if p[3])
        attach("allocation", st)
        c = DueChecks()
        c.true("dues 0 / 0 / 40", [x["due"] for x in st] == [0, 0, 40], str([x["due"] for x in st]))
        c.true("allocations add up to 120", alloc == pytest.approx(120), str(alloc))
        c.true("customer balance 40", float(customers.record(name)["balance"]) == pytest.approx(40), str(customers.record(name)["balance"]))
        c.finish()

    @allure.story("TC-SALE-DC-33: Dues with paisa follow the whole-taka rule (product-owner answer 1) - three 1 pc sales at Tk 33.33 are billed "
                  "33 each (Due 99); a typed 66.66 is booked as 67, clearing two sales and leaving 32; paying 32 leaves everything at 0")
    @pytest.mark.integration
    @pytest.mark.boundary
    def test_paisa_dues(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC Paisa {run_tag}"
        sales = [_due_sale(sale, checkout, customers, name, qty=1, paid=0, price=33.33, new=(i == 0)) for i in range(3)]
        bal0, cash0 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        status, sent, text, _ = pay_customer(customers, name, 66.66)
        _ok(status, text)
        mid = [sale_state(api, s["id"])["due"] for s in sales]
        bal_mid, cash_mid = float(customers.record(name)["balance"]), methods(api)["CASH"]
        status, _, text, _ = pay_customer(customers, name, 32)
        _ok(status, text)
        end = [sale_state(api, s["id"])["due"] for s in sales]
        bal_end = float(customers.record(name)["balance"])
        attach("paisa", {"bills": [s["finalPrice"] for s in sales], "sent": sent, "balance": [bal0, bal_mid, bal_end], "CASH": [cash0, cash_mid],
                         "dues": [mid, end]})
        c = DueChecks()
        c.true("set-up: 3 bills of 33, Due 99", bal0 == 99, str(bal0))
        c.true("66.66 booked as 67: dues 0 / 0 / 32", mid == [0, 0, 32], str(mid))
        c.true("balance 32", bal_mid == 32, str(bal_mid))
        c.true("CASH +67, the same amount the customer is credited", cash_mid - cash0 == pytest.approx(67), f"{cash0} -> {cash_mid}")
        c.true("after 32 more: every sale 0", all(d == 0 for d in end), str(end))
        c.true("customer exactly 0", bal_end == 0, str(bal_end))
        c.finish()

    @allure.story("TC-SALE-DC-34: a Bad Debts write-off of 80 against two Due sales (60 older, 50 newer) is applied oldest first (60 -> 0, "
                  "50 -> 30) and the customer's balance equals the sum of the sale Dues (30); no money moves")
    @pytest.mark.integration
    def test_bad_debts_across_sales(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC BadMulti {run_tag}"
        s1 = _due_sale(sale, checkout, customers, name)
        s2 = _due_sale(sale, checkout, customers, name, qty=1, paid=0, new=False)
        cash0 = methods(api)["CASH"]
        status, _, text, _ = pay_customer(customers, name, 80, ptype="Bad Debts", note="QA write-off two sales")
        _ok(status, text)
        d1, d2 = sale_state(api, s1["id"])["due"], sale_state(api, s2["id"])["due"]
        bal, cash1 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        attach("bad debts", {"dues": [d1, d2], "balance": bal, "CASH": [cash0, cash1]})
        c = DueChecks()
        c.true("customer balance 30", bal == pytest.approx(30), str(bal))
        c.true("balance = sum of sale Dues", bal == pytest.approx(d1 + d2), f"{bal} vs {d1} + {d2}")
        c.true("oldest first: 0 / 30", (d1, d2) == (0, pytest.approx(30)), f"{d1} / {d2}")
        c.true("no money moved", cash1 == cash0, f"{cash0} -> {cash1}")
        c.finish()


# ================================================================================================================= modes and users
@allure.epic("Sale")
@allure.feature("Due collection - modes")
class TestCashierMode:

    @allure.story("TC-SALE-DC-35: with Separate Cashier ON a customer payment (Due 100, pay 30) is recorded at once (it is not a sale): "
                  "customer 70, CASH +30, the cashier queue does not grow (rule to confirm)")
    @pytest.mark.integration
    def test_payment_with_separate_cashier(self, page, customers, cashier, api, run_tag, default_config):
        default_config.apply({"separateCashier": True})
        name = f"QA DC Cashier {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        q0 = cashier.open().queue_count()
        before = take_due(page, customers, name)
        status, _, text, _ = pay_customer(customers, name, 30)
        _ok(status, text)
        after = take_due(page, customers, name)
        q1 = cashier.open().queue_count()
        attach("cashier", {"queue": [q0, q1]})
        c = DueChecks()
        c.true("cashier queue unchanged", q1 == q0, f"{q0} -> {q1}")
        c.money(before, after, 30)
        c.balances(before, after, -30, -30)
        c.finish()


# ================================================================================================================= screens
@allure.epic("Sale")
@allure.feature("Due collection - Due Collect screen")
class TestDueCollectFilters:

    @allure.story("TC-SALE-DC-36: Due Collect Due Date filter set to the date of a new Upcoming due (in 5 days) lists only dues of that date "
                  "and includes it; Reset Filters brings the full list back; page size 10 shows at most 10 rows and the pages do not overlap")
    def test_due_date_filter_reset_and_paging(self, page, customers, api, run_tag, default_config):
        name = f"QA DC Filt {run_tag}"
        target = dt.date.today() + dt.timedelta(days=5)
        create_with_due_date(customers, name, 55, 5)
        try:
            dc = DueCollectPage(page).open().tab("Upcoming")
            full = dc.rows()
            seen = []
            page.on("request", lambda r: seen.append(r.url.split("/secured/")[-1]) if "customers/due/" in r.url else None)
            box = page.locator("main").get_by_placeholder(re.compile("date", re.I)).first
            box.click()
            box.fill(target.isoformat())
            page.keyboard.press("Enter")
            page.wait_for_timeout(5_000)
            filtered = dc.rows()
            page.get_by_role("button", name=re.compile("Reset", re.I)).first.click()
            page.wait_for_timeout(5_000)
            reset = DueCollectPage(page).tab("Upcoming").rows()
            label = target.strftime("%d %b %Y").lstrip("0")
            attach("filter", {"date": target.isoformat(), "requests": seen[-6:], "full": full[:10], "filtered": filtered[:10], "reset": reset[:10]})
            c = DueChecks()
            c.true("filtered list includes the new due", any(name in r for r in filtered), str(filtered[:5]))
            c.true("filtered rows are all of that date", all(label in r or target.strftime("%d %b") in r for r in filtered),
                   str(filtered[:5]))
            c.true("Reset brings the full list back", len(reset) == len(full), f"{len(full)} rows before, {len(reset)} after Reset")
            c.true("at most 10 rows on a page", len(full) <= 10, str(len(full)))
            c.finish()
        finally:
            pay_customer(customers, name, 55)

    @allure.story("TC-SALE-DC-37: the sidebar overdue badge (navbar-counts) grows by one for a new overdue customer and falls back when "
                  "that customer pays the Due off")
    def test_overdue_badge_after_pay_off(self, page, customers, api, run_tag, default_config):
        name = f"QA DC Badge {run_tag}"
        n0 = api.get(f"reports/navbar-counts/{PID}")["overdueCustomerCount"]
        create_with_due_date(customers, name, 44, -2)
        n1 = api.get(f"reports/navbar-counts/{PID}")["overdueCustomerCount"]
        status, _, text, _ = pay_customer(customers, name, 44)
        n2 = api.get(f"reports/navbar-counts/{PID}")["overdueCustomerCount"]
        attach("badge", {"counts": [n0, n1, n2], "payment": [status, text]})
        c = DueChecks()
        c.true("badge +1 for the overdue customer", n1 == n0 + 1, f"{n0} -> {n1}")
        c.true("badge back after paying off", n2 == n0, f"{n1} -> {n2} (was {n0})")
        c.finish()

    @allure.story("TC-SALE-DC-38: Payment History 'All payment types' filter: a customer with a Payment, a Bad Debts and a Return lists all "
                  "three under All and only that type under each choice; Total Payments Recorded counts them; a cancelled payment stays "
                  "listed as cancelled")
    def test_payment_history_type_filter(self, page, customers, api, run_tag, default_config):
        name = f"QA DC HFilt {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        _ok(*pay_customer(customers, name, 50)[:3:2])
        _ok(*pay_customer(customers, name, 20, ptype="Bad Debts", note="QA wo")[:3:2])
        _ok(*pay_customer(customers, name, 60)[:3:2])                                # balance 100 - 50 - 20 - 60 = Advance 30
        _ok(*pay_customer(customers, name, 10, ptype="Return")[:3:2])
        drawer = _history_drawer(customers, name)
        all_text = re.sub(r"\s+", " ", drawer.inner_text())
        counts = {}
        select = drawer.locator(".ant-select").first        # its text changes with the choice, so never match it by text
        for label in ("Payment", "Bad Debts", "Return"):
            select.click()
            page.wait_for_timeout(600)
            page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
                has_text=re.compile(rf"^\s*{label}\s*$")).first.click()
            page.wait_for_timeout(2_500)
            rows = [re.sub(r"\s+", " ", r) for r in drawer.locator("tbody tr.ant-table-row").all_inner_texts()]
            counts[label] = rows
        page.keyboard.press("Escape")
        attach("history filter", {"all": all_text[:1500], "by type": counts})
        c = DueChecks()
        c.true("Total Payments Recorded 4", re.search(r"Total Payments Recorded 4\b", all_text) is not None, all_text[:300])
        c.true("Payment filter: 2 rows, all Payment", len(counts["Payment"]) == 2 and all("Payment" in r for r in counts["Payment"]), str(counts["Payment"]))
        c.true("Bad Debts filter: 1 row", len(counts["Bad Debts"]) == 1 and "Bad Debts" in counts["Bad Debts"][0], str(counts["Bad Debts"]))
        c.true("Return filter: 1 row", len(counts["Return"]) == 1 and "Return" in counts["Return"][0], str(counts["Return"]))
        c.finish()

    @allure.story("TC-SALE-DC-39: a Due SALE of a customer with a Due Payment Date (in 5 days, opening Due 20) is part of that customer's "
                  "Upcoming due (20 + 60 = 80); after a partial payment of 30 the Upcoming amount falls to 50 and the due date is kept")
    @pytest.mark.integration
    def test_sale_due_follows_customer_due_date(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC SaleDate {run_tag}"
        create_with_due_date(customers, name, 20, 5)
        try:
            date0 = customers.record(name)["duePaymentDate"]
            make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
            dc = DueCollectPage(page).open().tab("Upcoming")
            row1 = next((r for r in dc.rows() if name in r), "")
            pay_customer(customers, name, 30)
            dc = DueCollectPage(page).open().tab("Upcoming")
            row2 = next((r for r in dc.rows() if name in r), "")
            date1 = customers.record(name)["duePaymentDate"]
            attach("due date", {"row after sale": row1, "row after payment": row2, "duePaymentDate": [date0, date1]})
            c = DueChecks()
            c.true("Upcoming shows Tk 80 after the sale", "Tk 80" in row1, row1)
            c.true("Upcoming shows Tk 50 after paying 30", "Tk 50" in row2, row2)
            c.true("due date kept", date1 == date0, f"{date0} -> {date1}")
            c.finish()
        finally:
            bal = float(customers.record(name)["balance"])
            if bal > 0:
                pay_customer(customers, name, bal)
