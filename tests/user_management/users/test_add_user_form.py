"""Add New User drawer (TC-USER-06..12): fields, validation, the options of the selects and Cancel.

No password is typed and no user is created: these tests only open the drawer, type harmless text into name / phone / discount, read
validation messages and cancel. Creating a user, duplicate phone, password rules and editing a user are Blocked in
docs/USER_ROLE_MANAGEMENT.md (the automation does not create accounts or enter passwords).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import allure
import pytest

pytestmark = [pytest.mark.user_management, pytest.mark.regression]


@allure.epic("User Management")
@allure.feature("Add user form")
class TestAddUserForm:

    @allure.story("TC-USER-06: the form has Full Name, Phone Number (+880), User Type, User Role, Maximum Sale Discount, Password, Confirm password and an Active status")
    def test_fields_and_defaults(self, users):
        users.open().open_add()
        text = users.drawer.inner_text()
        for label in ("Add New User", "Full Name", "Phone Number", "+880", "User Type", "User Role", "Maximum Sale Discount Amount",
                      "Password", "Confirm password", "Status", "Active", "Cancel", "Confirm New User"):
            assert label in text, f"{label!r} missing"
        for field in ("name", "phone", "userType", "roleId", "maxSaleDiscount", "password", "confirmPassword"):
            assert users.page.locator(f"#{field}").count() == 1, f"#{field} missing"
        assert users.page.locator("#password").get_attribute("type") == "password"
        assert users.page.locator("#confirmPassword").get_attribute("type") == "password"
        assert users.drawer.locator("#active").get_attribute("aria-checked") == "true"
        users.cancel()

    @allure.story("TC-USER-07: confirming an empty form shows five required messages and sends nothing")
    def test_required_fields(self, users):
        users.open().open_add()
        sent = users.submit_blank_form()
        errors = " | ".join(users.errors())
        for needle in ("Full name is required", "Phone number is required", "User role is required", "Password is required", "confirm the password"):
            assert needle.lower() in errors.lower(), f"{needle!r} not in {errors!r}"
        assert not sent, f"requests sent: {sent}"
        users.cancel()

    @allure.story("TC-USER-08: a phone number that is not 10 digits starting 1 is refused with an example")
    def test_phone_validation(self, users):
        users.open().open_add()
        problems = []
        for value in ("1", "123", "12345678"):
            users.page.locator("#phone").fill(value)
            users.page.locator("#name").click()
            users.drawer.get_by_role("button", name="Confirm New User").click()
            users.page.wait_for_timeout(900)
            if not any("valid phone" in e.lower() for e in users.errors()):
                problems.append(f"{value!r}: errors {users.errors()}")
        users.page.locator("#phone").fill("abcdefghij")                       # letters are not accepted by the box: nothing is typed
        assert users.page.locator("#phone").input_value() == "", "letters were accepted in the phone box"
        assert not problems, "; ".join(problems)
        users.cancel()

    @allure.story("TC-USER-09: User Type offers Pharmacist and Doctor; User Role offers the pharmacy's active roles but never Owner")
    def test_select_options(self, users):
        users.open().open_add()
        types = users.select_options("userType")
        roles = users.select_options("roleId")
        users.cancel()
        assert types == ["Pharmacist", "Doctor"], types
        assert roles and "Owner" not in roles, roles
        for expected in ("Cashier", "Manager", "Pharmacist"):
            assert expected in roles, f"{expected} missing from {roles}"

    @allure.story("TC-USER-10: choosing a role fills the box and changing the user type afterwards clears the role")
    def test_type_change_clears_role(self, users):
        users.open().open_add()
        users.choose("userType", "Pharmacist").choose("roleId", "Cashier")
        assert users.page.locator("#roleId").input_value() == "Cashier" or "Cashier" in users.drawer.inner_text()
        users.choose("userType", "Doctor")
        assert users.page.locator("#roleId").input_value() == "", "the role of the previous user type was kept"
        users.cancel()

    @allure.story("TC-USER-11: Maximum Sale Discount is kept between 0 and 100 percent")
    def test_discount_limits(self, users):
        users.open().open_add()
        box = users.page.locator("#maxSaleDiscount")
        problems = []
        for typed, ok in (("150", lambda v: v == "100"), ("-5", lambda v: v in ("", "0", "5")), ("abc", lambda v: v in ("", "0")),
                          ("100", lambda v: v == "100"), ("0", lambda v: v == "0")):
            box.fill(typed)
            users.page.locator("#name").click()
            value = box.input_value()
            if not ok(value):
                problems.append(f"typed {typed!r}, box shows {value!r}")
        assert not problems, "; ".join(problems)
        users.cancel()

    @allure.story("TC-USER-12: Cancel closes the drawer, sends nothing and the next Add New User opens empty")
    @allure.issue("BUG-USER-002")
    def test_cancel_sends_nothing(self, users):
        sent: list[str] = []
        users.open()
        users.page.on("request", lambda r: sent.append(r.method) if r.method in ("POST", "PUT") and "/secured/" in r.url else None)
        users.open_add()
        users.page.locator("#name").fill("QA Typed Name")
        users.cancel()
        users.open_add()
        assert users.page.locator("#name").input_value() == "", "the drawer kept the earlier text"
        users.cancel()
        assert not sent, f"requests sent: {sent}"
