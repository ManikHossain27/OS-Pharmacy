"""Roles list controls and the Owner role (TC-ROLE-32..35): the Owner view, page size, paging through more than ten roles and the search box.

Roles for the paging test are created through the API with the SPA's own credentials (named ``QA Role <tag>``) and removed again by the
``roles`` fixture. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today
(docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("Roles list controls")
class TestRolesListControls:

    @allure.story("TC-ROLE-32: the Owner role opens read-only with every grantable permission ticked")
    def test_owner_view(self, roles):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        grantable = sum(1 for s in catalogue for a in s["actions"] if a["grantable"])
        roles.open_view("Owner")
        text = roles.drawer.inner_text()
        assert re.search(r"Editable\s*No", text), text[:300]
        ticked = roles.drawer.locator("input[type=checkbox]:checked").count()
        assert ticked == grantable, f"the Owner role ticks {ticked} of {grantable} grantable permissions"

    @allure.story("TC-ROLE-33: Items Per Page offers 10, 20, 50 and 100 and the choice is sent as the page size")
    def test_page_size(self, roles):
        assert roles.page_size_options() == ["10", "20", "50", "100"], roles.page_size_options()
        queries = roles.set_page_size(20)
        assert any("size=20" in q for q in queries), queries

    @allure.story("TC-ROLE-34: more than ten roles are split over pages and the count stays the same on every page")
    @allure.issue("BUG-ROLE-002")
    def test_paging(self, roles, qa_name):
        for _ in range(8):
            assert roles.api_create(qa_name()) == 201
        roles.open()
        first_total = roles.total_roles()
        assert first_total >= 12
        assert f"Showing 1-10 of {first_total}" in roles.footer_text(), roles.footer_text()[-120:]
        roles.page.locator("main").get_by_text("Next", exact=True).click()
        roles.page.wait_for_timeout(2_500)
        second_total = roles.total_roles()
        assert second_total == first_total, f"Total Roles {first_total} on page 1 and {second_total} on page 2 ({roles.footer_text()[-70:]})"
        assert f"Showing 11-{first_total} of {first_total}" in roles.footer_text(), roles.footer_text()[-120:]

    @allure.story("TC-ROLE-44: a page of 10 shows 10 roles, not 11")
    @allure.issue("BUG-ROLE-002")
    def test_page_shows_ten_rows(self, roles, qa_name):
        for _ in range(8):
            assert roles.api_create(qa_name()) == 201
        roles.open()
        assert len(roles.rows()) == 10, f"{len(roles.rows())} rows on a page of 10 (footer: {roles.footer_text()[-60:]})"

    @allure.story("TC-ROLE-45: a percent sign in the role search box does not blank the page")
    @allure.issue("BUG-USER-003")
    def test_percent_in_search(self, roles):
        errors: list[str] = []
        roles.page.on("pageerror", lambda e: errors.append(str(e)))
        roles.search("%")
        assert roles.search_box.is_visible() and not errors, f"the page went blank after searching '%': {errors[:1]}"

    @allure.story("TC-ROLE-35: odd characters in the role search box do not break the page")
    def test_search_with_odd_characters(self, roles):
        errors: list[str] = []
        roles.page.on("pageerror", lambda e: errors.append(str(e)))
        for text in ("'", "<b>x</b>", "x" * 200, "\\", "漢字"):
            roles.search(text)
            assert roles.search_box.is_visible(), f"the page broke after searching {text[:10]!r}"
            assert not roles.toast_messages(), roles.toast_messages()
        roles.search("")
        assert not errors, errors[:2]
