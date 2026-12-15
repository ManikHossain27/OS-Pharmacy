"""Customization lists for staff roles (TC-CZ-ALL-29 view only, TC-CZ-ALL-30 no access).

Same pattern as ``test_sale_screens_by_role.py``: a role with exactly the listed permissions is assigned to the staff user (QA_STAFF_LABEL),
the staff user signs in fresh and its own session is checked, then the ``assign`` fixture restores the staff role. Permission names are the
role grid's Customizations rows (probed 2026-12-06). The create probes send a 'QA CZ ...' name: a 403 is the expected answer; an accepted one
leaves only a harmless QA record in pharmacy 602 (reported as the bug).
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from config import settings
from tests.user_management.permissions.test_sale_screens_by_role import _alive, _apply, staff  # noqa: F401

pytestmark = [pytest.mark.user_management, pytest.mark.customization, pytest.mark.regression, pytest.mark.security]

PID = settings.pharmacy_id
# grid name, route, list API, create API, create body
LISTS = [
    ("Company List", "companies", f"companies/for-pharmacy/{PID}", f"companies/for-pharmacy/create/{PID}", "companyName"),
    ("Generic List", "generics", f"generics/for-pharmacy/{PID}", f"generics/for-pharmacy/create/{PID}", "genericName"),
    ("Product Types List", "product-types", f"product-types/for-pharmacy/{PID}", f"product-types/for-pharmacy/create/{PID}", "name"),
    ("Payment Method List", "payment-methods", f"payment-methods/for-pharmacy/{PID}", f"payment-methods/for-pharmacy/create/{PID}",
     "paymentMethodName"),
    ("Income Category List", "income-categories", f"income-expense-categories/INCOME/{PID}",
     f"income-expense-categories/INCOME/create/{PID}", "title"),
    ("Expense Category List", "expense-categories", f"income-expense-categories/EXPENSE/{PID}",
     f"income-expense-categories/EXPENSE/create/{PID}", "title"),
]


@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestCustomizationByRole:

    @allure.story("TC-CZ-ALL-29: VIEW only on every Customization list: lists open, no Add / Edit controls, create API answers 403")
    def test_view_only(self, assign, staff):
        _apply(assign, staff, {name: ["VIEW"] for name, *_ in LISTS}, "cz-view")
        tag = time.strftime("%m%d%H%M%S")
        problems, seen = [], {}
        for name, route, list_api, create_api, field in LISTS:
            staff.open(route, wait_ms=6_000)
            _alive(staff)
            text = staff.main_text()
            add = staff.page.locator("main").get_by_role("button", name=re.compile(r"^\s*Add New", re.I)).count()
            lst = staff.api("GET", list_api + "?page=0&size=5")[0]
            body = {field: f"QA CZ Role {tag} {route}"}
            if field == "paymentMethodName":          # payment methods cannot be deleted: a blank name is never saved, 403 still shows
                body = {field: ""}
            made = staff.api("POST", create_api, body)
            seen[name] = {"denied page": staff.is_denied(), "add buttons": add, "list api": lst, "create": [made[0], str(made[1])[:150]]}
            assert 401 not in (lst, made[0]), f"the staff token was not accepted (401): {seen[name]}"
            if staff.is_denied() or lst != 200:
                problems.append(f"{name}: VIEW does not open the list (page denied {staff.is_denied()}, list API {lst})")
            if add:
                problems.append(f"{name}: 'Add New' is shown with VIEW only")
            if field == "paymentMethodName" and made[0] == 400:
                seen[name]["create"].append("inconclusive: validation answered before the permission")
            elif made[0] != 403:
                problems.append(f"{name}: create answered {made[0]} (expected 403) {str(made[1])[:120]}")
        allure.attach(str(seen), "per list", allure.attachment_type.TEXT)
        assert not problems, "VIEW-only role:\n  - " + "\n  - ".join(problems)

    @allure.story("TC-CZ-ALL-30: no Customization permission: menu hidden, direct URLs denied, list API 403")
    def test_no_access(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"]}, "cz-none")
        staff.open("dashboard", wait_ms=4_000)
        menu = " ".join(staff.menu())
        problems, seen = [], {"menu": menu[:400]}
        for name, route, list_api, *_ in LISTS:
            staff.open(route, wait_ms=6_000)
            _alive(staff)
            lst = staff.api("GET", list_api + "?page=0&size=5")[0]
            seen[name] = {"denied page": staff.is_denied(), "list api": lst}
            if not staff.is_denied():
                problems.append(f"{name}: /{route} renders without the permission")
            if lst != 403:
                problems.append(f"{name}: list API answered {lst} (expected 403)")
        if "Customizations" in menu:
            problems.append("the Customizations menu is shown without any Customization permission")
        allure.attach(str(seen), "per list", allure.attachment_type.TEXT)
        assert not problems, "no-access role:\n  - " + "\n  - ".join(problems)
