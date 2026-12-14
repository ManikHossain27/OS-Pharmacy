"""Expired Products: ticking rows and returning them to a supplier (TC-EXP-050..079)."""
from __future__ import annotations

import json

import allure
import pytest

from tests.expired_products.conftest import ALPHA, BETA, GAMMA

pytestmark = [pytest.mark.regression]


def _state(ep):
    s = ep.summary()["expired"]
    return {"batches": s["batchCount"], "pieces": s["quantity"], "value": s["costValue"], "badge": ep.nav_count(),
            **{f"sup {x['id']}": x["balance"] for x in ep.suppliers()}, "treasury": sum(ep.accounts().values())}


def _moved(a, b):
    return {k: round(b[k] - a[k], 2) for k in a if abs(b[k] - a[k]) > 0.005}


@allure.epic("Expired Products")
@allure.feature("Selection")
class TestSelection:

    @allure.story("TC-EXP-050: the selection bar appears with the first tick, counts the rows and goes away with the last")
    def test_bar(self, xp, stock):
        rows = xp.open("size=100").data()
        assert not xp.bar_visible()
        xp.tick(rows[0].batch)
        xp.tick(rows[1].batch)
        assert xp.selected_count() == 2
        xp.tick(rows[0].batch)
        xp.tick(rows[1].batch)
        assert not xp.bar_visible()

    @allure.story("TC-EXP-051: the header box ticks the page only; ticks are kept on the next page")
    def test_page_tick(self, xp, stock):
        xp.open()
        xp.tick_page()
        assert xp.selected_count() == 10 and xp.ticked() == 10
        xp.main.get_by_text("Next", exact=True).click()
        assert xp.settle().ticked() == 0 and xp.selected_count() == 10

    @allure.story("TC-EXP-052: Select all items takes every row of the filter on all pages; Deselect all items clears them")
    def test_select_all(self, ep, xp, stock):
        total = len(ep.rows(expired=True))
        xp.open()
        xp.tick_page()
        assert f"({total})" in xp.bar_button("Select all items").inner_text()
        xp.bar_button("Select all items").click()
        xp.settle()
        assert xp.selected_count() == total
        xp.bar_button("Deselect all items").click()
        xp.page.wait_for_timeout(800)
        assert not xp.bar_visible()

    @allure.story("TC-EXP-053: Select all items respects the search")
    def test_select_all_filtered(self, xp, stock):
        xp.open("searchKey=QA%20EXP%20BETA")
        n = xp.showing()[2]
        xp.tick_page()
        xp.bar_button("Select all items").click()
        assert xp.settle().selected_count() == n

    @allure.story("TC-EXP-054: ticks made in different buckets are kept together; Deselect all only clears the shown filter")
    def test_across_buckets(self, xp, stock):
        xp.open("size=100")
        xp.tick(stock.beta[0])
        xp.choose("≤ 1 week")
        xp.tick_page()
        n = xp.showing()[2]
        assert xp.selected_count() == n + 1
        xp.bar_button("Deselect all items").click()
        xp.page.wait_for_timeout(800)
        assert xp.selected_count() == 1

    @allure.story("TC-EXP-055: Cancel clears the selection and returns nothing")
    def test_cancel(self, ep, xp, stock):
        before = _state(ep)
        xp.open()
        xp.tick_page()
        xp.bar_button("Cancel").click()
        xp.page.wait_for_timeout(600)
        assert not xp.bar_visible() and xp.ticked() == 0 and _moved(before, _state(ep)) == {}


@allure.epic("Expired Products")
@allure.feature("Return to supplier")
class TestReturn:

    @allure.story("TC-EXP-060: the row icon opens Inventory Return with the whole batch in the cart at its cost")
    def test_row_icon(self, xp, ret, stock):
        xp.open("size=100").return_row(stock.beta[2])
        assert ret.cart_rows() == [{"batch": stock.beta[2], "qty": 13, "price": 200.0}] and ret.cart_total() == 200.0

    @allure.story("TC-EXP-061: several ticked batches go to the cart together, once each")
    def test_many(self, xp, ret, stock):
        xp.open("size=100")
        for b in (stock.beta[0], stock.ladder[-1], stock.gamma):
            xp.tick(b)
        xp.return_selected()
        assert {(r["batch"], r["qty"], r["price"]) for r in ret.cart_rows()} == {(stock.beta[0], 12, 200.0), (stock.ladder[-1], 10, 33.0),
                                                                               (stock.gamma, 1, 76.0)}
        assert ret.cart_total() == 309.0

    @allure.story("TC-EXP-062: a full return takes the batch off the list, the tile, the badge and the stock and credits the chosen supplier; "
                  "cancelling it puts all back")
    def test_complete_and_cancel(self, ep, xp, ret, stock, fresh):
        a, b = fresh(-3, supplier=1, boxes=2), fresh(-4, supplier=1, boxes=1)
        sup = stock.suppliers[1]
        before = _state(ep)
        xp.open("size=100&searchKey=QA%20EXP%20BETA")
        xp.tick(a)
        xp.tick(b)
        xp.return_selected()
        ret.go_to_checkout()
        ret.select_supplier(sup["supplierName"])
        assert ret.final_price() == 300.0
        status, body = ret.complete()
        assert status == 201, body[:300]
        after = _state(ep)
        assert _moved(before, after) == {"batches": -2, "pieces": -18, "value": -300.0, f"sup {sup['id']}": 300.0}
        assert ret.empty_cart_visible()
        shown = {r.batch for r in xp.open("size=100").data()}
        assert a not in shown and b not in shown and xp.tiles()[0]["batches"] == after["batches"]
        assert ep.cancel_return(json.loads(body)["id"])[0] == 200
        assert _moved(before, _state(ep)) == {} and {a, b} <= {r["batchNo"] for r in ep.rows(expired=True)}

    @allure.story("TC-EXP-063: a partial return leaves the rest of the batch on the list with its cost")
    def test_partial(self, ep, xp, ret, stock, fresh):
        no = fresh(-5, supplier=1, boxes=2)
        xp.open("size=100").return_row(no)
        ret.edit_row(0)
        ret.set_qty(5)
        ret.update_cart()
        assert ret.cart_rows()[0] == {"batch": no, "qty": 5, "price": pytest.approx(83.33, abs=0.02)}
        ret.go_to_checkout()
        ret.select_supplier(stock.suppliers[1]["supplierName"])
        assert ret.complete()[0] == 201
        row = next(r for r in xp.open("size=100").data() if r.batch == no)
        assert row.qty == 7 and row.value == pytest.approx(116.67, abs=0.02)

    @allure.story("TC-EXP-064: more than the batch holds is refused in the cart")
    def test_over(self, xp, ret, stock):
        xp.open("size=100").return_row(stock.beta[3])
        ret.edit_row(0)
        ret.set_qty(13)
        ret.update_cart()
        assert "can't exceed available quantity (12)" in ret.qty_error() and ret.cart_rows()[0]["qty"] == 12

    @allure.story("TC-EXP-065: a batch written off meanwhile cannot be returned from a stale list")
    def test_stale(self, ep, xp, ret, stock, fresh):
        no = fresh(-6, supplier=1)
        xp.open("size=100")
        assert ep.destroy(BETA, no, 6)[0] < 300
        xp.return_row(no)
        ret.go_to_checkout()
        ret.select_supplier(stock.suppliers[1]["supplierName"])
        status, body = ret.complete()
        assert status == 400 and "still in stock" in body

    @allure.story("TC-EXP-066: the supplier is not filled in and Complete stays off until one is chosen")
    def test_supplier_required(self, xp, ret, stock):
        xp.open("size=100").return_row(stock.beta[4])
        ret.go_to_checkout()
        assert not ret.supplier_preselected() and not ret.complete_enabled()

    @allure.story("TC-EXP-067: Back from Inventory Return opens the list again with its filters; a new return starts a new cart")
    def test_back(self, page, xp, ret, stock):
        xp.open("size=100&searchKey=QA%20EXP%20BETA").return_row(stock.beta[5])
        page.go_back()
        xp.wait_loaded()
        assert xp.params()["searchKey"] == "QA EXP BETA"
        xp.return_row(stock.beta[6])
        assert [r["batch"] for r in ret.cart_rows()] == [stock.beta[6]]

    @allure.story("TC-EXP-068: a batch that is only near its expiry can be returned too")
    def test_near_expiry(self, ep, xp, ret, stock, fresh):
        no = fresh(3, supplier=1)
        xp.open("size=100").choose("≤ 1 week").return_row(no)
        ret.go_to_checkout()
        ret.select_supplier(stock.suppliers[1]["supplierName"])
        assert ret.complete()[0] == 201 and no not in {r["batchNo"] for r in ep.rows(expired=False, days=7)}

    @allure.story("TC-EXP-069: the return API refuses 0, negative, too many pieces, the same batch twice and an unknown batch")
    def test_api_refusals(self, ep, stock):
        no = stock.beta[7]
        b, sup = ep.batch(BETA, no), stock.suppliers[0]["id"]
        got = {q: ep.return_batches(sup, [(b["id"], no, q)])[0] for q in (0, -1, 13)}
        got["twice"] = ep.return_batches(sup, [(b["id"], no, 12), (b["id"], no, 12)])[0]
        got["unknown"] = ep.return_batches(sup, [(99999999, "nope", 1)])[0]
        assert got == {0: 400, -1: 400, 13: 400, "twice": 400, "unknown": 404} and ep.batch(BETA, no)["availableQuantity"] == 12

    @allure.story("TC-EXP-070: the return API refuses a part of a piece (2.5)")
    @allure.issue("BUG-EXP-010")
    def test_api_decimal(self, ep, stock, fresh):
        no = fresh(-7, supplier=1)
        st, body = ep.return_batches(stock.suppliers[1]["id"], [(ep.batch(BETA, no)["id"], no, 2.5)])
        assert st == 400, f"2.5 pieces answered {st}; the batch now holds {ep.batch(BETA, no)['availableQuantity']} of 6"

    @allure.story("TC-EXP-071: a return sent to the API without a supplier is booked on the supplier the batch was bought from")
    def test_api_no_supplier(self, ep, stock, fresh):
        no = fresh(-8, supplier=1)
        before = _state(ep)
        st, body = ep.return_batches(None, [(ep.batch(BETA, no)["id"], no, 6)])
        assert st == 201 and body["supplierId"] == stock.suppliers[1]["id"]
        assert _moved(before, _state(ep)) == {"batches": -1, "pieces": -6, "value": -100.0, f"sup {stock.suppliers[1]['id']}": 100.0}

    @allure.story("TC-EXP-072: a whole page of batches from several suppliers goes into one cart with the right total")
    def test_bulk_cart(self, ep, xp, ret, stock):
        xp.open("searchKey=QA%20EXP%20BETA")
        xp.tick_page()
        xp.bar_button("Select all items").click()
        n = xp.settle().selected_count()
        want = round(sum(r["cost"]["total"] for r in ep.rows(expired=True, searchKey=BETA)), 2)
        xp.return_selected()
        assert len(ret.cart_rows()) == n and ret.cart_total() == pytest.approx(want, abs=0.01)

    @allure.story("TC-EXP-073: a double click on Complete makes one return; stock and supplier balance move once")
    @allure.issue("BUG-EXP-011")
    def test_double_click(self, ep, page, xp, ret, stock, fresh):
        no = fresh(-13, supplier=1, boxes=2)
        before, posts = _state(ep), []
        xp.open("size=100").return_row(no)
        ret.edit_row(0)
        ret.set_qty(3)
        ret.update_cart()
        ret.go_to_checkout()
        ret.select_supplier(stock.suppliers[1]["supplierName"])

        def seen(r):
            if "/inventories/return/" in r.url and r.request.method == "POST" and r.ok:
                posts.append(r.json()["id"])
        page.on("response", seen)
        try:
            page.get_by_role("button", name="Complete").last.dblclick()
            page.wait_for_timeout(6_000)
        finally:
            page.remove_listener("response", seen)
        moved = _moved(before, _state(ep))
        for extra in posts[1:]:
            ep.cancel_return(extra)                         # do not leave the second credit on the supplier
        assert len(posts) == 1, f"{len(posts)} returns of 3 pieces; stock and balances moved: {moved}"
