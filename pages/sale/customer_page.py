"""Customer List (route /customer): list, Add New Customer drawer, row actions, and the Payment History drawer's Add New Payment.

Balances are shown in the list as "Due | Tk 95" or "Advance | Tk 5". The drawers animate in and out, so every step waits for
the drawer's own fields rather than a fixed delay. Buttons that post money (Confirm New Customer / Confirm New Payment) are
clicked exactly as the tests ask (single or double) - BasePage.click is not used for them because its JS fallback would
re-click.
"""
from __future__ import annotations

import re
import time

import allure

from pages.common.base_page import BasePage

ROWS = "main tbody tr.ant-table-row"


def unique_phone() -> str:
    """A 10-digit local number (17xxxxxxxx) that is unique per call; the form adds the +880 prefix."""
    return f"17{int(time.time() * 1000) % 100_000_000:08d}"


def _number(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", (text or "").replace("Tk", ""))
    return float(m.group().replace(",", "")) if m else float("nan")


class CustomerPage(BasePage):
    ROUTE = "/customer"

    def __init__(self, page):
        super().__init__(page)
        self.add_btn = page.get_by_role("button", name="Add New Customer")
        self.name_input = page.get_by_placeholder("e.g. Rahim Uddin")
        self.phone_input = page.locator("#phoneNumber")
        self.balance_input = page.get_by_placeholder("Balance (Tk)")
        self.confirm_btn = page.get_by_role("button", name="Confirm New Customer")
        self.search_input = page.get_by_placeholder("Search by name or phone")

    @allure.step("Open Customer List")
    def open(self, route: str | None = None) -> "CustomerPage":
        self.goto_ready(self.ROUTE, self.add_btn, state="visible", timeout=120_000)
        self.page.wait_for_timeout(3_000)
        return self

    # ------------------------------------------------------------------ list
    def search(self, text: str) -> "CustomerPage":
        self.search_input.fill(text)
        self.page.wait_for_timeout(4_000)
        return self

    def record(self, name: str) -> dict:
        """The customer's JSON record from ``GET customers/{pharmacy}`` (keys: balance [Due +, Advance -], loyaltyPoint,
        loyaltyMember, totalOrders, totalSpent, discountPercentage, phoneNumber, active ...), read after searching ``name``."""
        import json
        self.goto_ready(self.ROUTE, self.search_input, state="visible", timeout=120_000)
        with self.page.expect_response(lambda r: r.request.method == "GET" and "/customers/" in r.url and "searchKey=" in r.url,
                                       timeout=60_000) as info:
            self.search_input.fill(name)
        self.page.wait_for_timeout(1_500)
        data = json.loads(info.value.text())
        rows = data.get("content", data) if isinstance(data, dict) else data
        for r in rows:
            if (r.get("customerName") or "").strip() == name.strip():
                return r
        raise AssertionError(f"customer {name!r} not in the list response: {[r.get('customerName') for r in rows]}")

    def chip(self, label: str):
        """The All / Due / Advance / Loyalty Program Customers tab button (its text ends with the count)."""
        return self.page.locator("main button.app-chip").filter(has_text=re.compile(rf"^{re.escape(label)}\s*\d+"))

    def chip_count(self, label: str) -> int:
        return int(re.search(r"(\d+)\s*$", self.chip(label).inner_text().strip()).group(1))

    def click_chip(self, label: str) -> "CustomerPage":
        self.chip(label).click()
        self.page.wait_for_timeout(5_000)
        return self

    def footer_total(self) -> int:
        m = re.search(r"Showing\s*\d+\s*-\s*\d+\s*of\s*(\d+)", self.page.locator("main").inner_text())
        return int(m.group(1)) if m else -1

    def open_list(self, size: int = 10, page_no: int = 1, extra: str = "") -> "CustomerPage":
        """Open the list through the URL (``size``, ``page``, optional ``balanceFilter=DUE`` ...), no clicking."""
        self.goto_ready(f"{self.ROUTE}?size={size}&page={page_no}{extra}", self.add_btn, state="visible", timeout=120_000)
        self.page.locator(ROWS).first.wait_for(state="visible", timeout=120_000)
        self.page.wait_for_timeout(2_500)
        return self

    def row_phones(self) -> list[str]:
        return [re.search(r"\+880\d+", t).group() if re.search(r"\+880\d+", t) else t
                for t in self.page.locator(ROWS).all_inner_texts()]

    def history_text(self, name: str) -> str:
        """Row menu > Payment History; the drawer text (Add New Payment is NOT clicked)."""
        self.open().search(name)
        self.row(name).locator(".ant-dropdown-trigger, button").last.click()
        self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="Payment History").first.click()
        self.page.get_by_text("Total Payments Recorded").first.wait_for(timeout=60_000)
        self.page.wait_for_timeout(2_000)
        return self.page.locator("[role=dialog]:visible").last.inner_text()

    def ledger_text(self, name: str) -> str:
        """Row menu > Customer Ledger for the customer ``name``; the whole drawer text."""
        self.open().search(name)
        self.row(name).locator(".ant-dropdown-trigger, button").last.click()
        self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="Customer Ledger").first.click()
        self.page.get_by_text("Closing Balance").first.wait_for(timeout=60_000)
        self.page.wait_for_timeout(1_500)
        return self.page.locator("[role=dialog]:visible").last.inner_text()

    def row(self, text: str):
        return self.page.locator(ROWS).filter(has_text=text).first

    def balance(self, text: str) -> float:
        """Signed balance of the row containing ``text``: Due positive, Advance negative, none 0."""
        self.row(text).get_by_text("+880").first.wait_for(state="visible", timeout=30_000)       # the row's cells render after the row
        cell = self.row(text).inner_text().replace("\n", " ")
        m = re.search(r"(Due|Advance)\s*Tk\s*([\d,]+(?:\.\d+)?)", cell)
        if not m:
            return 0.0
        value = float(m.group(2).replace(",", ""))
        return value if m.group(1) == "Due" else -value

    # ------------------------------------------------------------------ add customer
    def _type(self, field, text) -> None:
        field.click()
        self.page.keyboard.press("Control+A")
        self.page.keyboard.press("Delete")
        if str(text) != "":
            self.page.keyboard.type(str(text), delay=8)

    def open_add_form(self) -> "CustomerPage":
        self.add_btn.click()
        self.phone_input.wait_for(state="visible", timeout=15_000)
        self.page.wait_for_timeout(900)
        return self

    def fill_add_form(self, name: str, phone: str, balance=None, balance_type: str = "Due", discount=None,
                      loyalty: bool = False) -> "CustomerPage":
        self._type(self.name_input, name)
        self._type(self.phone_input, phone)
        if discount is not None:
            self._type(self.page.get_by_placeholder("Discount percentage (%)"), discount)
        if balance is not None:
            self._type(self.balance_input, balance)
            select = self.page.locator("#balanceType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
            if balance_type.lower() not in select.inner_text().lower():
                select.click()
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option") \
                    .filter(has_text=balance_type).first.click()
        if loyalty:                                            # the "Loyalty Member" switch (Inactive by default)
            switch = self.page.locator(".ant-drawer:visible, [role=dialog]").last.locator("button[role=switch]").nth(1)
            if switch.get_attribute("aria-checked") != "true":
                switch.click()
        return self

    def confirm_add_double_click(self) -> int:
        """Double-click Confirm New Customer; how many POST customers/create requests were sent within 8 s."""
        sent: list[str] = []
        handler = lambda r: sent.append(r.url) if r.method == "POST" and "customers/create" in r.url else None  # noqa: E731
        self.page.on("request", handler)
        try:
            self.confirm_btn.dblclick()
            self.page.wait_for_timeout(8_000)
        finally:
            self.page.remove_listener("request", handler)
        return len(sent)

    last_request_body: str = ""

    def submit_add_form(self) -> tuple[int | None, str, str]:
        """Single click on Confirm New Customer; (status, request body, toast / validation text). status None = no request sent."""
        status, body = None, ""
        try:
            with self.page.expect_response(lambda r: r.request.method == "POST" and "customers/create" in r.url, timeout=8_000) as info:
                self.confirm_btn.click()
            status, body = info.value.status, info.value.request.post_data or ""
        except Exception:
            pass
        self.page.wait_for_timeout(1_500)
        self.last_request_body = body
        return status, body, " | ".join(self.toast_messages() + self.form_errors())

    def close_form(self) -> None:
        self.page.keyboard.press("Escape")
        self.phone_input.wait_for(state="hidden", timeout=8_000)
        self.page.wait_for_timeout(1_200)

    @allure.step("Create customer {name} ({balance_type} {balance})")
    def create(self, name: str, phone: str | None = None, balance=None, balance_type: str = "Due", discount=None,
               loyalty: bool = False) -> str:
        """Create a customer with a single click; returns the 10-digit phone used. ``loyalty`` makes them a Loyalty Member."""
        phone = phone or unique_phone()
        self.open_add_form().fill_add_form(name, phone, balance, balance_type, discount, loyalty)
        status, body, text = self.submit_add_form()
        assert status is not None and status < 300, f"creating {name} failed: {status} {text}"
        self.page.wait_for_timeout(1_500)
        return phone

    # ------------------------------------------------------------------ payments
    def open_payment_form(self, text: str) -> "CustomerPage":
        """Row actions > Payment History > Add New Payment for the row containing ``text``."""
        self.row(text).locator(".ant-dropdown-trigger, button").last.click()
        self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="Payment History").click()
        self.page.get_by_role("button", name="Add New Payment").click(timeout=60_000)
        self.page.locator("[role=dialog] input[placeholder='0']").last.wait_for(state="visible", timeout=15_000)
        self.page.wait_for_timeout(800)
        return self

    def confirm_payment(self) -> tuple[int | None, str, str]:
        """Single click on Confirm New Payment; (status, request body, toast / validation text)."""
        status, body = None, ""
        try:
            with self.page.expect_response(lambda r: r.request.method == "POST" and "customer-payments/create" in r.url, timeout=8_000) as info:
                self.page.get_by_role("button", name="Confirm New Payment").click()
            status, body = info.value.status, info.value.request.post_data or ""
        except Exception:
            pass
        self.page.wait_for_timeout(1_500)
        return status, body, " | ".join(self.toast_messages() + self.form_errors())

    def open_edit(self, text: str) -> "CustomerPage":
        self.row(text).locator(".ant-dropdown-trigger, button").last.click()
        self.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="Edit").first.click()
        self.name_input.wait_for(state="visible", timeout=15_000)
        self.page.wait_for_timeout(1_500)
        return self

    def save_edit(self) -> tuple[int | None, str]:
        with self.page.expect_response(lambda r: r.request.method == "PUT" and "customers/update" in r.url, timeout=30_000) as info:
            self.page.get_by_role("button", name=re.compile("Confirm|Update|Save")).last.click()
        self.page.wait_for_timeout(2_500)
        return info.value.status, info.value.request.post_data or ""

    def fill_payment(self, amount, method: str = "CASH", ptype: str | None = None) -> "CustomerPage":
        """Payment amount and method; ``ptype`` selects 'Payment', 'Return' or 'Bad Debts'."""
        if ptype:
            self.page.locator("[role=dialog]").last.get_by_text(ptype, exact=True).click()
            self.page.wait_for_timeout(500)
        drawer = self.page.locator("[role=dialog]:visible").last
        drawer.locator("input[placeholder='0']").last.fill(str(amount))
        self.page.wait_for_timeout(800)                                   # 'After this payment' re-renders the drawer
        # Payment Method has no default and is a searchable select (2026-12-01): clicking an option while the drawer re-renders
        # misses it, so the method is typed into the select's search box and chosen with Enter.
        select = drawer.locator(".ant-select").last
        option = self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
            has=self.page.locator(".ant-select-item-option-content", has_text=re.compile(rf"^\s*{re.escape(method)}\s*$", re.I)))
        chosen = ""
        for _ in range(3):                                                # typing filters the list; the filtered option is clicked
            select.click()
            select.locator("input").first.fill(method)
            self.page.wait_for_timeout(600)
            try:
                option.first.click(timeout=4_000)
            except Exception:
                self.page.keyboard.press("Enter")
            self.page.wait_for_timeout(700)
            chosen = select.inner_text().strip().upper()
            if chosen == method.upper():
                break
            self.page.keyboard.press("Escape")
            self.page.wait_for_timeout(400)
        assert chosen == method.upper(), f"Payment Method shows {chosen!r} after choosing {method}"
        return self

    def confirm_payment_double_click(self) -> list[int]:
        """Double-click Confirm New Payment; statuses of every POST customer-payments/create seen within 8 s."""
        seen: list[int] = []

        def _on(resp) -> None:
            if resp.request.method == "POST" and "customer-payments/create" in resp.url:
                seen.append(resp.status)

        self.page.on("response", _on)
        try:
            self.page.get_by_role("button", name="Confirm New Payment").dblclick()
            self.page.wait_for_timeout(8_000)
        finally:
            self.page.remove_listener("response", _on)
        return seen
