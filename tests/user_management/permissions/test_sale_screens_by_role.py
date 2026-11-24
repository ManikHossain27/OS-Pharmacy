"""Sale screens and Sale APIs for staff users with specific roles (TC-SALE-CA-08, SR-15, SC-09, LC-07, NF-02).

Like ``test_role_assignment_matrix.py``: a role with exactly the listed permissions is created, assigned to the staff user, the staff user's own
session is checked and the staff user goes back to ``QA Limited Staff`` (the ``assign`` fixture in conftest.py). The staff account is made by the
product owner and signed in by the JSON file path of ``utils/staff_users.py``: the automation never creates an account.

The API probes use a sale id that does not exist (``NO_SUCH_SALE``): a user WITH the permission gets 404 / 400 for it, a user WITHOUT it gets 403,
so nothing real is changed or cancelled. Endpoints: GET sales/pending-cash-receipt, POST sales/cash-received, PUT sales/cancel, PUT sales/update,
GET and PUT sales-configs (found in the app's ``*.endpoints.ts``). Tests assert the CORRECT behaviour; ``allure.issue`` names a bug if one fails.
"""
from __future__ import annotations

import allure
import pytest

from config import settings

pytestmark = [pytest.mark.user_management, pytest.mark.sale, pytest.mark.regression, pytest.mark.security]

@pytest.fixture()
def staff(staff_session, staff_user):
    """The staff session object; the test signs the user in AFTER the role is assigned (see ``_apply``)."""
    if staff_user is None:
        pytest.skip("no test_data/staff_users.json: the staff user cannot be signed in again")
    staff_session.user = staff_user
    return staff_session


def _apply(assign, staff, perms: dict, label: str) -> None:
    """Assign the role, then sign the staff user in FRESH: the session saved before a role change lands on /login afterwards, so the project's
    sign-in routine (``StaffSession.sign_in`` from test_data/staff_users.json, approved by the product owner) runs once per test."""
    assign(perms, label)
    staff.sign_in(staff.user, staff.user.state_path)
    staff.open("dashboard", wait_ms=4_000)
    if staff.session_is_dead():
        pytest.fail("the staff user could not be signed in after the role change")


PID = settings.pharmacy_id
NO_SUCH_SALE = "999999999"
CASHIER_API = [("GET", f"sales/pending-cash-receipt/{PID}", None),
               ("POST", f"sales/cash-received/{NO_SUCH_SALE}/{PID}", {}),
               ("POST", f"sales/cashier-checkout/{NO_SUCH_SALE}/{PID}", {})]
RECORD_WRITE_API = [("PUT", f"sales/cancel/{NO_SUCH_SALE}/{PID}", {}),
                    ("PUT", f"sales/update/{NO_SUCH_SALE}/{PID}", {})]
CONFIG_WRITE_API = [("PUT", f"sales-configs/update/{PID}", {})]


def _alive(staff) -> None:
    """An expired staff session is a set-up failure, never a permission result (401 / login page are not 'refused')."""
    if "/login" in staff.page.url:
        pytest.fail("the staff session expired during the test (the page went to /login): this is not a permission result")


def _statuses(staff, calls) -> dict:
    staff.open("dashboard", wait_ms=2_000)
    _alive(staff)
    results = {f"{method} {path}": staff.api(method, path, body)[0] for method, path, body in calls}
    assert 401 not in results.values(), f"the staff token was not accepted (401), so the permission cannot be judged: {results}"
    return results


def _refused_pages(staff, routes) -> list[str]:
    """Routes that show the 403 page or the login page."""
    refused = []
    for route in routes:
        staff.open(route, wait_ms=5_000)
        _alive(staff)
        if staff.is_denied():
            refused.append(f"/{route}")
    return refused


def _denied_pages(staff, routes) -> list[str]:
    """Routes that DO render (should have been the 403 page)."""
    shown = []
    for route in routes:
        staff.open(route, wait_ms=5_000)
        _alive(staff)
        if not staff.is_denied():
            shown.append(f"/{route}: {staff.main_text()[:70]!r}")
    return shown


@allure.epic("Sale")
@allure.feature("Sale screens by role")
class TestSaleScreensByRole:

    @allure.story("TC-SALE-CA-08: a salesperson (Sale + Sale Record view, no Cashier) cannot open /cashier or call the cashier API")
    @allure.issue("BUG-SALE-066")
    def test_salesperson_cannot_use_the_cashier(self, assign, staff):
        _apply(assign, staff, {"Sale": ["CREATE"], "Sale Record": ["VIEW"]}, "salesperson")
        staff.open("dashboard")
        _alive(staff)
        assert "Cashier" not in staff.links(), f"the sidebar offers Cashier: {sorted(staff.links())}"
        shown = _denied_pages(staff, ["cashier"])
        assert not shown, f"/cashier opens for a role without the Cashier permission: {shown}"
        results = _statuses(staff, CASHIER_API)
        assert set(results.values()) == {403}, f"cashier API answers {results}"
        staff.open("sale", wait_ms=5_000)                                  # the same role does reach the POS
        assert not staff.is_denied(), f"/sale is refused although Sale CREATE is granted: {staff.main_text()[:80]!r}"

    @allure.story("TC-SALE-CA-08: a role with Cashier view/edit reaches /cashier and the cashier API")
    def test_cashier_role_reaches_the_cashier(self, assign, staff):
        _apply(assign, staff, {"Cashier": ["VIEW", "EDIT"]}, "cashier")
        refused = _refused_pages(staff, ["cashier"])
        assert not refused, f"/cashier is refused to a user with Cashier VIEW and EDIT: {refused}"
        status = _statuses(staff, CASHIER_API[:1])
        assert 403 not in status.values(), f"the queue API refuses a user with Cashier VIEW: {status}"

    @allure.story("TC-SALE-SR-15: a user with Sale Record VIEW only cannot cancel or edit a sale through the API")
    @allure.issue("BUG-SALE-067")
    def test_view_only_cannot_cancel_or_edit(self, assign, staff):
        _apply(assign, staff, {"Sale Record": ["VIEW"]}, "record-view")
        staff.open("dashboard")
        _alive(staff)
        refused = _refused_pages(staff, ["sale-record"])
        assert not refused, f"/sale-record is refused to a user with Sale Record VIEW: {refused}"
        status, _ = staff.api("GET", f"sales/{PID}?page=0&size=1")
        assert status == 200, f"GET sales answers {status} to a user with Sale Record VIEW"
        results = _statuses(staff, RECORD_WRITE_API)
        assert set(results.values()) == {403}, f"cancel / update answer {results} to a view-only user (expected 403)"

    @allure.story("TC-SALE-SR-15: a user with Sale Record EDIT and DELETE is let through to cancel and update (the sale does not exist: 4xx, not 403)")
    def test_edit_delete_reach_cancel_and_update(self, assign, staff):
        _apply(assign, staff, {"Sale Record": ["VIEW", "EDIT", "DELETE"]}, "record-edit")
        results = _statuses(staff, RECORD_WRITE_API)
        assert 403 not in results.values(), f"cancel / update refuse a user who holds Sale Record EDIT and DELETE: {results}"

    @allure.story("TC-SALE-SC-09 / LC-07: without Settings the Sale Config and Loyalty Config pages are the 403 page and the config API refuses writes")
    def test_no_settings_permission(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"], "Sale": ["CREATE"]}, "no-settings")
        shown = _denied_pages(staff, ["settings/sale-config", "settings/loyalty-config"])
        assert not shown, f"settings pages render for a role without Settings: {shown}"
        results = _statuses(staff, CONFIG_WRITE_API)                      # GET sales-configs is 200 without Settings (the POS reads it): not asserted
        assert set(results.values()) == {403}, f"sales-configs write answers {results}"

    @allure.story("TC-SALE-SC-09: Settings VIEW without EDIT opens the pages but the config write is refused")
    def test_settings_view_cannot_write(self, assign, staff):
        _apply(assign, staff, {"Settings": ["VIEW"]}, "settings-view")
        refused = _refused_pages(staff, ["settings/sale-config"])
        assert not refused, f"/settings/sale-config is refused although Settings VIEW is granted: {refused}"
        results = _statuses(staff, CONFIG_WRITE_API)
        assert set(results.values()) == {403}, f"the config write answers {results} to a user without Settings EDIT"

    @allure.story("TC-SALE-NF-02: role matrix - what each Sale-related role reaches, by page")
    @allure.issue("BUG-SALE-068")
    @allure.issue("BUG-SALE-066")
    @pytest.mark.parametrize("label, perms, reach, refused", [
        ("pos-only", {"Sale": ["CREATE"]}, ["sale"], ["sale-record", "cashier", "customer", "settings/sale-config"]),
        ("customers-only", {"Customer List": ["VIEW"]}, ["customer"], ["sale-record", "cashier", "settings/sale-config"]),
        ("returns-only", {"Sale Return": ["CREATE"], "Sale Return Record": ["VIEW"]}, ["sale-return-record"], ["sale-record", "cashier"]),
    ], ids=["pos-only", "customers-only", "returns-only"])
    def test_role_matrix(self, label, perms, reach, refused, assign, staff):
        _apply(assign, staff, perms, label)
        problems = []
        for route in reach:
            staff.open(route, wait_ms=5_000)
            _alive(staff)
            if staff.is_denied():
                problems.append(f"granted /{route} is refused")
        for route in refused:
            staff.open(route, wait_ms=5_000)
            _alive(staff)
            if not staff.is_denied():
                problems.append(f"not granted /{route} opens: {staff.main_text()[:60]!r}")
        assert not problems, "; ".join(problems)
