"""Add New Role (TC-ROLE-08..15): form defaults, validation, the permissions sent, duplicates and double submit.

Roles are named ``QA Role <run_tag>...`` and are deleted again by the ``roles`` fixture.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


def _key(catalogue: list, label: str) -> str:
    return next(s["key"] for s in catalogue if s["label"] == label)


@allure.epic("User Management")
@allure.feature("Add role")
class TestAddRole:

    @allure.story("TC-ROLE-08: the Add New Role form opens empty, Active, with no permission ticked and a box for every grantable permission")
    def test_form_defaults(self, roles):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        grantable = sum(1 for s in catalogue for a in s["actions"] if a["grantable"])
        roles.open_add()
        assert roles.name_value() == ""
        assert roles.is_active()
        assert roles.checked_count() == 0
        # 4 'All Permissions' boxes + one per grantable permission
        assert roles.box_count() == grantable + 4, f"{roles.box_count()} boxes, catalogue lists {grantable} grantable permissions"

    @allure.story("TC-ROLE-09: a role cannot be saved without a name")
    def test_name_is_required(self, roles):
        roles.open_add()
        status, _, _ = roles.submit()
        assert status is None, "a request was sent without a role name"
        assert any("required" in e.lower() for e in roles.errors()), roles.errors()

    @allure.story("TC-ROLE-10: a role name must be 2 to 60 characters; spaces alone are refused")
    def test_name_length_and_spaces(self, roles, qa_name):
        base = qa_name()
        problems = []
        for label, name, accepted in (("1 char", "Q", False), ("61 chars", ("QA Role " + "x" * 60)[:61], False), ("spaces only", "     ", False),
                                      ("60 chars", (base + "y" * 60)[:60], True)):
            roles.open_add().set_name(name)
            status, _, text = roles.submit()
            ok = status is not None and status < 300
            if ok != accepted:
                problems.append(f"{label}: {'accepted' if ok else 'refused'} (status {status}, errors {roles.errors()})")
            if roles.drawer_open():
                roles.cancel()
        assert not problems, "; ".join(problems)

    @allure.story("TC-ROLE-11: a role name that already exists is refused, whatever its case, and says so")
    def test_duplicate_name(self, roles, qa_name):
        name = qa_name()
        status, _, _ = roles.create(name)
        assert status == 201
        problems = []
        for label, dup in (("same name", name), ("other case", name.upper()), ("default role", "Cashier")):
            roles.open_add().set_name(dup)
            status, _, text = roles.submit()
            if status != 400 or "already exists" not in text:
                problems.append(f"{label}: status {status} {text[:100]}")
            if roles.drawer_open():
                roles.cancel()
        assert not problems, "; ".join(problems)

    @allure.story("TC-ROLE-12: the permissions ticked are the permissions stored; Edit / Create bring View with them")
    def test_permissions_are_stored(self, roles, qa_name):
        catalogue = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        name = qa_name()
        status, body, text = roles.create(name, {"Dashboard": ["VIEW"], "Sale Record": ["EDIT"], "Customer List": ["CREATE"]})
        assert status == 201, text[:200]
        expected = {f"{_key(catalogue, 'Dashboard')}:VIEW", f"{_key(catalogue, 'Sale Record')}:VIEW", f"{_key(catalogue, 'Sale Record')}:EDIT",
                    f"{_key(catalogue, 'Customer List')}:VIEW", f"{_key(catalogue, 'Customer List')}:CREATE"}
        assert set(body["screens"]) == expected, f"sent {sorted(body['screens'])}"
        stored = roles.api_role(roles.role_id(name))
        assert set(stored["screens"]) == expected and stored["active"] is True, stored

    @allure.story("TC-ROLE-13: the new role is listed Active with no users and is still there after a reload")
    def test_new_role_is_listed(self, roles, qa_name):
        name = qa_name()
        status, _, _ = roles.create(name, {"Dashboard": ["VIEW"]})
        assert status == 201
        roles.wait_for_list(name)
        before = roles.total_roles()
        row = next(r for r in roles.rows() if r["name"] == name)
        assert row["status"] == "Active" and row["users"] == 0, row
        roles.open()
        assert name in roles.names(), "the role is gone after a reload"
        assert roles.total_roles() == before

    @allure.story("TC-ROLE-14: double-clicking Confirm New Role creates one role")
    @allure.issue("BUG-SALE-057")
    def test_double_click_creates_one_role(self, roles, qa_name):
        name = qa_name()
        roles.open_add().set_name(name)
        codes = roles.submit_double_click()
        created = [r for r in roles.api_roles() if r["alias"] == name]
        assert len(created) == 1 and codes.count(201) == 1, f"{len(created)} roles created, responses {codes}"

    @allure.story("TC-ROLE-15: HTML in a role name is shown as text and never runs")
    def test_html_in_name_is_inert(self, roles, qa_name):
        name = f'QA Role <img src=x onerror="window.__xss=1"> {qa_name()[8:20]}'[:60]
        status, _, text = roles.create(name)
        assert status == 201, text[:200]
        roles.open()
        roles.page.wait_for_timeout(1_500)
        assert roles.page.evaluate("window.__xss") is None, "the injected script ran"
        assert roles.page.locator("main img[src='x']").count() == 0, "the injected <img> was rendered as HTML"

    @allure.story("TC-ROLE-28: after Cancel the next Add New Role drawer opens empty (no name, no permission ticked)")
    @allure.issue("BUG-USER-002")
    def test_cancel_resets_the_form(self, roles):
        roles.open_add().set_name("QA Role typed then cancelled").toggle_perm("Sale Record", "VIEW")
        roles.cancel()
        roles.open_add()
        assert roles.name_value() == "", f"the drawer kept the name {roles.name_value()!r}"
        assert roles.checked_count() == 0, f"the drawer kept {roles.checked_count()} ticked permissions"
        roles.cancel()
