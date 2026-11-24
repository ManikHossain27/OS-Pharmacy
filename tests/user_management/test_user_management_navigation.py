"""Keyboard, refresh and URL behaviour of User List and Roles & Permissions (TC-USER-31..34, TC-ROLE-54..59).

Read-only except for QA roles that the ``roles`` fixture deletes again. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that
makes one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.ui]


def _writes(page) -> list:
    sent: list[str] = []
    page.on("request", lambda r: sent.append(f"{r.method} {r.url[-40:]}") if r.method in ("POST", "PUT", "DELETE") and "/secured/" in r.url else None)
    return sent


@allure.epic("User Management")
@allure.feature("Keyboard and navigation")
class TestRolesNavigation:

    @allure.story("TC-ROLE-54: Esc closes the Add New Role drawer and sends nothing")
    def test_escape_closes_the_drawer(self, roles):
        sent = _writes(roles.page)
        roles.open_add().set_name("QA Role escaped")
        roles.page.keyboard.press("Escape")
        roles.page.wait_for_timeout(1_500)
        assert not roles.drawer_open(), "the drawer is still open after Esc"
        assert not sent, sent

    @allure.story("TC-ROLE-55: refreshing with the drawer open returns to the list, with no drawer and no request")
    def test_refresh_with_drawer_open(self, roles):
        sent = _writes(roles.page)
        roles.open_add().set_name("QA Role refreshed")
        roles.page.reload()
        roles.page.locator("tr.ant-table-row").first.wait_for(timeout=120_000)
        roles.page.wait_for_timeout(1_500)
        assert not roles.drawer_open() and not sent, sent

    @allure.story("TC-ROLE-56: from the Role Name box Tab reaches the Status switch within three presses")
    def test_tab_reaches_the_status_switch(self, roles):
        roles.open_add()
        roles.page.locator("#alias").focus()
        reached = False
        for _ in range(3):
            roles.page.keyboard.press("Tab")
            if roles.page.evaluate("document.activeElement && document.activeElement.getAttribute('role') === 'switch'"):
                reached = True
                break
        roles.cancel()
        assert reached, "the Status switch cannot be reached with the keyboard"

    @allure.story("TC-ROLE-57: the list state in the URL (search, page size) is restored on load")
    def test_url_restores_the_state(self, roles):
        roles.page.goto("/roles?size=20&search=man&page=1")
        roles.page.locator("tr.ant-table-row").first.wait_for(timeout=120_000)
        roles.page.wait_for_timeout(2_000)
        assert roles.search_box.input_value() == "man", f"search box shows {roles.search_box.input_value()!r}"
        assert roles.names() == ["Manager"], roles.names()
        assert roles.page_size_select().inner_text().strip() == "20", roles.page_size_select().inner_text()

    @allure.story("TC-ROLE-58: bad input in the Go to page box leaves the list working")
    def test_go_to_page_bad_input(self, roles):
        box = roles.page.get_by_placeholder("Page no")
        for value in ("abc", "0", "-3", "999"):
            box.fill(value)
            box.press("Enter")
            roles.page.wait_for_timeout(1_500)
            assert roles.names(), f"the list is empty after Go to page {value!r}"
            assert not roles.toast_messages(), roles.toast_messages()

    @allure.story("TC-ROLE-59: every sidebar link has a row in the permission grid under the same name")
    @allure.issue("BUG-ROLE-001")
    def test_grid_covers_every_sidebar_link(self, roles):
        leaves = roles.sidebar_leaves()
        roles.open_add()
        labels = set(roles.grid_labels())
        roles.cancel()
        missing = sorted({x for x in leaves if x not in labels})
        assert not missing, f"sidebar links without a grid row: {missing} (links: {leaves})"


@allure.epic("User Management")
@allure.feature("Keyboard and navigation")
class TestUserListNavigation:

    @allure.story("TC-USER-31: the list state in the URL (search, page size) is restored on load")
    def test_url_restores_the_state(self, users):
        users.page.goto("/user-list?size=50&search=rahim&page=1")
        users.add_btn.wait_for(state="visible", timeout=120_000)
        users.page.wait_for_timeout(2_500)
        assert users.search_box.input_value() == "rahim", f"search box shows {users.search_box.input_value()!r}"
        assert users._main_selects().last.inner_text().strip() == "50"

    @allure.story("TC-USER-32: bad input in the Go to page box leaves the page working")
    def test_go_to_page_bad_input(self, users):
        users.open()
        box = users.page.get_by_placeholder("Page no")
        for value in ("abc", "0", "-3", "999"):
            box.fill(value)
            box.press("Enter")
            users.page.wait_for_timeout(1_500)
            assert users.add_btn.is_visible(), f"the page broke after Go to page {value!r}"
            assert not users.toast_messages(), users.toast_messages()

    @allure.story("TC-USER-33: Esc closes the Add New User drawer and sends nothing")
    def test_escape_closes_the_drawer(self, users):
        users.open()
        sent = _writes(users.page)
        users.open_add()
        users.page.locator("#name").fill("QA Esc")
        users.page.keyboard.press("Escape")
        users.page.wait_for_timeout(1_500)
        assert not users.page.locator(".ant-drawer-open #name").count(), "the drawer is still open after Esc"
        assert not sent, sent

    @allure.story("TC-USER-34: Tab moves from Full Name to Phone Number")
    def test_tab_order(self, users):
        users.open().open_add()
        users.page.locator("#name").focus()
        users.page.keyboard.press("Tab")
        focused = users.page.evaluate("document.activeElement && document.activeElement.id")
        users.cancel()
        assert focused == "phone", f"Tab from Full Name went to {focused!r}"
