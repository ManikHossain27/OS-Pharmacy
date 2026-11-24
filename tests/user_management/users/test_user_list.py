"""User List page (TC-USER-01..05): tiles, table, empty state and the quick links.

Read-only. Manik Pharma has no staff user (only the Owner, who is not listed), so the list is empty; cases that need a listed user
(role filter, edit, deactivate, delete) are in docs/USER_ROLE_MANAGEMENT.md as Blocked: the automation does not create accounts.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("User List")
class TestUserList:

    @allure.story("TC-USER-01: the page shows the three tiles, the filters, Add New User and the seven columns")
    def test_page_loads(self, users):
        users.open()
        text = users.text()
        for label in ("User List", "Total Users", "Active Users", "Inactive Users", "Reset Filters", "Add New User"):
            assert label in text, f"{label!r} missing"
        assert users.headers() == ["Full Name", "Phone Number", "Roles", "Max Sale Discount", "Last Active", "Status", "Action"], users.headers()

    @allure.story("TC-USER-02: the tiles equal the API summary and the table lists as many users as the Total Users tile")
    def test_tiles_match_the_api(self, users):
        users.open()
        assert users.tile("Total Users") == users.summary["total"]
        assert users.tile("Active Users") == users.summary["active"]
        assert users.tile("Inactive Users") == users.summary["inactive"]
        assert users.summary["total"] == users.summary["active"] + users.summary["inactive"]
        assert len(users.rows()) == min(users.listing["totalElements"], 10)
        assert users.listing["totalElements"] == users.summary["total"]

    @allure.story("TC-USER-03: with no staff user the list says 'No users found' and the footer shows 0-0 of 0")
    def test_empty_state(self, users):
        users.open()
        if users.summary["total"]:
            pytest.skip("the pharmacy has staff users, so there is no empty state to check")
        assert "No users found" in users.text()
        assert "Showing 0-0 of 0" in users.text()

    @allure.story("TC-USER-04: the Owner account that is signed in is counted by the Owner role but is not one of the listed users")
    @allure.issue("BUG-USER-001")
    def test_owner_is_counted_consistently(self, users):
        from pages.user_management.roles_page import RolesPage
        roles = RolesPage(users.page).open()
        owner_users = next(r["users"] for r in roles.rows() if r["name"] == "Owner")
        users.open()
        assert users.summary["total"] >= owner_users, \
            f"the Owner role has {owner_users} user but User List counts {users.summary['total']} users"

    @allure.story("TC-USER-05: the Quick Links open Sale, Inventory, Sale Return and Cash Closer")
    def test_quick_links(self, users):
        for label, path in (("Sale", "/sale"), ("Inventory", "/inventory"), ("Sale Return", "/sale-return"), ("Cash Closer", "/accounts/cash-closer")):
            users.open()
            users.page.locator("main").get_by_role("button", name=label, exact=True).first.click()
            users.page.wait_for_url(f"**{path}*", timeout=60_000)
