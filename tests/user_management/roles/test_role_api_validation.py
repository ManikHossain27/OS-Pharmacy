"""The roles API when it is called without the screen's own checks (TC-ROLE-46..53).

Calls go through the page with the SPA's own credentials, so they act as the signed-in Owner on the configured pharmacy (settings.pharmacy_id) only. A role that a call
creates is named ``QA Role <tag>`` and is removed by the ``roles`` fixture. Neither the Owner role nor another pharmacy is touched.
Tests assert the CORRECT behaviour (a clean 4xx for bad input, never a 5xx); ``allure.issue`` names the bug that makes one fail today
(docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from config import settings

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security]


@allure.epic("User Management")
@allure.feature("Roles API validation")
class TestRolesApiValidation:

    def _post(self, roles, body=None, raw=None):
        return roles.api_call("POST", f"roles/pharmacy/{roles.pharmacy_id}", body=body, raw=raw)

    @allure.story("TC-ROLE-46: the API refuses a role name of 0, 1 or 61 characters, as the screen does")
    def test_name_length_is_checked_by_the_api(self, roles):
        problems = []
        for label, alias in (("empty", ""), ("1 char", "Q"), ("61 chars", "QA Role " + "x" * 53)):
            status, text = self._post(roles, {"alias": alias, "active": True, "screens": []})
            if status != 400:
                problems.append(f"{label}: status {status} {text[:80]}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-ROLE-47: a permission key that does not exist is refused")
    def test_unknown_screen_key(self, roles, qa_name):
        status, text = self._post(roles, {"alias": qa_name(), "active": True, "screens": ["NO_SUCH_SCREEN:VIEW"]})
        assert 400 <= status < 500, f"status {status}: {text[:120]}"

    @allure.story("TC-ROLE-48: a permission action that does not exist is refused")
    def test_unknown_action(self, roles, qa_name):
        status, text = self._post(roles, {"alias": qa_name(), "active": True, "screens": ["DASHBOARD:EXPLODE"]})
        assert 400 <= status < 500, f"status {status}: {text[:120]}"

    @allure.story("TC-ROLE-49: reading a role that does not exist answers 404, not an error page")
    def test_missing_role_is_404(self, roles):
        status, text = roles.api_call("GET", f"roles/pharmacy/999999999/{roles.pharmacy_id}")
        assert status == 404, f"status {status}: {text[:120]}"

    @allure.story("TC-ROLE-50: editing or deleting a role that does not exist answers 404")
    def test_missing_role_edit_and_delete(self, roles):
        put, _ = roles.api_call("PUT", f"roles/pharmacy/999999999/{roles.pharmacy_id}", body={"alias": "QA Role ghost", "active": True, "screens": []})
        delete, _ = roles.api_call("DELETE", f"roles/pharmacy/999999999/{roles.pharmacy_id}")
        assert (put, delete) == (404, 404), f"PUT {put}, DELETE {delete}"

    @allure.story("TC-ROLE-51: fields the client has no right to set (locked, userCount, id) are ignored")
    def test_extra_fields_are_ignored(self, roles, qa_name):
        name = qa_name()
        status, text = self._post(roles, {"alias": name, "active": True, "screens": [], "locked": True, "userCount": 7, "deletable": False, "id": 7})
        assert status == 201, f"{status} {text[:120]}"
        stored = next(r for r in roles.api_roles() if r["alias"] == name)
        assert stored["locked"] is False and stored["userCount"] == 0 and stored["deletable"] is True and stored["id"] != 7, stored

    @allure.story("TC-ROLE-52: a body of the wrong type or broken JSON answers 400, not 500")
    def test_malformed_bodies(self, roles):
        problems = []
        for label, kwargs in (("alias null", {"body": {"alias": None, "active": True, "screens": []}}),
                              ("active as text", {"body": {"alias": "QA Role x", "active": "yes", "screens": []}}),
                              ("screens as text", {"body": {"alias": "QA Role x", "active": True, "screens": "DASHBOARD:VIEW"}}),
                              ("broken JSON", {"raw": "{\"alias\": "})):
            status, text = self._post(roles, **kwargs)
            if not 400 <= status < 500:
                problems.append(f"{label}: status {status} {text[:60]}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-ROLE-53: a permission sent twice is stored once")
    def test_duplicate_screens_are_stored_once(self, roles, qa_name):
        name = qa_name()
        status, text = self._post(roles, {"alias": name, "active": True, "screens": ["DASHBOARD:VIEW", "DASHBOARD:VIEW"]})
        assert status == 201, f"{status} {text[:120]}"
        stored = roles.api_role(roles.role_id(name))["screens"]
        assert stored == ["DASHBOARD:VIEW"], stored
