"""Cash Closer (route /accounts/cash-closer): reads today's expected amounts per account for reconciliation tests."""
from __future__ import annotations

import re

from pages.common.base_page import BasePage
from pages.sale.dashboard_page import _num


class CashCloserPage(BasePage):
    ROUTE = "/accounts/cash-closer"

    def open(self, route: str | None = None) -> "CashCloserPage":
        self.goto_ready(self.ROUTE, self.page.get_by_text("Total expected").first, timeout=120_000)
        self.page.wait_for_timeout(5_000)
        return self

    def expected(self) -> dict[str, float]:
        """Today's expected amounts: total, cash, bank, card, mfs (the 'Expected' column of each account)."""
        text = self.page.locator("main").inner_text()
        out: dict[str, float] = {}
        m = re.search(r"Total expected\s*(-?)\s*Tk\s*(-?)\s*([\d,]+(?:\.\d+)?)", text)     # the sign is shown as 'Tk -16,147'
        out["total"] = (-1 if m and (m.group(1) or m.group(2)) else 1) * _num(m.group(3)) if m else float("nan")
        for key, label in (("cash", "Cash"), ("bank", "BANK"), ("card", "CARD"), ("mfs", "MFS")):
            m = re.search(rf"(?m)^{label}\s*\n\s*Tk\s*(-?[\d,.]+)\s*\n\s*Tk\s*(-?[\d,.]+)", text)
            out[key] = _num(m.group(2)) if m else float("nan")
        return out
