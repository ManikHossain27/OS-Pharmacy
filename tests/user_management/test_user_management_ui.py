"""Layout and accessibility of User List and Roles & Permissions (TC-USER-28, 29; TC-ROLE-41, 42, 43).

Read-only: nothing is created or changed. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today
(docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.ui]

WIDTHS = ((1366, 768), (1024, 768), (768, 1024), (390, 844))

UNNAMED_JS = """(root) => {
    const out = [];
    root.querySelectorAll('input:not([type=checkbox]):not([type=hidden]), textarea').forEach(el => {
        const lab = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
        const wrapped = el.closest('label');
        const name = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title
            || (lab && lab.innerText.trim()) || (wrapped && wrapped.innerText.trim());
        if (!name) out.push((el.type || el.tagName) + '#' + (el.id || el.placeholder || ''));
    });
    return out; }"""


def _overflow_problems(page) -> list[str]:
    original, problems = page.viewport_size, []
    try:
        for width, height in WIDTHS:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(1_200)
            overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            if overflow > 1:
                problems.append(f"{width}px: {overflow}px of horizontal overflow")
    finally:
        if original:
            page.set_viewport_size(original)
    return problems


@allure.epic("User Management")
@allure.feature("Layout and accessibility")
class TestUserManagementUi:

    @allure.story("TC-USER-28: User List has no horizontal overflow at 1366, 1024, 768 and 390 px")
    def test_user_list_widths(self, users):
        users.open()
        assert not _overflow_problems(users.page)

    @allure.story("TC-ROLE-41: Roles & Permissions has no horizontal overflow at 1366, 1024, 768 and 390 px")
    def test_roles_widths(self, roles):
        assert not _overflow_problems(roles.page)

    @allure.story("TC-USER-29: every field of the Add New User drawer has an accessible name")
    @allure.issue("BUG-SALE-033")
    def test_add_user_fields_have_names(self, users):
        users.open().open_add()
        unnamed = users.drawer.evaluate(UNNAMED_JS)
        users.cancel()
        assert not unnamed, f"fields without an accessible name: {unnamed}"

    @allure.story("TC-ROLE-42: the Role Name field of the Add New Role drawer has an accessible name")
    @allure.issue("BUG-SALE-033")
    def test_role_name_has_a_name(self, roles):
        roles.open_add()
        unnamed = roles.drawer.evaluate(UNNAMED_JS)
        roles.cancel()
        assert not unnamed, f"fields without an accessible name: {unnamed}"

    @allure.story("TC-ROLE-43: the Quick Links of Roles & Permissions open Sale, Inventory, Sale Return and Cash Closer")
    def test_roles_quick_links(self, roles):
        for label, path in (("Sale", "/sale"), ("Inventory", "/inventory"), ("Sale Return", "/sale-return"), ("Cash Closer", "/accounts/cash-closer")):
            roles.open()
            roles.page.locator("main").get_by_role("button", name=label, exact=True).first.click()
            roles.page.wait_for_url(f"**{path}*", timeout=60_000)
