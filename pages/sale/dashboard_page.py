"""Dashboard (route /dashboard): read-only reader for reconciliation tests (the Cash Closer is in cash_closer_page.py).

Every figure is read TWICE: as the number the screen shows (``ui()``) and as the number of the report API the screen was
drawn from (``api()``, the responses captured while the page loads and after *Recalculate*). The Dashboard period is "Today".
Report endpoints: reports/sales-overview, reports/profit-and-due, reports/inventory-overview, reports/treasury.
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

_ENDPOINTS = ("sales-overview", "profit-and-due", "inventory-overview", "treasury")
KEYS = ("sales", "due_sale", "customer_return", "profit", "customer_due", "units_in_stock", "stock_value",
        "treasury_total", "cash", "bank", "card", "mfs")


def _num(text: str) -> float:
    return float(text.replace(",", ""))


class DashboardPage(BasePage):
    ROUTE = "/dashboard"

    def __init__(self, page):
        super().__init__(page)
        self._api: dict[str, dict] = {}

    def _on_response(self, resp) -> None:
        if resp.request.method != "GET" or "/reports/" not in resp.url:
            return
        for name in _ENDPOINTS:
            if f"/reports/{name}/" in resp.url:
                try:
                    self._api[name] = resp.json()
                except Exception:
                    pass

    @allure.step("Open Dashboard and Recalculate")
    def open(self, route: str | None = None) -> "DashboardPage":
        self._api = {}
        self.page.on("response", self._on_response)
        try:
            self.goto_ready(self.ROUTE, self.page.get_by_text("Sale Summary").first, timeout=120_000)
            self.page.wait_for_timeout(4_000)
            self._api = {}
            self.page.get_by_text("Recalculate").first.click()           # the cards may show cached figures
            for _ in range(60):
                self.page.wait_for_timeout(1_000)
                if all(n in self._api for n in _ENDPOINTS):
                    break
            self.page.wait_for_timeout(3_000)
            for widget in ("Purchase Summary", "Units in Stock", "Total Treasury"):      # the cards below the first one render later
                self.page.get_by_text(widget).first.wait_for(timeout=120_000)
            self.page.wait_for_timeout(1_500)
        finally:
            self.page.remove_listener("response", self._on_response)
        return self

    def choose_period(self, label: str) -> "DashboardPage":
        """Today / Yesterday / Last 7 days / Last 30 days."""
        self.page.get_by_text(label, exact=True).first.click()
        self.page.wait_for_timeout(6_000)
        return self

    def mover_qty(self, product: str) -> float | None:
        """Pieces sold of ``product`` in the Product Movers list as shown ('TEST PRODUCT 18 pcs'); None when not listed."""
        text = re.sub(r"\s+", " ", self.page.locator("main").inner_text())
        m = re.search(re.escape(product) + r" (\d+) pcs", text)
        return float(m.group(1)) if m else None

    def staff_rows(self) -> list[tuple[str, int, float, float]]:
        """Staff Performance rows: (name, invoices, revenue, profit)."""
        out = []
        for tr in self.page.locator("main tr").all():
            cells = [c.strip() for c in tr.locator("td").all_inner_texts()]
            if len(cells) == 4 and re.fullmatch(r"\d+", cells[1]):
                out.append((cells[0], int(cells[1]), _num(re.sub(r"[^\d.,]", "", cells[2])), _num(re.sub(r"[^\d.,]", "", cells[3]))))
        return out

    # ------------------------------------------------------------------ what the screen shows
    def ui(self) -> dict[str, float]:
        text = re.sub(r"\s+", " ", self.page.locator("main").inner_text())
        low = text.lower()                                  # inner_text applies CSS text-transform: headings may come upper-case
        start, end = low.find("sale summary"), low.find("purchase summary")
        if start < 0 or end < start:
            raise AssertionError(f"Dashboard: Sale/Purchase Summary headings not found in: {text[:600]}")
        sale_part = text[start:end]
        out: dict[str, float] = {}

        def grab(key, pattern, source):
            m = re.search(pattern, source, re.I)
            out[key] = _num(m.group(1)) if m else float("nan")

        grab("sales", r"Sales Tk (-?[\d,.]+)", sale_part)
        grab("due_sale", r"Due Sale Tk (-?[\d,.]+)", sale_part)
        grab("customer_return", r"Customer Return Tk (-?[\d,.]+)", sale_part)
        grab("profit", r"Profit Tk (-?[\d,.]+)", sale_part)
        grab("customer_due", r"Customer Due Tk (-?[\d,.]+)", sale_part)
        grab("units_in_stock", r"Units in Stock (-?[\d,]+)", text)
        grab("stock_value", r"Stock Value Tk (-?[\d,.]+)", text)
        grab("treasury_total", r"Total Treasury Tk (-?[\d,.]+)", text)
        at = low.find("balance as of")
        tail = text[at:] if at >= 0 else text
        for key, label in (("cash", "CASH"), ("bank", "BANK"), ("card", "CARD"), ("mfs", "MFS")):
            grab(key, rf"{label} Tk (-?[\d,.]+)", tail)
        return out

    # ------------------------------------------------------------------ what the report API says
    def api(self) -> dict[str, float]:
        s, p = self._api.get("sales-overview", {}), self._api.get("profit-and-due", {})
        i, t = self._api.get("inventory-overview", {}), self._api.get("treasury", {})
        out = {"sales": s.get("sales"), "due_sale": s.get("dueSale"), "customer_return": s.get("customerReturn"),
               "profit": p.get("profit"), "customer_due": p.get("customerDue"),
               "units_in_stock": i.get("unitsInStock"), "stock_value": i.get("stockValue"), "treasury_total": t.get("balance")}
        groups = {str(g.get("name", "")).upper(): g.get("balance") for g in t.get("groups", [])}
        for key, label in (("cash", "CASH"), ("bank", "BANK"), ("card", "CARD"), ("mfs", "MFS")):
            out[key] = groups.get(label)
        return {k: (float(v) if v is not None else float("nan")) for k, v in out.items()}
