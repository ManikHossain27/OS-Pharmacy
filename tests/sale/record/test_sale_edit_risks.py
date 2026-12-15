"""Sale Edit - scenarios that can damage the system (SR-125..SR-135): the server's own checks on a hand-made update, drift after many edits,
the refund after a price edit, an edit of a sale whose cash day is closed, edits racing a Pay Due or a return, stock going back to an emptied
batch, and stored script injection.

API tests: the body the app itself sends for ``PUT sales/update/{id}/{pharmacy}`` is captured from a real Edit Sale (the request is aborted, so
nothing is saved), changed in ONE field and sent with the Owner's token. The server must refuse it (4xx) and leave the sale as it was. A
tampered update that is accepted is reported and the sale is cancelled straight away, so a corrupt sale does not stay in the books.
Every test makes its own sale (TEST PRODUCT at Tk 50 unless stated), except SR-136 (an earlier-day sale, put back afterwards).
Tests assert the CORRECT behaviour; ``allure.issue`` names a known bug; 'rule to confirm' marks a product-owner question.
"""
from __future__ import annotations

import copy
import datetime as dt
import json

import allure
import pytest

from config.settings import settings
from pages.sale.customer_page import CustomerPage
from pages.sale.sale_edit_history_page import history, raw_call
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json, effective_profit
from pages.sale.sale_record_page import SaleRecordPage
from pages.sale.sale_return_page import SaleReturnPage
from tests.sale.conftest import PRODUCT
from tests.sale.reconcile import Checks, make_sale, take, term
from tests.sale.stock.test_fefo_batches import EARLY, FEFO_PRODUCT, LATE, SELL_PRICE, _empty, _sell
from pages.inventory.inventory_flow import InventoryFlow
from pages.inventory.inventory_page import InventoryPage
from utils.inventory.inventory_scenarios import LineSpec, Scenario

pytestmark = [pytest.mark.sale, pytest.mark.regression]

PID = settings.pharmacy_id
OTHER_PHARMACY = "598" if PID != "598" else "602"
XSS = '<img src=x onerror="window.__qa_xss=1">QA-XSS'


def _ok(status, body) -> dict:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"
    return body_json(body)


def _item(sale: dict, name: str) -> dict | None:
    return next((i for i in sale.get("items", []) if i.get("productName") == name), None)


def _attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str)[:20_000], name, allure.attachment_type.JSON)


def _capture_update(edit: SaleEditPage, sale_record, qty: int, paid) -> dict:
    """Run a real Edit Sale (line 1 -> ``qty``, Customer Paid ``paid``) and return the JSON body of the PUT the app sends; the request is
    aborted, so the sale does not change."""
    edit.open_from_record(sale_record.open())
    edit.edit_line(0, qty=qty)
    edit.to_checkout().set_paid(paid)
    got: list = []

    def grab(route):
        got.append(route.request.post_data)
        route.abort()

    edit.page.route("**/sales/update/**", grab)
    try:
        edit.page.get_by_role("button", name="Update Sale").click()
        for _ in range(30):
            if got:
                break
            for label in ("Profit & Sale", "Less & Sale", "Due & Sale", "Advance & Sale"):
                opt = edit.page.get_by_text(label)
                if opt.count() and opt.first.is_visible():
                    opt.first.click()
                    break
            edit.page.wait_for_timeout(500)
    finally:
        edit.page.unroute("**/sales/update/**", grab)
    assert got and got[0], "the app sent no update to capture"
    return json.loads(got[0])


def _put(api, pk: int, body: dict) -> tuple[int, str]:
    return raw_call(api, "PUT", f"sales/update/{pk}/{PID}", json.dumps(body))


def _set_line(body: dict, qty=None, price=None, discount=None, total=None) -> dict:
    """Change line 1 of a captured body and keep the payment equal to the new line total (so only the tampered field is wrong)."""
    b = copy.deepcopy(body)
    it = b["items"][0]
    if qty is not None:
        it["qty"] = qty
    if price is not None:
        it["retailPrice"] = price
        it["retailPricePerBox"] = price * (it.get("pharmacyProduct", {}).get("quantityInBox") or 1)
    if discount is not None:
        it["discountType"], it["discountValue"] = "PERCENTAGE", discount
    it["totalItemPrice"] = total if total is not None else round(it["qty"] * it["retailPrice"] * (1 - (it.get("discountValue") or 0) / 100), 2)
    if b.get("payments"):
        b["payments"][0]["amount"] = max(it["totalItemPrice"], 0)
    return b


def _cancel_if_changed(sale_record, api, pk: int, before: dict) -> bool:
    """When a tampered update was saved, cancel the sale at once (it is the newest row) so a corrupt sale does not stay in the books."""
    now = api.sale(pk)
    if _item(now, PRODUCT) == _item(before, PRODUCT) and now["finalPrice"] == before["finalPrice"]:
        return False
    top = sale_record.open().top_row()
    if top.sale_id.lstrip("#") == now["saleNumber"]:
        sale_record.cancel_row(0)
    return True


# ================================================================================================================= server-side checks
TAMPER = {
    # id: (description, mutation)
    "price-0": ("unit price 0 (Allow Loss Sale OFF)", lambda b: _set_line(b, price=0)),
    "price-below-cost": ("unit price Tk 1, below the batch cost of about Tk 1.80 (Allow Loss Sale OFF)", lambda b: _set_line(b, price=1)),
    "qty-over-stock": ("quantity 50 above the stock (Out of Stock Sale OFF)",
                       lambda b: _set_line(b, qty=int(b["items"][0]["pharmacyProduct"].get("currentStock") or 0) + 50)),
    "qty-negative": ("quantity -1", lambda b: _set_line(b, qty=-1)),
    "qty-fraction": ("quantity 0.5 pc (the server side of BUG-SALE-103)", lambda b: _set_line(b, qty=0.5)),
    "discount-150": ("line discount 150 %", lambda b: _set_line(b, discount=150)),
    "price-huge": ("unit price Tk 1,000,000,000,000", lambda b: _set_line(b, price=10 ** 12)),
    "qty-huge": ("quantity 1,000,000,000", lambda b: _set_line(b, qty=10 ** 9)),
}


@allure.epic("Sale")
@allure.feature("Sale Edit - server-side checks")
class TestServerChecks:

    @allure.story("TC-SALE-SR-125: a hand-made update sent straight to the API with ONE invalid value is refused by the SERVER (4xx) and the "
                  "sale is unchanged - the screen's checks cannot be bypassed: price 0, price below cost, quantity above stock, -1, 0.5, "
                  "discount 150 %, price 1e12, quantity 1e9")
    @pytest.mark.security
    @pytest.mark.negative
    @pytest.mark.parametrize("case", list(TAMPER), ids=list(TAMPER))
    def test_tampered_update_refused(self, sale, checkout, sale_record, page, case, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        body = _capture_update(edit, sale_record, 3, 150)
        what, mutate = TAMPER[case]
        status, text = _put(api, pk, mutate(body))
        saved = _cancel_if_changed(sale_record, api, pk, before)
        _attach("response", {"case": what, "status": status, "body": text[:600], "saved and then cancelled": saved})
        assert status >= 400 and not saved, f"{what}: the server answered {status} and {'SAVED' if saved else 'did not save'} it ({text[:200]!r})"

    @allure.story("TC-SALE-SR-126: the server works out the bill itself: an update whose line total is falsified (3 x Tk 50 sent as Tk 1, "
                  "paid Tk 1) is refused, or saved with the true Tk 150 - never billed at Tk 1")
    @pytest.mark.security
    def test_client_total_not_trusted(self, sale, checkout, sale_record, page, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        body = _set_line(_capture_update(edit, sale_record, 3, 150), total=1)
        status, text = _put(api, pk, body)
        after = api.sale(pk)
        _attach("result", {"status": status, "body": text[:400], "final": after["finalPrice"], "line": _item(after, PRODUCT)})
        billed_one = status < 300 and after["finalPrice"] < 150
        if status < 300:
            _cancel_if_changed(sale_record, api, pk, before)
        assert not billed_one, f"the falsified line total was accepted: 3 pcs billed Tk {after['finalPrice']} ({status})"

    @allure.story("TC-SALE-SR-127: an update cannot move the sale (and its Due) onto another pharmacy's customer: refused, the sale keeps "
                  "its own customer")
    @pytest.mark.security
    def test_other_pharmacy_customer_refused(self, sale, checkout, sale_record, page, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        found = api.get(f"customers/{OTHER_PHARMACY}?page=0&size=1")
        rows = found.get("content", found) if isinstance(found, dict) else found
        if not rows:
            pytest.skip(f"pharmacy {OTHER_PHARMACY} has no customer to use")
        foreign = rows[0]
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        body = _capture_update(edit, sale_record, 3, 150)
        body["customer"] = {"id": foreign["id"]}
        status, text = _put(api, pk, body)
        after = api.sale(pk)
        moved = (after.get("customer") or {}).get("id") == foreign["id"]
        if status < 300:
            _cancel_if_changed(sale_record, api, pk, before)
        _attach("result", {"status": status, "body": text[:400], "customer after": after.get("customer")})
        assert status >= 400 and not moved, f"pharmacy {OTHER_PHARMACY}'s customer {foreign.get('name')} accepted ({status}); customer now {after.get('customer')}"

    @allure.story("TC-SALE-SR-128: an update cannot put another pharmacy's product on the sale (line pointed at a {other} pharmacy product): "
                  "refused or ignored - the line never points at the other pharmacy's product")
    @pytest.mark.security
    def test_other_pharmacy_product_refused(self, sale, checkout, sale_record, page, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        listed = api.get(f"sales/{OTHER_PHARMACY}?page=0&size=1").get("content") or []
        if not listed:
            pytest.skip(f"pharmacy {OTHER_PHARMACY} has no sale to take a product from")
        foreign_item = (api.get(f"sales/id/{listed[0]['id']}/{OTHER_PHARMACY}").get("items") or [None])[0]
        if not foreign_item:
            pytest.skip("the other pharmacy's sale has no line")
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        body = _capture_update(edit, sale_record, 3, 150)
        body["items"][0]["pharmacyProduct"] = {"id": foreign_item["pharmacyProduct"]["id"]}
        status, text = _put(api, pk, body)
        after = api.sale(pk)
        used = any(i["pharmacyProduct"]["id"] == foreign_item["pharmacyProduct"]["id"] for i in after.get("items", []))
        if status < 300:
            _cancel_if_changed(sale_record, api, pk, before)
        _attach("result", {"status": status, "body": text[:400], "items after": [(i["productName"], i["pharmacyProduct"]["id"]) for i in after.get("items", [])]})
        if status < 300 and not used:
            allure.attach(f"the server answered {status} but IGNORED the foreign product id and kept the sale's own product", "observed")
        assert not used, f"a pharmacy {OTHER_PHARMACY} product ({foreign_item['productName']}) was put on this sale ({status})"


# ================================================================================================================= drift
@allure.epic("Sale")
@allure.feature("Sale Edit - drift after many edits")
class TestDrift:

    @allure.story("TC-SALE-SR-129: a Due sale edited 8 times (2 -> 3 -> 1 -> 4 -> 2 -> 5 -> 1 -> 3 -> 2 pcs, paid 40 kept) ends exactly where it "
                  "started: stock, the line's cost and profit, the sale's Due, the customer's balance, and Dashboard Sales / Profit / Due "
                  "Sale / Treasury and the Cash Closer back to their values before the edits")
    @pytest.mark.integration
    def test_many_edits_no_drift(self, page, sale, checkout, sale_record, customers, run_tag, default_config):
        default_config.apply({"stockQty": True})
        api, edit = SaleApi(page), SaleEditPage(page)
        name = f"QA SER Drift {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        s0 = api.sale(pk)
        before = take(page, sale, customers, name)
        for qty in (3, 1, 4, 2, 5, 1, 3, 2):
            edit.open_from_record(sale_record.open())
            edit.edit_line(0, qty=qty)
            edit.to_checkout().set_paid(40)
            _ok(*edit.update("Due & Sale"))
        after = take(page, sale, customers, name)
        s1 = api.sale(pk)
        i0, i1 = _item(s0, PRODUCT), _item(s1, PRODUCT)
        c = Checks()
        c.true("line back to 2 pcs", i1["qty"] == 2, str(i1["qty"]))
        c.delta("line cost", float(i0["costAmount"]), float(i1["costAmount"]), 0)
        c.delta("sale profit", effective_profit(s0), effective_profit(s1), 0)
        c.delta("sale Due", s0["dueAmount"], s1["dueAmount"], 0)
        c.true("8 edits in the history", len(history(api, pk)) == 8, str(len(history(api, pk))))
        c.stock(before, after, 0)
        c.customer(before, after, 0)
        c.dashboard("sales", "Sales", before, after, 0)
        c.dashboard("profit", "Profit", before, after, 0, api_tol=0.1)
        c.dashboard("due_sale", "Due Sale", before, after, 0)
        c.treasury(before, after, 0)
        _attach("line before / after", {"before": {k: i0.get(k) for k in ("qty", "costAmount", "batches")},
                                        "after": {k: i1.get(k) for k in ("qty", "costAmount", "batches")}})
        c.finish()


# ================================================================================================================= refund after a price edit
@allure.epic("Sale")
@allure.feature("Sale Edit - refund after an edit")
class TestRefundAfterEdit:

    @allure.story("TC-SALE-SR-130: after a price edit (2 pcs Tk 50 -> Tk 40, paid 80) a return of 1 pc refunds Tk 40, the edited price - "
                  "not the original Tk 50: return screen, return document and Treasury / Cash Closer all show 40")
    @pytest.mark.integration
    def test_refund_uses_edited_price(self, page, sale, checkout, sale_record, sale_return, customers, default_config):
        default_config.apply({"stockQty": True})
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, price=40)
        edit.to_checkout().set_paid(80)
        _ok(*edit.update())
        assert api.sale(pk)["finalPrice"] == pytest.approx(80), "set-up: the price edit was not saved"
        before = take(page, sale, customers)
        ret = sale_return.open_from_record(sale_record.open(), 0)
        ret.set_return_qty(0, 1)
        preview = ret.refund_preview()
        ret.go_to_return_checkout()
        status, body = ret.complete_once()
        assert status is not None and status < 300, f"the return failed: {status} {body[:200]}"
        doc = body_json(body)
        after = take(page, sale, customers)
        c = Checks()
        c.true("return screen: Return to Customer Tk 40", preview == pytest.approx(40), f"preview {preview}")
        c.true("return document amount 40", float(doc.get("finalPrice") or 0) == pytest.approx(40), f"return finalPrice {doc.get('finalPrice')}")
        c.treasury(before, after, -40)
        c.dashboard("customer_return", "Customer Return", before, after, 40)
        c.finish()


# ================================================================================================================= cash day closed
@allure.epic("Sale")
@allure.feature("Sale Edit - closed cash day")
class TestClosedCashDay:

    @allure.story("TC-SALE-SR-131: editing a sale of an earlier, CLOSED cash day (Cash Closer: 'Only today can be edited') does not change "
                  "that day's closing; the money difference (+1 pc = +Tk price) lands in today's Cash Closer (rule to confirm); put back after")
    @pytest.mark.integration
    def test_edit_after_cash_day_closed(self, page, sale_record, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        today = dt.date.today()
        midnight = int(dt.datetime.combine(today, dt.time()).timestamp() * 1000)

        def open_range():
            sale_record.goto_ready(f"{sale_record.ROUTE}?size=50&from={midnight - 30 * 86_400_000}&to={midnight - 1}&page=1",
                                   sale_record.page.locator("main tbody tr.ant-table-row").first, state="visible", timeout=120_000)
            sale_record.page.wait_for_timeout(2_000)

        open_range()
        cands = [i for i in range(sale_record.row_count()) if sale_record.row(i).customer.lower().startswith("walk")
                 and sale_record.row(i).status == "Paid" and "1 item" in sale_record.row(i).raw]
        pk = s0 = None
        for i in cands[:6]:
            open_range()
            got = edit.open_from_record(sale_record, i)
            s = api.sale(got)
            it = s["items"][0]
            if it.get("productName") == PRODUCT and not it.get("returnedQty") and s.get("saleType") != "RETURN" \
                    and s["status"] not in ("CANCELLED", "CANCELED") and len(s.get("payments") or []) == 1:
                pk, s0 = got, s
                break
        if pk is None:
            pytest.skip("no plain one-payment walk-in TEST PRODUCT sale from an earlier day")
        day = dt.date.fromtimestamp(s0["createdAt"] / 1000).strftime("%d-%m-%Y")
        today_s = today.strftime("%d-%m-%Y")
        rows_of = lambda data: data.get("content", data) if isinstance(data, dict) else data  # noqa: E731
        old_day = lambda data: [e for e in rows_of(data) if e.get("date") == day]  # noqa: E731
        today_of = lambda data: [e for e in rows_of(data) if e.get("date") == today_s]  # noqa: E731
        closers0 = api.get(f"cash-closers/all/{PID}")
        if not old_day(closers0):
            pytest.skip(f"no Cash Closer entry for the sale's day {day} - nothing closed to compare")
        it0 = s0["items"][0]
        qty0, price = it0["qty"], it0["totalItemPrice"] / it0["qty"]
        try:
            edit.edit_line(0, qty=qty0 + 1)
            edit.to_checkout().set_paid(round(s0["paidAmount"] + price))
            status, body = edit.update()
            if status is None or status >= 400:
                allure.attach(f"the edit of a sale of a closed cash day is refused: {status} {str(body)[:200]}", "observed")
                return
            closers1 = api.get(f"cash-closers/all/{PID}")
            _attach("cash closers", {"day": day, "closed day before": old_day(closers0), "closed day after": old_day(closers1),
                                     "today before": today_of(closers0), "today after": today_of(closers1)})
            assert old_day(closers1) == old_day(closers0), f"the closed cash day {day} changed after editing one of its sales"
        finally:
            edit.open_by_id(pk)
            edit.edit_line(0, qty=qty0)
            edit.to_checkout().set_paid(s0["paidAmount"])
            edit.update()


# ================================================================================================================= races
@allure.epic("Sale")
@allure.feature("Sale Edit - races")
class TestRaces:

    @allure.story("TC-SALE-SR-132: an edit opened BEFORE a Pay Due and saved AFTER it (tab A: edit to 1 pc, paid box still 40; tab B: Pay "
                  "Due 30) keeps the Pay Due: payments total 70 and Treasury only +30 (the Pay Due); if saved, 1 pc and customer Advance 20; if refused as stale, 2 pcs and Due 30")
    @pytest.mark.integration
    def test_edit_racing_pay_due(self, page, sale, checkout, sale_record, customers, run_tag, default_config):
        default_config.apply({"stockQty": True})
        api, edit = SaleApi(page), SaleEditPage(page)
        name = f"QA SER RacePay {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        before = take(page, sale, customers, name)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout()                                             # tab A waits on the checkout with the old paid amount
        other = page.context.new_page()
        try:
            rec_b, cust_b = SaleRecordPage(other), CustomerPage(other)
            rec_b.open().open_row_action(0, "Pay Due")
            cust_b.fill_payment(30, "CASH")
            code, _, text = cust_b.confirm_payment()
            assert code is not None and code < 300, f"Pay Due in tab B failed: {text}"
        finally:
            other.close()
        status, body = edit.update(("Advance & Sale", "Due & Sale", "Profit & Sale", "Less & Sale"))
        s1 = api.sale(pk)
        after = take(page, sale, customers, name)
        live = [(p["paymentMethod"]["name"], p["amount"]) for p in s1["payments"] if not p.get("cancelled")]
        saved = status is not None and status < 300
        qty1 = _item(s1, PRODUCT)["qty"]
        _attach("tab A's update", {"status": status, "body": str(body)[:400], "qty after": qty1, "payments": live,
                                   "final": s1["finalPrice"], "due": s1.get("dueAmount"), "customer balance": after.cust_api})
        c = Checks()
        c.true("tab A's update answered", status is not None, str(body)[:200])
        c.true("payments total 70 (Pay Due kept)", sum(a for _, a in live) == pytest.approx(70), str(live))
        if saved:   # the stale edit went through: 1 pc = Tk 50, paid 70 -> Advance 20
            c.true("edit saved: line 1 pc", qty1 == 1, str(qty1))
            c.true("customer Advance 20", after.cust_api == pytest.approx(-20), f"balance {after.cust_api}")
        else:       # the stale edit was refused: the sale stays 2 pcs = Tk 100, paid 70 -> Due 30
            allure.attach(f"tab A's stale update was refused: {status} {str(body)[:300]}", "observed")
            c.true("refused edit: line still 2 pcs", qty1 == 2, str(qty1))
            c.true("customer Due 30", after.cust_api == pytest.approx(30), f"balance {after.cust_api}")
        c.treasury(before, after, 30)
        c.finish()

    @allure.story("TC-SALE-SR-133: an edit opened BEFORE a return and saved AFTER it (tab A: 2 -> 3 pcs; tab B: return 1 pc) is refused "
                  "('Return documents cannot be edited'); the sale keeps the return and its 2 pcs")
    @pytest.mark.integration
    def test_edit_racing_return(self, page, sale, checkout, sale_record, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        other = page.context.new_page()
        try:
            ret = SaleReturnPage(other).open_from_record(SaleRecordPage(other).open(), 0)
            ret.set_return_qty(0, 1).go_to_return_checkout()
            rs, rb = ret.complete_once()
            assert rs is not None and rs < 300, f"the return in tab B failed: {rs} {rb[:200]}"
        finally:
            other.close()
        status, body = edit.update()
        it = _item(api.sale(pk), PRODUCT)
        _attach("result", {"update": status, "body": str(body)[:300], "line": {k: it.get(k) for k in ("qty", "returnedQty")}})
        assert (status is None or status >= 400) and it["qty"] == 2 and it.get("returnedQty") == 1, \
            f"the stale edit was saved over the return ({status}): line {it['qty']} pcs, {it.get('returnedQty')} returned"


# ================================================================================================================= emptied batch
def _buy_boxes(page, run_tag, expiry, box_cost, boxes: int) -> float:
    """Buy ``boxes`` boxes of FEFO_PRODUCT as one batch; returns pieces per box."""
    inv = InventoryPage(page)
    InventoryPage.product_catalogue = [FEFO_PRODUCT]
    if not inv.soft_reset():
        inv.open("Default")
    if inv.cart_row_count():
        inv.clear_cart()
    flow = InventoryFlow(inv, run_tag)
    j = flow.fill_cart(Scenario("fefo-n", (LineSpec("P0", box_qty=boxes, btp_vat_per_box=box_cost, retail=SELL_PRICE,
                                                    wholesale=SELL_PRICE, expiry=expiry),)))
    co = flow.open_checkout(j)
    flow.pay(co, j, flow.oracle(j).final_price)
    flow.complete_and_open_details(co, j)
    return j.lines[0].qty_per_box


@allure.epic("Sale")
@allure.feature("Sale Edit - batches")
class TestEmptiedBatch:

    @allure.story("TC-SALE-SR-134: a piece given back by an edit goes back to the batch it came from even after a later sale emptied that "
                  "batch (sale A 2 pcs of the 3-pc early batch, sale B the last piece, A edited 2 -> 1): the next sale is costed at the "
                  "early batch again")
    def test_edit_down_into_emptied_batch(self, page, pharmacy, sale, checkout, sale_record, run_tag, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        default_config.apply({"stockQty": True, "outOfStockSale": True})
        _empty(page, run_tag, sale, checkout)
        _buy_boxes(page, run_tag, LATE, 240.0, 1)                       # late batch (dearer)
        qpb = _buy_boxes(page, run_tag, EARLY, 120.0, 3)                # early batch
        early_pcs = int(3 * qpb)
        if early_pcs < 3:
            pytest.skip(f"the early batch holds {early_pcs} pcs; 3 are needed")
        _sell(sale, checkout, 2)                                        # sale A: 2 pcs of the early batch
        pk_a = edit.open_from_record(sale_record.open())
        line_a = _item(api.sale(pk_a), FEFO_PRODUCT)
        _sell(sale, checkout, early_pcs - 2)                            # sale B: empties the early batch
        edit.open_from_record(sale_record.open(), 1)                    # sale A is now the second row
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(SELL_PRICE)
        _ok(*edit.update())
        _sell(sale, checkout, 1)                                        # the next sale should take the returned piece
        nxt = api.sale(edit.open_from_record(sale_record.open()))
        cost = float(_item(nxt, FEFO_PRODUCT)["costAmount"])
        early_cost = 120.0 / qpb
        _attach("batches", {"sale A before": line_a.get("batches"), "next sale": _item(nxt, FEFO_PRODUCT).get("batches")})
        assert cost == pytest.approx(early_cost, abs=0.02), f"the next piece cost {cost}, expected the early batch's {early_cost:.2f}"


# ================================================================================================================= stored script
@allure.epic("Sale")
@allure.feature("Sale Edit - stored script injection")
class TestStoredScript:

    @allure.story("TC-SALE-SR-135: script text saved by an edit in the walk-in detail and the note is shown as plain text and never runs: "
                  "Sale Record, View Details, Sale Edit History and Edit Sale")
    @pytest.mark.security
    def test_script_in_edit_text_fields(self, page, sale, checkout, sale_record, default_config):
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        body = _capture_update(edit, sale_record, 3, 150)
        body["walkInCustomerDetail"], body["note"] = XSS, XSS
        status, text = _put(api, pk, body)
        assert status < 300, f"set-up: the edit with text fields failed: {status} {text[:200]}"
        page.evaluate("() => { window.__qa_xss = undefined; }")
        ran = {}
        sale_record.open()
        ran["Sale Record"] = page.evaluate("() => window.__qa_xss")
        sale_record.open_details(0)
        ran["View Details"] = page.evaluate("() => window.__qa_xss")
        page.keyboard.press("Escape")
        sale_record.open().open_row_action(0, "Sale Edit History")
        page.wait_for_timeout(3_000)
        heads = page.locator("[role=dialog]:visible div[style*='cursor: pointer']")
        if heads.count():
            heads.first.locator("svg").last.click()
            page.wait_for_timeout(1_500)
        ran["Sale Edit History"] = page.evaluate("() => window.__qa_xss")
        page.keyboard.press("Escape")
        edit.open_by_id(pk)
        edit.to_checkout()
        ran["Edit Sale Checkout"] = page.evaluate("() => window.__qa_xss")
        saved = api.sale(pk)
        _attach("result", {"ran": ran, "walkInCustomerDetail": saved.get("walkInCustomerDetail"), "note": saved.get("note")})
        assert not any(ran.values()), f"the injected script ran on: {[k for k, v in ran.items() if v]}"


# ================================================================================================================= huge price typed on screens
HUGE = {"typo-5crore": 50_000_000, "price-1e12": 10 ** 12}
_PRICE = "#retailPrice, #retailPricePerBox, main input[id*='rice' i]:visible"
_ERR = ".ant-form-item-explain-error:visible, .ant-message-notice:visible, .ant-notification-notice:visible"


def _errors(page) -> list[str]:
    return [t.strip() for t in page.locator(_ERR).all_inner_texts() if t.strip()]


@allure.epic("Sale")
@allure.feature("Sale Edit - server-side checks")
class TestScreenPriceLimit:
    """Follow-up to BUG-SALE-107: is a huge unit price reachable from the SCREENS (a typing mistake), not only by a hand-made API call?
    A sale the screen manages to save is cancelled straight away."""

    @allure.story("TC-SALE-SR-136: a huge unit price TYPED on the POS (Tk 5 crore - extra zeros - and Tk 10^12, 1 pc) is refused or "
                  "blocked before Complete Sale; a sale that is saved is cancelled at once")
    @pytest.mark.negative
    @pytest.mark.parametrize("case", list(HUGE), ids=list(HUGE))
    def test_pos_huge_price(self, page, sale, checkout, sale_record, case, default_config):
        price = HUGE[case]
        sale.open()
        sale.select_product(term(PRODUCT), named=PRODUCT)
        sale.set_unit("pc")
        sale.qty_input.fill("1")
        sale.page.locator(_PRICE).first.fill(str(price))
        page.wait_for_timeout(800)
        shown = sale.page.locator(_PRICE).first.input_value()
        form_errors = _errors(page)
        sale.add_btn.click()
        page.wait_for_timeout(1_500)
        obs = {"typed": price, "price box shows": shown, "form errors": form_errors, "cart lines": sale.cart_count(),
               "cart total": sale.cart_total()}
        saved, status, body = False, None, ""
        if sale.cart_count() and not sale.checkout_blocked(1_500):
            sale.go_to_checkout()
            checkout.set_paid(price)
            status, body = checkout.complete_once()
            obs.update({"complete status": status, "body": str(body)[:300], "checkout errors": _errors(page)})
            if status is not None and status < 300:
                saved = True
                doc = body_json(body)
                obs["saved final price"] = doc.get("finalPrice")
                top = sale_record.open().top_row()
                if top.sale_id.lstrip("#") == doc.get("saleNumber"):
                    sale_record.cancel_row(0)
                    obs["cancelled"] = doc.get("saleNumber")
        else:
            obs["checkout"] = "blocked or empty cart"
            sale.clear_cart()
        _attach("POS huge price", obs)
        assert not saved, f"POS: a unit price of Tk {price:,} typed on the screen was SAVED (sale {obs.get('cancelled')}, cancelled): {obs}"

    @allure.story("TC-SALE-SR-137: a huge unit price TYPED on Edit Sale (Tk 5 crore and Tk 10^12 on a 1 pc Tk 50 sale) is refused or "
                  "blocked before Update Sale; a sale that is saved is cancelled at once")
    @pytest.mark.negative
    @pytest.mark.parametrize("case", list(HUGE), ids=list(HUGE))
    def test_edit_huge_price(self, page, sale, checkout, sale_record, case, default_config):
        price = HUGE[case]
        api, edit = SaleApi(page), SaleEditPage(page)
        pk = make_sale(sale, checkout, qty=1, price=50)["id"]
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit._action(0, 0).click()
        edit.qty_input.wait_for(state="visible", timeout=15_000)
        page.wait_for_timeout(1_500)
        box = page.locator(_PRICE).first
        box.fill(str(price))
        page.wait_for_timeout(800)
        obs = {"typed": price, "price box shows": box.input_value(), "form errors": _errors(page)}
        page.get_by_role("button", name="Save Changes").click()
        page.wait_for_timeout(2_000)
        obs["errors after Save Changes"] = _errors(page)
        status = None
        try:
            edit.to_checkout().set_paid(price)
            status, body = edit.update()
            obs.update({"update status": status, "body": str(body)[:300]})
        except Exception as exc:                                    # noqa: BLE001 - a blocked screen is a pass; record why
            obs["blocked"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        saved = _cancel_if_changed(sale_record, api, pk, before)
        obs["saved and then cancelled"] = saved
        if saved:
            obs["final after"] = api.sale(pk)["finalPrice"]
        _attach("Edit Sale huge price", obs)
        assert not saved, f"Edit Sale: a unit price of Tk {price:,} typed on the screen was SAVED (cancelled): {obs}"
