"""Access to User List and Roles & Permissions without a login (TC-USER-13, TC-ROLE-27).

A second role's login (a Cashier opening /roles, a role whose permissions are removed) is not automated: the suite has only the Owner
login (see docs/USER_ROLE_MANAGEMENT.md, Blocked cases).
"""
from __future__ import annotations

import allure
import pytest

from config.settings import settings

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security]

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"


@allure.epic("User Management")
@allure.feature("Access control")
class TestAnonymousAccess:

    @allure.story("TC-USER-13: without a login /user-list redirects to /login and the users API answers 401")
    def test_user_list_needs_login(self, page):
        ctx = page.context.browser.new_context()
        try:
            p = ctx.new_page()
            p.goto(settings.base_url + "user-list")
            p.wait_for_url("**/login*", timeout=60_000)
            assert ctx.request.get(API + f"users/pharmacy/{settings.pharmacy_id}?page=0&size=10").status == 401
            assert ctx.request.get(API + f"users/pharmacy/summary/{settings.pharmacy_id}").status == 401
        finally:
            ctx.close()

    @allure.story("TC-ROLE-27: without a login /roles redirects to /login and the roles API answers 401 for read and write")
    def test_roles_need_login(self, page):
        ctx = page.context.browser.new_context()
        try:
            p = ctx.new_page()
            p.goto(settings.base_url + "roles")
            p.wait_for_url("**/login*", timeout=60_000)
            assert ctx.request.get(API + f"roles/pharmacy/{settings.pharmacy_id}?page=0&size=10").status == 401
            assert ctx.request.post(API + f"roles/pharmacy/{settings.pharmacy_id}", data={"alias": "QA Anonymous", "active": True, "screens": []}).status == 401
        finally:
            ctx.close()
