"""Helpers for the Due collection tests (TC-SALE-DC-*): a snapshot of every place a customer payment touches, payment actions and API calls.

A customer payment (Customer List > Payment History > Add New Payment, Sale Record > Pay Due, Due Collect) posts
POST customer-payments/create/{customer}/{pharmacy} {"customerId","paymentType":PAYMENT|RETURN|BAD_DEBTS?,"amount","paymentMethod":{"id"},"note"};
the server allocates a PAYMENT to the customer's due sales oldest first (each gets a sale payment 'Allocated from customer payment
PAY_CUS_..'). Places checked: customer balance (Customer List row, customers API), every sale's Due and payments (sales API), the
pharmacy's account balances (payment-methods API), Dashboard Customer Due / Total Treasury / per-account (screen and report API),
Cash Closer (today's expected per account), Due Collect tiles (screen and customers/due/summary API), Customer List Due / Advance
tiles and customers/total-count.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field

import allure

from config.settings import settings
from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.dashboard_page import DashboardPage
from pages.sale.due_collect_page import DueCollectPage
from pages.sale.sale_edit_history_page import raw_call
from pages.sale.sale_edit_page import SaleApi
from tests.sale.reconcile import Checks

PID = settings.pharmacy_id
METHOD_IDS: dict[str, int] = {}


def attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str, ensure_ascii=False)[:20_000], name, allure.attachment_type.JSON)


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def methods(api: SaleApi) -> dict[str, float]:
    """The pharmacy's account balances by name (CASH, BANK, CARD, MFS ...) from payment-methods/for-pharmacy."""
    data = api.get(f"payment-methods/for-pharmacy/{PID}?size=50&page=0")
    out = {}
    for m in data.get("content", data) if isinstance(data, dict) else data:
        out[m["paymentMethodName"].upper()] = float(m.get("balance") or 0)
        METHOD_IDS[m["paymentMethodName"].upper()] = m["id"]
    return out


def method_id(api: SaleApi, name: str) -> int:
    if not METHOD_IDS:
        methods(api)
    return METHOD_IDS[name.upper()]


@dataclass
class DueSnap:
    dash_ui: dict
    dash_api: dict
    closer: dict
    accounts: dict
    summary: dict
    counts: dict
    dc_ui: dict
    list_tiles: dict
    cust_ui: float | None = None
    cust_api: float | None = None
    sales: dict = field(default_factory=dict)        # sale id -> {dueAmount, paidAmount, live payments}


def customer_list_tiles(customers) -> dict:
    t = re.sub(r"\s+", " ", customers.open().page.locator("main").inner_text())
    out = {}
    for key, label in (("due", "Due"), ("advance", "Advance")):
        m = re.search(rf"\b{label} \((\d+)\) Tk (-?[\d,.]+)", t)
        out[key] = (int(m.group(1)), _num(m.group(2))) if m else (None, float("nan"))
    return out


def sale_state(api: SaleApi, pk: int) -> dict:
    s = api.sale(pk)
    live = [(p.get("paymentNumber"), p["paymentMethod"]["name"], float(p["amount"]), p.get("customerPaymentNumber"))
            for p in s.get("payments", []) if not p.get("cancelled")]
    return {"due": float(s.get("dueAmount") or 0), "paid": float(s.get("paidAmount") or 0), "status": s.get("status"),
            "payments": live, "saleNumber": s.get("saleNumber")}


def take_due(page, customers, name: str | None = None, sales: tuple = ()) -> DueSnap:
    api = SaleApi(page)
    dash = DashboardPage(page).open()
    snap = DueSnap(dash.ui(), dash.api(), CashCloserPage(page).open().expected(), methods(api),
                   api.get(f"customers/due/summary/{PID}"), api.get(f"customers/total-count/{PID}"),
                   DueCollectPage(page).open().tiles(), customer_list_tiles(customers))
    if name:
        snap.cust_ui = customers.open().search(name).balance(name)
        snap.cust_api = float(customers.record(name)["balance"])
    for pk in sales:
        snap.sales[pk] = sale_state(api, pk)
    return snap


class DueChecks(Checks):
    """Checks for a customer payment of ``cash_in`` Tk (into account ``account``) that changes the customer's balance by ``cust``
    (Due +, Advance -) and the pharmacy's total Due by ``due_total`` and total Advance by ``adv_total``."""

    def money(self, b: DueSnap, a: DueSnap, cash_in: float, account: str = "CASH") -> None:
        key = account.lower()
        self.delta(f"account {account} balance (payment-methods API)", b.accounts.get(account, 0), a.accounts.get(account, 0), cash_in)
        for other in ("CASH", "BANK", "CARD", "MFS"):
            if other != account and other in b.accounts:
                self.delta(f"account {other} balance unchanged (API)", b.accounts[other], a.accounts[other], 0)
        self.dashboard("treasury_total", "Total Treasury", b, a, cash_in)
        self.dashboard(key, f"Dashboard {account}", b, a, cash_in)
        self.delta("Cash Closer total expected (UI)", b.closer["total"], a.closer["total"], cash_in)
        self.delta(f"Cash Closer {account} expected (UI)", b.closer.get(key, float("nan")), a.closer.get(key, float("nan")), cash_in)

    def balances(self, b: DueSnap, a: DueSnap, cust: float, due_total: float, adv_total: float = 0) -> None:
        if b.cust_api is not None:
            self.delta("customer balance, Customer List (UI)", b.cust_ui, a.cust_ui, cust)
            self.delta("customer balance, customers API", b.cust_api, a.cust_api, cust)
        self.dashboard("customer_due", "Customer Due", b, a, due_total)
        self.delta("Due Collect Total due Tk (UI)", b.dc_ui["total"][1], a.dc_ui["total"][1], due_total, tol=1.0)
        self.delta("Due Collect Total due (summary API)", b.summary["totalDueAmount"], a.summary["totalDueAmount"], due_total)
        self.delta("customers/total-count totalDue", b.counts["totalDue"], a.counts["totalDue"], due_total)
        self.delta("Customer List Due tile Tk (UI)", b.list_tiles["due"][1], a.list_tiles["due"][1], due_total, tol=1.0)
        self.delta("customers/total-count totalAdvance", b.counts["totalAdvance"], a.counts["totalAdvance"], adv_total)
        self.delta("Customer List Advance tile Tk (UI)", b.list_tiles["advance"][1], a.list_tiles["advance"][1], adv_total, tol=1.0)

    def no_sale_change(self, b: DueSnap, a: DueSnap) -> None:
        self.dashboard("sales", "Sales (a payment is not a sale)", b, a, 0)
        self.dashboard("profit", "Profit (a payment is not profit)", b, a, 0, api_tol=0.1)


# ------------------------------------------------------------------ actions
def row_index(sale_record, sale_no: str) -> int:
    sale_record.open()
    want = sale_no.lstrip("#")
    for i in range(min(sale_record.row_count(), 15)):
        if sale_record.row(i).sale_id.lstrip("#") == want:
            return i
    raise AssertionError(f"sale {sale_no} is not among the first 15 Sale Record rows")


def pay_due(sale_record, customers, sale_no: str, amount, method: str = "CASH", note: str | None = None) -> tuple:
    """Sale Record > row of ``sale_no`` > Pay Due > amount / method (/ note) > Confirm New Payment once."""
    sale_record.open_row_action(row_index(sale_record, sale_no), "Pay Due")
    customers.page.wait_for_timeout(2_000)
    preview = drawer_preview(customers.page)
    customers.fill_payment(amount, method)
    if note is not None:
        customers.page.locator("[role=dialog]:visible").last.locator("textarea, input[placeholder*='ote' i]").last.fill(note)
    after = drawer_preview(customers.page)
    status, body, text = customers.confirm_payment()
    return status, body, text, preview, after


def pay_customer(customers, name: str, amount, method: str = "CASH", ptype: str | None = None, note: str | None = None) -> tuple:
    """Customer List > Payment History > Add New Payment for ``name``; (status, request body, toast, drawer preview after typing)."""
    customers.open().search(name)
    customers.open_payment_form(name).fill_payment(amount, method, ptype)
    if note is not None:
        customers.page.locator("[role=dialog]:visible").last.locator("textarea, input[placeholder*='ote' i]").last.fill(note)
    after = drawer_preview(customers.page)
    status, body, text = customers.confirm_payment()
    customers.page.keyboard.press("Escape")
    return status, body, text, after


def drawer_preview(page) -> dict:
    """'Current balance Due/Advance Tk n' and 'After this payment Due/Advance Tk n' of the payment drawer (signed: Due +, Advance -)."""
    t = re.sub(r"\s+", " ", page.locator("[role=dialog]:visible").last.inner_text())
    out = {}
    for key, label in (("current", "Current balance"), ("after", "After this payment")):
        m = re.search(re.escape(label) + r" (Due|Advance)? ?Tk (-?[\d,.]+)", t)
        if m:
            out[key] = (-1 if m.group(1) == "Advance" else 1) * _num(m.group(2))
    return out


def payments_of(api: SaleApi, customer_id: int, ptype: str = "PAYMENT", size: int = 20) -> list[dict]:
    data = api.get(f"customer-payments/{PID}?paymentType={ptype}&page=0&size={size}")
    return [p for p in data.get("content", []) if p.get("customerId") == customer_id]


def post_payment(api: SaleApi, customer_path: int, body: dict) -> tuple[int, str]:
    return raw_call(api, "POST", f"customer-payments/create/{customer_path}/{PID}", json.dumps(body))


def create_with_due_date(customers, name: str, balance, days_from_today: int) -> None:
    """New customer with an opening Due and a Due Payment Date ``days_from_today`` (negative = in the past)."""
    from pages.sale.customer_page import unique_phone
    customers.open().open_add_form().fill_add_form(name, unique_phone(), balance=balance, balance_type="Due")
    box = customers.page.get_by_placeholder("Due payment date")
    box.click()
    box.fill((dt.date.today() + dt.timedelta(days=days_from_today)).isoformat())
    customers.page.keyboard.press("Enter")
    customers.page.wait_for_timeout(600)
    status, body, text = customers.submit_add_form()
    assert status is not None and status < 300, f"creating {name} with a due date failed: {status} {text}"
