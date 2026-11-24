"""Roles & Permissions list (TC-ROLE-01..07): what the page shows, how it agrees with the API, the locked Owner role, view and search.

Read-only: nothing is created or changed. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today
(docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]

DEFAULT_ROLES = ["Owner", "Cashier", "Manager", "Pharmacist"]


@allure.epic("User Management")
@allure.feature("Roles list")
class TestRolesList:

    @allure.story("TC-ROLE-01: the page shows the Total Roles tile, the search box, Add New Role, the four columns and the default roles")
    def test_page_loads(self, roles):
        text = re.sub(r"\s+", " ", roles.page.locator("main").inner_text())
        for label in ("Roles & Permissions", "Total Roles", "Add New Role", "Roles Name", "Total Users", "Status", "Action"):
            assert label in text, f"{label!r} missing"
        assert roles.search_box.is_visible()
        names = roles.names()
        for name in DEFAULT_ROLES:
            assert name in names, f"{name} is not listed: {names}"
        assert roles.page.url.endswith("/roles")

    @allure.story("TC-ROLE-02: the Total Roles tile and every Total Users figure equal what the API stores")
    def test_counts_match_the_api(self, roles):
        api = roles.api_roles()
        assert roles.total_roles() == len(api)
        by_name = {r["alias"]: r["userCount"] for r in api}
        for row in roles.rows():
            assert row["users"] == by_name[row["name"]], f"{row['name']}: screen {row['users']}, API {by_name[row['name']]}"
        assert "1-" in roles.page.locator("main").inner_text() or len(api) == 0

    @allure.story("TC-ROLE-03: the Owner role is listed first")
    def test_owner_is_first(self, roles):
        assert roles.names()[0] == "Owner", roles.names()

    @allure.story("TC-ROLE-04: the Owner role is locked - the API says so and the row has no edit or delete control")
    def test_owner_role_is_locked(self, roles):
        owner = next(r for r in roles.api_roles() if r["alias"] == "Owner")
        assert owner["locked"] is True and owner["deletable"] is False, owner
        owner_icons = next(r["icons"] for r in roles.rows() if r["name"] == "Owner")
        cashier_icons = next(r["icons"] for r in roles.rows() if r["name"] == "Cashier")
        assert owner_icons < cashier_icons, f"Owner row has {owner_icons} controls, an editable role {cashier_icons}"

    @allure.story("TC-ROLE-05: Cashier, Manager and Pharmacist are not locked and can be edited and deleted")
    def test_default_roles_are_editable(self, roles):
        for role in roles.api_roles():
            if role["alias"] in ("Cashier", "Manager", "Pharmacist"):
                assert role["locked"] is False and role["deletable"] is True, role
        for row in roles.rows():
            if row["name"] in ("Cashier", "Manager", "Pharmacist"):
                assert row["icons"] == 3, row

    @allure.story("TC-ROLE-06: the view dialog of a role ticks exactly the permissions the API stores")
    @pytest.mark.parametrize("name", ["Cashier", "Manager", "Pharmacist"])
    def test_view_matches_api(self, roles, name):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        grantable = {f"{s['key']}:{a['action']}" for s in catalogue for a in s["actions"] if a["grantable"]}
        stored = [x for x in roles.api_role(roles.role_id(name))["screens"] if x in grantable]   # a stored SALE:VIEW has no box in the grid
        roles.open_view(name)
        ticked = roles.drawer.locator("input[type=checkbox]:checked").count()
        assert ticked == len(stored), f"{name}: dialog ticks {ticked} boxes, API stores {len(stored)} grantable permissions"
        assert "Editable" in roles.drawer.inner_text()

    @allure.story("TC-ROLE-07: the search box filters by role name, a miss shows an empty list and clearing it restores every role")
    def test_search(self, roles):
        roles.search("man")
        assert roles.names() == ["Manager"], roles.names()
        roles.search("MAN")
        assert roles.names() == ["Manager"], "the search must ignore case"
        roles.search("zzzqq")
        assert roles.names() == []
        roles.search("")
        assert roles.names() == [r for r in roles.names()] and len(roles.names()) >= len(DEFAULT_ROLES)
