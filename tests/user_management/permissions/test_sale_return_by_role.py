"""Sale Return screens and APIs by role (TC-SALE-RN-090..094; the new build has Sale Return VIEW + CREATE). Probes use an id that does not exist, so nothing changes."""
from __future__ import annotations

import allure
import pytest

from config import settings
from tests.user_management.permissions.test_sale_screens_by_role import NO_SUCH_SALE, _alive, _apply, staff  # noqa: F401

pytestmark = [pytest.mark.user_management, pytest.mark.sale, pytest.mark.regression, pytest.mark.security]
PID = settings.pharmacy_id
# Complete bodies (the server validates the body before the permission) that point at a sale / product that do not exist:
# an allowed role gets 404, a refused one 403, and nothing can be created.
RETURN_BODY = {"items": [{"saleItemId": NO_SUCH_SALE, "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
               "cardCommissionPercent": 0, "payments": [], "refunds": [], "note": "QA permission probe"}
NOINV_BODY = {"items": [{"pharmacyProduct": {"id": NO_SUCH_SALE}, "qty": 1, "qtyUnitType": "PIECE", "retailPrice": 1, "retailPricePerBox": 10,
                         "wholesalePrice": 1, "wholesalePricePerBox": 10, "newBatch": {"batchNo": None, "expiryDate": None}}],
              "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0, "cardCommissionPercent": 0, "payments": [], "refunds": [],
              "note": "QA permission probe", "saleMode": "RETAIL", "customer": None, "walkInCustomerDetail": ""}
RETURN = ("POST", f"sales/return/{NO_SUCH_SALE}/{PID}", RETURN_BODY)
NOINV = ("POST", f"sales/return/no-invoice/{PID}", NOINV_BODY)
CANCEL = ("PUT", f"sales/return/cancel/{NO_SUCH_SALE}/{PID}", {})
CASES = {  # role -> permissions, refused APIs, allowed APIs, {page: denied}
    "none": ({"Dashboard": ["VIEW"]}, (RETURN, NOINV, CANCEL), (), {"sale-return": True, "sale-return-record": True}),
    "create": ({"Sale Return": ["VIEW", "CREATE"]}, (CANCEL,), (RETURN, NOINV), {"sale-return": False, "sale-return-record": True}),
    "view-only": ({"Sale Return": ["VIEW"]}, (RETURN, NOINV, CANCEL), (), {"sale-return": False, "sale-return-record": True}),
    "view": ({"Sale Return Record": ["VIEW"]}, (RETURN, NOINV, CANCEL), (), {"sale-return": True, "sale-return-record": False}),
    "cancel": ({"Sale Return Record": ["VIEW", "DELETE"]}, (RETURN, NOINV), (CANCEL,), {"sale-return": True, "sale-return-record": False}),
}


@allure.epic("Sale")
@allure.feature("Sale Return - permissions")
class TestSaleReturnByRole:

    @allure.story("TC-SALE-RN-090..094: Sale Return VIEW / CREATE, Sale Return Record VIEW / DELETE decide the pages and APIs")
    @pytest.mark.parametrize("label", list(CASES))
    def test_role(self, page, assign, staff, label):
        perms, refused, allowed, pages = CASES[label]
        _apply(assign, staff, perms, f"rn-{label}")
        bad = []
        for route, denied in pages.items():
            staff.open(route, wait_ms=6_000)
            _alive(staff)
            if staff.is_denied() is not denied:
                bad.append(f"/{route}: denied {staff.is_denied()}, expected {denied}")
        staff.open("dashboard", wait_ms=3_000)
        for calls, want403 in ((refused, True), (allowed, False)):
            for m, p, body in calls:
                st = staff.api(m, p, body)[0]
                assert st != 401, "the staff token was not accepted: not a permission result"
                assert st not in (200, 201), f"{m} {p} created something ({st}): the probe must point at nothing"
                if (st == 403) is not want403:
                    bad.append(f"{m} {p}: {st}, expected {'403' if want403 else 'not 403'}")
        assert not bad, "; ".join(bad)

    @allure.story("TC-SALE-RN-095: a staff user with Sale Return VIEW + CREATE completes a real return; the record names the staff user as Updated By")
    def test_staff_completes_return(self, page, roles, assign, staff, staff_name):
        from tests.sale.returns.rt import RT
        page.goto("/sale-return-record", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(4_000)
        rt = RT(page)
        s = rt.sell()
        roles.open()                                               # RT left the Roles page that `assign` works on
        _apply(assign, staff, {"Sale Return": ["VIEW", "CREATE"]}, "rn-does")
        _alive(staff)
        page.goto("/sale-return-record", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(4_000)
        b = rt.snap()
        res = staff.api("POST", f"sales/return/{s['id']}/{PID}", {
            "items": [{"saleItemId": s["items"][0]["id"], "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
            "cardCommissionPercent": 0, "payments": [], "refunds": rt.pays(("CASH", 50)), "note": "QA staff return"})
        assert res[0] < 300, f"the staff user's return was refused: {str(res)[:300]}"
        a = rt.snap()
        x = next(r for r in rt.api.get(f"sales/{PID}?page=0&size=10&saleType=RETURN")["content"] if r["returnedFromId"] == s["id"])
        rt.cancel(x["id"])
        assert (a["acct CASH"] - b["acct CASH"], a["stock TEST PRODUCT"] - b["stock TEST PRODUCT"]) == (-50, 1)
        assert x["createdBy"]["name"] == staff_name, f"made by {x['createdBy']['name']!r}, expected {staff_name!r}"

    @allure.story("TC-SALE-RN-358: the Owner and a staff user, each with an own login, return the whole sale (2 pcs, Tk 100) at the same moment: one "
                  "return, Tk 100 refunded, stock +2 (3 rounds)")
    def test_two_real_users(self, page, roles, assign, staff):
        from pages.sale.sale_edit_page import API
        from tests.sale.returns.rt import RT, attach
        page.goto("/sale-return-record", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(4_000)
        rt = RT(page)
        sales = [rt.sell() for _ in range(3)]
        roles.open()                                               # RT left the Roles page that `assign` works on
        _apply(assign, staff, {"Sale Return": ["VIEW", "CREATE"]}, "rn-both")
        _alive(staff)
        page.goto("/sale-return-record", wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(4_000)
        start = """([u, h, b, at]) => { window.__r = new Promise(ok => setTimeout(async () => { const r = await fetch(u, {method: 'POST', headers: h,
                   credentials: 'include', body: JSON.stringify(b)}); ok([r.status, (await r.text()).slice(0, 400)]); }, at - Date.now())); }"""
        bad = []
        for n, s in enumerate(sales, 1):
            b = rt.snap()
            body = {"items": [{"saleItemId": s["items"][0]["id"], "quantity": 2}], "exchangeItems": [], "discountType": "PERCENTAGE",
                    "discountValue": 0, "cardCommissionPercent": 0, "payments": [], "refunds": rt.pays(("CASH", 100)), "note": "QA two users"}
            url, at = f"{API}sales/return/{s['id']}/{PID}", page.evaluate("Date.now() + 2500")       # both browsers fire at this moment
            page.evaluate(start, [url, {**rt.api.auth, "Content-Type": "application/json"}, body, at])
            staff.page.evaluate(start, [url, {"authorization": staff.auth, "Content-Type": "application/json"}, body, at])
            res = [page.evaluate("window.__r"), staff.page.evaluate("window.__r")]
            a = rt.snap()
            attach(f"round {n}", {"owner": res[0], "staff": res[1]})
            assert 401 not in (res[0][0], res[1][0]), f"set-up: a login was not accepted: {res}"
            got = (sum(r[0] < 300 for r in res), a["acct CASH"] - b["acct CASH"], a["stock TEST PRODUCT"] - b["stock TEST PRODUCT"])
            if got != (1, -100, 2):
                bad.append(f"round {n}: (accepted, CASH, stock) {got}, answers {[r[0] for r in res]}")
        assert not bad, "; ".join(bad)
