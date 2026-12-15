"""Helpers for the Sale Return reconciliation / display / damage tests (TC-SALE-RT-25..).

Return screen (/sale-return?saleId=..): a Return Qty box per line and 'Return to Customer Tk n' at the bottom; 'Go to Return Checkout'
opens the drawer: Refund 'Return by Cash' / 'Adjust with Customer Wallet', a payment method select, Total Return Items, Return Price,
Exchange Price, Return to Customer, Adjusted with Due, Cash to Return, Customer Balance 'Tk a due -> Tk b due', Total Price (was), Revised
Price; 'Complete Sale Return' posts POST sales/return/{saleId}/{pharmacy} with {"items":[{"saleItemId","quantity"}],"note","refundMode",
"paymentMethod"} (probed 2026-12-02).
"""
from __future__ import annotations

import json
import re

import allure

from config.settings import settings
from pages.sale.sale_edit_history_page import raw_call

PID = settings.pharmacy_id
DRAWER_LABELS = ("Total Return Items", "Return Price", "Exchange Price", "Return to Customer", "Adjusted with Due", "Cash to Return",
                 "Round Off", "Round off", "Rounding", "Total Price (was)", "Revised Price")


def attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str, ensure_ascii=False)[:20_000], name, allure.attachment_type.JSON)


def open_return_for(sale_record, sale_return, sale_no: str):
    """Return Sale for the Sale Record row of ``sale_no`` (a return adds its own row on top, so the sale is not always row 0)."""
    sale_record.open()
    want = sale_no.lstrip("#")
    for i in range(min(sale_record.row_count(), 15)):
        if sale_record.row(i).sale_id.lstrip("#") == want:
            return sale_return.open_from_record(sale_record, i)
    raise AssertionError(f"sale {sale_no} is not among the first 15 Sale Record rows")


def footer_text(page) -> str:
    """The raw 'Return to Customer Tk ...' text at the bottom of the return screen (to check the number of decimals)."""
    text = page.locator("main").inner_text().replace("\n", " ")
    m = re.search(r"Return to Customer\s*(Tk\s*-?[\d,]+(?:\.\d+)?)", text)
    return m.group(1) if m else ""


def drawer(page):
    return page.locator("[role=dialog]:visible").last


def drawer_text(page) -> str:
    return drawer(page).inner_text()


def drawer_figures(page) -> dict:
    """Every labelled figure of the Return Checkout drawer (numbers), plus the Customer Balance text."""
    text = drawer_text(page).replace("\n", " ")
    out: dict = {}
    for label in DRAWER_LABELS:
        m = re.search(re.escape(label) + r"\s*(?:Tk\s*)?(-?[\d,]+(?:\.\d+)?)", text)
        if m:
            out[label] = float(m.group(1).replace(",", ""))
    m = re.search(r"Customer Balance\s*(.+?)(?:Total Price|Revised|Complete|$)", text)
    if m:
        out["Customer Balance"] = m.group(1).strip()
    return out


def choose_mode(page, mode: str | None) -> None:
    """``cash`` = Return by Cash, ``wallet`` = Adjust with Customer Wallet (only offered for a registered customer)."""
    if not mode:
        return
    label = {"cash": "Return by Cash", "wallet": "Adjust with Customer Wallet"}[mode]
    drawer(page).get_by_text(label, exact=True).first.click()
    page.wait_for_timeout(1_000)


def choose_method(page, method: str | None) -> None:
    """The refund payment method select in the drawer (CASH / CARD / BANK / MFS)."""
    if not method:
        return
    select = drawer(page).locator(".ant-select").last
    select.click()
    select.locator("input").first.fill(method)
    page.wait_for_timeout(600)
    page.keyboard.press("Enter")
    page.wait_for_timeout(800)
    chosen = select.inner_text().strip().upper()
    assert chosen == method.upper(), f"refund method shows {chosen!r} after choosing {method}"


def do_return(page, sale_record, sale_return, sale_no: str, qtys: list, mode: str | None = None, method: str | None = None,
              complete: bool = True) -> dict:
    """Open the return for ``sale_no``, type the Return Qty of each line (``qtys[i]``; 0/None skips), read the screen and the drawer,
    then (``complete``) Complete Sale Return once. Returns {footer, preview, figures, drawer, status, body}."""
    open_return_for(sale_record, sale_return, sale_no)
    for i, q in enumerate(qtys):
        if q:
            sale_return.set_return_qty(i, q)
    out = {"footer": footer_text(page), "preview": sale_return.refund_preview()}
    sale_return.go_to_return_checkout()
    choose_mode(page, mode)
    choose_method(page, method)
    page.wait_for_timeout(800)
    out["figures"], out["drawer"] = drawer_figures(page), drawer_text(page)
    out["status"] = out["body"] = None
    if complete:
        out["status"], out["body"] = sale_return.complete_once()
        assert out["status"] is not None and out["status"] < 300, f"the return failed: {out['status']} {str(out['body'])[:300]}"
    return out


def post_return(api, sale_pk: int, body: dict, pharmacy: str = PID) -> tuple[int, str]:
    return raw_call(api, "POST", f"sales/return/{sale_pk}/{pharmacy}", json.dumps(body))


def returned(api, sale_pk: int) -> list:
    """(saleItemId, qty, returnedQty) of every line of the sale."""
    s = api.sale(sale_pk)
    return [(i.get("id"), i.get("qty"), i.get("returnedQty") or 0) for i in s.get("items", [])]
