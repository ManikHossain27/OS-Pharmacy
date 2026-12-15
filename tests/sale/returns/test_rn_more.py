"""Sale Return, cases missing from the first pass (2026-12-14): which sales can be returned, safety of the API, the No Invoice form rules of
2026-12-13, the checkout page, and the Sale Return Record tiles, menus and receipt. TC-SALE-RN-230..263."""
from __future__ import annotations

import datetime as dt
import json
import os
import re

import allure
import pytest

from config import settings
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, attach, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression]
OTHER = {"602": "604", "604": "602"}                                # the second QA pharmacy of the same owner
LIVE = ("ACTIVE", "RETURNED", "PARTIALLY_RETURNED")


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def refused(res, why: str = ""):
    assert 400 <= res[0] < 500, f"{why or 'must be refused (4xx)'}: {res[0]} {str(res[1])[:250]}"


def returns(rt) -> list[dict]:
    return rt.api.get(f"sales/{PID}?page=0&size=1000&saleType=RETURN")["content"]


def any_return(rt, *status) -> dict:
    hit = next((r for r in returns(rt) if r["status"] in status), None)
    if hit is None:
        pytest.skip(f"Blocked: this pharmacy has no return with status {status}")
    return hit


@allure.epic("Sale")
@allure.feature("Sale Return - kinds of sale")
class TestKindsOfSale:

    @allure.story("TC-SALE-RN-230: a sale edited from 2 to 3 pcs: all 3 can be returned, Tk 150 back, stock +3")
    def test_edited_sale(self, rt, page):
        from pages.sale.sale_edit_page import SaleEditPage
        s = rt.sell()
        edit = SaleEditPage(page).open_by_id(s["id"])
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        st, body = edit.update()
        assert st is not None and st < 300, f"set-up edit failed: {st} {body[:200]}"
        s = rt.sale(s["id"])
        b = rt.snap()
        ok(rt.ret(s, [3], refunds=[("CASH", 150)]))
        expect(b, rt.snap(), {"acct CASH": -150, f"stock {TP}": 3})

    @allure.story("TC-SALE-RN-231: a Due sale whose Due was collected later is a paid sale: return 1 pc, Tk 50 cash back, balance stays 0")
    def test_due_collected_later(self, rt, cust):
        c = cust("collected")
        s = rt.sell(customer=c, paid=0, settle="DUE")
        ok(rt.call("POST", f"customer-payments/create/{c}/{PID}", {"customerId": c, "paymentType": "PAYMENT", "amount": 100,
                                                                    "paymentMethod": {"id": rt.method_id("CASH")}, "note": "QA return"}))
        assert rt.customer(c) == 0, f"set-up: the Due was not cleared, balance {rt.customer(c)}"
        b = rt.snap(c)
        ok(rt.ret(rt.sale(s["id"]), [1], refunds=[("CASH", 50)]))
        expect(b, rt.snap(c), {"acct CASH": -50, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-232: a sale still waiting for the cashier (Separate Cashier ON) cannot be returned")
    def test_waiting_for_cashier(self, rt):
        rt.set_config(separateCashier=True)
        s = rt.sell()
        try:
            assert s.get("awaitingCashier"), f"set-up: the sale is not waiting for the cashier: {s.get('status')}"
            b = rt.snap()
            res = rt.ret(s, [1], refunds=[("CASH", 50)])
            if res[0] < 300:
                rt.cancel(res[1]["id"])
            refused(res, "a sale not yet approved by the cashier was returned")
            expect(b, rt.snap(), {})
        finally:
            rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})

    @allure.story("TC-SALE-RN-233: a wholesale sale is returned at its wholesale price (2 x 40, return 1 = 40)")
    def test_wholesale(self, rt):
        s = rt.sell(((TP, 2, 40),), mode="WHOLESALE")
        assert s["saleMode"] == "WHOLESALE", s["saleMode"]
        b = rt.snap()
        ok(rt.ret(s, [1], refunds=[("CASH", 40)]))
        expect(b, rt.snap(), {"acct CASH": -40, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-234: one line taken from two batches, returned in full: every batch is back to its count before the sale")
    def test_two_batches(self, rt):
        live = [x for x in rt.batches(TP) if x["availableQuantity"] > 0]
        if len(live) < 2:
            pytest.skip("Blocked: the product has one batch with stock only")
        qty = int(max(x["availableQuantity"] for x in live)) + 1
        b = rt.snap()
        s = rt.sell(((TP, qty, 2),))
        done = False
        try:
            assert len(s["items"][0]["batches"]) >= 2, f"set-up: {qty} pcs came from {s['items'][0]['batches']}"
            res = rt.ret(s, [qty], refunds=[("CASH", 2 * qty)])
            done = res[0] < 300
            ok(res)
            expect(b, rt.snap(), {}, ignore=("sum ",))
        finally:
            if not done:
                rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})

    @allure.story("TC-SALE-RN-235: a sale paid half CASH half BANK: full return refunded the same way leaves both accounts as before the sale")
    def test_split_payment_sale(self, rt):
        b = rt.snap()
        s = rt.sell(pays=[("CASH", 50), ("BANK", 50)])
        ok(rt.ret(s, [2], refunds=[("CASH", 50), ("BANK", 50)]))
        expect(b, rt.snap(), {})

    @allure.story("TC-SALE-RN-237: Edit Sale of a walk-in Profit & Sale (bill 100, paid 120) from 2 to 1 pc gives back 50 + the whole extra 20 "
                  "(answer 26): by itself, and when the seller lowers the paid amount to 50")
    @pytest.mark.parametrize("paid", [None, 50], ids=["paid-untouched", "paid-set-to-50"])
    def test_edit_gives_extra_back(self, rt, page, paid):
        from pages.sale.sale_edit_page import SaleEditPage
        s = rt.sell(paid=120, settle="PROFIT")
        b = rt.snap()
        edit = SaleEditPage(page).open_by_id(s["id"])
        edit.edit_line(0, qty=1)
        checkout = edit.to_checkout()
        if paid is not None:
            checkout.set_paid(paid)
        attach("edit checkout", edit.checkout_text())
        st, body = edit.update()
        assert st is not None and st < 300, f"Update Sale: {st} {body[:300]}"
        expect(b, rt.snap(), {"acct CASH": -70, f"stock {TP}": 1})


@allure.epic("Sale")
@allure.feature("Sale Return - safety")
class TestSafety:

    @allure.story("TC-SALE-RN-240: without a login the return, No Invoice, cancel and summary APIs answer 401")
    @pytest.mark.security
    @pytest.mark.parametrize("method, path", [("POST", "sales/return/999999999/{p}"), ("POST", "sales/return/no-invoice/{p}"),
                                              ("PUT", "sales/return/cancel/999999999/{p}"), ("GET", "sales/return-summary/{p}"),
                                              ("GET", "sales/{p}?page=0&size=10&saleType=RETURN")])
    def test_no_login(self, rt, method, path):
        from pages.sale.sale_edit_page import API
        st = rt.page.evaluate("""async ([u, m]) => (await fetch(u, {method: m, credentials: 'omit', headers: {'Content-Type': 'application/json'},
                                 body: m === 'GET' ? undefined : '{}'})).status""", [API + path.format(p=PID), method])
        assert st == 401, f"{method} {path}: {st}"

    @allure.story("TC-SALE-RN-241: a sale cannot be returned, nor a return cancelled, through another pharmacy")
    @pytest.mark.security
    def test_other_pharmacy(self, rt):
        other = OTHER.get(str(PID))
        if not other:
            pytest.skip("Blocked: runs only between the two QA pharmacies B-1 and B-2")
        s = rt.sell()
        b = rt.snap()
        body = {"items": [{"saleItemId": s["items"][0]["id"], "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
                "cardCommissionPercent": 0, "payments": [], "refunds": rt.pays(("CASH", 50)), "note": ""}
        refused(rt.call("POST", f"sales/return/{s['id']}/{other}", body), "a sale was returned through another pharmacy")
        live = any_return(rt, "ACTIVE")
        refused(rt.call("PUT", f"sales/return/cancel/{live['id']}/{other}", {}), "a return was cancelled through another pharmacy")
        assert rt.sale(live["id"])["status"] == "ACTIVE"
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-242: a refund by an unknown payment method is refused and nothing moves")
    def test_unknown_method(self, rt):
        s = rt.sell()
        b = rt.snap()
        refused(rt.call("POST", f"sales/return/{s['id']}/{PID}", {
            "items": [{"saleItemId": s["items"][0]["id"], "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
            "cardCommissionPercent": 0, "payments": [], "refunds": [{"paymentMethod": {"id": 99999999}, "amount": 50}], "note": ""}))
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-243: HTML in the return note is shown as text in View Details, never run")
    @pytest.mark.security
    def test_note_html(self, rt, rec, page):
        note = "<img src=x onerror=window.__xss=1><b>QA</b>"
        x = ok(rt.ret(rt.sell(), [1], refunds=[("CASH", 50)], note=note))
        rec.open().action(x["saleNumber"], "View Details")
        page.wait_for_timeout(2_000)
        assert not page.evaluate("window.__xss"), "the note's HTML was run"
        assert rt.sale(x["id"])["note"] == note, "the note was not stored as typed"

    @allure.story("TC-SALE-RN-244: two Cancel Return requests at the same moment reverse the return once")
    def test_cancel_race(self, rt):
        from pages.sale.sale_edit_page import API
        s = rt.sell()
        b = rt.snap()
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        codes = rt.page.evaluate("""async ([u, h]) => Promise.all([1, 2].map(() => fetch(u, {method: 'PUT', headers: h, credentials: 'include',
                                    body: '{}'}).then(r => r.status)))""",
                                 [f"{API}sales/return/cancel/{x['id']}/{PID}", {**rt.api.auth, "Content-Type": "application/json"}])
        attach("answers", codes)
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-245: a refused return (walk-in, refund too small) says why with a 4xx, not a 500, and moves nothing")
    def test_refusal_is_clean(self, rt):
        s = rt.sell()
        b = rt.snap()
        st, data = rt.ret(s, [1], refunds=[("CASH", 10)])
        assert 400 <= st < 500 and isinstance(data, dict) and data.get("message"), f"{st} {str(data)[:200]}"
        expect(b, rt.snap(), {}, ignore=())


@allure.epic("Sale")
@allure.feature("Sale Return - screens")
class TestScreens:

    @allure.story("TC-SALE-RN-250: No Invoice refund price: fixed at the batch cost for an existing batch, typed by the seller for New batch "
                  "(owner 2026-12-13)")
    @pytest.mark.parametrize("batch, editable", [("QA_SALE_TP_1", False), ("New batch", True)], ids=["existing", "new"])
    def test_price_editable(self, no_inv, scr, batch, editable):
        scr.open(no_invoice=True)
        scr.pick("productId", TP)
        scr.pick_batch(batch)
        box = scr.page.locator("#retailPrice")
        can = box.is_enabled() and box.get_attribute("readonly") is None
        assert can is editable, f"{batch}: Refund Price {box.input_value()!r} editable {can}, expected {editable}"

    @allure.story("TC-SALE-RN-251: the 'return all' icon fills the whole sold quantity")
    def test_return_all_icon(self, rt, scr):
        scr.open(rt.sell()["id"])
        scr.page.locator("main tbody tr.ant-table-row").first.locator("td").nth(2).locator("svg").first.click()
        scr.page.wait_for_timeout(1_200)
        assert scr.qty_boxes.first.input_value() == "2" and scr.figure("Return to Customer") == 100, scr.flat()[-250:]

    @allure.story("TC-SALE-RN-252: the bin empties the line's Return Qty: totals 0 and checkout disabled")
    def test_bin(self, rt, scr):
        scr.open(rt.sell()["id"])
        scr.set_qty(0, 1)
        scr.page.locator("main tbody tr.ant-table-row").first.locator("td").last.locator("svg").first.click()
        scr.page.wait_for_timeout(1_200)
        assert scr.figure("Return to Customer") == 0 and scr.tab_count("Return") == 0 and scr.checkout_btn.is_disabled(), scr.flat()[-250:]

    @allure.story("TC-SALE-RN-253: reloading the checkout keeps the same return or goes back to it, and never completes anything")
    def test_reload_checkout(self, rt, scr, page):
        s = rt.sell()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        page.reload()
        page.wait_for_timeout(7_000)
        assert rt.sale(s["id"])["status"] == "ACTIVE"
        shown = scr.figure("Final Price") if "/checkout" in page.url else scr.figure("Return to Customer")
        assert shown in (50, 0), f"{page.url}: {scr.flat()[-300:]}"
        if shown == 0 and scr.complete_btn.count():
            assert scr.complete_btn.is_disabled(), "an empty return can be completed after a reload"

    @allure.story("TC-SALE-RN-254: the checkout address opened without a return: empty, Complete Sale Return disabled")
    def test_checkout_direct(self, rt, scr, page):
        page.goto("/sale-return/checkout")
        page.wait_for_timeout(6_000)
        assert not scr.complete_btn.count() or scr.complete_btn.is_disabled(), f"{page.url}: {scr.flat()[:300]}"


@allure.epic("Sale")
@allure.feature("Sale Return Record")
class TestRecordMore:

    @allure.story("TC-SALE-RN-255: the tiles equal the list: cancelled returns are listed but not counted")
    def test_tiles_equal_list(self, rt, rec):
        rows = returns(rt)
        live = [r for r in rows if r["status"] in LIVE]
        exch = [r for r in live if r["exchangeItemCount"]]
        t = rec.open().tiles()
        shown = int(re.search(r"Showing \S+ of (\d+)", re.sub(r"\s+", " ", rec.page.locator("main").first.inner_text())).group(1))
        attach("totals", {"tiles": t, "list": len(rows), "live": len(live), "shown": shown})
        assert shown == len(rows), f"list shows {shown}, API {len(rows)}"
        assert t["Total Returns"][0] == len(live), f"Total Returns ({t['Total Returns'][0]}) but {len(live)} returns are not cancelled"
        assert t["Total Exchanged"] == (len(exch), pytest.approx(sum(r["exchangeAmount"] for r in exch), abs=1)), f"{t['Total Exchanged']}"

    @allure.story("TC-SALE-RN-256: the tiles follow the Status filter; Canceled shows its rows with tiles 0")
    def test_tiles_follow_filter(self, rt, rec):
        any_return(rt, "CANCELLED")
        n = sum(1 for r in returns(rt) if r["status"] in LIVE and r["exchangeItemCount"])
        rec.open().choose(0, "Exchanged")
        assert rec.tiles()["Total Returns"][0] == n, f"{rec.tiles()} for {n} exchanges"
        rec.open()
        rows = rec.choose(0, "Canceled")
        assert rows and all("Cancel" in r for r in rows) and rec.tiles()["Total Returns"] == (0, 0), f"{rec.tiles()} {rows[:2]}"

    @allure.story("TC-SALE-RN-257: a cancelled return offers View Details only; its details say Canceled")
    def test_cancelled_menu(self, rt, rec, page):
        x = any_return(rt, "CANCELLED")
        rec.open().search(x["saleNumber"])
        assert rec.actions(x["saleNumber"]) == ["View Details"]
        page.wait_for_timeout(800)
        rec.action(x["saleNumber"], "View Details")
        text = re.sub(r"\s+", " ", page.locator(".ant-drawer:visible, .ant-modal:visible, [role=dialog]:visible").last.inner_text())
        assert x["saleNumber"] in text and "Status Canceled" in text, text[:400]

    @allure.story("TC-SALE-RN-258: the list is newest first and page after page shows every return once")
    def test_order(self, rt):
        seen = []
        for p in range(3):
            seen += rt.api.get(f"sales/{PID}?page={p}&size=10&saleType=RETURN")["content"]
        times = [r["createdAt"] for r in seen]
        assert times == sorted(times, reverse=True) and len({r["id"] for r in seen}) == len(seen), times

    @allure.story("TC-SALE-RN-259: search ignores case and spaces around the text")
    @pytest.mark.parametrize("change", [str.lower, lambda t: f"  {t}  "], ids=["lower-case", "spaces"])
    def test_search_forgiving(self, rt, rec, change):
        x = any_return(rt, *LIVE)
        rows = rec.open().search(change(x["saleNumber"]))
        assert any(x["saleNumber"] in r for r in rows), f"{change(x['saleNumber'])!r}: {rows[:2]}"

    @allure.story("TC-SALE-RN-260: Status filter and search work together")
    def test_search_and_status(self, rt, rec):
        x = any_return(rt, "CANCELLED")
        rec.open().choose(0, "Refunded")
        assert not rec.search(x["saleNumber"]), "a cancelled return is listed under Refunded"
        rec.open().choose(0, "Canceled")
        assert any(x["saleNumber"] in r for r in rec.search(x["saleNumber"]))

    @allure.story("TC-SALE-RN-261: the print icon of a return makes its receipt, one PDF (attached to the report to be read)")
    def test_receipt(self, rt, rec, page):
        x = next((r for r in returns(rt) if r["status"] == "ACTIVE" and r.get("returnedFromNumber") and not r["exchangeItemCount"]), None)
        if x is None:
            pytest.skip("Blocked: no live plain return to print")
        # the receipt is a PDF blob shown in a frame: keep the bytes of every PDF the page makes
        page.add_init_script("""{ const make = URL.createObjectURL; window.__pdfs = [];
            URL.createObjectURL = b => { if (b instanceof Blob && b.type.includes('pdf')) b.arrayBuffer().then(a => window.__pdfs.push([...new Uint8Array(a)]));
                                         return make.call(URL, b); }; }""")
        rec.open().search(x["saleNumber"])
        rec.row(x["saleNumber"]).locator("td").last.locator("svg").nth(1).click()
        page.wait_for_function("window.__pdfs && window.__pdfs.length", timeout=30_000)
        pdf = bytes(page.evaluate("window.__pdfs[0]"))
        allure.attach(pdf, "receipt", allure.attachment_type.PDF)
        assert pdf.startswith(b"%PDF") and len(pdf) > 2_000, f"no usable receipt: {len(pdf)} bytes"

    @allure.story("TC-SALE-RN-262: an end date before the start date never breaks the page")
    def test_reversed_dates(self, rt, rec, page):
        rec.open()
        today = dt.date.today()
        for ph, day in (("Start date", today), ("End date", today - dt.timedelta(days=5))):
            page.get_by_placeholder(ph).click()
            page.get_by_placeholder(ph).fill(day.isoformat())
            page.keyboard.press("Enter")
            page.wait_for_timeout(800)
        page.wait_for_timeout(3_000)
        assert page.get_by_text("Total Returns").first.is_visible() and "Something went wrong" not in page.locator("body").inner_text()

    @allure.story("TC-SALE-RN-263: the money of every plain return adds up: cash back + Due paid off + Advance = the returned value")
    def test_every_return_adds_up(self, rt):
        """Walks the pharmacy's whole return history; a return that does not add up is listed."""
        bad = []
        for r in returns(rt):
            if r["status"] in LIVE and not r["exchangeItemCount"]:
                back = sum(p["amount"] for p in r.get("payments") or []) + (r.get("returnCreditAmount") or 0)
                if abs(back - r["finalPrice"]) > 0.011:
                    bad.append(f"{r['saleNumber']}: refunded + credited {back:g}, returned value {r['finalPrice']:g}")
        assert not bad, f"{len(bad)} returns do not add up: " + "; ".join(bad[:8])


@allure.epic("Sale")
@allure.feature("Sale Return - more money cases")
class TestMoney:

    @allure.story("TC-SALE-RN-264: the same product on two lines at two prices (50 and 40): each line is returned at its own price")
    def test_two_lines_same_product(self, rt):
        s = rt.sell(((TP, 1, 50), (TP, 1, 40)))
        b = rt.snap()
        by_price = {round(i["netAmount"]): i["id"] for i in s["items"]}
        if set(by_price) != {50, 40}:
            pytest.skip(f"Blocked: the sale keeps the two lines as {by_price}")
        ok(rt.ret(s, [1], refunds=[("CASH", 40)], ids=[by_price[40]]))
        ok(rt.ret(s, [1], refunds=[("CASH", 50)], ids=[by_price[50]]))
        expect(b, rt.snap(), {"acct CASH": -90, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-265: rounding down: 3 x 49 less Tk 8 = 139, return 1 = 46.33 -> Tk 46 back")
    def test_round_down(self, rt):
        s = rt.sell(((TP, 3, 49),), disc_tk=8)
        b = rt.snap()
        x = ok(rt.ret(s, [1], refunds=[("CASH", 46)]))
        assert x["finalPrice"] == 46, x["finalPrice"]
        expect(b, rt.snap(), {"acct CASH": -46, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-266: a full return in one go gives back exactly what was paid, whatever the discount")
    @pytest.mark.parametrize("lines, disc", [(((TP, 3, 50),), 10), (((TP, 3, 49),), 8), (((TP, 7, 13),), 4), (((TP, 2, 50), (C3, 1, 400)), 37)],
                             ids=["140", "139", "87", "463"])
    def test_full_return_is_what_was_paid(self, rt, lines, disc):
        s = rt.sell(lines, disc_tk=disc)
        b = rt.snap(products=(TP, C3))
        ok(rt.ret(s, [i["quantity"] for i in s["items"]], refunds=[("CASH", s["paidAmount"])]))
        want = {"acct CASH": -s["paidAmount"]}
        for name, qty, _ in lines:
            want[f"stock {name}"] = qty
        expect(b, rt.snap(products=(TP, C3)), want)

    @allure.story("TC-SALE-RN-267: exchange for a whole box: return TP (50), take 1 box of 10 at Tk 500, pay 450; stock +1 - 10")
    def test_exchange_box(self, rt):
        s = rt.sell()
        b = rt.snap()
        ok(rt.ret(s, [1], exchange=[(TP, 1, 500, "BOX")], payments=[("CASH", 450)]))
        expect(b, rt.snap(), {"acct CASH": 450, f"stock {TP}": -9})

    @allure.story("TC-SALE-RN-268: the Advance from a return was spent on a new sale; cancelling that return leaves the customer with Due 50")
    def test_cancel_after_credit_spent(self, rt, cust):
        c = cust("spent")
        x = ok(rt.ret(rt.sell(customer=c), [1]))
        assert rt.customer(c) == -50, f"set-up: balance {rt.customer(c)}"
        rt.sell(((TP, 1, 50),), customer=c, paid=0, settle="DUE")
        assert rt.customer(c) == 0, f"set-up: the Advance was not used, balance {rt.customer(c)}"
        ok(rt.cancel(x["id"]))
        assert rt.customer(c) == 50, f"balance {rt.customer(c)}, expected Due 50"

    @allure.story("TC-SALE-RN-269: a return and a Cancel Sale sent at the same moment: only one of them happens")
    def test_return_and_cancel_race(self, rt):
        from pages.sale.sale_edit_page import API
        start = rt.snap()
        s = rt.sell()
        body = {"items": [{"saleItemId": s["items"][0]["id"], "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
                "cardCommissionPercent": 0, "payments": [], "refunds": rt.pays(("CASH", 50)), "note": ""}
        got = rt.page.evaluate("""async ([calls, h]) => Promise.all(calls.map(([m, u, b]) => fetch(u, {method: m, headers: h, credentials: 'include',
                                  body: JSON.stringify(b)}).then(async r => [r.status, await r.text()])))""",
                               [[["POST", f"{API}sales/return/{s['id']}/{PID}", body], ["PUT", f"{API}sales/cancel/{s['id']}/{PID}", {}]],
                                {**rt.api.auth, "Content-Type": "application/json"}])
        attach("answers", [[c, t[:300]] for c, t in got])
        returned, cancelled = got[0][0] < 300, got[1][0] < 300
        assert returned != cancelled, f"return {got[0][0]}, cancel sale {got[1][0]}"
        expect(start, rt.snap(), {"acct CASH": 50, f"stock {TP}": -1} if returned else {})


@pytest.fixture()
def member(rt, customers, loyalty_config):
    """(customer id, points()) of the loyalty member QA_LOYALTY_MEMBER with the rules of settings.loyalty saved (put back afterwards)."""
    name = os.getenv("QA_LOYALTY_MEMBER", "Manik Hossain")
    m = next((c for c in rt.api.get(f"customers/{PID}?page=0&size=1000")["content"] if c["customerName"] == name), None)
    if not m or not m["loyaltyMember"]:
        pytest.skip(f"Blocked: {name} is not a loyalty member in this pharmacy")
    loyalty_config.set(**settings.loyalty.as_dict())
    status, _, text = loyalty_config.save()
    assert status is not None and status < 300, f"set-up: Loyalty Config not saved: {text}"
    return m["id"], lambda: rt.api.get(f"customers/id/{m['id']}/{PID}")["loyaltyPoint"]


@allure.epic("Sale")
@allure.feature("Sale Return - loyalty points")
@allure.issue("BUG-SALE-026")
class TestLoyalty:
    """Rule of TC-SALE-LY-10: earned points are taken back and redeemed points given back in proportion to what is returned."""
    EARN = settings.loyalty.earning

    @allure.story("TC-SALE-RN-236: loyalty member: a full return takes back the points the sale earned; cancelling the return gives them back")
    def test_full_return(self, rt, member):
        cid, points = member
        p0 = points()
        s = rt.sell(((TP, 2, self.EARN),), customer=cid)
        p1 = points()
        assert p1 == p0 + 2, f"set-up: the sale earned {p1 - p0:g} points, expected 2"
        x = ok(rt.ret(s, [2], refunds=[("CASH", 2 * self.EARN)]))
        p2 = points()
        ok(rt.cancel(x["id"]))
        p3 = points()
        assert (p2, p3) == (p0, p1), f"points: before {p0:g}, sale {p1:g}, return {p2:g} (want {p0:g}), return cancelled {p3:g} (want {p1:g})"

    @allure.story("TC-SALE-RN-238: 1 of 2 pcs returned: one of the two earned points is taken back, the second return takes the other")
    def test_part_return(self, rt, member):
        cid, points = member
        p0 = points()
        s = rt.sell(((TP, 2, self.EARN),), customer=cid)
        p1 = points()
        ok(rt.ret(s, [1], refunds=[("CASH", self.EARN)]))
        p2 = points()
        ok(rt.ret(s, [1], refunds=[("CASH", self.EARN)]))
        p3 = points()
        assert (p1, p2, p3) == (p0 + 2, p0 + 1, p0), f"points: before {p0:g}, sale {p1:g}, 1 pc back {p2:g} (want {p0 + 1:g}), all back {p3:g} (want {p0:g})"

    @allure.story("TC-SALE-RN-239: a sale that redeemed points, returned in full: the customer gets the paid money and all redeemed points back")
    def test_redeemed_points_come_back(self, rt, member, sale, checkout, page):
        code = os.getenv("QA_OTP_CODE")
        if not code:
            pytest.skip("Blocked: redeeming needs an OTP; set QA_OTP_CODE in .env")
        cid, points = member
        need = settings.loyalty.min_redeem
        if points() < need:
            rt.sell(((TP, 1, self.EARN * need),), customer=cid)
        p0, cash0 = points(), rt.accounts()["CASH"]
        sale.open()
        sale.add_line("TEST PRODUCT", 2, price=250, named=TP)
        sale.go_to_checkout()
        checkout.choose_customer(os.getenv("QA_LOYALTY_MEMBER", "Manik Hossain"))
        if checkout.apply_max_loyalty():
            dialog = page.locator(".ant-modal:visible").last
            dialog.locator("input").first.click()
            page.keyboard.type(code, delay=150)
            page.wait_for_timeout(2_000)
            verify = dialog.get_by_role("button", name=re.compile("verify", re.I))
            if verify.count() and verify.last.is_visible() and verify.last.is_enabled():
                verify.last.click()
            checkout.wait_for_otp_done(30_000)
        used = checkout.loyalty_state()
        attach("redeemed", used)
        assert used["applied"], f"set-up: no points were applied: {used}"
        checkout.set_paid(checkout.summary()["Final Price"])
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        s = rt.sale((lambda d: d.get("data", d))(json.loads(body))["id"])
        p1 = points()
        ok(rt.ret(s, [2], refunds=[("CASH", s["paidAmount"])]))
        p2, cash2 = points(), rt.accounts()["CASH"]
        assert cash2 == pytest.approx(cash0), f"cash {cash0:g} -> {cash2:g}: the refund is not what was paid ({s['paidAmount']:g})"
        assert p2 == p0, f"points: before {p0:g}, after the sale that redeemed {used['applied']:g} {p1:g}, after the full return {p2:g} (want {p0:g})"
