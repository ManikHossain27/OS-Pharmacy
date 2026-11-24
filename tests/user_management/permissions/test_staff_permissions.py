"""A signed-in staff user and the role assigned to the account (TC-ROLE-60..67, TC-USER-35..37).

The staff user (role ``QA Limited Staff``: every permission except Settings, User List and Roles & Permissions, Max Sale Discount 5 %) was
created by the product owner and signed in by a person; these tests only reuse that saved session (see conftest.py). The Owner's session
changes the role during two tests and always puts it back. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes
one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from config import settings
from pages.sale.sale_page import SalePage
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from tests.user_management.permissions.conftest import STAFF_ROLE

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security]

NOT_FOR_STAFF = ("Settings", "User Management", "Billing & Subscription")


def _role_put(roles, role_id: int, alias: str, active: bool, screens: list) -> int:
    status, _ = roles.api_call("PUT", f"roles/pharmacy/{role_id}/{roles.pharmacy_id}", body={"alias": alias, "active": active, "screens": screens})
    return status


@allure.epic("User Management")
@allure.feature("Staff login and role")
class TestStaffLogin:

    @allure.story("TC-ROLE-60: the staff user signs in with the assigned role and the profile says so")
    def test_profile_carries_the_role(self, staff, staff_user_type):
        assert staff.role_alias() == STAFF_ROLE, staff.role_alias()
        assert staff.user_type() == staff_user_type, f"profile user type {staff.user_type()!r}, the account is a {staff_user_type}"
        assert (staff.profile["info"]["name"] or "").strip(), "the profile has no name"
        assert staff.permissions(), "the profile lists no permission"

    @allure.story("TC-ROLE-61: the sidebar offers every permitted screen and none of Settings, User Management and Billing & Subscription")
    def test_sidebar_follows_the_role(self, staff):
        menu = staff.menu()
        leaked = [m for m in NOT_FOR_STAFF if m in menu]
        assert not leaked, f"the staff sidebar shows {leaked}: {menu}"
        for expected in ("Dashboard", "Sale", "Sale Return", "Inventory", "Products", "Accounting", "Customizations"):
            assert expected in menu, f"{expected} is permitted but not shown: {menu}"

    @allure.story("TC-ROLE-62: opening User List, Roles & Permissions or Sale Config by URL shows the 403 page, not the screen")
    def test_forbidden_pages_are_denied(self, staff):
        shown = []
        for route in ("user-list", "roles", "settings/sale-config"):
            staff.open(route, wait_ms=6_000)
            if not staff.is_denied():
                shown.append(f"/{route}: {staff.main_text()[:80]!r}")
        assert not shown, f"forbidden pages rendered: {shown}"

    @allure.story("TC-ROLE-63: the roles API answers 403 to the staff user for read, create and modify")
    def test_roles_api_is_denied(self, staff):
        pid = settings.pharmacy_id
        results = {
            "GET list": staff.api("GET", f"roles/pharmacy/{pid}?page=0&size=10")[0],
            "GET screens": staff.api("GET", f"roles/pharmacy/screens/{pid}")[0],
            "POST": staff.api("POST", f"roles/pharmacy/{pid}", {"alias": "QA Role staff probe", "active": True, "screens": []})[0],
            "PUT own role": staff.api("PUT", f"roles/pharmacy/{staff.profile['info']['role']['id']}/{pid}",
                                      {"alias": STAFF_ROLE, "active": True, "screens": ["DASHBOARD:VIEW"]})[0],
        }
        assert set(results.values()) == {403}, results

    @allure.story("TC-USER-35: the users API answers 403 to a role without User List permission")
    @allure.issue("BUG-USER-005")
    def test_users_api_is_denied(self, staff):
        status, text = staff.api("GET", f"users/pharmacy/{settings.pharmacy_id}?page=0&size=10")
        assert status == 403, f"status {status}: the staff user can read the account list ({text[:110]})"

    @allure.story("TC-ROLE-64: the permitted pages open for the staff user")
    def test_permitted_pages_open(self, staff):
        denied = []
        for route in ("sale", "sale-record", "due-collect", "customer"):
            staff.open(route, wait_ms=7_000)
            if staff.is_denied() or "/login" in staff.page.url:
                denied.append(route)
        assert not denied, f"permitted pages refused: {denied}"


@allure.epic("User Management")
@allure.feature("Staff login and role")
class TestRoleChangesReachTheUser:

    @allure.story("TC-ROLE-65: removing a permission from the role removes the screen from the signed-in user's sidebar and blocks its URL")
    def test_permission_removed(self, roles, staff):
        role_id = roles.role_id(STAFF_ROLE)
        original = roles.api_role(role_id)["screens"]
        assert "DUE_COLLECT:VIEW" in original and "Due Collect" in staff.menu(), "set-up: the role must grant Due Collect"
        try:
            assert _role_put(roles, role_id, STAFF_ROLE, True, [s for s in original if not s.startswith("DUE_COLLECT:")]) == 200
            staff.open("dashboard")
            assert "Due Collect" not in staff.menu(), f"Due Collect is still in the sidebar: {staff.menu()}"
            staff.open("due-collect", wait_ms=6_000)
            assert staff.is_denied(), f"/due-collect still opens: {staff.main_text()[:80]!r}"
        finally:
            assert _role_put(roles, role_id, STAFF_ROLE, True, original) == 200
        staff.open("dashboard")
        assert "Due Collect" in staff.menu(), "the permission was not restored"

    @allure.story("TC-ROLE-66: making the role inactive stops its users from using the app")
    def test_inactive_role_blocks_the_user(self, roles, staff):
        role_id = roles.role_id(STAFF_ROLE)
        original = roles.api_role(role_id)["screens"]
        try:
            assert _role_put(roles, role_id, STAFF_ROLE, False, original) == 200
            status, text = staff.api("GET", f"customers/{settings.pharmacy_id}?page=0&size=1")
            staff.open("sale-record", wait_ms=6_000)
            blocked = status in (401, 403) or staff.is_denied() or "/login" in staff.page.url
            assert blocked, f"an inactive role still works: API {status}, page {staff.main_text()[:60]!r}"
        finally:
            assert _role_put(roles, role_id, STAFF_ROLE, True, original) == 200

    @allure.story("TC-ROLE-67: a role that has a user cannot be deleted from the list: its row offers view and edit but no delete")
    def test_role_with_users_has_no_delete(self, roles, staff):
        row = next(r for r in roles.rows() if r["name"] == STAFF_ROLE)
        assert row["users"] >= 1, row
        assert row["icons"] == 2, f"a role with {row['users']} user(s) shows {row['icons']} row controls (view, edit and delete would be 3)"


@allure.epic("User Management")
@allure.feature("Staff user in the lists")
class TestStaffInTheLists:

    @allure.story("TC-USER-36: the staff user is listed with name, phone, role, Max Sale Discount, Active and a Last Active time, and the role counts its users")
    def test_staff_is_listed(self, users, roles, staff, staff_name):
        users.open()
        assert users.summary["total"] >= 1 and users.summary["active"] >= 1, users.summary
        cells = users.row_text(staff_name)
        assert cells, f"{staff_name!r} is not listed: {users.rows()}"
        stored = next(u for u in users.listing["content"] if u["name"] == staff_name)
        assert STAFF_ROLE in cells and "Active" in cells, cells
        assert f"{stored['maxSaleDiscount']:g}%" in cells, f"the Max Sale Discount column does not show the stored {stored['maxSaleDiscount']}%: {cells}"
        assert stored["phone"].lstrip("+").endswith(staff.profile["info"]["phone"].lstrip("+")[-10:]), "the list shows another phone than the profile"
        assert "Never" not in cells, f"Last Active still says Never after a sign-in: {cells}"
        roles.open()
        assert next(r for r in roles.rows() if r["name"] == STAFF_ROLE)["users"] >= 1

    @allure.story("TC-USER-38: the general discount at checkout above the user's Max Sale Discount (5 %) is not accepted")
    @allure.issue("BUG-USER-006")
    def test_max_sale_discount_at_checkout(self, staff):
        from pages.sale.sale_checkout_page import SaleCheckoutPage
        sale = SalePage(staff.page).open()
        try:
            sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
            sale.go_to_checkout()
            checkout = SaleCheckoutPage(staff.page)
            checkout.set_overall_discount(10)
            summary = checkout.summary()
            messages = sale.toast_messages() + sale.form_errors()
            accepted_in_full = abs(summary["Final Price"] - 90.0) < 0.5            # 2 x Tk 50 less 10 %
            assert not accepted_in_full or messages, f"a 10 % general discount was accepted in full ({summary}) for a user limited to 5 %"
        finally:
            try:
                staff.page.goto("/sale")
                SalePage(staff.page).clear_cart()
            except Exception:
                pass

    @allure.story("TC-USER-37: a line discount above the user's Max Sale Discount (5 %) is not accepted at the POS")
    @allure.issue("BUG-USER-006")
    def test_max_sale_discount_is_enforced(self, staff):
        sale = SalePage(staff.page).open()
        try:
            sale.add_line(term(PRODUCT), 2, price=50, discount_pct=10, named=PRODUCT)
            messages = sale.toast_messages() + sale.form_errors()
            accepted_in_full = sale.cart_count() == 1 and abs(sale.cart_total() - 90.0) < 0.01
            assert not accepted_in_full or messages, \
                f"a 10 % line discount was accepted in full (cart Tk {sale.cart_total():g}) for a user limited to 5 %"
        finally:
            try:
                sale.clear_cart()
            except Exception:
                pass
