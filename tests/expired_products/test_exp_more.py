"""Expired Products: two users at once, demurrage, keyboard, a long list, the Dashboard label, the subscription plan (TC-EXP-046, 056, 074-075, 089, 093-094)."""
from __future__ import annotations

import json
import re
import time

import allure
import pytest

from config import settings
from pages.inventory.inventory_return_page import InventoryReturnRecordPage
from tests.expired_products.conftest import BETA
from tests.expired_products.ep import PID, day
from tests.expired_products.test_exp_return import _moved, _state
from tests.sale.returns.rt import API

pytestmark = [pytest.mark.regression]


def _together(ep, bodies) -> list[int]:
    """Send the returns at the same moment, as two users would; the status codes."""
    ep.suppliers()                                                        # a fresh token
    return ep.page.evaluate(
        """async ([u, h, bodies]) => Promise.all(bodies.map(b => fetch(u, {method: 'POST', headers: h, credentials: 'include', body: b}).then(r => r.status)))""",
        [f"{API}inventories/return/{PID}", {**ep.api.auth, "Content-Type": "application/json"}, [json.dumps(b) for b in bodies]])


def _body(ep, no, qty, supplier):
    return {"supplierId": supplier, "note": "QA two users", "invoiceNumber": "", "demurrageType": "PERCENTAGE", "demurrageValue": 0,
            "items": [{"stockBatchId": ep.batch(BETA, no)["id"], "batchNo": no, "quantity": qty, "returnQtyUnit": "PC"}]}


@allure.epic("Expired Products")
@allure.feature("Return to supplier")
class TestReturnMore:

    @allure.story("TC-EXP-074: two users return the same batch at the same moment: stock and supplier balance stay in step")
    @allure.issue("BUG-EXP-011")
    @pytest.mark.parametrize("qty", [12, 3], ids=["whole batch", "3 of 12 each"])
    def test_two_users(self, ep, stock, fresh, qty):
        no, sup = fresh(-14, supplier=1, boxes=2), stock.suppliers[1]["id"]
        before = _state(ep)
        codes = _together(ep, [_body(ep, no, qty, sup)] * 2)
        moved, done = _moved(before, _state(ep)), sum(c == 201 for c in codes)
        credit = round(done * qty * 200 / 12, 2)
        assert done <= 12 // qty and -moved.get("pieces", 0) == done * qty and moved.get(f"sup {sup}", 0) == pytest.approx(credit, abs=0.02), \
            f"answers {codes}: {done} returns of {qty} pieces booked, but stock and balances moved {moved}"

    @allure.story("TC-EXP-075: a return with 10% demurrage credits the reduced price; Return Record shows batch, pieces, supplier and demurrage")
    def test_demurrage_and_record(self, ep, page, xp, ret, stock, fresh):
        no, sup = fresh(-15, supplier=1, boxes=2), stock.suppliers[1]
        before = _state(ep)
        xp.open("size=100").return_row(no)
        ret.go_to_checkout()
        ret.select_supplier(sup["supplierName"])
        ret.set_demurrage(10)
        assert ret.final_price() == 180.0
        status, body = ret.complete()
        assert status == 201, body[:300]
        assert _moved(before, _state(ep)) == {"batches": -1, "pieces": -12, "value": -200.0, f"sup {sup['id']}": 180.0}
        rec, number = InventoryReturnRecordPage(page).open(), json.loads(body).get("data", json.loads(body))["inventoryNumber"]
        row = rec.row_values(rec.row_by_id(number))
        assert row["supplier"] == sup["supplierName"] and row["price"] == 180.0 and "20" in row["demurrage"], row
        details = rec.open_details(rec.row_by_id(number))
        rec.close_details()
        assert BETA in details and no in details and "12" in details, details[:600]


@allure.epic("Expired Products")
@allure.feature("Selection")
class TestKeyboard:

    @allure.story("TC-EXP-056: search, days, chips, filters, Reset and tick boxes are reached with Tab; Space ticks a row")
    def test_keyboard(self, page, xp, stock):
        xp.open()
        xp.search_box.click()
        page.keyboard.press("Shift+Tab")
        for _ in range(12):
            page.keyboard.press("Shift+Tab")
        seen, ticked = [], False
        for _ in range(60):
            page.keyboard.press("Tab")
            f = page.evaluate("""() => { const e = document.activeElement, r = e.closest('tbody tr.ant-table-row');
                return {tag: e.tagName, type: e.type || '', text: (e.innerText || e.placeholder || e.id || '').trim().slice(0, 40), row: !!r, main: !!e.closest('main')}; }""")
            if f["main"]:
                seen.append(f)
            if f["row"] and f["type"] == "checkbox" and not ticked:
                page.keyboard.press("Space")
                page.wait_for_timeout(500)
                ticked = xp.selected_count() == 1
                page.keyboard.press("Space")
                break
        allure.attach(json.dumps(seen, indent=1, ensure_ascii=False), "Tab order", allure.attachment_type.TEXT)
        texts = " | ".join(f["text"] for f in seen)
        missing = [w for w in ("Expired", "≤ 1 week", "how many", "Search by", "Reset") if w not in texts]
        assert not missing and ticked, f"not reached with Tab: {missing}; row ticked with Space: {ticked}; reached: {texts}"


@allure.epic("Expired Products")
@allure.feature("Paging")
class TestLongList:

    @allure.story("TC-EXP-046: 520 more expired batches: list, tile, last page and Select all (which reads 500 at a time) stay right")
    def test_520(self, ep, xp, stock):
        tag, before = time.strftime("%H%M%S"), ep.summary()["expired"]["batchCount"]
        p = ep.find_product(BETA)
        line = {"pharmacyProduct": {"id": p["id"]}, "boxQty": 1, "btpVatPerBox": 100, "retailPricePerBox": 150, "wholesalePricePerBox": 140, "rackNo": "",
                "quantityInBox": 6, "totalQty": 6, "freeQty": 0, "expiryDate": day(-70), "storageType": "RACK", "minQty": 0, "barcodeValue": None,
                "volume": "", "totalItemPrice": 100, "specialDiscountType": None, "specialDiscountValue": None}
        st, inv = ep.call("POST", f"inventories/create/{PID}", {
            "type": "PURCHASE", "mode": "DEFAULT", "supplierId": stock.suppliers[0]["id"], "invoiceNumber": "", "discountType": "PERCENTAGE",
            "discountValue": 0, "note": "QA long list", "payments": [], "items": [{**line, "batchNo": f"QL{tag}_{i}"} for i in range(520)]})
        assert st < 300, f"{st} {str(inv)[:300]}"
        try:
            total = before + 520
            assert ep.summary()["expired"]["batchCount"] == total == len({r["id"] for r in ep.rows(expired=True)})
            t0 = time.time()
            xp.open("size=100")
            allure.attach(f"{time.time() - t0:.1f} s", "time to open with 100 rows", allure.attachment_type.TEXT)
            assert xp.tiles()[0]["batches"] == total and len(xp.data()) == 100
            xp.tick_page()
            xp.bar_button("Select all items").click()
            xp.settle()
            assert xp.selected_count() == total
            xp.open(f"size=100&page={(total - 1) // 100 + 1}")
            assert xp.showing()[1:] == (total, total) and len(xp.data()) == (total - 1) % 100 + 1
        finally:
            assert ep.call("PUT", f"inventories/cancel/{inv['id']}/{PID}", {})[0] == 200
        assert ep.summary()["expired"]["batchCount"] == before


@allure.epic("Expired Products")
@allure.feature("Integration")
class TestDashboardLabel:

    @allure.story("TC-EXP-089: a batch that is not expired has the same days left on the Dashboard and on this page (run in a pharmacy with few expired ones)")
    @allure.issue("BUG-EXP-003")
    def test_days_left_label(self, ep, page, xp):
        soon = [r for r in ep.call("GET", f"reports/expiring-stock/{PID}")[1] if r["status"] != "EXPIRED"]
        if not soon:
            pytest.skip("the Dashboard's six rows are all expired here")
        xp.open("size=100&withinDays=365")
        here = {r.batch: r.status for r in xp.data()}
        page.goto("/dashboard", wait_until="domcontentloaded")
        page.get_by_text("Expiring Stock", exact=True).first.wait_for(timeout=120_000)
        page.wait_for_timeout(5_000)
        there = re.findall(r"\d+d left", page.locator("main").inner_text())
        assert there == [here[r["batchNo"]] for r in soon], f"Dashboard {there}; Expired Products {[here[r['batchNo']] for r in soon]}"


@allure.epic("Expired Products")
@allure.feature("Subscription")
class TestPlan:

    @allure.story("TC-EXP-093: a plan without the Expired Products feature does not open the page (plan answer edited in the browser; screen only)")
    def test_plan_without_feature(self, page, xp):
        pat, hit = re.compile(r"/subscription-details"), []

        def edit(route):
            r = route.fetch()
            data = r.json()
            plan = (data.get("data") or data).get("plan") or {}
            for holder in (data, data.get("data") or {}, plan):
                if isinstance(holder.get("menus"), list):
                    holder["menus"] = [m for m in holder["menus"] if m != "EXPIRED_PRODUCTS"]
                    hit.append(1)
            route.fulfill(response=r, json=data)
        page.route(pat, edit)
        try:
            page.goto("/expired-products", wait_until="domcontentloaded")
            page.wait_for_timeout(12_000)
            text = page.locator("body").inner_text()
            allure.attach(page.screenshot(), "plan without the feature", allure.attachment_type.PNG)
            assert hit, "the plan answer was not seen, nothing was tested"
            assert "Expired Products List" not in text, "the page opens although the plan does not include it"
        finally:
            page.unroute(pat)

    @allure.story("TC-EXP-094: a pharmacy whose subscription has ended gets 402 from the list and the totals")
    def test_ended_subscription(self, ep, page, xp):
        xp.open()
        ended = next((i for i in (600, 601, 603) if ep.call("GET", f"pharmacies/subscription-details/id/{i}")[1].get("status") != "ACTIVE"), None)
        if ended is None:
            pytest.skip("no pharmacy with an ended subscription")
        got = [ep.call("GET", f"pharmacy-products/expired/{p}")[0] for p in (f"{ended}?expired=true&page=0&size=5", f"total-count/{ended}")]
        assert got == [402, 402], got
