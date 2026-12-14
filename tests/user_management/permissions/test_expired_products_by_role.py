"""Expired Products for staff roles (TC-EXP-090 no access, TC-EXP-091 view only, TC-EXP-092 view + Inventory Return).

The grid has one action for the screen: 'Expired Products' VIEW. Returning needs 'Inventory Return' VIEW and CREATE. Same pattern as
test_customization_by_role.py: a role is made, given to the staff user, checked in the staff user's own session, and the old role is put back.
The return probe names a batch that does not exist (404 = allowed, 403 = refused), so nothing is returned.
"""
from __future__ import annotations

import allure
import pytest

from config import settings
from pages.expired.expired_products_page import ExpiredProductsPage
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
