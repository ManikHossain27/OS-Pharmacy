"""Reconciliation of Due / Advance sales and of every kind of sale edit: does each module move by the right amount?

For each scenario a snapshot (tests/sale/reconcile.py ``take``: product stock and batches, Dashboard on screen and in its report API,
Cash Closer, the customer's balance on screen and in the API) is taken before and after the action, and the sale is read from the API
(GET sales/id) before and after. Two kinds of check are collected (all mismatches are reported together):
  * the RULE for the scenario (e.g. a Due sale edited up to Tk 150 with Tk 40 paid has Due 110 and the customer owes 50 more);
  * CONSISTENCY between modules: Dashboard Sales moves by the change in Final Price, Profit by the change in the sale's profit,
    Due Sale by the change in Due, Total Treasury and the Cash Closer by the change in money received, the stock by the pieces.
Sales are TEST PRODUCT at Tk 50 a piece. SR-99..SR-109. Tests assert the CORRECT behaviour; ``allure.issue`` names a known bug.
"""
from __future__ import annotations

import json

import allure
import pytest

from pages.sale.sale_edit_page import SaleApi, SaleEditPage, effective_profit
from tests.sale.reconcile import Checks, make_sale, take

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


@pytest.fixture()
def stock_qty_on(default_config):
    default_config.apply({"stockQty": True})


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


def _ok(status, body) -> None:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"


def _consistent(c: Checks, before, after, s0: dict, s1: dict, stock: float) -> None:
    """Every module moves by what the sale itself says changed."""
    _attach("sale before / after", {k: (s0.get(k), s1.get(k)) for k in
                                    ("finalPrice", "paidAmount", "dueAmount", "advanceAdjusted", "approximateProfit", "adjustedProfit",
                                     "settlementType", "paymentStatus", "status", "createdAt")})
    c.stock(before, after, stock)
    c.dashboard("sales", "Sales", before, after, s1["finalPrice"] - s0["finalPrice"])
    c.dashboard("profit", "Profit", before, after, effective_profit(s1) - effective_profit(s0), api_tol=0.1)
    c.dashboard("due_sale", "Due Sale", before, after, (s1["dueAmount"] or 0) - (s0["dueAmount"] or 0))
    c.treasury(before, after, (s1["paidAmount"] or 0) - (s0["paidAmount"] or 0))
    c.true("sale date kept", s1["createdAt"] == s0["createdAt"], f"createdAt {s0['createdAt']} -> {s1['createdAt']}")


def _row(c: Checks, sale_record, s1: dict) -> None:
    """The Sale Record row (newest first) shows the saved bill, paid and status."""
    top = sale_record.open().top_row()
    c.true("Sale Record row is this sale", top.sale_id.lstrip("#") == s1["saleNumber"], top.raw)
    c.true("Sale Record bill / paid", top.bill == pytest.approx(s1["finalPrice"]) and top.paid == pytest.approx(s1["paidAmount"]),
           f"row bill {top.bill} paid {top.paid}; sale {s1['finalPrice']} / {s1['paidAmount']}")
    want = "Due" if (s1["dueAmount"] or 0) > 0 else None
    if want:
        c.true("Sale Record status", top.status == want, f"row status {top.status!r}, sale due {s1['dueAmount']}")


def _attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str), name, allure.attachment_type.JSON)


# ================================================================================================================= sales
@allure.epic("Sale")
@allure.feature("Reconciliation - Due / Advance")
class TestAdvanceSaleReconciliation:

    @allure.story("TC-SALE-SR-99: an Advance sale (registered customer pays Tk 150 on Tk 100, Advance & Sale): stock -2, Sales +100, "
                  "Due Sale 0, Total Treasury and Cash Closer +150, customer balance -50 (Advance 50)")
    def test_advance_sale(self, page, sale, checkout, customers, sale_record, api, run_tag, stock_qty_on):
        name = f"QA ER Adv {run_tag}"
        customers.open().create(name)
        before = take(page, sale, customers, name)
        body = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=150, settle="Advance & Sale")
        after = take(page, sale, customers, name)
        s = api.sale(body["id"])
        _attach("sale", {k: s.get(k) for k in ("finalPrice", "paidAmount", "dueAmount", "advanceAdjusted", "settlementType", "paymentStatus")})
        c = Checks()
        c.true("sale: bill 100", s["finalPrice"] == pytest.approx(100), str(s["finalPrice"]))
        c.stock(before, after, -2)
        c.dashboard("sales", "Sales", before, after, 100)
        c.dashboard("profit", "Profit", before, after, effective_profit(s), api_tol=0.1)
        c.dashboard("due_sale", "Due Sale", before, after, 0)
        c.treasury(before, after, 150)
        c.customer(before, after, -50)
        _row(c, sale_record, s)
        c.finish()

    @allure.story("TC-SALE-SR-100: a sale paid from the customer's existing Advance (Advance 100, bill 100, paid 0): stock -2, Sales +100, "
                  "no money in (Treasury and Cash Closer 0), customer balance -100 -> 0")
    def test_sale_paid_from_advance(self, page, sale, checkout, customers, sale_record, api, run_tag, stock_qty_on):
        name = f"QA ER UseAdv {run_tag}"
        customers.open().create(name, balance=100, balance_type="Advance")
        assert customers.record(name)["balance"] == -100, "set-up: the customer does not hold an Advance of 100"
        before = take(page, sale, customers, name)
        body = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=0, settle="Due & Sale")
        after = take(page, sale, customers, name)
        s = api.sale(body["id"])
        _attach("sale", {k: s.get(k) for k in ("finalPrice", "paidAmount", "dueAmount", "advanceAdjusted", "settlementType", "paymentStatus")})
        c = Checks()
        c.stock(before, after, -2)
        c.dashboard("sales", "Sales", before, after, 100)
        c.treasury(before, after, 0)
        c.customer(before, after, +100)
        c.true("customer balance is 0 after using the Advance", after.cust_api == pytest.approx(0), f"balance {after.cust_api}")
        c.finish()


# ================================================================================================================= edits
@allure.epic("Sale")
@allure.feature("Reconciliation - sale edit")
class TestEditReconciliation:

    @allure.story("TC-SALE-SR-101: walk-in edited up (2 -> 3 pcs, paid 100 -> 150): stock -1, Sales +50, Profit by the sale's profit change, "
                  "Treasury and Cash Closer +50, Sale Record row Tk 150 / 150, sale date kept")
    def test_walk_in_edit_up(self, page, sale, checkout, customers, sale_record, edit, api, stock_qty_on):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        after = take(page, sale, customers)
        s1 = api.sale(pk)
        c = Checks()
        c.true("rule: bill and paid 150", (s1["finalPrice"], s1["paidAmount"]) == (150, 150), f"{s1['finalPrice']} / {s1['paidAmount']}")
        _consistent(c, before, after, s0, s1, -1)
        c.treasury(before, after, 50)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-102: Due sale edited DOWN (paid 40 of 100, edited to 1 pc, paid kept, Due & Sale): Due 60 -> 10, customer "
                  "-50, Due Sale and Customer Due -50, stock +1, Sales -50, no money moves")
    def test_due_sale_edit_down(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER DueDn {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(40)
        _ok(*edit.update("Due & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        c = Checks()
        c.true("rule: Due 10", s1["dueAmount"] == pytest.approx(10), f"due {s1['dueAmount']}")
        _consistent(c, before, after, s0, s1, +1)
        c.customer(before, after, -50)
        c.dashboard("customer_due", "Customer Due", before, after, -50)
        c.treasury(before, after, 0)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-103: Due sale edited UP (paid 40 of 100, edited to 3 pcs, paid kept, Due & Sale): Due 60 -> 110, customer "
                  "+50, Due Sale and Customer Due +50, stock -1, Sales +50, no money moves")
    def test_due_sale_edit_up(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER DueUp {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(40)
        _ok(*edit.update("Due & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        c = Checks()
        c.true("rule: Due 110", s1["dueAmount"] == pytest.approx(110), f"due {s1['dueAmount']}")
        _consistent(c, before, after, s0, s1, -1)
        c.customer(before, after, +50)
        c.dashboard("customer_due", "Customer Due", before, after, +50)
        c.treasury(before, after, 0)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-104: Advance sale edited UP (paid 150 on 100, Advance 50; edited to 3 pcs = Tk 150, paid 150): the Advance is "
                  "used up (customer -50 -> 0), stock -1, Sales +50, no money moves")
    def test_advance_sale_edit_up(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER AdvUp {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=150, settle="Advance & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        c = Checks()
        _consistent(c, before, after, s0, s1, -1)
        c.customer(before, after, +50)
        c.true("customer balance 0", after.cust_api == pytest.approx(0), f"balance {after.cust_api}")
        c.treasury(before, after, 0)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-105: Advance sale edited DOWN (paid 150 on 100; edited to 1 pc = Tk 50, paid 150, Advance & Sale): Advance "
                  "50 -> 100 (customer -50), stock +1, Sales -50, no money moves")
    def test_advance_sale_edit_down(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER AdvDn {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=150, settle="Advance & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update("Advance & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        c = Checks()
        _consistent(c, before, after, s0, s1, +1)
        c.customer(before, after, -50)
        c.true("customer balance -100", after.cust_api == pytest.approx(-100), f"balance {after.cust_api}")
        c.treasury(before, after, 0)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-106: a Due sale moved to another customer (A owes 60; Edit Sale Checkout chooses B, paid kept 40): A's balance "
                  "60 -> 0, B's 0 -> 60, Customer Due and Treasury unchanged")
    def test_due_moved_to_other_customer(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        a, b = f"QA ER MvA {run_tag}", f"QA ER MvB {run_tag}"
        customers.open().create(a)
        customers.open().create(b)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=a, paid=40, settle="Due & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, a)
        b0 = float(customers.record(b)["balance"])
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        edit.page.get_by_text("Walk in Customer", exact=True).first.click()      # clear A first: 'Choose Customer' shows only then
        edit.page.wait_for_timeout(1_500)
        co.choose_customer(b)
        co.set_paid(40)
        _ok(*edit.update("Due & Sale"))
        after = take(page, sale, customers, a)
        b1 = float(customers.record(b)["balance"])
        s1 = api.sale(pk)
        c = Checks()
        _consistent(c, before, after, s0, s1, 0)
        c.customer(before, after, -60)
        c.delta("customer B balance (API)", b0, b1, +60)
        c.dashboard("customer_due", "Customer Due", before, after, 0)
        c.treasury(before, after, 0)
        c.finish()

    @allure.story("TC-SALE-SR-107: walk-in moved to a registered customer with less paid (paid 100 -> 60, Due & Sale): Treasury and Cash "
                  "Closer -40, customer +40, Due Sale and Customer Due +40, stock and Sales unchanged")
    def test_walk_in_to_customer_paid_less(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER W2C {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.choose_customer(name)
        co.set_paid(60)
        _ok(*edit.update("Due & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        c = Checks()
        c.true("rule: paid 60, due 40", (s1["paidAmount"], s1["dueAmount"]) == (60, 40), f"{s1['paidAmount']} / {s1['dueAmount']}")
        _consistent(c, before, after, s0, s1, 0)
        c.customer(before, after, +40)
        c.dashboard("customer_due", "Customer Due", before, after, +40)
        c.treasury(before, after, -40)
        _row(c, sale_record, s1)
        c.finish()

    @allure.story("TC-SALE-SR-108: the payment method changed in an edit (CASH 100 -> CARD / BANK / MFS 100): Total Treasury unchanged, "
                  "Dashboard CASH -100 and the new account +100, Cash Closer the same")
    @pytest.mark.parametrize("method", ["CARD", "BANK", "MFS"])
    def test_method_change_moves_accounts(self, page, sale, checkout, customers, sale_record, edit, api, stock_qty_on, method):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers)
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.set_tender(0, method)
        co.set_paid(100)
        _ok(*edit.update())
        after = take(page, sale, customers)
        s1 = api.sale(pk)
        key = method.lower()
        c = Checks()
        c.true("rule: payment is " + method, [p["paymentMethod"]["name"] for p in s1["payments"] if not p.get("cancelled")] == [method],
               str([(p["paymentMethod"]["name"], p["amount"], p.get("cancelled")) for p in s1["payments"]]))
        _consistent(c, before, after, s0, s1, 0)
        c.treasury(before, after, 0)
        c.dashboard("cash", "CASH balance", before, after, -100)
        c.dashboard(key, f"{method} balance", before, after, +100)
        c.delta("Cash Closer, Cash expected (UI)", before.closer["cash"], after.closer["cash"], -100)
        c.delta(f"Cash Closer, {method} expected (UI)", before.closer[key], after.closer[key], +100)
        c.finish()

    @allure.story("TC-SALE-SR-109: a Due sale with a later Pay Due (paid 40 + 30) edited to 1 pc (Tk 50), Customer Paid left as the app "
                  "fills it: the box shows the 70 paid, both payments are kept (70), the extra 20 becomes Advance (customer 30 -> -20), stock "
                  "+1, Sales -50, no money moves")
    def test_edit_after_pay_due_paid_untouched(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER PayEd0 {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        sale_record.open().open_row_action(0, "Pay Due")
        customers.fill_payment(30, "CASH")
        code, _, text = customers.confirm_payment()
        assert code is not None and code < 300, f"Pay Due failed: {text}"
        s0 = api.sale(pk)
        assert s0["paidAmount"] == pytest.approx(70), f"set-up: paid {s0['paidAmount']} after Pay Due"
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        co = edit.to_checkout()
        shown = co.page.get_by_placeholder("Enter paid amount").first.input_value()
        status, body = edit.update(("Advance & Sale", "Profit & Sale", "Due & Sale", "Less & Sale"))
        _ok(status, body)
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        live = [(p["paymentMethod"]["name"], p["amount"]) for p in s1["payments"] if not p.get("cancelled")]
        c = Checks()
        c.true("Edit Sale Checkout pre-fills the paid 70", shown.replace(",", "").startswith("70"), f"Customer Paid box shows {shown!r}")
        c.true("rule: payments total 70 kept", sum(a for _, a in live) == pytest.approx(70), str(live))
        _consistent(c, before, after, s0, s1, +1)
        c.customer(before, after, -50)
        c.true("customer Advance 20", after.cust_api == pytest.approx(-20), f"balance {after.cust_api}")
        c.treasury(before, after, 0)
        c.finish()

    @allure.story("TC-SALE-SR-109b: the same edit after a Pay Due with Customer Paid typed as the total paid so far (70): both payments kept "
                  "(70 in all), customer -20, no money moves (typing the amount already paid must not book new cash)")
    def test_edit_after_pay_due(self, page, sale, checkout, customers, sale_record, edit, api, run_tag, stock_qty_on):
        name = f"QA ER PayEd {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        sale_record.open().open_row_action(0, "Pay Due")
        customers.fill_payment(30, "CASH")
        code, _, text = customers.confirm_payment()
        assert code is not None and code < 300, f"Pay Due failed: {text}"
        s0 = api.sale(pk)
        assert s0["paidAmount"] == pytest.approx(70), f"set-up: paid {s0['paidAmount']} after Pay Due"
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        co = edit.to_checkout()
        shown = co.page.get_by_placeholder("Enter paid amount").first.input_value()
        co.set_paid(70)
        _ok(*edit.update("Advance & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        live = [(p["paymentMethod"]["name"], p["amount"]) for p in s1["payments"] if not p.get("cancelled")]
        c = Checks()
        c.true("Edit Sale Checkout pre-fills the paid 70", shown.replace(",", "").startswith("70"), f"Customer Paid box shows {shown!r}")
        c.true("rule: payments total 70 kept", sum(a for _, a in live) == pytest.approx(70), str(live))
        _consistent(c, before, after, s0, s1, +1)
        c.customer(before, after, -50)
        c.true("customer Advance 20", after.cust_api == pytest.approx(-20), f"balance {after.cust_api}")
        c.treasury(before, after, 0)
        c.finish()
