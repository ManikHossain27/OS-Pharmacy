"""Expired Products: a return is saved without demurrage (it is optional) and the demurrage is added later with Edit Return (TC-EXP-099..108).

Owner, 2026-12-15: demurrage is not mandatory when the batch is returned; the seller edits the return and applies it later.
Own light ``stock``: no ladder, only the batches these tests return.
"""
from __future__ import annotations

import json
import time

import allure
import pytest

from pages.inventory.inventory_return_page import InventoryReturnRecordPage
from tests.expired_products.conftest import BETA, GAMMA, Stock
from tests.expired_products.ep import PID
from tests.expired_products.test_exp_return import _moved, _state
from tests.sale.returns.rt import API, attach

pytestmark = [pytest.mark.regression]


@pytest.fixture(scope="module")
def stock(ep):
    s = Stock(ep, time.strftime("%m%d%H%M%S"), ep.suppliers())
    yield s
    left = s.clean()
    assert not left, f"batches left: {left}"


@pytest.fixture()
def saved(ep, stock, fresh):
    """One return of a whole batch (12 pieces, Tk 200) without demurrage; cancelled afterwards, when everything must be back."""
    no, sup = fresh(-18, supplier=1, boxes=2), stock.suppliers[1]["id"]
    before = _state(ep)
    st, d = ep.return_batches(sup, [(ep.batch(BETA, no)["id"], no, 12)])
    assert st == 201, f"{st} {d}"
    yield {"id": d["id"], "number": d["inventoryNumber"], "batch": no, "sup": sup, "before": before}
    ep.cancel_return(d["id"])
    assert _moved(before, _state(ep)) == {}, "stock or balances are not back after cancelling the edited return"


def _body(r, value, kind="PERCENTAGE", qty=12):
    return {"supplierId": r["sup"], "note": "QA demurrage later", "invoiceNumber": "", "demurrageType": kind, "demurrageValue": value,
            "items": [{"batchNo": r["batch"], "quantity": qty, "returnQtyUnit": "PC"}]}


def _edit(ep, r, value, kind="PERCENTAGE", qty=12):
    return ep.call("PUT", f"inventories/return/update/{r['id']}/{PID}", _body(r, value, kind, qty))


def _credit(ep, r):
    """(supplier credit, pieces that left the expired stock) since before the return."""
    m = _moved(r["before"], _state(ep))
    return m.get(f"sup {r['sup']}", 0), -m.get("pieces", 0)


def _open_edit(page, ret, number, pieces=None):
    rec = InventoryReturnRecordPage(page).open()
    rec.choose_action(rec.row_by_id(number), "Edit Return")
    page.wait_for_url("**/inventory-return/edit/*", timeout=60_000)
    page.locator("main tbody tr.ant-table-row").first.wait_for(timeout=60_000)
    page.wait_for_timeout(1_500)
    if pieces:                                                            # the checkout panel covers the cart, so the row comes first
        ret.edit_row(0)
        ret.set_qty(pieces)
        ret.update_cart()
    page.get_by_role("button", name="Go to Return Checkout").click()
    save = page.get_by_role("button", name="Save Changes")
    save.wait_for(timeout=30_000)
    page.wait_for_timeout(1_500)
    return save


def _save(page, save):
    with page.expect_response(lambda r: r.request.method == "PUT" and "/inventories/return/update/" in r.url, timeout=60_000) as i:
        save.click()
    page.wait_for_url("**/inventory-return-record*", timeout=60_000)
    return i.value.status


@allure.epic("Expired Products")
@allure.feature("Return to supplier")
class TestDemurrageLater:

    @allure.story("TC-EXP-099: a return without demurrage is accepted; 10% added later with Edit Return lowers the supplier credit only")
    def test_add_later(self, ep, page, xp, ret, stock, fresh):
        no, sup = fresh(-19, supplier=1, boxes=2), stock.suppliers[1]
        before = _state(ep)
        xp.open("size=100").return_row(no)
        ret.go_to_checkout()
        ret.select_supplier(sup["supplierName"])
        assert ret.demurrage_value() in ("", "0") and ret.complete_enabled(), "demurrage is asked for"
        status, body = ret.complete()
        d = json.loads(body).get("data") or json.loads(body)
        assert status == 201, body[:300]
        try:
            assert _moved(before, _state(ep))[f"sup {sup['id']}"] == 200
            save = _open_edit(page, ret, d["inventoryNumber"])
            ret.set_demurrage(10)
            s = ret.summary()
            assert (s["total_price"], s["demurrage"], s["final_price"]) == (200, 20, 180), s
            assert _save(page, save) == 200
            assert _moved(before, _state(ep)) == {"batches": -1, "pieces": -12, "value": -200.0, "badge": -1, f"sup {sup['id']}": 180.0}
            rec = InventoryReturnRecordPage(page).open()
            row = rec.row_values(rec.row_by_id(d["inventoryNumber"]))
            assert row["price"] == 180 and "20" in row["demurrage"] and row["status"] == "Returned", row
            details = rec.open_details(rec.row_by_id(d["inventoryNumber"]))
            assert "Demurrage (10%)" in details and "Tk 180" in details, details[:700]
        finally:
            ep.cancel_return(d["id"])
        assert _moved(before, _state(ep)) == {}

    @allure.story("TC-EXP-100: Edit History says who changed the demurrage, from what to what")
    def test_history(self, ep, page, saved):
        assert _edit(ep, saved, 10)[0] == 200
        st, h = ep.call("GET", f"inventories/history/{saved['id']}/{PID}")
        attach("history", h)
        rec = InventoryReturnRecordPage(page).open()
        rec.choose_action(rec.row_by_id(saved["number"]), "Edit History")
        page.get_by_text("Total Changes").wait_for(timeout=30_000)
        page.wait_for_timeout(1_500)
        entry = page.get_by_text("by Training Client").last
        entry.click()
        page.wait_for_timeout(1_500)
        text = page.locator("body").inner_text()
        text = text[text.rfind("Edit History"):]
        allure.attach(page.screenshot(), "Edit History", allure.attachment_type.PNG)
        assert st == 200 and "demurrage" in text.lower() and "10" in text, f"screen: {text!r}; API: {json.dumps(h)[:1500]}"

    @allure.story("TC-EXP-101: the demurrage can be changed again (Tk 30) and taken away again")
    def test_change_again(self, ep, page, ret, saved):
        seen = []
        for value, unit in ((10, "%"), (30, "Tk"), (None, "Tk")):
            save = _open_edit(page, ret, saved["number"])
            ret.set_demurrage(value, unit)
            assert _save(page, save) == 200
            seen.append(_credit(ep, saved))
        assert seen == [(180, 12), (170, 12), (200, 12)], seen

    @allure.story("TC-EXP-102: fewer pieces and demurrage in one edit: the pieces go back to the batch, the credit follows both")
    def test_quantity_too(self, ep, page, xp, ret, saved):
        save = _open_edit(page, ret, saved["number"], pieces=6)
        ret.set_demurrage(10)
        assert _save(page, save) == 200
        assert _credit(ep, saved) == (90, 6)
        row = next(r for r in xp.open("size=100").data() if r.batch == saved["batch"])
        assert (row.qty, row.value) == (6, 100), row

    @allure.story("TC-EXP-103: demurrage over 100 %, negative or above the return total is refused in an edit too, and nothing moves")
    def test_limits(self, ep, saved):
        got = {}
        for value, kind in ((100.01, "PERCENTAGE"), (-1, "PERCENTAGE"), (201, "FLAT"), (-1, "FLAT")):
            st, data = _edit(ep, saved, value, kind)
            got[f"{value} {kind}"] = (st, str(data)[:150] if st >= 300 else data.get("finalPrice"), _credit(ep, saved))
            _edit(ep, saved, 0)
        attach("answers", got)
        assert all(st == 400 and credit == (200, 12) for st, _, credit in got.values()), got

    @allure.story("TC-EXP-108: demurrage added later that leaves a final price of 0 is refused, as for a new return (product owner, BUG-INV-044)")
    @pytest.mark.parametrize("value,unit", [(100, "%"), (200, "Tk")], ids=["100 percent", "Tk equal to the total"])
    def test_nothing_credited(self, ep, page, ret, stock, fresh, saved, value, unit):
        no = fresh(-22, supplier=1, boxes=2)
        st, d = ep.call("POST", f"inventories/return/{PID}", {
            "supplierId": saved["sup"], "note": "", "invoiceNumber": "", "demurrageType": "PERCENTAGE" if unit == "%" else "FLAT", "demurrageValue": value,
            "items": [{"stockBatchId": ep.batch(BETA, no)["id"], "batchNo": no, "quantity": 12, "returnQtyUnit": "PC"}]})
        if st < 300:
            ep.cancel_return(d["id"])
        ep.call("PUT", f"inventories/cancel/{stock.purchases[-1][0]}/{PID}", {})          # its stock is not part of the edited return
        stock.purchases.pop()
        save = _open_edit(page, ret, saved["number"])
        ret.set_demurrage(value, unit)
        enabled, answer = save.is_enabled(), None
        if enabled:
            with page.expect_response(lambda r: r.request.method == "PUT" and "/inventories/return/update/" in r.url, timeout=30_000) as i:
                save.click()
            answer = i.value.status
            page.wait_for_timeout(2_000)
            allure.attach(page.screenshot(), "after Save Changes", allure.attachment_type.PNG)
        facts = {"new return with the same demurrage": (st, str(d)[:200]), "Save Changes on": enabled, "answer": answer,
                 "final price": ep.call("GET", f"inventories/id/{saved['id']}/{PID}")[1]["finalPrice"], "credit, pieces": _credit(ep, saved)}
        attach("facts", facts)
        assert (answer is None or 400 <= answer < 500) and facts["credit, pieces"] == (200, 12), facts

    @allure.story("TC-EXP-104: a cancelled return cannot be given demurrage: not offered on the screen, refused by the server")
    def test_cancelled(self, ep, page, saved):
        assert ep.cancel_return(saved["id"])[0] == 200
        rec = InventoryReturnRecordPage(page).open()
        rec.menu_items(rec.row_by_id(saved["number"]))
        item = page.locator(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", has_text="Edit Return").first
        off = item.get_attribute("aria-disabled") == "true"
        st, data = _edit(ep, saved, 10)
        assert off and 400 <= st < 500 and _moved(saved["before"], _state(ep)) == {}, (off, st, str(data)[:200])

    @allure.story("TC-EXP-105: a double click on Save Changes, or a second try after a lost answer, applies the demurrage once")
    @pytest.mark.parametrize("how", ["double click", "lost answer"])
    def test_saved_once(self, ep, page, ret, saved, how):
        save = _open_edit(page, ret, saved["number"])
        ret.set_demurrage(10)
        codes = []

        def seen(route):
            if route.request.method != "PUT":
                return route.fallback()
            r = route.fetch()
            codes.append(r.status)
            return route.abort("connectionreset") if how == "lost answer" and len(codes) == 1 else route.fulfill(response=r)
        page.route("**/inventories/return/update/**", seen)
        try:
            if how == "double click":
                save.dblclick()
            else:
                save.click()
                page.wait_for_timeout(5_000)
                save.click()
            page.wait_for_timeout(6_000)
        finally:
            page.unroute("**/inventories/return/update/**")
        credit = _credit(ep, saved)
        attach("facts", {"answers": codes, "credit, pieces": credit})
        assert codes and codes[0] == 200 and credit == (180, 12), (codes, credit)

    @allure.story("TC-EXP-106: two users save a different demurrage at the same moment: the balance agrees with the saved return")
    def test_two_users(self, ep, saved):
        ep.suppliers()                                                    # a fresh token
        codes = ep.page.evaluate(
            """async ([u, h, bodies]) => Promise.all(bodies.map(b => fetch(u, {method: 'PUT', headers: h, credentials: 'include', body: b}).then(r => r.status)))""",
            [f"{API}inventories/return/update/{saved['id']}/{PID}", {**ep.api.auth, "Content-Type": "application/json"},
             [json.dumps(_body(saved, v)) for v in (10, 50)]])
        final = ep.call("GET", f"inventories/id/{saved['id']}/{PID}")[1]["finalPrice"]
        credit = _credit(ep, saved)
        attach("facts", {"answers": codes, "finalPrice": final, "credit, pieces": credit})
        assert 200 in codes and credit == (final, 12), f"answers {codes}; the return says Tk {final}, supplier credit and pieces are {credit}"

    @allure.story("TC-EXP-107: two products in one return, 12.5%: added later gives the same result as entered at once, and as the screen shows")
    def test_two_batches(self, ep, page, ret, stock, fresh):
        a, b, sup = fresh(-20, supplier=1, boxes=2), fresh(-21, GAMMA, supplier=1, cost=75.5), stock.suppliers[1]["id"]
        before, ids = _state(ep), [(ep.batch(BETA, a)["id"], a, 12), (ep.batch(GAMMA, b)["id"], b, 1)]
        st, d = ep.call("POST", f"inventories/return/{PID}", {
            "supplierId": sup, "note": "", "invoiceNumber": "", "demurrageType": "PERCENTAGE", "demurrageValue": 12.5,
            "items": [{"stockBatchId": i, "batchNo": no, "quantity": q, "returnQtyUnit": "PC"} for i, no, q in ids]})
        assert st == 201, d
        at_once = (d["demurrageAmount"], d["finalPrice"], _moved(before, _state(ep))[f"sup {sup}"])
        ep.cancel_return(d["id"])
        st, d = ep.return_batches(sup, ids)
        assert st == 201, d
        try:
            save = _open_edit(page, ret, d["inventoryNumber"])
            ret.set_demurrage(12.5)
            shown = ret.summary()
            assert _save(page, save) == 200
            e = ep.call("GET", f"inventories/id/{d['id']}/{PID}")[1]
            later = (e["demurrageAmount"], e["finalPrice"], _moved(before, _state(ep))[f"sup {sup}"])
        finally:
            ep.cancel_return(d["id"])
        facts = {"total": 275.5, "entered at once (demurrage, final, credit)": at_once, "added later": later, "screen": shown}
        attach("facts", facts)
        assert later == at_once and later[1] == later[2] == shown["final_price"] and later[0] == pytest.approx(shown["demurrage"], abs=0.01), facts
        assert _moved(before, _state(ep)) == {}
