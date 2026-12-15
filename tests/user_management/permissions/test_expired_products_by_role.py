"""Expired Products for staff roles (TC-EXP-090 no access, TC-EXP-091 view only, TC-EXP-092 view + Inventory Return,
TC-EXP-109 editing a return, TC-EXP-110 cancelling one).

The grid has one action for the screen: 'Expired Products' VIEW. Returning needs 'Inventory Return' VIEW and CREATE. Same pattern as
test_customization_by_role.py: a role is made, given to the staff user, checked in the staff user's own session, and the old role is put back.
The return probe names a batch that does not exist (404 = allowed, 403 = refused), so nothing is returned.
"""
from __future__ import annotations

import allure
import pytest

from config import settings
from pages.expired.expired_products_page import ExpiredProductsPage
from pages.inventory.inventory_return_page import InventoryReturnRecordPage
from tests.user_management.permissions.test_sale_screens_by_role import _alive, _apply, staff  # noqa: F401

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security]
PID = settings.pharmacy_id
READ = (f"pharmacy-products/expired/{PID}?expired=true&page=0&size=5", f"pharmacy-products/expired/total-count/{PID}")
RETURN = {"supplierId": 1, "note": "", "invoiceNumber": "", "demurrageType": "PERCENTAGE", "demurrageValue": 0,
          "items": [{"stockBatchId": 999999999, "batchNo": "QA-NO-SUCH", "quantity": 1, "returnQtyUnit": "PC"}]}


def _look(staff) -> dict:
    staff.open("expired-products", wait_ms=7_000)
    _alive(staff)
    seen = {"menu": "Expired Products" in " ".join(staff.menu()), "denied": staff.is_denied(),
            "ticks": staff.page.locator("main .ant-checkbox-input").count(), "read": [staff.api("GET", p)[0] for p in READ],
            "return": staff.api("POST", f"inventories/return/{PID}", RETURN)[0]}
    allure.attach(str(seen), "what the staff user gets", allure.attachment_type.TEXT)
    assert 401 not in (*seen["read"], seen["return"]), f"the staff token was not accepted: {seen}"
    return seen


@allure.epic("Expired Products")
@allure.feature("Roles")
class TestExpiredProductsByRole:

    @allure.story("TC-EXP-090: without the permission there is no menu item, the URL is refused and both APIs answer 403")
    def test_no_access(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"]}, "exp-none")
        seen = _look(staff)
        assert (seen["menu"], seen["denied"], seen["read"], seen["return"]) == (False, True, [403, 403], 403), seen

    @allure.story("TC-EXP-091: VIEW only: the list opens without tick boxes and return icons, and the return API answers 403")
    def test_view_only(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"], "Expired Products": ["VIEW"]}, "exp-view")
        seen = _look(staff)
        assert seen == {"menu": True, "denied": False, "ticks": 0, "read": [200, 200], "return": 403}, seen
        assert "Action" not in ExpiredProductsPage(staff.page).headers()

    @allure.story("TC-EXP-092: VIEW plus Inventory Return VIEW and CREATE: rows can be ticked and sent to the return cart")
    def test_view_and_return(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"], "Expired Products": ["VIEW"], "Inventory Return": ["VIEW", "CREATE"]}, "exp-return")
        seen = _look(staff)
        assert not seen["denied"] and seen["ticks"] and seen["return"] not in (401, 403), seen
        xp = ExpiredProductsPage(staff.page)
        batch = xp.data()[0].batch
        xp.return_row(batch)
        assert staff.page.locator("main tbody").get_by_text(batch, exact=True).count() == 1

    @allure.story("TC-EXP-109: adding demurrage later needs Inventory Return Record EDIT: without it Edit Return is off and the API answers 403")
    @pytest.mark.parametrize("may", [False, True], ids=["without EDIT", "with EDIT"])
    def test_edit_return(self, assign, staff, may):
        _apply(assign, staff, {"Dashboard": ["VIEW"], "Inventory Return": ["VIEW", "CREATE"], "Inventory Return Record": ["VIEW"] + ["EDIT"] * may}, "exp-edit")
        staff.open("inventory-return-record", wait_ms=7_000)
        _alive(staff)
        rec = InventoryReturnRecordPage(staff.page)
        rec.choose_status("Returned")                                     # cancelled returns can never be edited
        allure.attach(staff.page.screenshot(), "Return Record as the staff user", allure.attachment_type.PNG)
        rec.rows.filter(has_text="Returned").first.wait_for(timeout=30_000)
        items = rec.menu_items(rec.rows.filter(has_text="Returned").first)
        edit = staff.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", has_text="Edit Return")
        offered = edit.count() > 0 and edit.first.get_attribute("aria-disabled") != "true"
        body = {**RETURN, "demurrageValue": 10, "items": [{"batchNo": "QA-NO-SUCH", "quantity": 1, "returnQtyUnit": "PC"}]}
        st = staff.api("PUT", f"inventories/return/update/999999999/{PID}", body)[0]      # no such return: 404 = allowed, 403 = refused
        staff.open("inventory-return/edit/999999999", wait_ms=5_000)
        page_open = not staff.is_denied()
        allure.attach(f"{items} offered={offered} api={st} edit page open={page_open}", "what the staff user gets", allure.attachment_type.TEXT)
        assert st != 401 and offered == may and (st != 403) == may and page_open == may, (items, offered, st, page_open)

    @allure.story("TC-EXP-110: a role without the right to cancel is not offered Cancel Return")
    @allure.issue("BUG-INV-057")
    def test_cancel_not_offered(self, assign, staff):
        _apply(assign, staff, {"Dashboard": ["VIEW"], "Inventory Return Record": ["VIEW"]}, "exp-cancel")
        staff.open("inventory-return-record", wait_ms=7_000)
        _alive(staff)
        rec = InventoryReturnRecordPage(staff.page)
        rec.choose_status("Returned")
        items = rec.menu_items(rec.rows.filter(has_text="Returned").first)
        st = staff.api("PUT", f"inventories/return/cancel/999999999/{PID}", {})[0]
        assert st == 403 and "Cancel Return" not in items, (items, st)
