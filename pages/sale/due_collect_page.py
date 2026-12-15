"""Due Collect (route /due-collect): tiles Total due / Todays due / Upcoming due / Overdue (count and Tk), tabs Today / Upcoming /
Overdue (customers with a Due Payment Date: Customer Details, Due Amount, Due Date, Action) and Paid (customer payments: Customer
Details, Payment Id / Date, Paid Due Amount + method, Payment Recorded By, Note, Actions/Status with Cancel).
API behind it: GET customers/due/summary/{pharmacy}, customers/due/{pharmacy}?dueDateFilter=TODAY|UPCOMING|OVERDUE,
customer-payments/{pharmacy}?paymentType=PAYMENT (probed 2026-12-03).
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

ROWS = "main tbody tr.ant-table-row"


def _num(text: str) -> float:
    return float(text.replace(",", ""))


class DueCollectPage(BasePage):
    ROUTE = "/due-collect"

    def open(self, route: str | None = None) -> "DueCollectPage":
        self.goto_ready(route or self.ROUTE, self.page.get_by_text("Total due").first, state="visible", timeout=120_000)
        self.page.wait_for_timeout(4_000)
        return self

    def text(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").inner_text())

    def tiles(self) -> dict:
        """{'total': (count, Tk), 'today': .., 'upcoming': .., 'overdue': .., 'paid_tab': count, 'today_tab' ..}."""
        t = self.text()
        out: dict = {}
        for key, label in (("total", "Total due"), ("today", "Todays due"), ("upcoming", "Upcoming due"), ("overdue", "Overdue")):
            m = re.search(re.escape(label) + r" \((\d+)\) Tk (-?[\d,.]+)", t)
            out[key] = (int(m.group(1)), _num(m.group(2))) if m else (None, float("nan"))
        for key, label in (("today_tab", "Today"), ("upcoming_tab", "Upcoming"), ("overdue_tab", "Overdue"), ("paid_tab", "Paid")):
            m = re.search(r"(?<![A-Za-z])" + label + r" \((\d+)\)(?! Tk)", t)
            out[key] = int(m.group(1)) if m else None
        return out

    @allure.step("Due Collect: open tab {label}")
    def tab(self, label: str) -> "DueCollectPage":
        # Today / Upcoming / Overdue / Paid became an antd Segmented control (seen 2026-12-06); older builds used tabs.
        self.page.locator("main .ant-segmented-item, main .ant-tabs-tab, main [role=tab]").filter(has_text=re.compile(r"^\s*" + label)).first.click()
        self.page.wait_for_timeout(4_000)
        return self

    def rows(self) -> list[str]:
        return [re.sub(r"\s+", " ", r) for r in self.page.locator(ROWS).all_inner_texts()]

    def row(self, text: str):
        return self.page.locator(ROWS).filter(has_text=text).first

    def search(self, text: str) -> "DueCollectPage":
        box = self.page.locator("main input[placeholder*='Search' i]").first
        box.fill(text)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(4_000)
        return self

    @allure.step("Due Collect Paid tab: cancel payment {payment_no}")
    def cancel_payment(self, payment_no: str) -> tuple[int | None, str, str]:
        """Paid tab row of ``payment_no`` > Cancel > confirm. (status, 'METHOD path', toast) of the request that cancels it."""
        got = cancel_row(self.page, self.row(payment_no))
        return got["status"], f"{got['method']} {got['path']}", got["toast"]


def cancel_row(page, row) -> dict:
    """Click the row's 'Cancel' and confirm; {status, method, path, body, toast} of the (last payment-related) write request sent."""
    seen: list = []

    def _on(resp):
        req = resp.request
        if req.method in ("POST", "PUT", "PATCH", "DELETE") and "/secured/" in resp.url:
            seen.append({"status": resp.status, "method": req.method, "path": resp.url.split("/secured/")[1], "body": req.post_data})

    page.on("response", _on)
    try:
        row.get_by_text("Cancel", exact=True).first.click()
        page.wait_for_timeout(1_000)
        for name in ("Yes", "Confirm", "OK", "Cancel Payment"):
            btn = page.locator(".ant-popover:visible, .ant-popconfirm:visible, .ant-modal:visible, .ant-modal-confirm:visible").get_by_role(
                "button", name=re.compile(rf"^\s*{re.escape(name)}", re.I))
            if btn.count():
                btn.last.click()
                break
        page.wait_for_timeout(4_000)
    finally:
        page.remove_listener("response", _on)
    hit = next((s for s in reversed(seen) if "payment" in s["path"].lower()), seen[-1] if seen else
               {"status": None, "method": "", "path": "", "body": None})
    toasts = [t.strip() for t in page.locator(".ant-message-notice, .ant-notification-notice").all_inner_texts() if t.strip()]
    return {**hit, "toast": " | ".join(toasts), "all": seen}
