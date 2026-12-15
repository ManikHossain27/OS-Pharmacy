"""Sale Edit - remaining edge cases (SR-110..SR-124): edit after a return, another pharmacy's sale, input validation on the edit screen,
the receipt after an edit, batches (FEFO spill and expired batch), Wholesale mode, a deactivated customer, an older sale, a failed update,
a large sale and accessible names. Edit after Pay Due, Advance and account (CARD / BANK / MFS) effects are in
tests/sale/stock/test_edit_reconciliation.py.

Every test makes its own sale (TEST PRODUCT at Tk 50 unless stated) except SR-121 (an existing sale from an earlier day, restored after).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail; 'rule to confirm' marks a product-owner question.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import zlib

import allure
import pytest

from config.settings import settings
from pages.sale.sale_edit_history_page import history, raw_call
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale
from tests.sale.stock.test_fefo_batches import (  # noqa: F401  (batches is a fixture)
    BOX_COST_1, BOX_COST_2, FEFO_PRODUCT, LATE, SELL_PRICE, _buy, _empty, _sell, _top_cost, batches)

pytestmark = [pytest.mark.sale, pytest.mark.regression]

PID = settings.pharmacy_id
OTHER_PHARMACY = "598" if PID != "598" else "602"


def _ok(status, body) -> dict:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"
    return body_json(body)


def _item(sale: dict, name: str) -> dict | None:
    return next((i for i in sale.get("items", []) if i.get("productName") == name), None)


def _attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str)[:20_000], name, allure.attachment_type.JSON)


def _return(sale_record, sale_return, qty: int) -> None:
    ret = sale_return.open_from_record(sale_record.open(), 0)
    ret.set_return_qty(0, qty).go_to_return_checkout()
    status, body = ret.complete_once()
    assert status is not None and status < 300, f"set-up return failed: {status} {body[:200]}"


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


# ================================================================================================================= edit after a return
@allure.epic("Sale")
@allure.feature("Sale Edit - after a return")
class TestEditAfterReturn:

    @allure.story("TC-SALE-SR-110: a sale of 3 pcs with 2 returned cannot be edited below the returned quantity (to 1 pc): refused, the sale "
                  "keeps 3 pcs with 2 returned (or Edit Sale is not offered after a return)")
    def test_edit_below_returned_refused(self, sale, checkout, sale_record, sale_return, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=3, price=50)["id"]
        _return(sale_record, sale_return, 2)
        before = api.sale(pk)
        if not sale_record.open().action_enabled(0, "Edit Sale"):
            allure.attach("Edit Sale is disabled for a sale with a return", "observed")
            return
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        status = None
        if not edit.save_blocked():
            edit.to_checkout().set_paid(50)
            status, body = edit.update()
        after = api.sale(pk)
        it0, it1 = _item(before, PRODUCT), _item(after, PRODUCT)
        _attach("line before / after", {"before": {k: it0.get(k) for k in ("qty", "returnedQty")}, "after": {k: it1.get(k) for k in ("qty", "returnedQty")},
                                        "update status": status})
        assert (it1["qty"], it1.get("returnedQty")) == (it0["qty"], it0.get("returnedQty")), \
            f"the line went from {it0['qty']} pcs ({it0.get('returnedQty')} returned) to {it1['qty']} pcs ({it1.get('returnedQty')} returned)"

    @allure.story("TC-SALE-SR-111: a sale with a return (3 pcs, 1 returned): the server refuses its edit ('Return documents cannot be "
                  "edited'), so Edit Sale is not offered for it - the user is not let through the whole edit to be refused at Update Sale; "
                  "if the edit is allowed, 3 -> 4 pcs takes exactly 1 more piece and keeps the returned piece on record")
    def test_edit_up_after_return(self, sale, checkout, sale_record, sale_return, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=3, price=50)["id"]
        _return(sale_record, sale_return, 1)
        before = api.sale(pk)
        if not sale_record.open().action_enabled(0, "Edit Sale"):
            return                                                       # not offered: consistent with the server's rule
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=4)
        edit.to_checkout().set_paid(150)
        status, body = edit.update()
        after = api.sale(pk)
        if status is None or status >= 400:
            assert _item(after, PRODUCT)["qty"] == 3, "the update was refused but the sale changed"
            pytest.fail(f"Edit Sale is offered for a sale with a return, but Update Sale is then refused ({status}: "
                        f"{(body_json(body) or {}).get('message') or str(body)[:160]}) - the user's edit is lost at the last step")
        it0, it1 = _item(before, PRODUCT), _item(after, PRODUCT)
        stock0, stock1 = float(it0["pharmacyProduct"]["quantity"]), float(it1["pharmacyProduct"]["quantity"])
        _attach("before / after", {"qty": (it0["qty"], it1["qty"]), "returnedQty": (it0.get("returnedQty"), it1.get("returnedQty")),
                                   "stock": (stock0, stock1), "final": (before["finalPrice"], after["finalPrice"])})
        problems = []
        if it1["qty"] != 4:
            problems.append(f"line qty {it1['qty']}, expected 4")
        if it1.get("returnedQty") != it0.get("returnedQty"):
            problems.append(f"returned qty {it0.get('returnedQty')} -> {it1.get('returnedQty')}")
        if stock1 != stock0 - 1:
            problems.append(f"stock {stock0:g} -> {stock1:g}, expected one piece less")
        assert not problems, "; ".join(problems)


# ================================================================================================================= another pharmacy's sale
@allure.epic("Sale")
@allure.feature("Sale Edit - pharmacy isolation")
class TestOtherPharmacySale:

    @staticmethod
    def _other_sale(api) -> dict:
        status, _ = raw_call(api, "GET", f"sales/{OTHER_PHARMACY}?page=0&size=1")
        if status != 200:
            pytest.skip(f"no access to pharmacy {OTHER_PHARMACY}'s sales ({status})")
        content = api.get(f"sales/{OTHER_PHARMACY}?page=0&size=1").get("content") or []      # full body (raw_call cuts it at 2000 chars)
        if not content:
            pytest.skip(f"pharmacy {OTHER_PHARMACY} has no sale to use")
        return content[0]

    @allure.story("TC-SALE-SR-112: with this pharmacy selected, another pharmacy's sale cannot be read or updated through this pharmacy's "
                  "path: GET sales/id/{other}/{this} and PUT sales/update/{other}/{this} are refused (403 / 404) and the other sale is unchanged")
    @pytest.mark.security
    def test_other_pharmacy_sale_api(self, sale_record, api, default_config):
        sale_record.open()
        other = self._other_sale(api)
        oid, number = other["id"], other.get("saleNumber")
        get_status, get_body = raw_call(api, "GET", f"sales/id/{oid}/{PID}")
        put_status, put_body = raw_call(api, "PUT", f"sales/update/{oid}/{PID}", "{}")
        after = api.get(f"sales/id/{oid}/{OTHER_PHARMACY}")
        _attach("responses", {"GET": [get_status, get_body[:300]], "PUT": [put_status, put_body[:300]]})
        problems = []
        if get_status not in (403, 404) or (number and number in get_body):
            problems.append(f"GET through pharmacy {PID} answers {get_status} {get_body[:120]!r}")
        refused = put_status in (403, 404) or (put_status == 400 and re.search(r"not found|pharmacy|access", put_body, re.I))
        if not refused:
            problems.append(f"PUT through pharmacy {PID} answers {put_status} {put_body[:160]!r} (not refused for the pharmacy)")
        if after.get("updatedAt") != other.get("updatedAt"):
            problems.append(f"the other pharmacy's sale changed: updatedAt {other.get('updatedAt')} -> {after.get('updatedAt')}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-SR-113: opening /sale/edit/{id} of another pharmacy's sale while this pharmacy is selected does not load that "
                  "sale's lines for editing")
    @pytest.mark.security
    def test_other_pharmacy_sale_edit_screen(self, page, sale_record, api, default_config):
        sale_record.open()
        other = self._other_sale(api)
        page.goto(f"/sale/edit/{other['id']}")
        page.wait_for_timeout(15_000)
        rows = page.locator("main tbody tr.ant-table-row").count()
        text = page.locator("main").inner_text()
        full = api.get(f"sales/id/{other['id']}/{OTHER_PHARMACY}")          # the list entry carries no items
        names = [i.get("productName") for i in (full.get("items") or []) if i.get("productName")]
        shown = [n for n in names if n and n in text]
        _attach("screen", {"rows": rows, "shown product names": shown, "text": text[:500]})
        assert not (rows and shown), f"pharmacy {OTHER_PHARMACY}'s sale {other.get('saleNumber')} opened for editing with lines {shown}"


# ================================================================================================================= input validation
@allure.epic("Sale")
@allure.feature("Sale Edit - input validation")
class TestEditValidation:

    @allure.story("TC-SALE-SR-114: invalid values on an edited line are refused and the sale is unchanged (2 pcs, Tk 100): quantity 0.5 / "
                  "-1 / 99999999, price 0 / -5, line discount 101 % / -1 %")
    @pytest.mark.negative
    @pytest.mark.parametrize("field, value", [("qty", 0.5), ("qty", -1), ("qty", 99999999), ("price", 0), ("price", -5),
                                              ("discount_pct", 101), ("discount_pct", -1)],
                             ids=["qty-0.5", "qty-neg", "qty-huge", "price-0", "price-neg", "disc-101", "disc-neg"])
    def test_invalid_line_values_refused(self, sale, checkout, sale_record, edit, api, default_config, field, value):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, **{field: value})
        status, body = None, ""
        if not edit.save_blocked():
            edit.to_checkout()
            status, body = edit.update()
        s = api.sale(pk)
        it = _item(s, PRODUCT)
        line = {"qty": it["qty"], "retailPrice": it.get("retailPrice"), "discountValue": it.get("discountValue"), "final": s["finalPrice"]}
        _attach("after", {"update": status, "line": line})
        assert it["qty"] == 2 and s["finalPrice"] == pytest.approx(100), f"{field} = {value} was saved ({status}): {line}"


# ================================================================================================================= receipt
def _pdf_text(raw: bytes) -> str:
    """Text strings of a PDF's content streams (Tj / TJ literal strings); '' when the text is not stored as plain strings."""
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        for block in re.findall(rb"BT(.*?)ET", data, re.S):
            chunks += [s[1:-1] for s in re.findall(rb"\((?:\\.|[^\\()])*\)", block)]
    return " ".join(c.decode("latin1") for c in chunks)


@allure.epic("Sale")
@allure.feature("Sale Edit - receipt")
class TestReceiptAfterEdit:

    @allure.story("TC-SALE-SR-115: Print Receipt after an edit (2 -> 3 pcs, Tk 150) shows the edited quantity and amount, not the original")
    def test_receipt_shows_edited_sale(self, page, sale, checkout, sale_record, edit, api, default_config):
        created = make_sale(sale, checkout, qty=2, price=50)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        urls = []
        handler = lambda r: urls.append(r.url) if "pdf" in (r.headers.get("content-type") or "") else None   # noqa: E731
        page.on("response", handler)
        try:
            sale_record.open().open_details(0)
            page.locator("[role=dialog]:visible").last.get_by_text("Print Receipt").first.click()
            page.wait_for_timeout(8_000)
        finally:
            page.remove_listener("response", handler)
        assert urls, "Print Receipt produced no PDF"
        b64 = page.evaluate("""async (u) => { const r = await fetch(u); const by = new Uint8Array(await r.arrayBuffer());
            let s = ''; for (let i = 0; i < by.length; i++) s += String.fromCharCode(by[i]); return btoa(s); }""", urls[0])
        text = _pdf_text(base64.b64decode(b64))
        allure.attach(text[:5000], "receipt text", allure.attachment_type.TEXT)
        if not re.search(r"[A-Za-z]{3}", text):
            pytest.skip("the receipt PDF stores its text as glyph codes, not readable strings: check the receipt by eye")
        number = created.get("saleNumber", "")
        problems = []
        if number and number not in text.replace(" ", ""):
            problems.append(f"sale number {number} not on the receipt")
        if not re.search(r"\b150(\.00)?\b", text):
            problems.append("the edited total 150 is not on the receipt")
        if re.search(r"\b100(\.00)?\b", text) and not re.search(r"\b150(\.00)?\b", text):
            problems.append("the receipt shows the original 100")
        assert not problems, f"{problems}: {text[:400]!r}"


# ================================================================================================================= batches
@allure.epic("Sale")
@allure.feature("Sale Edit - batches")
class TestEditBatches:

    @allure.story("TC-SALE-SR-116: an edit that raises the quantity past the first batch (sale = all of batch 1, edited +1) takes the extra "
                  "piece from batch 2 at batch 2's cost (FEFO)")
    def test_edit_spills_into_next_batch(self, batches, sale, checkout, sale_record, edit):  # noqa: F811
        _sell(sale, checkout, int(batches.pcs1))
        qty = int(batches.pcs1) + 1
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=qty)
        edit.to_checkout().set_paid(qty * SELL_PRICE)
        _ok(*edit.update())
        want = batches.pcs1 * batches.cost1 + batches.cost2
        assert _top_cost(sale_record) == pytest.approx(want, abs=0.05), f"edited line cost, expected {want:.2f} (FEFO)"

    @allure.story("TC-SALE-SR-117: an edit that raises the quantity does not take the extra piece from an expired batch (active batch "
                  "costed, expired batch skipped)")
    @allure.issue("BUG-SALE-030")
    def test_edit_skips_expired_batch(self, page, pharmacy, sale, checkout, sale_record, edit, api, run_tag, default_config):
        default_config.apply({"stockQty": True, "outOfStockSale": True})
        _empty(page, run_tag, sale, checkout)
        qpb = _buy(page, run_tag, LATE, BOX_COST_2)                     # active batch
        _sell(sale, checkout, 1)
        _buy(page, run_tag, (15, "Jan", 2025), BOX_COST_1)              # expired batch, bought after the sale
        pk = edit.open_from_record(sale_record.open())
        before = _item(api.sale(pk), FEFO_PRODUCT)
        edit.edit_line(0, qty=2)
        edit.to_checkout().set_paid(2 * SELL_PRICE)
        _ok(*edit.update())
        line = _item(api.sale(pk), FEFO_PRODUCT)                         # the line's batches from the API
        _attach("line before / after", {"before": {k: before.get(k) for k in ("qty", "costAmount", "batches")},
                                        "after": {k: line.get(k) for k in ("qty", "costAmount", "batches")}})
        # the active batch may hold a single piece (1 pc a box): then the extra piece has no valid stock and, with Out of Stock Sale ON,
        # is sold without a batch (cost pending). What must never happen is a piece taken from the expired batch.
        known = {b["stockBatchId"] for b in before.get("batches", []) if b.get("stockBatchId")}
        active_left = qpb - 1
        new = [b for b in line.get("batches", []) if b.get("stockBatchId") and b["stockBatchId"] not in known]
        assert line["qty"] == 2, f"edited line qty {line['qty']}"
        if active_left < 1:
            assert not new, f"the extra piece was taken from a batch bought after the sale - the expired one: {new}"
        else:
            want = 2 * BOX_COST_2 / qpb
            assert float(line["costAmount"]) == pytest.approx(want, abs=0.05), \
                f"edited line costs {line['costAmount']}, expected {want:.2f} (active batch; the expired batch costs {BOX_COST_1 / qpb:.2f} a piece)"


# ================================================================================================================= wholesale
@allure.epic("Sale")
@allure.feature("Sale Edit - Wholesale mode")
class TestEditWholesale:

    @allure.story("TC-SALE-SR-118: a Wholesale-mode sale (2 pcs at the wholesale price) edited to 3 pcs stays WHOLESALE and bills 3 x the "
                  "wholesale price")
    def test_wholesale_sale_edit(self, sale, checkout, sale_record, edit, api, default_config):
        default_config.apply({"retail": False})
        created = make_sale(sale, checkout, qty=2, price=None)
        pk, unit = created["id"], created["finalPrice"] / 2
        s0 = api.sale(pk)
        assert s0["saleMode"] == "WHOLESALE", f"set-up: the sale was made in {s0['saleMode']} mode"
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(round(3 * unit))
        _ok(*edit.update())
        s1 = api.sale(pk)
        assert s1["saleMode"] == "WHOLESALE" and s1["totalPrice"] == pytest.approx(3 * unit, abs=0.01), \
            f"mode {s1['saleMode']}, total {s1['totalPrice']} (3 x wholesale {unit:g} = {3 * unit:g})"


# ================================================================================================================= deactivated customer
def _set_customer_active(customers, name: str, active: bool) -> None:
    """Customer List > row menu > Edit > Status switch > Confirm Edit Customer."""
    page = customers.page
    customers.open().search(name)
    customers.row(name).locator(".ant-dropdown-trigger, button").last.click()
    page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="Edit").first.click()
    switch = page.locator("[role=dialog]:visible #active")
    switch.wait_for(state="visible", timeout=30_000)
    if (switch.get_attribute("aria-checked") == "true") != active:
        switch.click()
    page.get_by_role("button", name="Confirm Edit Customer").click()
    page.wait_for_timeout(3_000)


@allure.epic("Sale")
@allure.feature("Sale Edit - deactivated customer")
class TestEditDeactivatedCustomer:

    @allure.story("TC-SALE-SR-119: a Due sale of a customer who was deactivated afterwards: editing it (2 -> 1 pc, paid 40 kept) either is "
                  "refused with a message, or is saved AND the customer's Due follows (60 -> 10) - rule to confirm")
    def test_edit_sale_of_deactivated_customer(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SEG Inact {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        _set_customer_active(customers, name, False)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(40)
        status, body = edit.update("Due & Sale")
        s = api.sale(pk)
        cust = s.get("customer") or {}
        _attach("result", {"update": status, "body": str(body)[:300], "due": s["dueAmount"], "customer": cust})
        if status is None or status >= 400:
            assert _item(s, PRODUCT)["qty"] == 2, "the edit was refused but the sale changed"
            return
        balance = cust.get("balance")
        if balance is None:
            balance = customers.record(name).get("balance")
        assert s["dueAmount"] == pytest.approx(10) and float(balance) == pytest.approx(10), \
            f"the edit was saved but sale Due {s['dueAmount']}, customer balance {balance} (expected 10 / 10)"


# ================================================================================================================= older sale
@allure.epic("Sale")
@allure.feature("Sale Edit - older sale")
class TestEditOlderSale:

    @allure.story("TC-SALE-SR-120: every edit keeps the sale's own date (createdAt) and stamps updatedAt / updatedBy: a sale edited today "
                  "keeps its creation time")
    def test_edit_keeps_sale_date(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        s0 = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        s1 = api.sale(pk)
        assert s1["createdAt"] == s0["createdAt"], f"createdAt {s0['createdAt']} -> {s1['createdAt']}"
        assert (s1.get("updatedAt") or 0) > (s0.get("updatedAt") or 0), f"updatedAt {s0.get('updatedAt')} -> {s1.get('updatedAt')}"
        assert (s1.get("updatedBy") or {}).get("email", "").lower() == settings.login_phone.lower(), s1.get("updatedBy")

    @allure.story("TC-SALE-SR-121: a walk-in sale from an earlier day can be edited (rule to confirm) and keeps its own date: it does not "
                  "move to today in Sale Record; the edit is logged; the sale is put back afterwards")
    def test_older_sale_keeps_its_day(self, page, sale_record, edit, api, default_config):
        today = dt.date.today().strftime("%d %b %Y")
        midnight = int(dt.datetime.combine(dt.date.today(), dt.time()).timestamp() * 1000)      # today has 80+ sales: list up to yesterday

        def open_range():
            sale_record.goto_ready(f"{sale_record.ROUTE}?size=50&from={midnight - 30 * 86_400_000}&to={midnight - 1}&page=1",
                                   sale_record.page.locator("main tbody tr.ant-table-row").first, state="visible", timeout=120_000)
            sale_record.page.wait_for_timeout(2_000)

        open_range()
        candidates = [i for i in range(sale_record.row_count()) if today not in sale_record.row(i).raw
                      and sale_record.row(i).customer.lower().startswith("walk") and sale_record.row(i).status == "Paid"
                      and "1 item" in sale_record.row(i).raw]
        pk = s0 = None
        for i in candidates[:6]:                                           # the first plain TEST PRODUCT sale among them
            open_range()
            if not sale_record.action_enabled(i, "Edit Sale"):
                allure.attach("Edit Sale is disabled for a sale from an earlier day", "observed")
                return
            open_range()
            got = edit.open_from_record(sale_record, i)
            s = api.sale(got)
            it = s["items"][0]
            if it.get("productName") == PRODUCT and not it.get("returnedQty") and s["status"] not in ("CANCELLED", "CANCELED") \
                    and s.get("saleType") != "RETURN":                    # Sale Record also lists return documents (not editable)
                pk, s0 = got, s
                break
        if pk is None:
            pytest.skip(f"no plain {PRODUCT} walk-in sale among the first {min(len(candidates), 6)} earlier-day candidates")
        it0 = s0["items"][0]
        qty0, price = it0["qty"], it0["totalItemPrice"] / it0["qty"]
        n0 = len(history(api, pk))
        try:
            edit.edit_line(0, qty=qty0 + 1)
            edit.to_checkout().set_paid(round((qty0 + 1) * price))
            _ok(*edit.update())
            s1 = api.sale(pk)
            top = sale_record.open().top_row()
            problems = []
            if s1["createdAt"] != s0["createdAt"]:
                problems.append(f"createdAt {s0['createdAt']} -> {s1['createdAt']}")
            if top.sale_id.lstrip("#") == s0["saleNumber"]:
                problems.append("the earlier sale now heads today's Sale Record")
            if len(history(api, pk)) != n0 + 1:
                problems.append("the edit is not in its history")
            assert not problems, "; ".join(problems)
        finally:                                                           # put the earlier sale back as it was
            edit.open_by_id(pk)
            edit.edit_line(0, qty=qty0)
            edit.to_checkout().set_paid(s0["paidAmount"])
            edit.update()


# ================================================================================================================= failed update
@allure.epic("Sale")
@allure.feature("Sale Edit - failed update")
class TestFailedUpdate:

    @allure.story("TC-SALE-SR-122: when Update Sale fails (server error 500), the user sees an error, stays on the edit checkout, the sale "
                  "and its history are unchanged; a second Update Sale then saves once")
    @pytest.mark.negative
    def test_server_error_on_update(self, page, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        hits = []

        def fail(route):
            hits.append(route.request.url)
            route.fulfill(status=500, content_type="application/json",
                          body='{"message":"Internal server error (test)","errors":["Unexpected error occurred."]}')

        page.route("**/sales/update/**", fail)
        try:
            status, msg = edit.update()
            page.wait_for_timeout(2_000)
            stayed = "/sale/edit/checkout/" in page.url
            seen = " | ".join(edit.toast_messages() + edit.form_errors())
        finally:
            page.unroute("**/sales/update/**", fail)
        problems = []
        if not hits:
            problems.append("Update Sale sent no request")
        if not stayed:
            problems.append(f"the page left the edit checkout after the error: {page.url}")
        if not re.search(r"error|fail|wrong|try again", seen + str(msg), re.I):
            problems.append(f"no error shown to the user (toasts {seen!r})")
        if _item(api.sale(pk), PRODUCT)["qty"] != 2 or history(api, pk):
            problems.append("the sale or its history changed although the update failed")
        if stayed:
            _ok(*edit.update())
            if _item(api.sale(pk), PRODUCT)["qty"] != 3 or len(history(api, pk)) != 1:
                problems.append(f"the retry: qty {_item(api.sale(pk), PRODUCT)['qty']}, history {len(history(api, pk))} entries (expected 3 / 1)")
        assert not problems, "; ".join(problems)


# ================================================================================================================= large sale
@allure.epic("Sale")
@allure.feature("Sale Edit - large sale")
class TestLargeSale:

    @allure.story("TC-SALE-SR-123: a sale of 10+ different products edited (every line +1) saves every line, within 30 s, and the bill is "
                  "the sum of the lines (needs QA_BULK_PRODUCTS: 10+ stocked products with a price)")
    @pytest.mark.slow
    def test_large_sale_edit(self, sale, checkout, sale_record, edit, api, default_config):
        names = [n.strip() for n in os.getenv("QA_BULK_PRODUCTS", "").split(",") if n.strip()]
        if len(names) < 10:
            pytest.skip("set QA_BULK_PRODUCTS to 10 or more stocked products (comma-separated) to run the large-sale edit")
        price = 10
        sale.open()
        sale.clear_cart()
        for n in names:
            sale.add_line(term(n), 1, price=price, named=n)
        sale.go_to_checkout()
        checkout.set_paid(len(names) * price)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        pk = body_json(body)["id"]
        edit.open_from_record(sale_record.open())
        for i in range(edit.line_count()):
            edit.edit_line(i, qty=2)
        edit.to_checkout().set_paid(2 * len(names) * price)
        import time
        t0 = time.time()
        _ok(*edit.update())
        took = time.time() - t0
        s = api.sale(pk)
        qtys = [i["qty"] for i in s["items"]]
        assert all(q == 2 for q in qtys) and len(qtys) == len(names), f"lines after the edit: {qtys}"
        assert s["finalPrice"] == pytest.approx(2 * len(names) * price), s["finalPrice"]
        assert took < 30, f"Update Sale took {took:.1f}s"


# ================================================================================================================= accessibility
_UNNAMED_JS = """() => {
    const out = [];
    document.querySelectorAll('main input:not([type=hidden]), main textarea, main [role=combobox], main button').forEach(el => {
        if (!el.offsetParent) return;
        const lab = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
        const wrapped = el.closest('label');
        const text = el.tagName === 'BUTTON' ? el.innerText.trim() : '';
        const name = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title || text
            || (lab && lab.innerText.trim()) || (wrapped && wrapped.innerText.trim());
        if (!name) out.push(el.tagName.toLowerCase() + (el.type ? '[' + el.type + ']' : '') + '#' + (el.id || el.placeholder || el.className.slice(0, 30)));
    });
    return out; }"""


@allure.epic("Sale")
@allure.feature("Sale Edit - accessibility")
class TestEditAccessibility:

    @allure.story("TC-SALE-SR-124: every visible control on Edit Sale (cart, line form) and Edit Sale Checkout has an accessible name "
                  "(label, aria-label or text)")
    @allure.issue("BUG-SALE-033")
    @pytest.mark.ui
    def test_edit_screens_have_accessible_names(self, sale, checkout, sale_record, edit, default_config):
        make_sale(sale, checkout, qty=2, price=50)
        edit.open_from_record(sale_record.open())
        cart = edit.page.evaluate(_UNNAMED_JS)
        edit.to_checkout()
        co = edit.page.evaluate(_UNNAMED_JS)
        _attach("unnamed controls", {"Edit Sale": cart, "Edit Sale Checkout": co})
        assert not cart and not co, f"unnamed controls - Edit Sale: {cart[:8]}; Edit Sale Checkout: {co[:8]}"
