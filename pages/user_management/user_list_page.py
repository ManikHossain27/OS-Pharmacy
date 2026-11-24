"""User Management > User List (route /user-list).

Tiles Total / Active / Inactive Users, filters "User" (type) and "Roles" with "Search by role" and Reset Filters, Add New User, a table
(Full Name, Phone Number, Roles, Max Sale Discount, Last Active, Status, Action) and the pagination footer. The Add New User drawer has
Full Name (#name), Phone Number (#phone, +880), User Type (#userType), User Role (#roleId), Maximum Sale Discount (#maxSaleDiscount,
percent), Password (#password), Confirm password (#confirmPassword), Status switch, Cancel and Confirm New User.
No test types a password or creates a user (accounts are not created by the automation).
API: GET users/pharmacy/{pharmacyId}?page=&size=, GET users/pharmacy/summary/{pharmacyId}.
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

DRAWER = "[role=dialog]:visible, .ant-drawer-content:visible"


class UserListPage(BasePage):
    ROUTE = "/user-list"

    def __init__(self, page):
        super().__init__(page)
        self.add_btn = page.get_by_role("button", name="Add New User")
        self.reset_btn = page.get_by_role("button", name="Reset Filters")
        self.api_base = ""
        self.pharmacy_id = ""
        self.summary: dict = {}
        self.listing: dict = {}

    @allure.step("Open User List")
    def open(self, route: str | None = None) -> "UserListPage":
        got: dict = {}

        def _on(resp) -> None:
            if resp.request.method != "GET":
                return
            if re.search(r"users/pharmacy/summary/\d+", resp.url):
                got["summary"] = resp
            elif re.search(r"users/pharmacy/\d+\?", resp.url):
                got["list"] = resp

        self.page.on("response", _on)
        try:
            self.page.goto(self.ROUTE)
            self.add_btn.wait_for(state="visible", timeout=120_000)
            for _ in range(60):
                if "summary" in got and "list" in got:
                    break
                self.page.wait_for_timeout(500)
        finally:
            self.page.remove_listener("response", _on)
        m = re.search(r"(.*/secured/)users/pharmacy/(?:summary/)?(\d+)", got["list"].url)
        self.api_base, self.pharmacy_id = m.group(1), m.group(2)
        self.summary, self.listing = got["summary"].json(), got["list"].json()
        self.page.wait_for_timeout(1_500)
        return self

    # ---------------------------------------------------------------- filters and paging
    @property
    def search_box(self):
        return self.page.get_by_placeholder("Search by name or phone number")

    def _main_selects(self):
        return self.page.locator("main .ant-select")

    def list_queries(self, action) -> list[str]:
        """Run ``action`` and return the query strings of the users-list GET requests it caused."""
        queries: list[str] = []

        def _on(req) -> None:
            if req.method == "GET" and re.search(r"users/pharmacy/\d+\?", req.url):
                queries.append(req.url.split("?", 1)[1])

        self.page.on("request", _on)
        try:
            action()
            self.page.wait_for_timeout(3_000)
        finally:
            self.page.remove_listener("request", _on)
        return queries

    def search(self, text: str) -> list[str]:
        return self.list_queries(lambda: self.search_box.fill(text))

    def _open_main_select(self, index: int) -> list[str]:
        self._main_selects().nth(index).click()
        self.page.wait_for_timeout(900)
        return [o.strip() for o in self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]

    def role_filter_options(self) -> list[str]:
        options = self._open_main_select(0)
        self.page.keyboard.press("Escape")
        return options

    def choose_role_filter(self, name: str) -> list[str]:
        def _do() -> None:
            self._open_main_select(0)
            self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text=name).first.click()
        return self.list_queries(_do)

    def page_size_options(self) -> list[str]:
        options = self._open_main_select(self._main_selects().count() - 1)
        self.page.keyboard.press("Escape")
        return options

    def set_page_size(self, size: int) -> list[str]:
        def _do() -> None:
            self._open_main_select(self._main_selects().count() - 1)
            self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
                has_text=re.compile(rf"^\s*{size}\s*$")).first.click()
        return self.list_queries(_do)

    def reset(self) -> list[str]:
        return self.list_queries(lambda: self.reset_btn.click())

    def role_filter_text(self) -> str:
        return self._main_selects().first.inner_text().strip()

    def text(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").inner_text())

    def tile(self, label: str) -> int:
        m = re.search(rf"{label}\s*(\d+)", self.text())
        return int(m.group(1)) if m else -1

    def headers(self) -> list[str]:
        return [h.strip() for h in self.page.locator("main th").all_inner_texts() if h.strip()]

    def rows(self) -> list[list[str]]:
        return [[c.strip() for c in tr.locator("td").all_inner_texts()] for tr in self.page.locator("tr.ant-table-row").all()]

    # ---------------------------------------------------------------- drawer
    @property
    def drawer(self):
        return self.page.locator(DRAWER).last

    def open_add(self) -> "UserListPage":
        self.add_btn.click()
        self.page.locator("#name").wait_for(state="visible", timeout=60_000)
        self.page.wait_for_timeout(1_500)
        return self

    def _wrapper(self, field_id: str):
        return self.drawer.locator(f"#{field_id}").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")

    def _open_select(self, field_id: str) -> None:
        self.page.wait_for_timeout(600)                     # the drawer is still sliding in
        for _ in range(3):
            self._wrapper(field_id).click()
            try:
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").first.wait_for(timeout=4_000)
                return
            except Exception:
                self.drawer.get_by_text("Add New User", exact=True).first.click()      # close a half-open dropdown (Escape would close the drawer)
                self.page.wait_for_timeout(500)

    def select_options(self, field_id: str) -> list[str]:
        """Open the select behind ``#field_id`` and return the options it offers (the dropdown is closed by clicking the drawer title)."""
        self._open_select(field_id)
        options = self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()
        self.drawer.get_by_text("Add New User", exact=True).first.click()
        self.page.wait_for_timeout(400)
        return [o.strip() for o in options]

    def choose(self, field_id: str, option: str) -> "UserListPage":
        self._open_select(field_id)
        self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text=option).first.click()
        self.page.wait_for_timeout(500)
        return self

    def errors(self) -> list[str]:
        return [t.strip() for t in self.page.locator(".ant-form-item-explain-error").all_inner_texts() if t.strip()]

    def submit_blank_form(self) -> list[str]:
        """Click Confirm New User (nothing typed into the password boxes) and return any write request sent."""
        sent: list[str] = []

        def _on(req) -> None:
            if req.method in ("POST", "PUT") and "/secured/" in req.url:
                sent.append(f"{req.method} {req.url}")

        self.page.on("request", _on)
        try:
            self.drawer.get_by_role("button", name="Confirm New User").click()
            self.page.wait_for_timeout(2_000)
        finally:
            self.page.remove_listener("request", _on)
        return sent

    def open_edit(self, name: str) -> "UserListPage":
        """Open the Edit User drawer of the row whose text contains ``name`` (second row icon; the first one is the read-only details)."""
        self.page.locator("tr.ant-table-row").filter(has_text=name).first.locator("svg").nth(1).click()
        self.page.locator("#roleId").wait_for(state="visible", timeout=60_000)
        self.page.wait_for_timeout(2_000)
        return self

    def assign_role(self, user_name: str, role: str) -> tuple:
        """Edit User > User Role > ``role`` > Confirm Edit User. The edit form has no password box; nothing else is changed.
        Returns (status, response text) of the PUT."""
        self.open_edit(user_name)
        self.choose("roleId", role)
        with self.page.expect_response(lambda r: r.request.method in ("PUT", "PATCH") and "/secured/users" in r.url, timeout=30_000) as info:
            self.drawer.get_by_role("button", name="Confirm Edit User").click()
        self.page.wait_for_timeout(2_000)
        return info.value.status, info.value.text()[:200]

    def row_text(self, name: str) -> str:
        loc = self.page.locator("tr.ant-table-row").filter(has_text=name)
        return re.sub(r"\s+", " ", loc.first.inner_text()) if loc.count() else ""

    def cancel(self) -> "UserListPage":
        self.page.wait_for_timeout(600)
        self.drawer.get_by_role("button", name="Cancel").click(timeout=20_000)
        self.page.wait_for_timeout(800)
        return self
