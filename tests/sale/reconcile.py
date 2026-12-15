"""Reconciliation helpers: take a snapshot of everything a sale / edit / cancel / return / customer payment touches, from the
SCREENS and from the API behind them, so a test can compare before and after.

Sources per figure
  product stock   My Products row (UI) | Product Details "Current Stock" (UI) | POS search dropdown (UI) | pharmacy-products API
  batches         Product Details batch rows (UI) | stock-batches API
  customer        Customer List balance cell (UI) | customers API
  dashboard       Sale Summary / Inventory / Treasury cards (UI) | reports/* API
  cash closer     today's Expected column (UI)
Deltas are checked for every source; a failing source is named in the message, so a UI-only or API-only defect is visible.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from config import settings
from pages.sale.customer_page import CustomerPage
from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.dashboard_page import DashboardPage
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term


def _num(text: str) -> float:
    return float(text.replace(",", ""))


@dataclass
class ProductState:
    ui_row: float = float("nan")          # My Products row, pieces
    ui_details: float = float("nan")      # Product Details > Current Stock, pieces
    ui_dropdown: float = float("nan")     # POS search dropdown (Stock Qty switch ON), pieces
    api_qty: float = float("nan")         # pharmacy-products API 'quantity'
    ui_batches: dict = field(default_factory=dict)    # {(batchNo, inventoryNo): pieces}, first page of Product Details
    api_batches: dict = field(default_factory=dict)   # same from stock-batches API


def read_product(page, sale, name: str = PRODUCT) -> ProductState:
    st = ProductState()
    st.ui_dropdown = sale.open().stock_in_dropdown(term(name))[0]
    captured: dict = {}

    def on_response(resp):
        if resp.request.method != "GET":
            return
        try:
            if f"/pharmacy-products/{settings.pharmacy_id}?" in resp.url and "searchKey" in resp.url:
                captured["list"] = resp.json()
            elif "/stock-batches/" in resp.url and "page=0" in resp.url and "batches" not in captured:
                captured["batches"] = resp.json()
        except Exception:
            pass

    page.on("response", on_response)
    try:
        page.goto("/my-products?size=10&searchKey=" + name.replace(" ", "%20"))
        row = page.locator("tr.ant-table-row").filter(has_text=name).first
        row.wait_for(state="visible", timeout=120_000)
        page.wait_for_timeout(3_000)
        m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*pcs", re.sub(r"\s+", " ", row.inner_text()))
        st.ui_row = _num(m.group(1)) if m else float("nan")
        row.locator("td").last.locator("div[style*='cursor']").first.click()
        dlg = page.get_by_role("dialog")
        dlg.wait_for(state="visible", timeout=30_000)
        try:                                                  # a product with no stock left lists no batches
            dlg.locator("tbody tr.ant-table-row").first.wait_for(state="visible", timeout=120_000)
        except Exception:
            pass
        page.wait_for_timeout(3_000)
        text = re.sub(r"\s+", " ", dlg.inner_text())
        m = re.search(r"Current Stock (-?[\d,]+(?:\.\d+)?) pcs", text)
        st.ui_details = _num(m.group(1)) if m else float("nan")
        for tr in dlg.locator("tbody tr.ant-table-row").all():
            t = re.sub(r"\s+", " ", tr.inner_text())
            key = re.match(r"(\S+) (INV_\S+)", t)
            qty = re.search(r"(-?[\d,]+(?:\.\d+)?) pcs", t)
            if key and qty:
                st.ui_batches[key.groups()] = _num(qty.group(1))
    finally:
        page.remove_listener("response", on_response)
    for item in (captured.get("list") or {}).get("content", []):
        if item.get("productName") == name:
            st.api_qty = float(item.get("quantity"))
            break
    for b in (captured.get("batches") or {}).get("content", []):
        st.api_batches[(b.get("batchNo"), b.get("inventoryNumber"))] = float(b.get("availableQuantity"))
    return st


@dataclass
class Snap:
    product: ProductState
    dash_ui: dict
    dash_api: dict
    closer: dict
    cust_ui: float | None = None          # signed balance from the Customer List: Due +, Advance -
    cust_api: float | None = None


def take(page, sale, customers: CustomerPage, customer: str | None = None) -> Snap:
    product = read_product(page, sale)
    dash = DashboardPage(page).open()
    snap = Snap(product, dash.ui(), dash.api(), CashCloserPage(page).open().expected())
    if customer:
        snap.cust_ui = customers.open().search(customer).balance(customer)
        snap.cust_api = float(customers.record(customer)["balance"])
    return snap


class Checks:
    """Collects every mismatch of a scenario so one run reports them all."""

    def __init__(self):
        self.failures: list[str] = []

    def delta(self, label: str, before: float, after: float, expected: float, tol: float = 0.01) -> None:
        change = after - before
        if not (change == change) or abs(change - expected) > tol:           # NaN-safe
            self.failures.append(f"{label}: {before:g} -> {after:g} (changed {change:g}, expected {expected:g})")

    def batches(self, label: str, before: dict, after: dict, expected: float) -> None:
        """Total pieces of the listed batches changed by ``expected``. Use it only for a product whose batches all fit the first page
        (Product Details lists 10): a batch that sold out drops off the list and a returned piece brings it back."""
        change = sum(after.values()) - sum(before.values())
        if abs(change - expected) > 0.01:
            self.failures.append(f"{label}: batches changed by {change:g}, expected {expected:g} ({before} -> {after})")

    def same_batches(self, label: str, earlier: dict, later: dict) -> None:
        """The pieces are back in the very batches they came from: the two listings are identical."""
        if earlier != later:
            self.failures.append(f"{label}: batches differ ({earlier} vs {later})")

    def true(self, label: str, ok: bool, detail: str = "") -> None:
        if not ok:
            self.failures.append(f"{label}: {detail}")

    def stock(self, before: Snap, after: Snap, expected: float, batches: bool = False) -> None:
        """Product stock on every screen and in the API, and the Dashboard unit count. ``batches`` also compares the first page of
        Product Details batches - only meaningful for a product with few batches (TEST PRODUCT has 663 and the sale takes its pieces
        from a batch that is not on the first page)."""
        b, a = before.product, after.product
        self.delta("stock, My Products row (UI)", b.ui_row, a.ui_row, expected)
        self.delta("stock, Product Details (UI)", b.ui_details, a.ui_details, expected)
        self.delta("stock, POS dropdown (UI)", b.ui_dropdown, a.ui_dropdown, expected)
        self.delta("stock, products API", b.api_qty, a.api_qty, expected)
        if batches:
            self.batches("batches, Product Details (UI)", b.ui_batches, a.ui_batches, expected)
            self.batches("batches, stock-batches API", b.api_batches, a.api_batches, expected)
        self.delta("Dashboard Units in Stock (UI)", before.dash_ui["units_in_stock"], after.dash_ui["units_in_stock"], expected)
        self.delta("Dashboard Units in Stock (API)", before.dash_api["units_in_stock"], after.dash_api["units_in_stock"], expected)

    def dashboard(self, key: str, label: str, before: Snap, after: Snap, expected: float, ui_tol: float = 1.0,
                  api_tol: float = 0.05) -> None:
        """A Dashboard figure: the screen (rounded to whole taka) and the report API."""
        self.delta(f"Dashboard {label} (UI)", before.dash_ui[key], after.dash_ui[key], expected, tol=ui_tol)
        self.delta(f"Dashboard {label} (API)", before.dash_api[key], after.dash_api[key], expected, tol=api_tol)

    def treasury(self, before: Snap, after: Snap, expected: float) -> None:
        self.dashboard("treasury_total", "Total Treasury", before, after, expected)
        self.delta("Cash Closer total expected (UI)", before.closer["total"], after.closer["total"], expected)

    def customer(self, before: Snap, after: Snap, expected: float) -> None:
        self.delta("customer balance, Customer List (UI)", before.cust_ui, after.cust_ui, expected)
        self.delta("customer balance, customers API", before.cust_api, after.cust_api, expected)

    def finish(self) -> None:
        assert not self.failures, "reconciliation mismatches:\n  - " + "\n  - ".join(self.failures)


def make_sale(sale, checkout, qty: int = 2, price=50, customer: str | None = None, paid=None, settle: str | None = None,
              product: str = PRODUCT) -> dict:
    """Complete a sale of PRODUCT and return the sale response (totalPrice, finalPrice, paidAmount, dueAmount, approximateProfit...).
    ``settle`` is the shortfall/excess dialog option to click ('Due & Sale', 'Less & Sale / Discount', 'Profit & Sale')."""
    sale.open()
    sale.add_line(term(product), qty, price=price, named=product)
    sale.go_to_checkout()
    if customer:
        checkout.choose_customer(customer)
    if paid is None and price is not None and not settle:
        paid = qty * price                       # type it: the pre-filled amount is not sent when Complete Sale is clicked at once (BUG-SALE-083)
    if paid is not None:
        checkout.set_paid(paid)
    if settle:
        checkout.complete_btn.click()
        status, body = checkout.settle(settle)
    else:
        status, body = checkout.complete_once()
    assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
    return json.loads(body)
