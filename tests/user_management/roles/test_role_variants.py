"""Role names and permission sets that the first create / edit tests do not cover (TC-ROLE-36..40).

Roles are named ``QA Role <tag>...`` and removed by the ``roles`` fixture. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug
that makes one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("Role variants")
class TestRoleVariants:

    @allure.story("TC-ROLE-36: spaces around a role name are not stored")
    def test_name_is_trimmed(self, roles, qa_name):
        name = qa_name()
        status, body, text = roles.create(f"   {name}   ")
        assert status == 201, text[:200]
        stored = [r["alias"] for r in roles.api_roles() if r["alias"].strip() == name]
        assert stored == [name], f"stored as {stored!r}"

    @allure.story("TC-ROLE-37: a role name with letters of another script, punctuation and an emoji is saved and shown unchanged")
    def test_unicode_name(self, roles, qa_name):
        name = f"{qa_name()[:20]} ফার্মাসিস্ট & Co. #1 (A/B) 💊"
        status, _, text = roles.create(name)
        assert status == 201, text[:200]
        roles.open()
        roles.wait_for_list(name)
        assert name in roles.names(), f"listed as {[n for n in roles.names() if 'QA Role' in n]}"

    @allure.story("TC-ROLE-38: ticking All Permissions in every column stores every grantable permission")
    def test_all_permissions_are_stored(self, roles, qa_name):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        grantable = {f"{s['key']}:{a['action']}" for s in catalogue for a in s["actions"] if a["grantable"]}
        name = qa_name()
        status, body, text = roles.create(name, {"All Permissions": ["VIEW", "CREATE", "EDIT", "DELETE"]})
        assert status == 201, text[:200]
        stored = set(roles.api_role(roles.role_id(name))["screens"])
        assert grantable <= stored, f"{len(grantable - stored)} grantable permissions were not stored, e.g. {sorted(grantable - stored)[:3]}"

    @allure.story("TC-ROLE-39: a role created inactive is listed as Inactive")
    def test_inactive_role_listed(self, roles, qa_name):
        name = qa_name()
        status, body, text = roles.create(name, active=False)
        assert status == 201 and body["active"] is False, text[:200]
        roles.wait_for_list(name)
        assert next(r for r in roles.rows() if r["name"] == name)["status"] == "Inactive"

    @allure.story("TC-ROLE-40: unticking a permission in the edit drawer removes it and keeps the others")
    def test_edit_removes_a_permission(self, roles, qa_name):
        name = qa_name()
        assert roles.create(name, {"Dashboard": ["VIEW"], "Analytics": ["VIEW"]})[0] == 201
        before = set(roles.api_role(roles.role_id(name))["screens"])
        assert len(before) == 2
        roles.open_edit(name)
        assert roles.perm("Analytics")[0] is True and roles.perm("Dashboard")[0] is True, "the stored permissions are not ticked in the edit drawer"
        roles.toggle_perm("Analytics", "VIEW")
        status, body, text = roles.submit("Confirm Edit Role")
        assert status == 200, text[:200]
        after = set(roles.api_role(roles.role_id(name))["screens"])
        assert after == {s for s in before if s.startswith("DASHBOARD")}, f"stored {sorted(after)}"
