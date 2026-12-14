"""Sale Record > Edit Sale (route /sale/edit/{id}) and its checkout (/sale/edit/checkout/{id}).

The edit screen is the POS cart of the sale: each cart line has two actions (pencil = load the line back into the add-to-cart form,
then 'Save Changes'; bin = remove the line at once, no confirmation). 'Go to Sale Checkout' opens 'Edit Sale Checkout #SALE_...'
with the usual Customer Paid / tender / discount / customer controls and an 'Update Sale' button, which sends PUT sales/update/....
A shortfall or excess opens the same settlement dialog as a new sale (Less & Sale, Due & Sale, Profit & Sale, Advance & Sale).

``SaleApi`` reads a sale as the server holds it (GET sales/id/{id}/{pharmacy}) with the SPA's own Authorization header.
"""
from __future__ import annotations

import json
import re

import allure

from config.settings import settings
from pages.sale.sale_checkout_page import SaleCheckoutPage
from pages.sale.sale_page import SalePage

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"
SETTLE = ("Profit & Sale", "Less & Sale", "Due & Sale", "Advance & Sale")


class SaleApi:
    """GET the server's copy of a sale. Captures the Authorization header from the first secured request the page sends."""

    def __init__(self, page):
        self.page = page
        self.auth: dict = {}
        page.on("request", self._grab)

    def _grab(self, req) -> None:
        if "/secured/" in req.url:                           # keep the newest header: a re-login replaces the token
            auth = {k: v for k, v in req.headers.items() if k.lower() == "authorization"}
            if auth:
                self.auth = auth

    def get(self, path: str):
        if not self.auth:                                   # make the SPA send something
            self.page.reload()
            self.page.wait_for_timeout(4_000)
        for attempt in range(2):
            status, body = self.page.evaluate(
                """async ([url, headers]) => { const r = await fetch(url, {headers, credentials: 'include'});
                     let b = null; try { b = await r.json(); } catch (e) {} return [r.status, b]; }""", [API + path, self.auth])
            if status != 401 or attempt:
                break
            self.refresh()                                  # the access token expired: let the SPA renew it, then ask again
        assert status == 200, f"GET {path} -> {status}"
        return body.get("data", body) if isinstance(body, dict) else body

    def refresh(self) -> None:
        """Reload the page so the SPA sends a request with a fresh Authorization header (picked up by _grab)."""
        self.auth = {}
        for _ in range(3):
            try:
                self.page.reload(wait_until="domcontentloaded", timeout=90_000)
                break
            except Exception:
                self.page.wait_for_timeout(3_000)
        for _ in range(20):
            if self.auth:
                return
            self.page.wait_for_timeout(500)

    def sale(self, sale_pk: int) -> dict:
        return self.get(f"sales/id/{sale_pk}/{settings.pharmacy_id}")


def effective_profit(sale: dict) -> float:
    """Profit of a sale after any later cost adjustment (approximate + adjusted)."""
    return round(float(sale.get("approximateProfit") or 0) + float(sale.get("adjustedProfit") or 0), 2)


class SaleEditPage(SalePage):

    def rows(self):
        return self.page.locator("main tbody tr.ant-table-row")

    def line_count(self) -> int:
        return self.rows().count()

    def _action(self, line: int, n: int):
        return self.rows().nth(line).locator("td").last.locator(".ant-flex > div").nth(n)

    @allure.step("Sale Record: Edit Sale")
    def open_from_record(self, sale_record, index: int = 0) -> int:
        """Row Actions > Edit Sale on row ``index``; returns the sale's id (from /sale/edit/{id})."""
        sale_record.open_row_action(index, "Edit Sale")
        self.page.get_by_text("Add to Cart").first.wait_for(timeout=90_000)
        self.rows().first.wait_for(state="visible", timeout=60_000)
        self.page.wait_for_timeout(3_000)
        return int(re.search(r"/sale/edit/(\d+)", self.page.url).group(1))

    def open_by_id(self, sale_pk: int) -> "SaleEditPage":
        self.page.goto(f"/sale/edit/{sale_pk}")
        self.rows().first.wait_for(state="visible", timeout=120_000)
        self.page.wait_for_timeout(3_000)
        return self

    @allure.step("Edit Sale: change cart line")
    def edit_line(self, line: int = 0, qty=None, price=None, discount_pct=None, unit: str | None = None) -> "SaleEditPage":
        """Pencil on the line, change unit (pc / box) / quantity / price / line discount %, Save Changes."""
        self._action(line, 0).click()
        self.qty_input.wait_for(state="visible", timeout=15_000)
        for _ in range(30):                                  # wait for the line's values to load into the form
            if self.qty_input.input_value().strip():
                break
            self.page.wait_for_timeout(300)
        self.page.wait_for_timeout(800)
        if unit is not None:
            self.set_unit(unit)
        if qty is not None:
            self.qty_input.fill(str(qty))
        if price is not None:
            self.page.locator("#retailPrice, #retailPricePerBox, main input[id*='rice' i]:visible").first.fill(str(price))
        if discount_pct is not None:
            self.page.locator("#discountValue").fill(str(discount_pct))
        self.page.wait_for_timeout(500)
        self.page.get_by_role("button", name="Save Changes").click()
        self.page.wait_for_timeout(2_000)
        return self

    @allure.step("Edit Sale: remove cart line")
    def remove_line(self, line: int) -> "SaleEditPage":
        before = self.line_count()
        self._action(line, 1).click()
        for _ in range(20):
            if self.line_count() < before:
                break
            self.page.wait_for_timeout(300)
        return self

    def save_blocked(self, wait_ms: int = 2_000) -> bool:
        """True when 'Go to Sale Checkout' is disabled for the edited cart."""
        self.page.wait_for_timeout(wait_ms)
        btn = self.page.get_by_role("button", name="Go to Sale Checkout")
        return btn.count() > 0 and btn.first.is_disabled()

    @allure.step("Edit Sale: Go to Sale Checkout")
    def to_checkout(self) -> SaleCheckoutPage:
        self.page.get_by_role("button", name="Go to Sale Checkout").click()
        self.page.wait_for_url("**/sale/edit/checkout/**", timeout=60_000)
        self.page.get_by_role("button", name="Update Sale").wait_for(timeout=60_000)
        self.page.wait_for_timeout(2_500)
        return SaleCheckoutPage(self.page)

    def paid_box_editable(self) -> bool:
        box = self.page.get_by_placeholder("Enter paid amount").first
        return box.is_visible() and box.is_enabled() and not box.get_attribute("readonly")

    def checkout_text(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").inner_text())

    @allure.step("Edit Sale: Update Sale")
    def update(self, settle: str | tuple[str, ...] | None = None) -> tuple[int | None, str]:
        """Click Update Sale; when the settlement dialog opens, click ``settle`` (a label or the first visible of several; by default any
        of them in the order of ``SETTLE``). Returns (status, body) of PUT sales/update, (None, toasts) when nothing was sent."""
        got: list = []
        handler = lambda r: got.append(r) if r.request.method == "PUT" and "/sales/update/" in r.url else None   # noqa: E731
        self.page.on("response", handler)
        try:
            self.page.get_by_role("button", name="Update Sale").click()
            choices = (settle,) if isinstance(settle, str) else (settle or SETTLE)
            clicked = False
            for _ in range(120):
                if got:
                    break
                if not clicked:
                    for label in choices:
                        opt = self.page.get_by_text(re.compile(rf"^\s*{re.escape(label)}"))
                        if opt.count() and opt.first.is_visible():
                            opt.first.click()
                            clicked = True
                            break
                self.page.wait_for_timeout(500)
            if not got:
                return None, f"no update sent; settlement options {self.settle_options()}; " + " | ".join(self.toast_messages() + self.form_errors())
            resp = got[0]
            return resp.status, resp.text()
        finally:
            self.page.remove_listener("response", handler)

    def settle_options(self) -> list[str]:
        out = []
        for label in SETTLE:
            opt = self.page.get_by_text(re.compile(rf"^\s*{re.escape(label)}"))
            if opt.count() and opt.first.is_visible():
                out.append(opt.first.inner_text().strip())
        return out


def body_json(body: str) -> dict:
    try:
        data = json.loads(body)
        return data.get("data", data) if isinstance(data, dict) else {}
    except Exception:
        return {}
