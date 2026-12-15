"""Sale Return: what was still missing on 2026-12-15 - lost connection, money limits, changed product, receipts, exchange variants,
TC-SALE-RN-325..337. Analytics, Cashbook and the Customer Ledger are not here: the site shows dummy data there."""
from __future__ import annotations

import json
import re
import time

import allure
import pytest

from config import settings
from tests.expired_products.ep import EP, day
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, attach, expect
from tests.sale.returns.test_rn_more import member  # noqa: F401

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]
RETURN_API = re.compile(r"/sales/return/\d+/\d+$")


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def refused(res, why: str) -> None:
    assert 400 <= res[0] < 500, f"{why}: {res[0]} {str(res[1])[:250]}"


def shot(page, name: str) -> None:
    try:
        allure.attach(page.screenshot(timeout=15_000), name, allure.attachment_type.PNG)
    except Exception as e:                                        # evidence only: a slow screenshot must not decide the result
        allure.attach(str(e)[:300], f"{name} (no screenshot)", allure.attachment_type.TEXT)


@allure.epic("Sale")
@allure.feature("Sale Return - lost connection")
class TestLostConnection:

    @pytest.fixture()
    def ready(self, rt, scr):
        """A sale of 2 x 50 with 1 pc on the return checkout: (sale, figures before)."""
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        return s, b

    def _click(self, page, scr) -> str:
        """Click Complete Sale Return; every message shown in the next 8 seconds."""
        scr.complete_btn.click()
        seen = ""
        for _ in range(16):
            page.wait_for_timeout(500)
            for t in scr.toast_messages():
                seen += "" if t in seen else t + " | "
        return seen

    @allure.story("TC-SALE-RN-325: no connection when Complete Sale Return is clicked: a message, nothing moves, the checkout stays and the second "
                  "try makes exactly one return")
    @pytest.mark.parametrize("how", ["offline", "server-error-500"])
    def test_request_fails(self, rt, page, scr, ready, how):
        s, b = ready
        head = {"access-control-allow-origin": settings.base_url.rstrip("/"), "access-control-allow-credentials": "true"}
        page.route(RETURN_API, lambda r: r.abort() if how == "offline" or r.request.method != "POST" else
                   r.fulfill(status=500, headers=head, content_type="application/json", body='{"message":"Unexpected error occurred."}'))
        msg = self._click(page, scr)
        shot(page, "after the failed try")
        page.unroute(RETURN_API)
        attach("message", msg)
        expect(b, rt.snap(), {}, ignore=())
        assert "/sale-return/checkout" in page.url and scr.complete_btn.is_enabled(), f"the checkout was lost: {page.url}"
        seen = scr.complete()
        assert [x[0] for x in seen if x[0] < 300], seen
        expect(b, rt.snap(), {"acct CASH": -50, f"stock {TP}": 1})
        assert msg, "no message told the seller that the return failed"

    @allure.story("TC-SALE-RN-326: the return is saved but the answer is lost on the way (connection drops): trying again must not refund the "
                  "customer a second time")
    @allure.issue("BUG-SALE-126")
    def test_answer_lost(self, rt, page, scr, ready):
        s, b = ready
        sent: list = []

        def drop(route):
            if route.request.method != "POST":
                return route.continue_()
            sent.append(route.fetch().status)                     # the server does its work ...
            route.abort()                                        # ... and the browser never hears of it
        page.route(RETURN_API, drop)
        msg = self._click(page, scr)
        shot(page, "after the lost answer")
        page.unroute(RETURN_API)
        assert sent and sent[0] < 300, f"set-up: the server answered {sent}"
        expect(b, rt.snap(), {"acct CASH": -50, f"stock {TP}": 1})
        again = scr.complete() if "/checkout" in page.url and scr.complete_btn.is_visible() and scr.complete_btn.is_enabled() else []
        shot(page, "after the second try")
        attach("result", {"message after the first try": msg, "second try": [[x[0], x[2][:300]] for x in again], "url": page.url})
        expect(b, rt.snap(), {"acct CASH": -50, f"stock {TP}": 1})


@allure.epic("Sale")
@allure.feature("Sale Return - remaining cases")
class TestRemaining:

    @allure.story("TC-SALE-RN-327: a refund larger than the money in that account is refused with the reason, and nothing moves")
    def test_account_too_low(self, rt):
        have = rt.accounts()["BANK"]
        price = int(have) + 1000
        s = rt.sell(((TP, 1, price),))
        b = rt.snap()
        st, data = rt.ret(s, [1], refunds=[("BANK", price)])
        if st < 300:
            ok(rt.cancel(data["id"]))
        refused((st, data), f"Tk {price} refunded from BANK with Tk {have:g}")
        assert "insufficient balance" in str(data).lower(), data
        expect(b, rt.snap(), {}, ignore=())
        ok(rt.ret(s, [1], refunds=[("CASH", price)]))

    @allure.story("TC-SALE-RN-328: a refund split over CASH and BANK is refused as a whole when BANK has too little; the CASH part does not leave either")
    def test_split_one_account_too_low(self, rt):
        have = rt.accounts()["BANK"]
        price = int(have) + 1000
        s = rt.sell(((TP, 1, price),))
        b = rt.snap()
        refused(rt.ret(s, [1], refunds=[("CASH", 500), ("BANK", price - 500)]), "a split refund with one account too low")
        expect(b, rt.snap(), {}, ignore=())
        rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})

    @allure.story("TC-SALE-RN-329: the product's box size (10 -> 5) and price are changed after a sale of 1 box for Tk 200: still exactly its 10 pcs "
                  "and Tk 200 come back")
    def test_product_changed(self, rt, page):
        ep = EP(page)
        ep.api = rt.api
        name = "QA RN BOX"
        ep.ensure_product(name, ep.product(TP))
        pid = ep.pid(name)
        d = ok(ep.call("GET", f"pharmacy-products/id/{pid}/{PID}"))

        def save(box: int, price: float):
            body = {"id": pid, "productName": name, "strength": d["strength"], "quantityInBox": box, "costPerBox": 100, "retailPricePerBox": price,
                    "wholesalePricePerBox": 140, "medicine": True, "company": {"id": d["product"]["company"]["id"]},
                    "productType": {"id": d["productType"]["id"]}, "origin": "BANGLADESH"}
            return ep.call("PUT", f"pharmacy-products/update/{pid}/{PID}", body)
        if ep.product(name)["quantityInBox"] != 10:
            ok(save(10, 150))
        if ep.product(name)["quantity"] < 10:
            sup = next(x for x in ep.suppliers() if "QA" in x["supplierName"])["id"]
            ok(ep.buy([{"product": name, "batch": f"XB{int(time.time())}", "expiry": day(300), "boxes": 3}], sup))
        s = ep.sell(((name, 1, 200, "BOX"),))
        try:
            ok(save(5, 300))
            now = ep.product(name)
            assert (now["quantityInBox"], now["retailPricePerBox"]) == (5, 300), f"set-up: the product was not changed: {now}"
            stock = now["quantity"]
            s = rt.sale(s["id"])
            refused(rt.ret(s, [11], refunds=[("CASH", 220)]), "11 pcs of a box of 10")
            ok(rt.ret(s, [4], refunds=[("CASH", 80)]))
            ok(rt.ret(s, [6], refunds=[("CASH", 120)]))
            assert ep.product(name)["quantity"] == stock + 10
        finally:
            ok(save(10, 150))

    @allure.story("TC-SALE-RN-330: a sale waiting for the cashier: the Sale Return screen says so and Go to Return Checkout stays disabled")
    def test_waiting_sale_on_screen(self, rt, page, scr):
        rt.set_config(separateCashier=True)
        s = rt.sell()
        try:
            page.goto(f"/sale-return?saleId={s['id']}", wait_until="domcontentloaded")
            page.get_by_text("is waiting for the cashier").first.wait_for(timeout=60_000)
            page.wait_for_timeout(3_000)
            if scr.qty_boxes.count() and scr.qty_boxes.first.is_enabled():
                scr.set_qty(0, 1)
            shot(page, "waiting sale")
            assert not scr.checkout_btn.is_enabled()
        finally:
            rt.set_config(separateCashier=False)
            rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})

    @allure.story("TC-SALE-RN-331: the receipt of an exchange, of a No Invoice return and of a registered customer's return with part cash is made "
                  "(PDF in the report, read line by line)")
    @pytest.mark.parametrize("kind", ["exchange", "no-invoice", "part-cash"])
    def test_receipt(self, rt, rec, page, cust, kind):
        if kind == "exchange":
            x = ok(rt.ret(rt.sell(((TP, 3, 50),), disc_tk=10), [1], exchange=[(C3, 1, 420)], payments=[("CASH", 373)], note="QA exchange note"))
        elif kind == "no-invoice":
            rt.set_config(noInvoiceReturn=True)
            x = ok(rt.no_invoice(TP, 2, 5, refunds=[("CASH", 10)], new={"batchNo": f"QAR{int(time.time())}", "expiryDate": day(200)}, detail="QA walk-in"))
        else:
            x = ok(rt.ret(rt.sell(customer=cust("receipt")), [2], refunds=[("CASH", 30), ("BANK", 20)]))
        x = rt.sale(x["id"])
        page.add_init_script("""{ const make = URL.createObjectURL; window.__pdfs = [];
            URL.createObjectURL = b => { if (b instanceof Blob && b.type.includes('pdf')) b.arrayBuffer().then(a => window.__pdfs.push([...new Uint8Array(a)]));
                                         return make.call(URL, b); }; }""")
        rec.open().search(x["saleNumber"])
        rec.row(x["saleNumber"]).locator("td").last.locator("svg").nth(1).click()
        page.wait_for_function("window.__pdfs && window.__pdfs.length", timeout=60_000)
        pdf = bytes(page.evaluate("window.__pdfs[0]"))
        allure.attach(pdf, f"receipt {kind}", allure.attachment_type.PDF)
        attach("return", {k: x.get(k) for k in ("saleNumber", "finalPrice", "exchangeAmount", "advanceAmount", "returnCreditAmount", "payments")})
        assert pdf.startswith(b"%PDF") and len(pdf) > 2_000, f"no usable receipt: {len(pdf)} bytes"

    @allure.story("TC-SALE-RN-332: exchange paid by CARD with 2 % commission: 420 + 7.56 - 50 = 377.56 -> Tk 378; less (370) is refused for a walk-in")
    def test_exchange_commission(self, rt):
        s = rt.sell()
        b = rt.snap(products=(TP, C3))
        refused(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CARD", 370)], commission=2), "the commission was not asked for")
        x = ok(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CARD", 378)], commission=2))
        expect(b, rt.snap(products=(TP, C3)), {"acct CARD": 378, f"stock {TP}": 1, f"stock {C3}": -1})
        assert rt.sale(x["id"])["cardCommissionAmount"] == pytest.approx(7.56, abs=0.01)
        ok(rt.cancel(x["id"]))
        expect(b, rt.snap(products=(TP, C3)), {}, ignore=())

    @allure.story("TC-SALE-RN-333: loyalty member exchanges 1 of 2 pcs for a dearer item: the point of the returned piece goes, the new item earns "
                  "its 2; cancelling the exchange puts the points back")
    def test_exchange_points(self, rt, member):  # noqa: F811
        cid, points = member
        earn = settings.loyalty.earning
        s = rt.sell(((TP, 2, earn),), customer=cid)
        p1 = points()
        x = ok(rt.ret(s, [1], exchange=[(TP, 1, 2 * earn)], payments=[("CASH", earn)]))
        p2 = points()
        ok(rt.cancel(x["id"]))
        p3 = points()
        assert (p2, p3) == (p1 + 1, p1), f"points: sale {p1:g}, exchange {p2:g} (want {p1 + 1:g}), cancelled {p3:g} (want {p1:g})"

    @allure.story("TC-SALE-RN-334: exchange on a wholesale sale: the form fills the wholesale price and the customer pays the wholesale difference")
    def test_wholesale_exchange(self, rt, page, scr):
        want = rt.product(C3)["wholesalePricePerBox"]
        s = rt.sell(((TP, 2, 40),), mode="WHOLESALE")
        b = rt.snap(products=(TP, C3))
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.tab("Exchange")
        scr.pick("productId", C3)
        assert float(page.locator("#wholesalePricePerBox").input_value()) == want
        page.locator("#qty").fill("1")
        page.get_by_role("button", name="Add to Exchange Cart").click()
        page.wait_for_timeout(1_800)
        scr.to_checkout()
        shot(page, "checkout")
        seen = scr.complete()
        assert seen and seen[0][0] < 300, seen
        expect(b, rt.snap(products=(TP, C3)), {"acct CASH": want - 40, f"stock {TP}": 1, f"stock {C3}": -rt.product(C3)["quantityInBox"]})

    @allure.story("TC-SALE-RN-335: the customer's Total Spent follows a return (100 -> 50) and Orders stay 1; cancelling the return brings it back")
    @allure.issue("BUG-SALE-026")
    def test_total_spent(self, rt, cust):
        c = cust("spent")
        look = lambda: (lambda d: (d["totalOrders"], d["totalSpent"]))(rt.api.get(f"customers/id/{c}/{PID}"))  # noqa: E731
        s = rt.sell(customer=c)
        a = look()
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        b = look()
        ok(rt.cancel(x["id"]))
        d = look()
        assert (a, b, d) == ((1, 100), (1, 50), (1, 100)), f"(orders, spent): sale {a}, 1 pc returned {b} (want (1, 50)), return cancelled {d}"

    @allure.story("TC-SALE-RN-336: a sale with 30 lines: the return screen shows all of them, and all 30 are returned in one go for the exact bill (765)")
    def test_thirty_lines(self, rt, page, scr):
        s = rt.sell(tuple((TP, 1, 11 + i) for i in range(30)))
        assert len(s["items"]) == 30 and s["finalPrice"] == 765, (len(s["items"]), s["finalPrice"])
        b = rt.snap()
        scr.open(s["id"])
        n = scr.qty_boxes.count()
        assert n == 30, f"{n} of 30 lines on the screen"
        for i in range(30):
            scr.qty_boxes.nth(i).fill("1")
            scr.qty_boxes.nth(i).press("Tab")
        page.wait_for_timeout(1_500)
        assert scr.figure("Return to Customer") == 765
        scr.to_checkout()
        seen = scr.complete()
        assert seen and seen[0][0] < 300, seen
        expect(b, rt.snap(), {"acct CASH": -765, f"stock {TP}": 30})

    @allure.story("TC-SALE-RN-337: Top Products on the Dashboard: 5 sold, 1 returned: the sold quantity goes down by 1 (answer 34)")
    @allure.issue("BUG-SALE-127")
    def test_product_movers(self, rt):
        import datetime as dt
        t0 = int(dt.datetime.combine(dt.date.today(), dt.time()).timestamp() * 1000)

        def sold() -> tuple:
            st, rows = rt.call("GET", f"reports/product-movers/{PID}?from={t0}&to={t0 + 86_399_999}&type=TOP")
            assert st == 200, st
            return next(((r["qty"], float(r["revenue"])) for r in rows if r["productName"] == TP), (0, 0))
        s = rt.sell(((TP, 5, 50),))
        a = sold()
        ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        b = sold()
        attach("TEST PRODUCT sold today (pcs, Tk)", {"before the return": a, "after": b})
        assert b[0] == a[0] - 1, f"Top Products: {a[0]:g} sold -> {b[0]:g} after 1 pc came back, expected {a[0] - 1:g}"


@allure.epic("Sale")
@allure.feature("Sale Return - after the cash was closed")
class TestAfterClosing:
    """'Save Closing' does not lock the day: today's closing can be saved again. The test puts the counted money back as it was."""

    @allure.story("TC-SALE-RN-338: today's cash is counted and closed, then 1 pc is returned for Tk 50 cash: the return is accepted, the counted money "
                  "stays as saved, and the expected cash goes down by 50, so the Cash Closer shows a difference of Tk 50")
    @pytest.mark.parametrize("how", ["return", "cancel-return"])
    def test_return_after_closing(self, rt, page, how):
        import datetime as dt
        from pages.sale.cash_closer_page import CashCloserPage
        today = dt.date.today()
        path = f"cash-closers/{PID}?date={today.isoformat()}"
        keys = ("counted", "expectedBalance", "difference", "closingBalance", "deposit", "grandTotalAmount")

        def read() -> dict:
            st, d = rt.call("GET", path)
            assert st == 200, f"cash closer answered {st}"
            return {k: float(d.get(k) or 0) for k in keys}

        def row() -> dict:
            d = rt.call("GET", f"cash-closers/all/{PID}?size=10&page=0")[1]["content"]
            return {k: float(next(x for x in d if x["date"] == today.strftime("%d-%m-%Y")).get(k) or 0) for k in keys}

        def save(count: int) -> None:
            CashCloserPage(page).open()
            page.locator("main input[placeholder='0']").nth(10).fill(str(count))          # number of Tk 1 coins
            page.locator("main input[placeholder='0']").nth(10).press("Tab")
            with page.expect_response(lambda r: "cash-closers/update" in r.url and r.request.method == "PUT", timeout=60_000) as got:
                page.get_by_role("button", name="Save Closing").click()
                page.wait_for_timeout(1_500)
                sure = page.locator(".ant-modal:visible button, .ant-popover:visible button").filter(has_text=re.compile("yes|save|confirm", re.I))
                if sure.count():
                    sure.last.click()
            attach("save closing", {"sent": got.value.request.post_data, "answer": [got.value.status, got.value.text()[:600]]})
            assert got.value.status < 300, got.value.text()[:300]

        s = rt.sell()
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)])) if how == "cancel-return" else None
        assert read()["counted"] == 0, "set-up: somebody counted today's cash already"
        want = int(read()["expectedBalance"])
        move = 50 if x else -50
        try:
            save(want)
            closed, snap = read(), rt.snap()
            assert (closed["counted"], closed["difference"]) == (want, 0), f"set-up: not closed on the expected cash: {closed}"
            shot(page, "closed")
            ok(rt.cancel(x["id"]) if x else rt.ret(s, [1], refunds=[("CASH", 50)]))
            after, listed = read(), row()
            expect(snap, rt.snap(), {"acct CASH": move, f"stock {TP}": -1 if x else 1})
            CashCloserPage(page).open()
            shot(page, "after")
            screen = re.sub(r"\s+", " ", page.locator("main").inner_text())
            attach("cash closer", {"closed": closed, "after": after, "history list": listed, "screen": screen[:900]})
            assert after["counted"] == want, f"the counted money changed: {closed} -> {after}"
            assert after["expectedBalance"] == want + move, f"expected cash {closed['expectedBalance']:g} -> {after['expectedBalance']:g}"
            assert abs(after["difference"]) == 50, after
        finally:
            save(0)
