"""Due collection (TC-SALE-DC-01..DC-26): a customer payment and everything it touches.

Ways in: Sale Record > Pay Due, Customer List > Payment History > Add New Payment, Due Collect (Today / Upcoming / Overdue rows; Paid
tab with Cancel). For each scenario a snapshot (tests/sale/customer/due_helpers.py ``take_due``) is taken before and after: the customer's
balance (screen + API), each due sale's Due and payments, the pharmacy's account balances (payment-methods API), Dashboard Customer Due /
Total Treasury / per-account (screen + report API), Cash Closer, Due Collect tiles (screen + summary API), Customer List Due / Advance
tiles and customers/total-count. Sales are TEST PRODUCT at Tk 50 a piece. Tests assert the CORRECT behaviour; 'rule to confirm'
marks a product-owner question. API tampering uses only this pharmacy's own test customers; an accepted bad payment is cancelled.
"""
from __future__ import annotations

import datetime as dt
import json
import re

import allure
import pytest

from pages.sale.due_collect_page import DueCollectPage
from pages.sale.sale_edit_page import SaleApi
from tests.sale.customer.due_helpers import (PID, DueChecks, attach, create_with_due_date, drawer_preview, method_id, methods,
                                             pay_customer, pay_due, payments_of, post_payment, row_index, sale_state, take_due)
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]

XSS = '<img src=x onerror="window.__qa_xss=1">QA-XSS'


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


def _due_sale(sale, checkout, customers, name: str, qty=2, paid=40, opening=None) -> dict:
    """New customer ``name`` (optional opening Due) and a Due sale of ``qty`` x Tk 50 with ``paid``."""
    customers.open().create(name, balance=opening, balance_type="Due") if opening else customers.open().create(name)
    return make_sale(sale, checkout, qty=qty, price=50, customer=name, paid=paid, settle="Due & Sale")


def _ok(status, text) -> None:
    assert status is not None and status < 300, f"the payment failed: {status} {text}"


# ================================================================================================================= Pay Due: balances
@allure.epic("Sale")
@allure.feature("Due collection - balances")
class TestPayDueBalances:

    @allure.story("TC-SALE-DC-01: Pay Due Tk 30 CASH on a Due sale (Tk 100, paid 40): customer 60 -> 30, the sale's Due 60 -> 30 with a "
                  "new allocated payment of 30, CASH account / Total Treasury / Dashboard CASH / Cash Closer +30, Customer Due / Due Collect "
                  "total / Customer List Due tile / total-count -30, Sales and Profit unchanged, Sale Record row Paid 70; drawer preview 60 -> 30")
    @pytest.mark.integration
    def test_partial_pay_due(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Part {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        before = take_due(page, customers, name, (s["id"],))
        status, _, text, preview, after_preview = pay_due(sale_record, customers, s["saleNumber"], 30)
        _ok(status, text)
        after = take_due(page, customers, name, (s["id"],))
        b, a = before.sales[s["id"]], after.sales[s["id"]]
        top = sale_record.open().row(row_index(sale_record, s["saleNumber"]))
        attach("sale before / after", {"before": b, "after": a, "drawer": [preview, after_preview], "row": top.raw})
        c = DueChecks()
        c.true("drawer: current balance Due 60", preview.get("current") == pytest.approx(60), str(preview))
        c.true("drawer: after this payment Due 30", after_preview.get("after") == pytest.approx(30), str(after_preview))
        c.delta("sale Due", b["due"], a["due"], -30)
        c.delta("sale Paid", b["paid"], a["paid"], 30)
        new = [p for p in a["payments"] if p not in b["payments"]]
        c.true("one new allocated sale payment of 30 linked to a PAY_CUS payment", len(new) == 1 and new[0][2] == 30 and bool(new[0][3]), str(new))
        c.true("Sale Record row: Paid 70, status Due", top.paid == pytest.approx(70) and top.status == "Due", top.raw)
        c.money(before, after, 30)
        c.balances(before, after, -30, -30)
        c.no_sale_change(before, after)
        c.finish()

    @allure.story("TC-SALE-DC-02: Pay Due of exactly the Due (60): the sale's Due 0 and Sale Record status Paid, customer 0, the customer "
                  "leaves Due Collect (Total due count -1) and the Customer List Due tab (count -1); +60 in CASH")
    @pytest.mark.integration
    def test_full_pay_due(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Full {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        before = take_due(page, customers, name, (s["id"],))
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 60)
        _ok(status, text)
        after = take_due(page, customers, name, (s["id"],))
        top = sale_record.open().row(row_index(sale_record, s["saleNumber"]))
        c = DueChecks()
        c.true("sale Due 0", after.sales[s["id"]]["due"] == 0, str(after.sales[s["id"]]))
        c.true("Sale Record status Paid", top.status == "Paid", top.raw)
        c.true("customer balance 0", after.cust_api == 0, str(after.cust_api))
        c.delta("Due Collect Total due count (UI)", before.dc_ui["total"][0], after.dc_ui["total"][0], -1)
        c.delta("Due Collect Total due count (API)", before.summary["totalDueCount"], after.summary["totalDueCount"], -1)
        c.delta("Customer List Due tab count", before.list_tiles["due"][0], after.list_tiles["due"][0], -1)
        c.money(before, after, 60)
        c.balances(before, after, -60, -60)
        c.finish()

    @allure.story("TC-SALE-DC-03: Pay Due of Tk 100 on a Due of 60: the sale is paid 100 (never more than its bill), the extra 40 becomes the "
                  "customer's Advance (60 -> -40), total Due -60 and total Advance +40, +100 in CASH; drawer preview shows Advance 40")
    @pytest.mark.integration
    def test_overpay_becomes_advance(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Over {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        before = take_due(page, customers, name, (s["id"],))
        status, _, text, _, after_preview = pay_due(sale_record, customers, s["saleNumber"], 100)
        _ok(status, text)
        after = take_due(page, customers, name, (s["id"],))
        c = DueChecks()
        c.true("drawer: after this payment Advance 40", after_preview.get("after") == pytest.approx(-40), str(after_preview))
        c.true("sale paid 100 (its bill), Due 0", after.sales[s["id"]]["paid"] == pytest.approx(100) and after.sales[s["id"]]["due"] == 0,
               str(after.sales[s["id"]]))
        c.money(before, after, 100)
        c.balances(before, after, -100, -60, adv_total=40)
        c.finish()

    @allure.story("TC-SALE-DC-04: a payment from a customer with nothing due (balance 0) is an Advance deposit: customer 0 -> -50, total "
                  "Advance +50, total Due unchanged, +50 in CASH")
    @pytest.mark.integration
    def test_deposit_without_due(self, page, customers, run_tag, default_config):
        name = f"QA DC Dep {run_tag}"
        customers.open().create(name)
        before = take_due(page, customers, name)
        status, _, text, after_preview = pay_customer(customers, name, 50)
        _ok(status, text)
        after = take_due(page, customers, name)
        c = DueChecks()
        c.true("drawer: after this payment Advance 50", after_preview.get("after") == pytest.approx(-50), str(after_preview))
        c.money(before, after, 50)
        c.balances(before, after, -50, 0, adv_total=50)
        c.finish()


# ================================================================================================================= allocation
@allure.epic("Sale")
@allure.feature("Due collection - allocation")
class TestAllocation:

    @allure.story("TC-SALE-DC-05: one customer payment of 70 against two Due sales (older Due 60, newer Due 50) is allocated oldest first: "
                  "older Due 0, newer Due 40; each allocation is a sale payment linked to the same PAY_CUS payment and they add up to 70")
    @pytest.mark.integration
    def test_oldest_sale_first(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC Alloc {run_tag}"
        s1 = _due_sale(sale, checkout, customers, name)
        s2 = make_sale(sale, checkout, qty=1, price=50, customer=name, paid=0, settle="Due & Sale")
        b1, b2 = sale_state(api, s1["id"]), sale_state(api, s2["id"])
        status, _, text, _ = pay_customer(customers, name, 70)
        _ok(status, text)
        a1, a2 = sale_state(api, s1["id"]), sale_state(api, s2["id"])
        new = [p for p in a1["payments"] if p not in b1["payments"]] + [p for p in a2["payments"] if p not in b2["payments"]]
        attach("allocation", {"older": [b1, a1], "newer": [b2, a2]})
        c = DueChecks()
        c.true("older sale Due 0", a1["due"] == 0, str(a1))
        c.true("newer sale Due 40", a2["due"] == pytest.approx(40), str(a2))
        c.true("allocations add up to 70", sum(p[2] for p in new) == pytest.approx(70), str(new))
        c.true("all allocations from one PAY_CUS payment", len({p[3] for p in new}) == 1 and all(p[3] for p in new), str(new))
        c.finish()

    @allure.story("TC-SALE-DC-06: Pay Due opened from the NEWER sale's row (older sale Due 60, newer Due 50, pay 50) pays the sale it was "
                  "opened from: newer Due 0, older Due still 60 (product owner, 2026-12-07)")
    @pytest.mark.integration
    def test_pay_due_pays_the_clicked_sale(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Click {run_tag}"
        s1 = _due_sale(sale, checkout, customers, name)
        s2 = make_sale(sale, checkout, qty=1, price=50, customer=name, paid=0, settle="Due & Sale")
        status, body, text, *_ = pay_due(sale_record, customers, s2["saleNumber"], 50)
        _ok(status, text)
        a1, a2 = sale_state(api, s1["id"]), sale_state(api, s2["id"])
        attach("allocation", {"older": a1, "newer (clicked)": a2, "request": body})
        assert a2["due"] == 0 and a1["due"] == pytest.approx(60), \
            f"Pay Due from {s2['saleNumber']} paid the older sale instead: older Due {a1['due']}, clicked sale Due {a2['due']} (request {body})"

    @allure.story("TC-SALE-DC-42: Pay Due of 80 opened from the NEWEST of three Due sales (60, 50, 50): the opened sale is paid first (50 -> 0) "
                  "and the remaining 30 goes to the oldest (60 -> 30); the middle sale keeps its 50 (product owner, 2026-12-07)")
    @pytest.mark.integration
    def test_pay_due_remainder_goes_to_oldest(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Rest {run_tag}"
        s1 = _due_sale(sale, checkout, customers, name)
        s2, s3 = [make_sale(sale, checkout, qty=1, price=50, customer=name, paid=0, settle="Due & Sale") for _ in range(2)]
        status, body, text, *_ = pay_due(sale_record, customers, s3["saleNumber"], 80)
        _ok(status, text)
        dues = [sale_state(api, s["id"])["due"] for s in (s1, s2, s3)]
        bal = float(customers.record(name)["balance"])
        attach("allocation", {"dues oldest / middle / opened": dues, "balance": bal, "request": body})
        c = DueChecks()
        c.true("oldest 30 / middle 50 / opened sale 0", dues == [pytest.approx(30), pytest.approx(50), 0], str(dues))
        c.true("customer balance 80", bal == pytest.approx(80), str(bal))
        c.finish()

    @allure.story("TC-SALE-DC-07: a customer with an opening Due of 100 and a Due sale of 60 pays 50: the balance falls 160 -> 110 and it "
                  "always equals the opening Due still owed plus the sales' Dues (which one is paid first - the opening balance as the oldest, "
                  "or the sales - is a rule to confirm; recorded)")
    @pytest.mark.integration
    def test_opening_balance_and_sales_add_up(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC Open {run_tag}"
        s = _due_sale(sale, checkout, customers, name, opening=100)
        status, _, text, _ = pay_customer(customers, name, 50)
        _ok(status, text)
        rec = customers.record(name)
        st = sale_state(api, s["id"])
        opening_left = float(rec["balance"]) - st["due"]
        attach("opening vs sale", {"balance": rec["balance"], "initBalance": rec.get("initBalance"), "sale": st,
                                   "paid first": "the sale" if st["due"] < 60 else "the opening balance", "opening still owed": opening_left})
        c = DueChecks()
        c.true("balance 110", float(rec["balance"]) == pytest.approx(110), str(rec["balance"]))
        c.true("opening still owed is between 0 and 100", -0.01 <= opening_left <= 100.01, f"{opening_left}")
        c.true("the 50 went to exactly one place (sale 60 -> 10, or opening 100 -> 50)",
               st["due"] == pytest.approx(10) or st["due"] == pytest.approx(60), str(st))
        c.finish()


# ================================================================================================================= accounts
@allure.epic("Sale")
@allure.feature("Due collection - accounts")
class TestPaymentAccounts:

    @allure.story("TC-SALE-DC-08: Pay Due Tk 30 by CARD / BANK / MFS: that account +30 in payment-methods, on the Dashboard and in the Cash "
                  "Closer, CASH unchanged, Total Treasury +30; the allocated sale payment carries the method")
    @pytest.mark.integration
    @pytest.mark.parametrize("method", ["CARD", "BANK", "MFS"])
    def test_pay_due_by_method(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config, method):
        name = f"QA DC {method} {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        before = take_due(page, customers, name, (s["id"],))
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 30, method)
        _ok(status, text)
        after = take_due(page, customers, name, (s["id"],))
        new = [p for p in after.sales[s["id"]]["payments"] if p not in before.sales[s["id"]]["payments"]]
        c = DueChecks()
        c.true(f"allocated sale payment by {method}", len(new) == 1 and new[0][1] == method, str(new))
        c.money(before, after, 30, method)
        c.balances(before, after, -30, -30)
        c.finish()


# ================================================================================================================= cancel
@allure.epic("Sale")
@allure.feature("Due collection - cancel a payment")
class TestCancelPayment:

    @allure.story("TC-SALE-DC-09: cancelling a customer payment (Due Collect > Paid > Cancel) undoes all of it: customer back 30 -> 60, "
                  "the sale's Due back to 60 and its allocated payment cancelled, CASH / Treasury / Cash Closer -30, Due totals +30, the Paid "
                  "row shows it cancelled and offers no second Cancel")
    @pytest.mark.integration
    def test_cancel_payment_reverses_everything(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC Cancel {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 30)
        _ok(status, text)
        cid = customers.record(name)["id"]
        pay_no = payments_of(api, cid)[0]["customerPaymentNumber"]
        before = take_due(page, customers, name, (s["id"],))
        dc = DueCollectPage(page).open().tab("Paid")
        code, call, toast = dc.cancel_payment(pay_no)
        after = take_due(page, customers, name, (s["id"],))
        row = DueCollectPage(page).open().tab("Paid").row(pay_no)
        row_text = re.sub(r"\s+", " ", row.inner_text()) if row.count() else "(row gone)"
        rec = payments_of(api, cid)
        attach("cancel", {"request": [code, call], "toast": toast, "row after": row_text, "payment record": rec[:1],
                          "sale before / after": [before.sales[s["id"]], after.sales[s["id"]]]})
        c = DueChecks()
        c.true("the cancel request succeeded", code is not None and code < 300, f"{code} {call} {toast}")
        c.true("payment record marked cancelled", bool(rec) and rec[0].get("cancelled") is True, str(rec[:1]))
        c.delta("sale Due back", before.sales[s["id"]]["due"], after.sales[s["id"]]["due"], 30)
        c.true("no live allocated payment left", not any(p[3] == pay_no for p in after.sales[s["id"]]["payments"]),
               str(after.sales[s["id"]]["payments"]))
        c.true("Paid row: no second Cancel", not row.count() or row.get_by_text("Cancel", exact=True).count() == 0, row_text)
        c.money(before, after, -30)
        c.balances(before, after, 30, 30)
        c.finish()

    @allure.story("TC-SALE-DC-10: cancelling a sale whose Due was collected (Tk 100, paid 40 + Pay Due 60) never loses the customer's money: "
                  "the Tk 100 paid comes back as Advance or as cash - customer Advance change + cash refunded = 100 (rule to confirm which)")
    @pytest.mark.integration
    def test_cancel_sale_after_due_collected(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        name = f"QA DC CnSale {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, *_ = pay_due(sale_record, customers, s["saleNumber"], 60)
        _ok(status, text)
        before = take_due(page, customers, name, (s["id"],))
        sale_record.open()
        toast = sale_record.cancel_row(row_index(sale_record, s["saleNumber"]))
        after = take_due(page, customers, name, (s["id"],))
        advance_gain = before.cust_api - after.cust_api
        cash_out = before.accounts["CASH"] - after.accounts["CASH"]
        attach("cancel sale", {"toast": toast, "sale after": after.sales[s["id"]], "customer change": -advance_gain, "cash out": cash_out})
        c = DueChecks()
        c.true("the sale is cancelled", str(after.sales[s["id"]]["status"]).upper().startswith("CANCEL"), str(after.sales[s["id"]]))
        c.true("Advance gained + cash refunded = 100", abs(advance_gain + cash_out - 100) <= 0.01, f"Advance +{advance_gain}, cash out {cash_out}")
        c.finish()


# ================================================================================================================= payment types
@allure.epic("Sale")
@allure.feature("Due collection - payment types")
class TestPaymentTypes:

    @allure.story("TC-SALE-DC-11: Payment Type 'Return' of Tk 40 CASH to a customer holding an Advance of 100: Advance 100 -> 60, CASH / "
                  "Treasury / Cash Closer -40, total Advance -40")
    @pytest.mark.integration
    def test_return_type_refunds_advance(self, page, customers, run_tag, default_config):
        name = f"QA DC RetAdv {run_tag}"
        customers.open().create(name, balance=100, balance_type="Advance")
        before = take_due(page, customers, name)
        status, body, text, _ = pay_customer(customers, name, 40, ptype="Return")
        _ok(status, text)
        after = take_due(page, customers, name)
        attach("request", body)
        c = DueChecks()
        c.money(before, after, -40)
        c.balances(before, after, 40, 0, adv_total=-40)
        c.finish()

    @allure.story("TC-SALE-DC-12: Payment Type 'Return' to a customer who OWES money (Due 50) or returning more than the Advance (Advance 30, "
                  "Return 50) is refused - cash is never paid out to a customer who has nothing to get back")
    @pytest.mark.negative
    @pytest.mark.parametrize("opening, kind, amount", [(50, "Due", 20), (30, "Advance", 50)], ids=["owes-money", "more-than-advance"])
    def test_return_type_needs_an_advance(self, page, customers, api, run_tag, default_config, opening, kind, amount):
        name = f"QA DC Ret{kind[0]} {run_tag}"
        customers.open().create(name, balance=opening, balance_type=kind)
        cash0, bal0 = methods(api)["CASH"], float(customers.record(name)["balance"])
        status, body, text, _ = pay_customer(customers, name, amount, ptype="Return")
        cash1, bal1 = methods(api)["CASH"], float(customers.record(name)["balance"])
        attach("result", {"status": status, "toast": text, "balance": [bal0, bal1], "CASH": [cash0, cash1]})
        assert (status is None or status >= 400) and bal1 == bal0 and cash1 == cash0, \
            f"a Return of Tk {amount} to a customer with {kind} {opening} was accepted ({status}): balance {bal0} -> {bal1}, CASH {cash0} -> {cash1}"

    @allure.story("TC-SALE-DC-13: Bad Debts write-off of a sale Due (Tk 100 sale, paid 40, Due 60) with a note: customer 0, the sale's Due "
                  "follows (customer balance = sum of sale Dues), no money moves (accounts / Treasury / Cash Closer unchanged), total Due "
                  "-60; writing off more than the Due is refused")
    @pytest.mark.integration
    def test_bad_debts_write_off(self, page, sale, checkout, customers, api, run_tag, default_config):
        name = f"QA DC Bad {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        status, _, text, _ = pay_customer(customers, name, 80, ptype="Bad Debts", note="QA write-off above the due")
        over_refused = status is None or status >= 400
        bal_after_over = float(customers.record(name)["balance"])
        before = take_due(page, customers, name, (s["id"],))
        status, _, text, _ = pay_customer(customers, name, 60, ptype="Bad Debts", note="QA write-off")
        _ok(status, text)
        after = take_due(page, customers, name, (s["id"],))
        c = DueChecks()
        c.true("writing off 80 of a 60 Due refused", over_refused and bal_after_over == pytest.approx(60), f"balance {bal_after_over}")
        c.true("customer balance = sale Dues", after.cust_api == pytest.approx(after.sales[s["id"]]["due"]),
               f"balance {after.cust_api}, sale Due {after.sales[s['id']]['due']}")
        c.money(before, after, 0)
        c.balances(before, after, -60, -60)
        c.finish()


# ================================================================================================================= validation
AMOUNTS = {
    "letters": ("abc", "no payment (the box takes numbers only)"),
    "three-decimals": ("10.555", "stored with at most 2 decimals and the balance moves by exactly what is stored"),
    "huge": ("1000000000000", "refused or confirmed (a Tk 1e12 payment on a Due of 100)"),
}


@allure.epic("Sale")
@allure.feature("Due collection - validation")
class TestPaymentValidation:

    @allure.story("TC-SALE-DC-14: the payment amount box: letters give no payment; 10.555 is stored with 2 decimals and the balance moves "
                  "by exactly that; Tk 1,000,000,000,000 on a Due of 100 is refused (an accepted one is cancelled)")
    @pytest.mark.negative
    @pytest.mark.parametrize("case", list(AMOUNTS), ids=list(AMOUNTS))
    def test_amount_box(self, page, customers, api, run_tag, default_config, case):
        typed, rule = AMOUNTS[case]
        name = f"QA DC Amt{case[:3]} {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        cid = customers.record(name)["id"]
        customers.open().search(name)
        customers.open_payment_form(name)
        box = page.locator("[role=dialog]:visible").last.locator("input[placeholder='0']").last
        box.fill("")
        box.press_sequentially(typed, delay=30)
        shown = box.input_value()
        try:
            customers.fill_payment(shown or "0", "CASH") if shown else None
        except AssertionError:
            pass
        status, body, text = customers.confirm_payment()
        page.keyboard.press("Escape")
        bal = float(customers.record(name)["balance"])
        pays = payments_of(api, cid)
        attach("result", {"typed": typed, "box shows": shown, "status": status, "sent": body, "toast": text, "balance": bal, "payments": pays[:2]})
        if case == "letters":
            assert (status is None or status >= 400) and bal == 100, f"letters in the amount: {status}, balance {bal}"
        elif case == "three-decimals":
            assert status is not None and status < 300, f"Tk 10.555 refused: {text}"
            stored = float(pays[0]["amount"])
            assert round(stored, 2) == stored and bal == pytest.approx(100 - stored, abs=0.001), \
                f"stored {stored}, balance {bal} (expected 2 decimals and 100 - stored)"
        else:
            if status is not None and status < 300 and pays:
                dc = DueCollectPage(page).open().tab("Paid")
                dc.cancel_payment(pays[0]["customerPaymentNumber"])
            assert status is None or status >= 400, f"a Tk 1e12 payment on a Due of 100 was accepted (cancelled after): balance {bal}"

    @allure.story("TC-SALE-DC-15: Confirm New Payment without a Payment Method sends nothing (the method is required)")
    @pytest.mark.negative
    def test_method_required(self, page, customers, run_tag, default_config):
        name = f"QA DC NoMeth {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        customers.open().search(name)
        customers.open_payment_form(name)
        page.locator("[role=dialog]:visible").last.locator("input[placeholder='0']").last.fill("10")
        status, body, text = customers.confirm_payment()
        page.keyboard.press("Escape")
        bal = float(customers.record(name)["balance"])
        attach("result", {"status": status, "sent": body, "message": text, "balance": bal})
        assert (status is None or status >= 400) and bal == 100, f"a payment without a method was recorded: {status} {body}, balance {bal}"

    @allure.story("TC-SALE-DC-16: a payment for a DEACTIVATED customer with a Due of 100: refused with a message, or recorded and the "
                  "balance follows (100 -> 70) - rule to confirm; never money in with no balance change")
    def test_payment_for_deactivated_customer(self, page, customers, api, run_tag, default_config):
        from tests.sale.record.test_sale_edit_gaps import _set_customer_active
        name = f"QA DC Inact {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        _set_customer_active(customers, name, False)
        try:
            cash0 = methods(api)["CASH"]
            try:
                status, _, text, _ = pay_customer(customers, name, 30)
            except Exception as exc:                                         # noqa: BLE001 - no Payment History for an inactive row
                status, text = None, f"{type(exc).__name__}: {str(exc)[:150]}"
            bal, cash1 = float(customers.record(name)["balance"]), methods(api)["CASH"]
            attach("result", {"status": status, "message": text, "balance": bal, "CASH": [cash0, cash1]})
            if status is not None and status < 300:
                assert bal == pytest.approx(70) and cash1 - cash0 == pytest.approx(30), f"recorded but balance {bal}, CASH +{cash1 - cash0}"
            else:
                assert bal == 100 and cash1 == cash0, f"refused but balance {bal}, CASH +{cash1 - cash0}"
        finally:
            _set_customer_active(customers, name, True)


# ================================================================================================================= Due Collect screen
@allure.epic("Sale")
@allure.feature("Due collection - Due Collect screen")
class TestDueCollectScreen:

    @allure.story("TC-SALE-DC-17: a customer Due with a Due Payment Date of today / in 5 days / 3 days ago is listed in Today / Upcoming / "
                  "Overdue with its amount, and the matching tile count and Tk grow by it; the overdue one also raises the sidebar overdue "
                  "badge (navbar-counts); paid off afterwards")
    @pytest.mark.integration
    @pytest.mark.parametrize("days, tab, tile", [(0, "Today", "today"), (5, "Upcoming", "upcoming"), (-3, "Overdue", "overdue")],
                             ids=["today", "upcoming", "overdue"])
    def test_due_date_tabs(self, page, customers, api, run_tag, default_config, days, tab, tile):
        name = f"QA DC Date{tab[:3]} {run_tag}"
        dc = DueCollectPage(page).open()
        t0, nav0 = dc.tiles(), api.get(f"reports/navbar-counts/{PID}")
        create_with_due_date(customers, name, 77, days)
        try:
            dc = DueCollectPage(page).open()
            t1 = dc.tiles()
            dc.tab(tab)
            rows = dc.rows()
            nav1 = api.get(f"reports/navbar-counts/{PID}")
            mine = [r for r in rows if name in r]
            attach("due collect", {"tiles before": t0, "tiles after": t1, "rows": rows[:10], "navbar": [nav0, nav1],
                                   "customer": customers.record(name)})
            c = DueChecks()
            c.true(f"listed in {tab} with Tk 77", bool(mine) and "77" in mine[0], f"{rows[:5]}")
            c.delta(f"{tab} tile count", t0[tile][0] or 0, t1[tile][0] or 0, 1)
            c.delta(f"{tab} tile Tk", t0[tile][1], t1[tile][1], 77, tol=1.0)
            c.delta("Total due count", t0["total"][0] or 0, t1["total"][0] or 0, 1)
            if tab == "Overdue":
                c.delta("sidebar overdue badge (navbar-counts)", nav0["overdueCustomerCount"], nav1["overdueCustomerCount"], 1)
            c.finish()
        finally:
            pay_customer(customers, name, 77)

    @allure.story("TC-SALE-DC-18: the Due totals agree everywhere at one moment: Due Collect Total due (screen and summary API) = Customer "
                  "List Due tile = customers/total-count totalDue = Dashboard Customer Due; the Today / Upcoming / Overdue tiles add up to no "
                  "more than the total, and each tile equals the sum of its tab's rows")
    def test_due_totals_agree(self, page, customers, api, default_config):
        snap = take_due(page, customers)
        dc = DueCollectPage(page).open()
        sums = {}
        for tab, key in (("Today", "today"), ("Upcoming", "upcoming"), ("Overdue", "overdue")):
            dc.tab(tab)
            amounts = [float(m.group(1).replace(",", "")) for r in dc.rows() for m in [re.search(r"Tk ([\d,.]+)", r)] if m]
            sums[key] = sum(amounts)
        attach("totals", {"due collect ui": snap.dc_ui, "summary api": snap.summary, "total-count": snap.counts,
                          "customer list": snap.list_tiles, "dashboard customer due": [snap.dash_ui.get("customer_due"), snap.dash_api.get("customer_due")],
                          "tab row sums (first page)": sums})
        c = DueChecks()
        total = snap.summary["totalDueAmount"]
        c.true("Due Collect Total due (UI) = summary API", abs(snap.dc_ui["total"][1] - total) <= 1, f"{snap.dc_ui['total']} vs {total}")
        c.true("Customer List Due tile = summary", abs(snap.list_tiles["due"][1] - total) <= 1, f"{snap.list_tiles['due']} vs {total}")
        c.true("total-count totalDue = summary", abs(snap.counts["totalDue"] - total) <= 0.01, f"{snap.counts['totalDue']} vs {total}")
        c.true("Dashboard Customer Due (API) = summary", abs(snap.dash_api["customer_due"] - total) <= 0.01, f"{snap.dash_api['customer_due']} vs {total}")
        c.true("Due count: Customer List = summary", snap.list_tiles["due"][0] == snap.summary["totalDueCount"],
               f"{snap.list_tiles['due'][0]} vs {snap.summary['totalDueCount']}")
        parts = snap.summary["todayDueAmount"] + snap.summary["upcomingDueAmount"] + snap.summary["overdueAmount"]
        c.true("Today + Upcoming + Overdue <= Total", parts <= total + 0.01, f"{parts} > {total}")
        for key, api_key in (("today", "todayDueAmount"), ("upcoming", "upcomingDueAmount"), ("overdue", "overdueAmount")):
            if snap.dc_ui[f"{key}"][0] is not None and snap.dc_ui[key][0] <= 10:
                c.true(f"{key} tile = sum of its rows", abs(sums[key] - snap.summary[api_key]) <= 1, f"rows {sums[key]} vs tile {snap.summary[api_key]}")
        c.finish()

    @allure.story("TC-SALE-DC-19: the Paid tab lists a new payment at the top with its PAY_CUS id, customer, Tk amount, method and who "
                  "recorded it, and its count grows by one; the Due Collect search finds it by customer name and by phone, and an unknown "
                  "name lists nothing")
    def test_paid_tab_and_search(self, page, customers, api, run_tag, default_config):
        name = f"QA DC Paid {run_tag}"
        phone = customers.open().create(name, balance=100, balance_type="Due")
        n0 = DueCollectPage(page).open().tiles()["paid_tab"]
        status, _, text, _ = pay_customer(customers, name, 25, "MFS", note="QA paid tab")
        _ok(status, text)
        pay = payments_of(api, customers.record(name)["id"])[0]
        dc = DueCollectPage(page).open()
        n1 = dc.tiles()["paid_tab"]
        dc.tab("Paid")
        top = dc.rows()[0] if dc.rows() else ""
        by_name = dc.search(name).rows()
        by_phone = DueCollectPage(page).open().tab("Paid").search(phone[-6:]).rows()
        unknown = DueCollectPage(page).open().tab("Paid").search("QA-NO-SUCH-CUSTOMER-XYZ").rows()
        attach("paid tab", {"count": [n0, n1], "top": top, "payment": pay, "by name": by_name[:3], "by phone": by_phone[:3], "unknown": unknown[:3]})
        c = DueChecks()
        c.delta("Paid tab count", n0 or 0, n1 or 0, 1)
        for part in (pay["customerPaymentNumber"], name, "Tk 25", "MFS"):
            c.true(f"top Paid row shows {part}", part in top, top)
        c.true("search by name finds it", any(pay["customerPaymentNumber"] in r for r in by_name), str(by_name[:3]))
        c.true("search by phone finds it", any(pay["customerPaymentNumber"] in r for r in by_phone), str(by_phone[:3]))
        c.true("unknown name lists nothing", not unknown, str(unknown[:3]))
        c.finish()

    @allure.story("TC-SALE-DC-20: collecting from a Due Collect row (a Today due of Tk 77): the row's action opens the payment form for that "
                  "customer; paying 77 takes the customer off the Today tab and the Today tile falls by 77")
    @pytest.mark.integration
    def test_collect_from_due_collect_row(self, page, customers, run_tag, default_config):
        name = f"QA DC Row {run_tag}"
        create_with_due_date(customers, name, 77, 0)
        dc = DueCollectPage(page).open()
        t0 = dc.tiles()
        dc.tab("Today")
        row = dc.row(name)
        assert row.count(), f"set-up: {name} is not on the Today tab: {dc.rows()[:5]}"
        actions = row.locator("button, a, .ant-dropdown-trigger")
        labels = [a.strip() for a in actions.all_inner_texts()]
        actions.last.click()
        page.wait_for_timeout(1_500)
        menu = [x.strip() for x in page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").all_inner_texts()]
        pick = next((m for m in menu if re.search(r"collect|pay", m, re.I)), None)
        if pick:
            page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text=pick).first.click()
            page.wait_for_timeout(1_500)
        form = drawer_preview(page) if page.locator("[role=dialog]:visible").count() else {}
        opened = bool(form) and name in page.locator("[role=dialog]:visible").last.inner_text()
        status = None
        if opened:
            customers.fill_payment(77, "CASH")
            status, _, _ = customers.confirm_payment()
            page.keyboard.press("Escape")
        else:
            pay_customer(customers, name, 77)                               # clean up
        dc = DueCollectPage(page).open()
        t1 = dc.tiles()
        still = [r for r in dc.tab("Today").rows() if name in r]
        attach("row collect", {"row actions": labels, "menu": menu, "form": form, "status": status, "tiles": [t0, t1], "still listed": still})
        c = DueChecks()
        c.true("the row's action opens the payment form for this customer", opened, f"actions {labels}, menu {menu}")
        c.true("payment recorded", status is not None and status < 300, str(status))
        c.true("customer off the Today tab", not still, str(still))
        c.delta("Today tile Tk", t0["today"][1], t1["today"][1], -77, tol=1.0)
        c.finish()


# ================================================================================================================= damage scenarios
def _body(cid, amount, method_pk, **extra) -> dict:
    return {"customerId": cid, "paymentType": "PAYMENT", "amount": amount, "paymentMethod": {"id": method_pk}, "note": "", **extra}


TAMPER = {
    "amount-negative": ("amount -50", lambda c, o, m: (c, _body(c, -50, m))),
    "amount-zero": ("amount 0", lambda c, o, m: (c, _body(c, 0, m))),
    "amount-text": ("amount 'abc'", lambda c, o, m: (c, _body(c, "abc", m))),
    "amount-huge": ("amount 1,000,000,000,000", lambda c, o, m: (c, _body(c, 10 ** 12, m))),
    "type-bogus": ("paymentType 'FREE_MONEY'", lambda c, o, m: (c, _body(c, 10, m, paymentType="FREE_MONEY"))),
    "customer-mismatch": ("body customerId of customer A, path customer B", lambda c, o, m: (o, _body(c, 10, m))),
    "customer-unknown": ("an unknown customer id", lambda c, o, m: (999_999_999, _body(999_999_999, 10, m))),
    "method-unknown": ("an unknown payment method id", lambda c, o, m: (c, _body(c, 10, 999_999_999))),
}


@allure.epic("Sale")
@allure.feature("Due collection - server-side checks")
class TestPaymentServerChecks:

    @allure.story("TC-SALE-DC-21: a hand-made customer payment with ONE invalid value is refused by the SERVER (4xx) and nothing changes: "
                  "amount -50 / 0 / 'abc' / 1e12, unknown payment type, customer id in the body different from the path, unknown customer, "
                  "unknown payment method (an accepted one is cancelled at once)")
    @pytest.mark.security
    @pytest.mark.negative
    @pytest.mark.parametrize("case", list(TAMPER), ids=list(TAMPER))
    def test_tampered_payment_refused(self, page, customers, api, run_tag, default_config, case):
        a, b = f"QA DC TA {case} {run_tag}", f"QA DC TB {case} {run_tag}"
        customers.open().create(a, balance=100, balance_type="Due")
        customers.open().create(b, balance=100, balance_type="Due")
        ca, cb = customers.record(a)["id"], customers.record(b)["id"]
        cash0 = methods(api)["CASH"]
        what, build = TAMPER[case]
        path, body = build(ca, cb, method_id(api, "CASH"))
        status, text = post_payment(api, path, body)
        bal_a, bal_b, cash1 = float(customers.record(a)["balance"]), float(customers.record(b)["balance"]), methods(api)["CASH"]
        changed = bal_a != 100 or bal_b != 100 or cash1 != cash0
        if status is not None and status < 300:
            for cid in (ca, cb):
                for p in payments_of(api, cid):
                    if not p.get("cancelled"):
                        DueCollectPage(page).open().tab("Paid").cancel_payment(p["customerPaymentNumber"])
        attach("result", {"case": what, "status": status, "body": text[:500], "balances": [bal_a, bal_b], "CASH": [cash0, cash1]})
        assert status is not None and status >= 400 and not changed, \
            f"{what}: the server answered {status}; balances A {bal_a} / B {bal_b}, CASH {cash0} -> {cash1}: {text[:200]!r}"

    @allure.story("TC-SALE-DC-22: two tabs collect the same Due of 60 at the same time (each pays 60): the money is never lost or "
                  "doubled - the customer's balance falls by exactly the payments accepted and CASH rises by the same (one refused, or both "
                  "kept and the second becomes Advance 60)")
    @pytest.mark.integration
    def test_two_tabs_collect_the_same_due(self, page, sale, checkout, customers, sale_record, api, run_tag, default_config):
        from pages.sale.customer_page import CustomerPage
        from pages.sale.sale_record_page import SaleRecordPage
        name = f"QA DC Race {run_tag}"
        s = _due_sale(sale, checkout, customers, name)
        bal0, cash0 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        sale_record.open().open_row_action(row_index(sale_record, s["saleNumber"]), "Pay Due")
        customers.fill_payment(60, "CASH")
        other = page.context.new_page()
        try:
            rec_b, cust_b = SaleRecordPage(other), CustomerPage(other)
            rec_b.open().open_row_action(row_index(rec_b, s["saleNumber"]), "Pay Due")
            cust_b.fill_payment(60, "CASH")
            status_b, _, text_b = cust_b.confirm_payment()
        finally:
            other.close()
        status_a, _, text_a = customers.confirm_payment()
        bal1, cash1 = float(customers.record(name)["balance"]), methods(api)["CASH"]
        accepted = 60 * sum(1 for st in (status_a, status_b) if st is not None and st < 300)
        attach("race", {"tab B": [status_b, text_b], "tab A": [status_a, text_a], "balance": [bal0, bal1], "CASH": [cash0, cash1],
                        "sale": sale_state(api, s["id"])})
        c = DueChecks()
        c.true("balance fell by the payments accepted", bal0 - bal1 == pytest.approx(accepted), f"{bal0} -> {bal1}, accepted {accepted}")
        c.true("CASH rose by the payments accepted", cash1 - cash0 == pytest.approx(accepted), f"{cash0} -> {cash1}, accepted {accepted}")
        c.true("the sale is never paid above its bill", sale_state(api, s["id"])["paid"] <= 100, str(sale_state(api, s["id"])))
        c.finish()

    @allure.story("TC-SALE-DC-23: script text saved in a payment's note is shown as text and never runs: Payment History, Due Collect "
                  "Paid tab")
    @pytest.mark.security
    def test_script_in_payment_note(self, page, customers, api, run_tag, default_config):
        name = f"QA DC Xss {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        cid = customers.record(name)["id"]
        status, text = post_payment(api, cid, {**_body(cid, 5, method_id(api, "CASH")), "note": XSS})
        assert status is not None and status < 300, f"set-up payment failed: {status} {text[:200]}"
        ran = {}
        customers.open().search(name)
        customers.history_text(name)
        ran["Payment History"] = page.evaluate("window.__qa_xss || null")
        page.keyboard.press("Escape")
        page.goto("/due-collect")
        page.wait_for_timeout(6_000)
        DueCollectPage(page).tab("Paid")
        ran["Due Collect Paid"] = page.evaluate("window.__qa_xss || null")
        attach("result", {"ran": ran, "note": payments_of(api, cid)[0].get("note")})
        assert not any(ran.values()), f"the script in the payment note ran: {ran}"


# ================================================================================================================= closed day
@allure.epic("Sale")
@allure.feature("Due collection - cash day")
class TestPaymentCashDay:

    @allure.story("TC-SALE-DC-24: collecting Tk 1 of a Due whose sale is from an earlier, CLOSED cash day lands in TODAY's Cash Closer "
                  "(+1) and leaves that day's entry unchanged; the payment is cancelled afterwards")
    @pytest.mark.integration
    def test_old_due_collected_today(self, page, customers, api, default_config):
        today = dt.date.today()
        midnight = int(dt.datetime.combine(today, dt.time()).timestamp() * 1000)
        target = None
        for r in api.get(f"sales/{PID}?page=0&size=200")["content"]:
            if r.get("createdAt", midnight) < midnight and (r.get("dueAmount") or 0) > 1 and r.get("customer") and r.get("saleType") != "RETURN":
                cust = r["customer"]
                name = cust.get("customerName") if isinstance(cust, dict) else None
                if name and name.startswith("QA "):
                    target = (r, name)
                    break
        if target is None:
            pytest.skip("no QA customer with a Due on a sale from an earlier day in the last 200 sales")
        r, name = target
        day = dt.date.fromtimestamp(r["createdAt"] / 1000).strftime("%d-%m-%Y")
        rows_of = lambda d: d.get("content", d) if isinstance(d, dict) else d  # noqa: E731
        old0 = [e for e in rows_of(api.get(f"cash-closers/all/{PID}")) if e.get("date") == day]
        if not old0:
            pytest.skip(f"no Cash Closer entry for {day}")
        before = take_due(page, customers, name, (r["id"],))
        status, _, text, _ = pay_customer(customers, name, 1)
        _ok(status, text)
        after = take_due(page, customers, name, (r["id"],))
        old1 = [e for e in rows_of(api.get(f"cash-closers/all/{PID}")) if e.get("date") == day]
        pay = payments_of(api, customers.record(name)["id"])[0]
        DueCollectPage(page).open().tab("Paid").cancel_payment(pay["customerPaymentNumber"])
        attach("closed day", {"sale": r.get("saleNumber"), "day": day, "before": old0, "after": old1})
        c = DueChecks()
        c.true(f"closed day {day} unchanged", old1 == old0, f"{old0} -> {old1}")
        c.money(before, after, 1)
        c.delta("old sale Due", before.sales[r["id"]]["due"], after.sales[r["id"]]["due"], -1)
        c.finish()
