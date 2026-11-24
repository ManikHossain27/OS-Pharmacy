"""The permission grid of the Add / Edit Role drawer (TC-ROLE-16..19): dependencies, the All Permissions row and coverage of the app's screens.

Nothing is saved here: every test opens the Add New Role drawer, ticks boxes and cancels.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]

SIDEBAR_SCREENS = ("Dashboard", "Analytics", "Expired Products", "Due Collect", "Sale", "Sale Return", "Inventory", "Inventory Return",
                   "Stock Adjust", "Requisition", "Products", "Accounting", "Billing & Subscription", "Customizations", "Online Store",
                   "Doctors Portal", "Patient List", "Prescription Templates", "Quick List", "Settings", "User Management")


@allure.epic("User Management")
@allure.feature("Permission grid")
class TestPermissionGrid:

    @allure.story("TC-ROLE-16: ticking Create, Edit or Delete ticks View of the same screen")
    def test_action_brings_view(self, roles):
        roles.open_add()
        assert roles.perm("Sale Record")[0] is False
        roles.toggle_perm("Sale Record", "EDIT")
        assert roles.perm("Sale Record") == [True, None, True, False], roles.perm("Sale Record")
        roles.toggle_perm("Sale Record", "VIEW")
        roles.toggle_perm("Sale Record", "DELETE")
        assert roles.perm("Sale Record")[0] is True and roles.perm("Sale Record")[3] is True, "Delete did not bring View"
        roles.cancel()

    @allure.story("TC-ROLE-17: unticking View clears Create, Edit and Delete of that screen")
    def test_unticking_view_clears_the_row(self, roles):
        roles.open_add()
        roles.toggle_perm("Customer List", "EDIT")
        assert roles.perm("Customer List")[2] is True
        roles.toggle_perm("Customer List", "VIEW")
        assert roles.perm("Customer List") == [False, False, False, None] or roles.perm("Customer List")[:3] == [False, False, False], roles.perm("Customer List")
        roles.cancel()

    @allure.story("TC-ROLE-18: the All Permissions boxes tick and clear every box of their column")
    def test_all_permissions_row(self, roles):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        views = sum(1 for s in catalogue for a in s["actions"] if a["action"] == "VIEW" and a["grantable"])
        roles.open_add()
        roles.toggle_perm("All Permissions", "VIEW")
        assert roles.checked_count() >= views, f"{roles.checked_count()} boxes ticked, {views} View permissions exist"
        roles.toggle_perm("All Permissions", "VIEW")
        assert roles.checked_count() == 0, "unticking All Permissions did not clear the column"
        roles.cancel()

    @allure.story("TC-ROLE-19: every menu entry of the sidebar has a row in the permission grid, so a role can be limited on it")
    @allure.issue("BUG-ROLE-001")
    def test_every_sidebar_screen_has_a_permission_row(self, roles):
        roles.open_add()
        labels = set(roles.grid_labels())
        missing = [s for s in SIDEBAR_SCREENS if s not in labels]
        assert not missing, f"no permission row for: {missing}"
        roles.cancel()
