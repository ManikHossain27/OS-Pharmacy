"""Edit and delete a role (TC-ROLE-20..25) and the role as an option of the Add New User form.

Roles are named ``QA Role <run_tag>...`` and are deleted again by the ``roles`` fixture. Deleting a role that has users and changing the
permissions of a role a user signs in with need a staff account: not automated (see docs/USER_ROLE_MANAGEMENT.md).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import allure
import pytest

from pages.user_management.user_list_page import UserListPage

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("Edit role")
class TestEditRole:

    @allure.story("TC-ROLE-20: editing a role saves the new name, status and permissions and the list shows them")
    def test_edit_saves_everything(self, roles, qa_name):
        name, new_name = qa_name("a"), qa_name("b")
        assert roles.create(name, {"Dashboard": ["VIEW"]})[0] == 201
        roles.open_edit(name)
        assert roles.name_value() == name and roles.is_active()
        roles.set_name(new_name).toggle_status().toggle_perm("Sale Record", "VIEW")
        status, body, text = roles.submit("Confirm Edit Role")
        assert status == 200, text[:200]
        assert body["alias"] == new_name and body["active"] is False and len(body["screens"]) == 2, body
        roles.wait_for_list(new_name)
        row = next(r for r in roles.rows() if r["name"] == new_name)
        assert row["status"] == "Inactive", row
        assert name not in roles.names()
        assert len(roles.api_role(roles.role_id(new_name))["screens"]) == 2

    @allure.story("TC-ROLE-21: renaming a role to an existing name is refused")
    def test_edit_to_duplicate_name(self, roles, qa_name):
        name = qa_name()
        assert roles.create(name)[0] == 201
        roles.open_edit(name).set_name("Manager")
        status, _, text = roles.submit("Confirm Edit Role")
        assert status == 400 and "already exists" in text, f"{status} {text[:120]}"

    @allure.story("TC-ROLE-22: Cancel in the edit drawer discards the changes and sends nothing")
    def test_cancel_discards(self, roles, qa_name):
        name = qa_name()
        assert roles.create(name, {"Dashboard": ["VIEW"]})[0] == 201
        sent: list[str] = []
        roles.page.on("request", lambda r: sent.append(r.method) if r.method in ("POST", "PUT", "DELETE") else None)
        roles.open_edit(name).set_name("QA Role discarded").toggle_status()
        roles.cancel()
        assert not sent, f"requests sent: {sent}"
        row = next(r for r in roles.rows() if r["name"] == name)
        assert row["status"] == "Active", row

    @allure.story("TC-ROLE-23: an inactive role is not offered in the User Role list of Add New User, an active one is")
    def test_inactive_role_not_assignable(self, roles, qa_name, page):
        active, inactive = qa_name("on"), qa_name("off")
        assert roles.create(active)[0] == 201
        assert roles.create(inactive, active=False)[0] == 201
        users = UserListPage(page).open().open_add()
        offered = users.select_options("roleId")
        users.cancel()
        assert active in offered, f"the active role is missing from {offered}"
        assert inactive not in offered, f"the inactive role is offered: {offered}"


@allure.epic("User Management")
@allure.feature("Delete role")
class TestDeleteRole:

    @allure.story("TC-ROLE-24: the delete dialog names the role, warns it cannot be brought back and Cancel keeps the role")
    def test_delete_dialog_and_cancel(self, roles, qa_name):
        name = qa_name()
        assert roles.create(name)[0] == 201
        roles.delete(name, confirm=False)
        assert name in roles.names()
        roles.row(name).locator("svg").nth(2).click()
        text = roles.page.locator(".ant-modal:visible, .ant-popover:not(.ant-popover-hidden), [role=dialog]:visible").last.inner_text()
        assert name in text and "can't be brought back" in text, text
        roles.page.get_by_role("button", name="Cancel").last.click()

    @allure.story("TC-ROLE-25: deleting a role without users removes it from the list, the tile and the API")
    def test_delete_removes_the_role(self, roles, qa_name):
        name = qa_name()
        assert roles.create(name)[0] == 201
        roles.wait_for_list(name)
        before = roles.total_roles()
        assert roles.delete(name) == 204
        roles.wait_for_list(name, present=False, total=before - 1)
        assert name not in roles.names()
        assert roles.total_roles() == before - 1, f"the Total Roles tile shows {roles.total_roles()} after the delete (was {before})"
        assert all(r["alias"] != name for r in roles.api_roles())
