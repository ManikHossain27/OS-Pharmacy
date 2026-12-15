"""Sale Return, new process (explored 2026-12-08): /sale-return, its checkout PAGE /sale-return/checkout, and /sale-return-record.

Has Invoice (/sale-return?saleId=..): tabs 'Return Items n' / 'Exchange Items n', one Return Qty box per sold line. No Invoice (?mode=no-invoice,
only with Sale Config 'No Invoice Return' ON): product + batch (or 'New batch': #newBatchNo, #expiryDate) + #qty + #retailPrice, 'Add to Return Cart'.
Exchange: #productId #qty #retailPrice #discountValue, 'Add to Exchange Cart'. Checkout: 'Enter refund amount' or 'Enter paid amount', payment method
select, 'Complete Sale Return' -> POST sales/return/{sale}/{pharmacy} or sales/return/no-invoice/{pharmacy}; cancel -> PUT sales/return/cancel/{return}/{pharmacy}.
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

ROWS = "main tbody tr.ant-table-row"
OPTIONS = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"


def _n(text: str) -> float:
    return float(text.replace(",", ""))


class ReturnScreen(BasePage):
    ROUTE = "/sale-return"

    def flat(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").first.inner_text())

    @property
    def checkout_btn(self):
        return self.page.get_by_role("button", name="Go to Return Checkout")

    @property
    def complete_btn(self):
        return self.page.get_by_role("button", name="Complete Sale Return")

    @property
    def qty_boxes(self):
        return self.page.locator(f"{ROWS} input")

    @allure.step("Open Sale Return (sale {sale_id}, no invoice {no_invoice})")
    def open(self, sale_id: int | None = None, no_invoice: bool = False) -> "ReturnScreen":
        query = f"?saleId={sale_id}" if sale_id else ("?mode=no-invoice" if no_invoice else "")
        self.goto_ready(self.ROUTE + query, self.checkout_btn, state="visible", timeout=120_000)
        if sale_id:
            self.page.locator(ROWS).first.wait_for(state="visible", timeout=60_000)
        self.page.wait_for_timeout(1_500)
        if no_invoice:
            self.clear_cart()
        return self

    def clear_cart(self) -> "ReturnScreen":
        """The No Invoice return / exchange carts are kept between visits: empty both so a test starts clean."""
        for name in ("Exchange", "Return"):
            if not self.tab_count(name):
                continue
            self.tab(name)
            for _ in range(30):
                rows = self.page.locator(ROWS)
                if not rows.count() or not self.tab_count(name):
                    break
                rows.first.locator("td").last.locator("svg").last.click()
                self.page.wait_for_timeout(800)
        return self

    def tab(self, name: str) -> "ReturnScreen":
        self.page.locator("main").get_by_role("button", name=re.compile(rf"^{name} Items")).click()
        self.page.wait_for_timeout(1_200)
        return self

    def tab_count(self, name: str) -> int:
        m = re.search(rf"{name} Items (\d+)", self.flat())
        return int(m.group(1)) if m else -1

    def set_qty(self, line: int, value) -> str:
        box = self.qty_boxes.nth(line)
        box.fill(str(value))
        box.press("Tab")
        self.page.wait_for_timeout(1_200)
        return box.input_value()

    def pick(self, field: str, text: str = "", option: str | None = None) -> list[str]:
        """Open the select ``#field``, type ``text``, click ``option`` (default the first); the options seen."""
        self.page.locator(f"#{field}").click(force=True)
        if text:
            self.page.locator(f"#{field}").fill(text)
        self.page.wait_for_timeout(2_500)
        opts = self.page.locator(OPTIONS)
        seen = [re.sub(r"\s+", " ", t) for t in opts.all_inner_texts()]
        target = opts.filter(has_text=option).first if option else opts.first
        target.click(timeout=10_000)
        self.page.wait_for_timeout(1_800)
        return seen

    def pick_batch(self, name: str) -> None:
        """No Invoice batch box: read-only and a virtual list (only ~6 options exist at a time), so walk it with the arrow keys."""
        self.page.locator("#batchId").click(force=True)
        self.page.wait_for_timeout(1_500)
        for _ in range(120):
            hit = self.page.locator(OPTIONS).filter(has_text=name)
            if hit.count() and hit.first.is_visible():
                hit.first.click(timeout=10_000)
                self.page.wait_for_timeout(1_800)
                return
            self.page.keyboard.press("ArrowDown")
            self.page.wait_for_timeout(120)
        raise AssertionError(f"batch {name!r} is not in the No Invoice batch list")

    @allure.step("Exchange cart: {qty} x {product}")
    def add_exchange(self, product: str, qty=1, price=None, discount=None) -> "ReturnScreen":
        self.tab("Exchange")
        self.pick("productId", product)
        self.page.locator("#qty").fill(str(qty))
        if price is not None:
            self.page.locator("#retailPrice").fill(str(price))
        if discount is not None:
            self.page.locator("#discountValue").fill(str(discount))
        self.page.get_by_role("button", name="Add to Exchange Cart").click()
        self.page.wait_for_timeout(1_800)
        return self

    @allure.step("No Invoice cart: {qty} x {product}")
    def add_no_invoice(self, product: str, qty=1, batch: str | None = None, price=None, new_no: str | None = None) -> float:
        """``batch`` None = the first own batch, 'New batch' = a new one; returns the refund price that was filled in."""
        self.pick("productId", product)
        if batch:
            self.pick_batch(batch)
        else:
            self.pick("batchId")
        filled = self.page.locator("#retailPrice").input_value()
        if new_no:
            self.page.locator("#newBatchNo").fill(new_no)
        self.page.locator("#qty").fill(str(qty))
        if price is not None:
            self.page.locator("#retailPrice").fill(str(price))
        self.page.get_by_role("button", name="Add to Return Cart").click()
        self.page.wait_for_timeout(1_800)
        return _n(filled) if filled else float("nan")

    def to_checkout(self) -> "ReturnScreen":
        self.checkout_btn.click()
        self.page.wait_for_url("**/sale-return/checkout**", timeout=60_000)
        self.complete_btn.wait_for(state="visible", timeout=60_000)
        self.page.wait_for_timeout(2_000)
        return self

    def figure(self, label: str) -> float | None:
        """The LAST 'label Tk n' on the page (the summary is below the cart)."""
        hits = re.findall(re.escape(label) + r"(?: \([^)]*\))? (?:- )?Tk (-?[\d,]+(?:\.\d+)?)", self.flat())
        return _n(hits[-1]) if hits else None

    def figure_text(self, label: str) -> str:
        hits = re.findall(re.escape(label) + r" Tk (-?[\d,]+(?:\.\d+)?)", self.flat())
        return hits[-1] if hits else ""

    def amount(self, value) -> "ReturnScreen":
        box = self.page.get_by_placeholder(re.compile("Enter (refund|paid) amount")).first
        box.fill(str(value))
        box.press("Tab")
        self.page.wait_for_timeout(1_200)
        return self

    def method(self, name: str) -> "ReturnScreen":
        """Payment method of the first refund / payment row (the select left of the amount box)."""
        sel = self.page.locator("main .ant-select").filter(has_text=re.compile(r"^\s*(CASH|BANK|CARD|MFS|QA CZ \w+ SUB)\s*$")).first
        sel.click()
        self.page.wait_for_timeout(1_200)
        self.page.locator(OPTIONS).filter(has_text=re.compile(rf"^\s*{name}\s*$")).first.click()
        self.page.wait_for_timeout(1_000)
        return self

    def complete(self, double: bool = False) -> list[tuple[int, str, str]]:
        """Click (or double click) Complete Sale Return; [(status, request body, response body)] of every return POST seen."""
        seen: list = []

        def on(r):
            if r.request.method == "POST" and "/sales/return/" in r.url:
                try:
                    seen.append((r.status, r.request.post_data or "", r.text()))
                except Exception:
                    seen.append((r.status, r.request.post_data or "", ""))
        self.page.on("response", on)
        try:
            (self.complete_btn.dblclick if double else self.complete_btn.click)()
            for _ in range(30):
                self.page.wait_for_timeout(700)
                if seen:
                    break
            self.page.wait_for_timeout(6_000 if double else 2_000)
        finally:
            self.page.remove_listener("response", on)
        return seen


class ReturnRecord(BasePage):
    ROUTE = "/sale-return-record"

    @allure.step("Open Sale Return Record")
    def open(self, query: str = "") -> "ReturnRecord":
        self.goto_ready(self.ROUTE + query, self.page.get_by_text("Total Returns").first, timeout=120_000)
        self.page.wait_for_timeout(3_000)
        return self

    def rows(self) -> list[str]:
        return [re.sub(r"\s+", " ", t).strip() for t in self.page.locator(ROWS).all_inner_texts()]

    def row(self, number: str):
        return self.page.locator(ROWS).filter(has_text=number).first

    def search(self, text: str) -> list[str]:
        self.page.get_by_placeholder(re.compile("Search by return id")).fill(text)
        self.page.wait_for_timeout(4_000)
        return self.rows()

    def tiles(self) -> dict:
        t = re.sub(r"\s+", " ", self.page.locator("main").first.inner_text())
        out = {}
        for key in ("Total Returns", "Total Exchanged", "Total Refunded"):
            m = re.search(rf"{key} \((\d+)\) Tk (-?[\d,.]+)", t)
            out[key] = (int(m.group(1)), _n(m.group(2))) if m else None
        return out

    def choose(self, index: int, label: str) -> list[str]:
        """Filter select ``index`` (0 = Status, 1 = Updated By)."""
        self.page.locator("main .ant-select").nth(index).click()
        self.page.wait_for_timeout(1_200)
        self.page.locator(OPTIONS).filter(has_text=label).first.click()
        self.page.wait_for_timeout(4_000)
        return self.rows()

    def action(self, number: str, name: str) -> "ReturnRecord":
        self.row(number).locator(".ant-dropdown-trigger").click()
        self.page.wait_for_timeout(1_000)
        self.page.locator(".ant-dropdown:visible").get_by_text(name, exact=True).click()
        self.page.wait_for_timeout(2_500)
        return self

    def actions(self, number: str) -> list[str]:
        self.row(number).locator(".ant-dropdown-trigger").click()
        self.page.wait_for_timeout(1_000)
        out = self.page.locator(".ant-dropdown:visible li").all_inner_texts()
        self.page.keyboard.press("Escape")
        return [x.strip() for x in out]
