"""User List search, role filter, Reset Filters and page size (TC-USER-21..25), and the Add New User box rules (TC-USER-26, 27).

Manik Pharma has no staff user, so these tests check what the screen asks of the API (query string) and what it shows, not the rows.
Nothing is created and no password is typed. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today
(docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("User List filters")
class TestUserListFilters:

    @allure.story("TC-USER-21: the search box asks the API for the typed text, shows 'No users found' on a miss and stops filtering when cleared")
    def test_search(self, users):
        users.open()
        queries = users.search("rahim")
        assert any("search=rahim" in q for q in queries), queries
        assert "No users found" in users.text()
        cleared = users.search("")
        assert cleared and all("search=" not in q or re.search(r"search=(&|$)", q) for q in cleared), cleared

    @allure.story("TC-USER-22: the role filter offers every role of the pharmacy and sends the chosen role's id")
    def test_role_filter(self, users):
        users.open()
        options = users.role_filter_options()
        for role in ("Owner", "Cashier", "Manager", "Pharmacist"):
            assert role in options, f"{role} missing from the role filter: {options}"
        queries = users.choose_role_filter("Cashier")
        assert any(re.search(r"roleId=\d+", q) for q in queries), queries
        assert users.role_filter_text() == "Cashier"

    @allure.story("TC-USER-23: Reset Filters clears the search text and the role and loads the unfiltered list")
    def test_reset_filters(self, users):
        users.open()
        users.search("rahim")
        users.choose_role_filter("Cashier")
        queries = users.reset()
        assert users.search_box.input_value() == ""
        assert users.role_filter_text() == "Search by role", users.role_filter_text()
        assert queries and all("search=" not in q and "roleId=" not in q for q in queries[-1:]), queries

    @allure.story("TC-USER-24: Items Per Page offers 10, 20, 50 and 100 and the choice is sent as the page size")
    def test_page_size(self, users):
        users.open()
        assert users.page_size_options() == ["10", "20", "50", "100"], users.page_size_options()
        queries = users.set_page_size(20)
        assert any("size=20" in q for q in queries), queries

    @allure.story("TC-USER-25: odd characters in the search box do not break the page")
    def test_search_with_odd_characters(self, users):
        users.open()
        errors: list[str] = []
        users.page.on("pageerror", lambda e: errors.append(str(e)))
        for text in ("'", "<b>x</b>", "x" * 200, "\\", "漢字"):
            users.search(text)
            assert users.search_box.is_visible(), f"the page broke after searching {text[:10]!r}"
            assert not users.toast_messages(), users.toast_messages()
        users.search("")
        assert not errors, errors[:2]


    @allure.story("TC-USER-30: a percent sign in the search box does not blank the page")
    @allure.issue("BUG-USER-003")
    def test_percent_in_search(self, users):
        users.open()
        errors: list[str] = []
        users.page.on("pageerror", lambda e: errors.append(str(e)))
        users.search("%")
        assert users.search_box.is_visible() and not errors, f"the page went blank after searching '%': {errors[:1]}"


@allure.epic("User Management")
@allure.feature("Add user form")
class TestAddUserBoxes:

    @allure.story("TC-USER-26: a valid 10-digit phone number clears the phone message while the other required messages stay")
    def test_valid_phone_is_accepted(self, users):
        users.open().open_add()
        users.page.locator("#phone").fill("1712345678")
        users.drawer.get_by_role("button", name="Confirm New User").click()
        users.page.wait_for_timeout(1_000)
        errors = " | ".join(users.errors())
        assert "valid phone" not in errors.lower() and "phone number is required" not in errors.lower(), errors
        assert "Full name is required" in errors
        users.cancel()

    @allure.story("TC-USER-27: a name made only of spaces is refused as required")
    @allure.issue("BUG-USER-004")
    def test_spaces_only_name(self, users):
        users.open().open_add()
        users.page.locator("#name").fill("     ")
        users.drawer.get_by_role("button", name="Confirm New User").click()
        users.page.wait_for_timeout(1_000)
        assert any("name" in e.lower() and "required" in e.lower() for e in users.errors()), users.errors()
        users.cancel()
