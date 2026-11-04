"""Reconciliation: after a sale, a sale edit, a cancel, a return and a customer payment, do the stock, the batches, the customer's
balance, the Dashboard and the Cash Closer all move by the right amount?

Every figure is checked on the SCREEN and in the API behind it (see tests/sale/reconcile.py). A scenario takes a snapshot before the
action and one after, then collects ALL mismatches, so a single run names every module that is out of step.
Product: TEST PRODUCT (many batches; the first page of batches in Product Details is compared). Sales are 1-2 pcs at Tk 50.
Batch cases covered by test_batches_follow_sale_return_cancel: TC-SALE-IV-01 (single-batch deduction), IV-02/IV-03 (FEFO order: test_fefo_batches.py),
IV-07 (return restores the source batch); Treasury: TC-SALE-DB-05 (Dashboard and Cash Closer move by the paid / refunded amounts).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.reconcile import Checks, make_sale, read_product, take
from tests.sale.stock.test_fefo_batches import FEFO_PRODUCT, batches  # noqa: F401  (the fixture buys two known batches of FEFO_PRODUCT)

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@pytest.fixture()
def stock_qty_on(default_config):
    """The POS dropdown only shows stock when Stock Qty is ON (restored by default_config afterwards)."""
    default_config.apply({"stockQty": True})


def _return(sale_record, sale_return, qty: int) -> None:
    sale_return.open_from_record(sale_record.open(), 0)
    sale_return.set_return_qty(0, qty).go_to_return_checkout()
    status, body = sale_return.complete_once()
    assert status is not None and status < 300, f"return failed: {status} {body[:200]}"


@allure.epic("Sale")
@allure.feature("Reconciliation")
class TestReconciliation:

    @allure.story("Batches: a sale of 1, a return of it, a second sale of 1 and its cancel move the product's two batches by the right pieces")
    def test_batches_follow_sale_return_cancel(self, page, stock_qty_on, batches, sale, checkout, sale_record, sale_return):  # noqa: F811
        def state():
            return read_product(page, sale, FEFO_PRODUCT)

        def check(label, before, after, expected):
            c = Checks()
            c.delta(f"{label}: stock, My Products row (UI)", before.ui_row, after.ui_row, expected)
            c.delta(f"{label}: stock, Product Details (UI)", before.ui_details, after.ui_details, expected)
            c.delta(f"{label}: stock, POS dropdown (UI)", before.ui_dropdown, after.ui_dropdown, expected)
            c.delta(f"{label}: stock, products API", before.api_qty, after.api_qty, expected)
            c.batches(f"{label}: batches, Product Details (UI)", before.ui_batches, after.ui_batches, expected)
            c.batches(f"{label}: batches, stock-batches API", before.api_batches, after.api_batches, expected)
            return c.failures

        failures = []
        s0 = state()
        make_sale(sale, checkout, qty=1, price=1000, product=FEFO_PRODUCT)       # the two batches may hold only 1 pc each
        s1 = state()
        failures += check("sale of 1", s0, s1, -1)
        _return(sale_record, sale_return, 1)
        s2 = state()
        failures += check("return of 1", s1, s2, +1)
        make_sale(sale, checkout, qty=1, price=1000, product=FEFO_PRODUCT)
        s3 = state()
        failures += check("second sale of 1", s2, s3, -1)
        toast = sale_record.open().cancel_row(0)
        assert "cancel" in toast.lower(), f"the cancel did not go through: {toast!r}"
        s4 = state()
        failures += check("cancel of the sale of 1", s3, s4, +1)
        same = Checks()
        same.same_batches("return of 1 puts the piece back into its batch (UI)", s0.ui_batches, s2.ui_batches)
        same.same_batches("return of 1 puts the piece back into its batch (API)", s0.api_batches, s2.api_batches)
        same.same_batches("cancel puts the piece back into its batch (UI)", s2.ui_batches, s4.ui_batches)
        same.same_batches("cancel puts the piece back into its batch (API)", s2.api_batches, s4.api_batches)
        failures += same.failures
        assert not failures, "reconciliation mismatches:\n  - " + "\n  - ".join(failures)

    @allure.story("Sale: a 2 pc walk-in sale moves stock, batches, Dashboard and Cash Closer")
    @allure.issue("BUG-SALE-004")
    def test_walk_in_sale(self, page, sale, checkout, customers, sale_record, stock_qty_on):
        before = take(page, sale, customers)
        body = make_sale(sale, checkout, qty=2, price=50)
        after = take(page, sale, customers)
        c = Checks()
        c.stock(before, after, -2)
        c.dashboard("sales", "Sales", before, after, body["finalPrice"])
        c.dashboard("profit", "Profit", before, after, body["approximateProfit"])
        for key, label in (("due_sale", "Due Sale"), ("customer_return", "Customer Return"), ("customer_due", "Customer Due")):
            c.dashboard(key, label, before, after, 0)
        c.treasury(before, after, body["paidAmount"])
        c.true("Stock Value falls (UI)", after.dash_ui["stock_value"] < before.dash_ui["stock_value"],
               f"{before.dash_ui['stock_value']:g} -> {after.dash_ui['stock_value']:g}")
        c.true("Stock Value falls (API)", after.dash_api["stock_value"] < before.dash_api["stock_value"],
               f"{before.dash_api['stock_value']:g} -> {after.dash_api['stock_value']:g}")
        top = sale_record.open().top_row()
        c.true("Sale Record top row (UI)", top.bill == body["finalPrice"] and top.paid == body["paidAmount"] and top.status == "Paid", top.raw)
        c.finish()

    @allure.story("Sale on credit: a part-paid sale to a registered customer raises Due Sale, Customer Due and the customer's balance")
    def test_due_sale_to_registered_customer(self, page, sale, checkout, customers, run_tag, stock_qty_on):
        name = f"QA RC Due {run_tag}"
        customers.open().create(name)
        before = take(page, sale, customers, name)
        body = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
        after = take(page, sale, customers, name)
        c = Checks()
        c.true("sale response", body["dueAmount"] == 60 and body["paidAmount"] == 40, str(body)[:200])
        c.stock(before, after, -2)
        c.dashboard("sales", "Sales", before, after, body["finalPrice"])
        c.dashboard("due_sale", "Due Sale", before, after, body["dueAmount"])
        c.dashboard("customer_due", "Customer Due", before, after, body["dueAmount"])
        c.treasury(before, after, body["paidAmount"])
        c.customer(before, after, body["dueAmount"])
        c.finish()

    @allure.story("Sale edit: changing 2 pcs to 1 gives the stock back and moves Sales and the treasury by the bill / paid change")
    def test_edit_sale_quantity(self, page, sale, checkout, customers, sale_record, stock_qty_on):
        body = make_sale(sale, checkout, qty=2, price=50)
        cost_per_pc = (body["finalPrice"] - body["approximateProfit"]) / 2
        old = sale_record.open().top_row()
        before = take(page, sale, customers)
        toast = sale_record.open().edit_first_line_qty(0, 1)
        assert toast and not re.search(r"error|fail|invalid|not ", toast, re.I), f"the edit did not save: {toast!r}"
        new = sale_record.open().top_row()
        after = take(page, sale, customers)
        c = Checks()
        c.true("edited bill (UI)", new.bill == 50, f"bill {old.bill} -> {new.bill}")
        c.stock(before, after, +1)
        c.dashboard("sales", "Sales", before, after, new.bill - old.bill)
        # the edit settles the difference with "Profit & Sale" (the customer keeps what was paid), so profit = paid - cost:
        # it changes by the change in paid plus the cost of the piece that went back to stock
        c.dashboard("profit", "Profit", before, after, (new.paid - old.paid) + cost_per_pc, api_tol=0.1)
        c.treasury(before, after, new.paid - old.paid)
        c.finish()

    @allure.story("Cancel: a cancelled sale returns its pieces and takes its sales, profit and money back out")
    def test_cancel_sale(self, page, sale, checkout, customers, sale_record, stock_qty_on):
        body = make_sale(sale, checkout, qty=2, price=50)
        before = take(page, sale, customers)
        toast = sale_record.open().cancel_row(0)
        assert "cancel" in toast.lower(), f"the cancel did not go through: {toast!r}"
        after = take(page, sale, customers)
        c = Checks()
        c.true("Sale Record status (UI)", sale_record.open().top_row().status == "Cancelled", sale_record.top_row().raw)
        c.stock(before, after, +2)
        c.dashboard("sales", "Sales", before, after, -body["finalPrice"])
        c.dashboard("profit", "Profit", before, after, -body["approximateProfit"], api_tol=0.1)
        c.treasury(before, after, -body["paidAmount"])
        c.finish()

    @allure.story("Return: returning 1 of 2 pcs restores the stock, shows under Customer Return and takes the refund out of the money")
    @allure.issue("BUG-SALE-009")
    def test_partial_return(self, page, sale, checkout, customers, sale_record, sale_return, stock_qty_on):
        body = make_sale(sale, checkout, qty=2, price=50)
        before = take(page, sale, customers)
        _return(sale_record, sale_return, 1)
        after = take(page, sale, customers)
        c = Checks()
        c.stock(before, after, +1)
        c.dashboard("customer_return", "Customer Return", before, after, 50)
        c.dashboard("sales", "Sales (a return is not a sale)", before, after, 0)
        c.dashboard("profit", "Profit", before, after, -body["approximateProfit"] / 2, api_tol=0.1)
        c.treasury(before, after, -50)
        c.finish()

    @allure.story("Return on a part-paid sale: the Tk 50 refund reduces the customer's Due or the cash, and the two always add up to 50")
    @allure.issue("BUG-SALE-059")
    def test_return_on_due_sale(self, page, sale, checkout, customers, sale_record, sale_return, run_tag, stock_qty_on):
        name = f"QA RC Ret {run_tag}"
        customers.open().create(name)
        make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
        before = take(page, sale, customers, name)
        _return(sale_record, sale_return, 1)
        after = take(page, sale, customers, name)
        c = Checks()
        c.stock(before, after, +1)
        c.dashboard("customer_return", "Customer Return", before, after, 50)
        for src, b_cust, a_cust, b_dash, a_dash in (
                ("UI", before.cust_ui, after.cust_ui, before.dash_ui["treasury_total"], after.dash_ui["treasury_total"]),
                ("API", before.cust_api, after.cust_api, before.dash_api["treasury_total"], after.dash_api["treasury_total"])):
            due_drop, cash_drop = b_cust - a_cust, b_dash - a_dash
            c.true(f"refund split, {src}", abs(due_drop + cash_drop - 50) <= 1.0,
                   f"Due fell by {due_drop:g} and the treasury by {cash_drop:g}; together they must be the Tk 50 refund")
        c.delta("Dashboard Customer Due follows the customer (UI)", before.dash_ui["customer_due"], after.dash_ui["customer_due"],
                after.cust_ui - before.cust_ui, tol=1.0)
        c.finish()

    @allure.story("Customer payment: Tk 40 cash against a Due of 100 lowers the balance and Customer Due and raises the cash")
    def test_customer_payment(self, page, sale, customers, run_tag, stock_qty_on):
        name = f"QA RC Pay {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        before = take(page, sale, customers, name)
        customers.open().search(name)
        customers.open_payment_form(name).fill_payment(40, "CASH")
        status, _, text = customers.confirm_payment()
        assert status is not None and status < 300, text
        after = take(page, sale, customers, name)
        c = Checks()
        c.customer(before, after, -40)
        c.dashboard("customer_due", "Customer Due", before, after, -40)
        c.treasury(before, after, +40)
        c.dashboard("cash", "CASH balance", before, after, +40)
        c.delta("Cash Closer, Cash expected (UI)", before.closer["cash"], after.closer["cash"], +40)
        c.stock(before, after, 0)
        c.dashboard("sales", "Sales", before, after, 0)
        c.finish()

    @allure.story("Bad Debts write-off: clears the customer's Due and Customer Due and moves no money")
    @allure.issue("BUG-SALE-028")
    def test_bad_debt_write_off(self, page, sale, customers, run_tag, stock_qty_on):
        name = f"QA RC Bad {run_tag}"
        customers.open().create(name, balance=100, balance_type="Due")
        before = take(page, sale, customers, name)
        customers.open().search(name)
        customers.open_payment_form(name).fill_payment(100, "CASH", ptype="Bad Debts")
        status, _, text = customers.confirm_payment()
        assert status is not None and status < 300, text
        after = take(page, sale, customers, name)
        c = Checks()
        c.customer(before, after, -100)
        c.dashboard("customer_due", "Customer Due", before, after, -100)
        c.treasury(before, after, 0)
        c.finish()
