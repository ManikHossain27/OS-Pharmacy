"""Accounting > Income (/income) and Expenses (/expense) entry lists (probed 2026-12-06, pharmacy 602).

Both screens: filters Date Range / Category / Payment Method / Status, Reset Filters, a 'Total Incomes n' / 'Total Expenses n' tile,
'Manage Categories', 'Add New Income' / 'Add New Expense' opening a drawer with Category (antd select #category), Amount (#amount),
Payment Method (select #paymentMethod), Note (#note) and 'Cancel' / 'Confirm New Income|Expense'. Table: Date, Category, Amount,
Payment Method, Note, Status, Actions. APIs: GET incomes/{pid} | expenses/{pid}?page=&size=, categories income-expense-categories/{TYPE}/{pid},
balances reconciliations/balance-summary/{pid} (Money Transfer tiles), Cash Closer cash-closers/{pid}?date=YYYY-MM-DD.
The create / cancel endpoints are captured from the responses (not known in advance).
"""
from __future__ import annotations

import re

import allure

from pages.customization.cz_list import CzList, Spec

INCOME = Spec("income-entry", "Income List", "income", "incomes/{pid}", "Income", "amount", "Total Incomes", "categoryTitle", shared=False)
EXPENSE = Spec("expense-entry", "Expense List", "expense", "expenses/{pid}", "Expense", "amount", "Total Expenses", "categoryTitle",
               shared=False)
OPTIONS = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"


class EntryList(CzList):
    """Income / Expense entries. Reuses the Customization list helpers (drawer, submit capture, rows, pager)."""

    def _select(self, input_id: str):
        return self.drawer().locator(".ant-select").filter(has=self.page.locator(f"input#{input_id}")).first

    def options(self, input_id: str, typed: str = "") -> list[str]:
        sel = self._select(input_id)
        sel.click()
        if typed:
            sel.locator("input").first.fill(typed)
        self.page.wait_for_timeout(900)
        opts = [t.strip() for t in self.page.locator(OPTIONS).all_inner_texts() if t.strip()]
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(300)
        return opts

    def choose(self, input_id: str, label: str) -> str:
        sel = self._select(input_id)
        for _ in range(3):
            sel.click()
            sel.locator("input").first.fill(label)
            self.page.wait_for_timeout(700)
            opt = self.page.locator(OPTIONS).filter(has_text=re.compile(rf"^\s*{re.escape(label)}\s*$", re.I)).first
            try:
                opt.click(timeout=4_000)
            except Exception:
                self.page.keyboard.press("Escape")
                continue
            self.page.wait_for_timeout(500)
            if label.lower() in sel.inner_text().lower():
                break
        return sel.inner_text().strip()

    @allure.step("Add entry: {category!r} Tk {amount} {method}")
    def add(self, category: str, amount, method: str = "CASH", note: str | None = None) -> dict:
        self.open_add()
        chosen = {"category": self.choose("category", category)}
        self.drawer().locator("#amount").fill(str(amount))
        chosen["method"] = self.choose("paymentMethod", method)
        if note is not None:
            self.drawer().locator("#note").fill(note)
        got = self.submit()
        if got["open"]:
            self.close_drawer()
        return {**got, "chosen": chosen}


def cash_balance(api) -> float:
    """'Total Cash Balance' of the Money Transfer tiles (reconciliations/balance-summary)."""
    from config.settings import settings
    data = api.get(f"reconciliations/balance-summary/{settings.pharmacy_id}")
    return float(data["cashBalance"])
