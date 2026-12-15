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

    @allure.story("TC-SALE-SR-48: Cashier Mode ON - a staff user with Sale Record EDIT but no Cashier permission opens Edit Sale but cannot "
                  "change the Customer Paid amount and cannot open the Cashier screen (answer 16)")
    @allure.issue("BUG-SALE-085")
    def test_editor_without_cashier_cannot_change_paid(self, page, roles, assign, staff):
        from pages.sale.cashier_page import CashierPage
        from pages.sale.sale_checkout_page import SaleCheckoutPage
        from pages.sale.sale_edit_page import SaleEditPage
        from pages.sale.sale_page import SalePage
        from pages.sale.sale_record_page import SaleRecordPage
        from pages.settings.sale_config_page import TOGGLES, SaleConfigPage
        from tests.sale.conftest import PRODUCT

        config = SaleConfigPage(page).open()
        original = config.state()
        try:
            SaleConfigPage(page).open().apply({**{t: False for t in TOGGLES}, "retail": True, "separateCashier": True})
            sale = SalePage(page).open()                                   # the owner sells and approves a sale
            sale.clear_cart()
            sale.add_line(PRODUCT.lower(), 2, price=50, named=PRODUCT)
            sale.go_to_checkout()
            SaleCheckoutPage(page).set_paid(100)
            SaleCheckoutPage(page).complete_once()
            CashierPage(page).open().complete()
            roles.open()                                                   # assign() works on the owner's Roles & Permissions page
            _apply(assign, staff, {"Sale": ["CREATE"], "Sale Record": ["VIEW", "EDIT"]}, "editor")
            problems = []
            shown = _denied_pages(staff, ["cashier"])
            if shown:
                problems.append(f"the Cashier screen opens for a user without the Cashier permission: {shown}")
            edit = SaleEditPage(staff.page)
            edit.open_from_record(SaleRecordPage(staff.page).open())
            edit.to_checkout()
            if edit.paid_box_editable():
                problems.append("the Customer Paid box is editable in Edit Sale Checkout")
            assert not problems, "; ".join(problems)
        finally:
            now = SaleConfigPage(page).open()
            now.set_state(original)
            now.save()

    @allure.story("TC-SALE-SR-97: Sale Edit History follows Sale Record VIEW: without it GET sales/history is refused (403); with it the "
                  "request is let through (unknown sale: 404, not 403)")
    @pytest.mark.parametrize("label, perms, refused", [("no-record", {"Sale": ["CREATE"]}, True),
                                                       ("record-view", {"Sale Record": ["VIEW"]}, False)], ids=["no-record", "record-view"])
    def test_history_api_needs_record_view(self, page, assign, staff, label, perms, refused):
        from pages.sale.sale_edit_page import SaleApi
        real = SaleApi(page).get(f"sales/{PID}?page=0&size=1")["content"][0]          # a real sale of this pharmacy: GET only, nothing changes
        _apply(assign, staff, perms, label)
        _alive(staff)
        missing, _ = staff.api("GET", f"sales/history/{NO_SUCH_SALE}/{PID}")
        status, body = staff.api("GET", f"sales/history/{real['id']}/{PID}")
        assert 401 not in (missing, status), "the staff token was not accepted (401): the permission cannot be judged"
        if refused:
            assert status == 403 and missing == 403, \
                f"a user without Sale Record reads Sale Edit History: real sale {real['saleNumber']} -> {status} {body[:120]!r}; unknown sale -> {missing}"
        else:
            assert status == 200, f"a user with Sale Record VIEW gets {status} for the history of {real['saleNumber']}: {body[:120]!r}"

    @allure.story("TC-SALE-RT-45: the return API follows Sale Return CREATE: without it POST sales/return is refused (403); with it the "
                  "request is let through to validation (an empty return: 400, not 403). Nothing is returned either way")
    @pytest.mark.parametrize("label, perms, refused", [("no-return", {"Sale": ["CREATE"], "Sale Record": ["VIEW"]}, True),
                                                       ("return-create", {"Sale Return": ["CREATE"], "Sale Record": ["VIEW"]}, False)],
                             ids=["no-return", "return-create"])
    def test_return_api_needs_sale_return(self, page, assign, staff, label, perms, refused):
        from pages.sale.sale_edit_page import SaleApi
        api = SaleApi(page)
        real = next(r for r in api.get(f"sales/{PID}?page=0&size=10")["content"] if r.get("saleType") != "RETURN")
        before = [(i.get("id"), i.get("returnedQty")) for i in api.sale(real["id"]).get("items", [])]
        _apply(assign, staff, perms, label)
        _alive(staff)
        empty = {"items": [], "note": "", "refundMode": "CASH", "paymentMethod": None}
        status, body = staff.api("POST", f"sales/return/{real['id']}/{PID}", empty)
        after = [(i.get("id"), i.get("returnedQty")) for i in api.sale(real["id"]).get("items", [])]
        assert after == before, f"the probe changed the sale {real['saleNumber']}: {before} -> {after}"
        assert status != 401, "the staff token was not accepted (401): the permission cannot be judged"
        if refused:
            assert status == 403, f"a user without Sale Return reaches the return API: {real['saleNumber']} -> {status} {body[:150]!r}"
        else:
            assert status != 403 and status < 500, f"a user with Sale Return CREATE gets {status} from the return API: {body[:150]!r}"

    @allure.story("TC-SALE-DC-25: the customer payment API follows Customer Payment CREATE: without it POST customer-payments/create is "
                  "refused (403); with it the request reaches validation (amount 0: 400, not 403). No payment is recorded either way")
    @pytest.mark.parametrize("label, perms, refused", [("view-only", {"Customer List": ["VIEW"], "Customer Payment": ["VIEW"]}, True),
                                                       ("pay-create", {"Customer List": ["VIEW"], "Customer Payment": ["CREATE"]}, False)],
                             ids=["view-only", "pay-create"])
    def test_payment_api_needs_customer_payment(self, page, assign, staff, label, perms, refused):
        from pages.sale.sale_edit_page import SaleApi
        api = SaleApi(page)
        cust = next(c for c in api.get(f"customers/{PID}?page=0&size=20")["content"] if c.get("active"))
        bal0 = api.get(f"customers/id/{cust['id']}/{PID}")["balance"]
        _apply(assign, staff, perms, label)
        _alive(staff)
        cash = next(m for m in api.get(f"payment-methods/for-pharmacy/{PID}?size=20&page=0")["content"] if m["paymentMethodName"] == "CASH")
        body = {"customerId": cust["id"], "paymentType": "PAYMENT", "amount": 0, "paymentMethod": {"id": cash["id"]}, "note": ""}
        status, text = staff.api("POST", f"customer-payments/create/{cust['id']}/{PID}", body)
        bal1 = api.get(f"customers/id/{cust['id']}/{PID}")["balance"]
        assert bal1 == bal0, f"the probe changed {cust['customerName']}'s balance {bal0} -> {bal1}"
        assert status != 401, "the staff token was not accepted (401): the permission cannot be judged"
        if refused:
            assert status == 403, f"a user with Customer Payment VIEW only reaches the payment API: {status} {text[:150]!r}"
        else:
            assert status != 403 and status < 500, f"a user with Customer Payment CREATE gets {status}: {text[:150]!r}"

    @allure.story("TC-SALE-DC-25b: a staff user with Customer Payment VIEW only cannot record a real payment (Tk 1) through the API: 403 and "
                  "no payment; if one is recorded it is cancelled again")
    def test_view_only_cannot_record_payment(self, page, assign, staff):
        from pages.sale.due_collect_page import DueCollectPage
        from pages.sale.sale_edit_page import SaleApi
        api = SaleApi(page)
        cust = next(c for c in api.get(f"customers/{PID}?page=0&size=50")["content"]
                    if c.get("active") and str(c.get("customerName", "")).startswith("QA ") and float(c.get("balance") or 0) > 5)
        bal0 = float(api.get(f"customers/id/{cust['id']}/{PID}")["balance"])
        _apply(assign, staff, {"Customer List": ["VIEW"], "Customer Payment": ["VIEW"]}, "pay-view-real")
        _alive(staff)
        cash = next(m for m in api.get(f"payment-methods/for-pharmacy/{PID}?size=20&page=0")["content"] if m["paymentMethodName"] == "CASH")
        body = {"customerId": cust["id"], "paymentType": "PAYMENT", "amount": 1, "paymentMethod": {"id": cash["id"]}, "note": "QA view-only probe"}
        status, text = staff.api("POST", f"customer-payments/create/{cust['id']}/{PID}", body)
        bal1 = float(api.get(f"customers/id/{cust['id']}/{PID}")["balance"])
        cancelled = None
        if bal1 != bal0:                                                 # recorded: undo it so the customer is back where it was
            rec = next(p for p in api.get(f"customer-payments/{PID}?paymentType=PAYMENT&page=0&size=10")["content"] if p["customerId"] == cust["id"])
            cancelled = DueCollectPage(page).open().tab("Paid").cancel_payment(rec["customerPaymentNumber"])
        assert status != 401, "the staff token was not accepted (401): the permission cannot be judged"
        assert status == 403 and bal1 == bal0, \
            f"a user with Customer Payment VIEW only recorded a payment: {status} {text[:150]!r}; balance {bal0} -> {bal1}; cancelled again: {cancelled}"

    @allure.story("TC-SALE-DC-40: a customer payment made by a staff user (Customer Payment CREATE) is recorded under the staff user's "
                  "name - Payment Recorded By / createdBy - not the Owner's")
    def test_staff_payment_recorded_by(self, page, assign, staff, staff_name):
        from pages.sale.sale_edit_page import SaleApi
        api = SaleApi(page)
        cust = next(c for c in api.get(f"customers/{PID}?page=0&size=50")["content"]
                    if c.get("active") and str(c.get("customerName", "")).startswith("QA ") and float(c.get("balance") or 0) > 5)
        _apply(assign, staff, {"Customer List": ["VIEW"], "Customer Payment": ["VIEW", "CREATE"]}, "payer")
        _alive(staff)
        cash = next(m for m in api.get(f"payment-methods/for-pharmacy/{PID}?size=20&page=0")["content"] if m["paymentMethodName"] == "CASH")
        body = {"customerId": cust["id"], "paymentType": "PAYMENT", "amount": 1, "paymentMethod": {"id": cash["id"]}, "note": "QA staff payment"}
        status, text = staff.api("POST", f"customer-payments/create/{cust['id']}/{PID}", body)
        assert status is not None and status < 300, f"the staff payment failed: {status} {text[:150]!r}"
        rec = next(p for p in api.get(f"customer-payments/{PID}?paymentType=PAYMENT&page=0&size=10")["content"] if p["customerId"] == cust["id"])
        assert rec["createdBy"]["name"] == staff_name, f"the staff payment is recorded as {rec['createdBy']}, expected {staff_name!r}"

    @allure.story("TC-SALE-DC-41: cancelling a customer payment needs permission: a staff user with Customer Payment VIEW only cannot "
                  "cancel one (403) and the payment stays live")
    def test_staff_cannot_cancel_payment_without_permission(self, page, roles, assign, staff):
        from pages.sale.due_collect_page import DueCollectPage
        from pages.sale.sale_edit_history_page import raw_call
        from pages.sale.sale_edit_page import SaleApi
        api = SaleApi(page)
        cust = next(c for c in api.get(f"customers/{PID}?page=0&size=50")["content"]
                    if c.get("active") and str(c.get("customerName", "")).startswith("QA ") and float(c.get("balance") or 0) > 5)
        cash = next(m for m in api.get(f"payment-methods/for-pharmacy/{PID}?size=20&page=0")["content"] if m["paymentMethodName"] == "CASH")
        body = {"customerId": cust["id"], "paymentType": "PAYMENT", "amount": 1, "paymentMethod": {"id": cash["id"]}, "note": "QA cancel probe"}
        st, _ = raw_call(api, "POST", f"customer-payments/create/{cust['id']}/{PID}", __import__("json").dumps(body))
        assert st is not None and st < 300, "set-up: the Owner payment failed"
        recs = [p for p in api.get(f"customer-payments/{PID}?paymentType=PAYMENT&page=0&size=10")["content"] if p["customerId"] == cust["id"]]
        mine, older = recs[0], recs[1] if len(recs) > 1 else None
        # learn the cancel request on screen from a second Owner payment, then replay it as the staff user on ``mine``
        st, _ = raw_call(api, "POST", f"customer-payments/create/{cust['id']}/{PID}", __import__("json").dumps(body))
        probe = [p for p in api.get(f"customer-payments/{PID}?paymentType=PAYMENT&page=0&size=10")["content"] if p["customerId"] == cust["id"]][0]
        code, call, _ = DueCollectPage(page).open().tab("Paid").cancel_payment(probe["customerPaymentNumber"])
        assert code is not None and code < 300, f"set-up: the Owner could not cancel on screen: {code} {call}"
        method, path = call.split(" ", 1)
        staff_path = path.replace(str(probe["id"]), str(mine["id"]))
        roles.open()                                       # the Owner page was left on Due Collect
        _apply(assign, staff, {"Customer List": ["VIEW"], "Customer Payment": ["VIEW"]}, "pay-view")
        _alive(staff)
        status, text = staff.api(method, staff_path, None)
        still = next(p for p in api.get(f"customer-payments/{PID}?paymentType=PAYMENT&page=0&size=10")["content"] if p["id"] == mine["id"])
        if not still.get("cancelled"):
            DueCollectPage(page).open().tab("Paid").cancel_payment(mine["customerPaymentNumber"])      # clean up the Tk 1
        assert status == 403 and not still.get("cancelled"),             f"a user with Customer Payment VIEW only cancelled a payment ({method} {staff_path} -> {status} {text[:120]!r}); cancelled={still.get('cancelled')}"

    @allure.story("TC-SALE-SR-98: an edit made by a staff user (Sale Record VIEW + EDIT) is recorded under that user's name, not the Owner's")
    def test_staff_edit_recorded_under_staff_name(self, page, roles, assign, staff, staff_name):
        from pages.sale.sale_checkout_page import SaleCheckoutPage
        from pages.sale.sale_edit_history_page import history
        from pages.sale.sale_edit_page import SaleApi, SaleEditPage
        from pages.sale.sale_page import SalePage
        from pages.sale.sale_record_page import SaleRecordPage
        from pages.settings.sale_config_page import TOGGLES, SaleConfigPage
        from tests.sale.reconcile import make_sale

        config = SaleConfigPage(page).open()
        original = config.state()
        try:
            SaleConfigPage(page).open().apply({**{t: False for t in TOGGLES}, "retail": True})
            pk = make_sale(SalePage(page).open(), SaleCheckoutPage(page), qty=2, price=50)["id"]      # the Owner sells
            roles.open()
            _apply(assign, staff, {"Sale": ["CREATE"], "Sale Record": ["VIEW", "EDIT"]}, "editor")
            edit = SaleEditPage(staff.page)
            got = edit.open_from_record(SaleRecordPage(staff.page).open())
            assert got == pk, f"the staff user's top row is sale {got}, expected {pk}"
            edit.edit_line(0, qty=3)
            edit.to_checkout().set_paid(150)
            status, body = edit.update()
            assert status is not None and status < 300, f"the staff user's edit failed: {status} {body[:200]}"
            [entry] = history(SaleApi(page), pk)
            assert entry["changedBy"]["name"] == staff_name, f"the staff edit is recorded as {entry['changedBy']}, expected {staff_name!r}"
            assert (entry["changedBy"].get("email") or "").lower() != settings.login_phone.lower(), "the staff edit is credited to the Owner"
        finally:
            now = SaleConfigPage(page).open()
            now.set_state(original)
            now.save()
