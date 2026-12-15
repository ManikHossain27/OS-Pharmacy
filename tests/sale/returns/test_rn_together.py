"""Sale Return: two users at the same moment, a page that is out of date, an expired login, browser Back, notes and keyboard, TC-SALE-RN-339..360.

The 'at the same moment' cases send both requests together from one page (Promise.all): for the server that is the same as two sellers clicking
at once. Timing differs from run to run, so each of them is repeated ROUNDS times. RN-358 uses two real users (tests/user_management/permissions)."""
from __future__ import annotations

import json
import re

import allure
import pytest

from config import settings
from pages.sale.sale_edit_page import API, SaleEditPage
from tests.sale.record.test_sale_edit_risks import _capture_update
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, attach, diff, expect
from tests.sale.returns.test_rn_gaps import RETURN_API, ok, refused, shot

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]
ROUNDS = 3
CASH, STOCK = "acct CASH", f"stock {TP}"


def body(rt, sale: dict, qty: int, refund: float, **more) -> dict:
    return {"items": [{"saleItemId": sale["items"][0]["id"], "quantity": qty}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
            "cardCommissionPercent": 0, "payments": [], "refunds": rt.pays(("CASH", refund)), "note": "", **more}


def ret_call(rt, sale, qty, refund, **more) -> tuple:
    return "POST", f"sales/return/{sale['id']}/{PID}", body(rt, sale, qty, refund, **more)


def together(rt, *calls, late=0) -> list[tuple[int, str]]:
    """Send every (method, path, body) at the same moment (the last one ``late`` ms after the others); [(status, answer)] in the same order."""
    rt.api.get(f"sales-configs/{PID}")                            # renews an expired token first
    out = rt.page.evaluate(
        """async ([api, head, calls, late]) => Promise.all(calls.map(async ([m, p, b], i) => {
             if (late && i === calls.length - 1) await new Promise(ok => setTimeout(ok, late));
             const r = await fetch(api + p, {method: m, headers: head, credentials: 'include', body: JSON.stringify(b)}); return [r.status, await r.text()]; }))""",
        [API, {**rt.api.auth, "Content-Type": "application/json"}, [list(c) for c in calls], late])
    attach("sent together", [{"call": f"{c[0]} {c[1]}", "body": c[2], "answer": [o[0], o[1][:500]]} for c, o in zip(calls, out)])
    assert not any(o[0] == 401 for o in out), f"set-up: the login was not accepted: {[o[0] for o in out]}"
    return [tuple(o) for o in out]


def good(res) -> int:
    return sum(r[0] < 300 for r in res)


def rounds(one) -> None:
    """Run ``one(n)`` ROUNDS times; report every round that failed, not only the first."""
    bad = []
    for n in range(1, ROUNDS + 1):
        try:
            one(n)
        except AssertionError as e:
            bad.append(f"round {n}: {str(e)[:500]}")
    assert not bad, f"{len(bad)} of {ROUNDS} rounds failed\n" + "\n".join(bad)


@allure.epic("Sale")
@allure.feature("Sale Return - two users at the same moment")
class TestTogether:

    @allure.story("TC-SALE-RN-339: two users return the whole sale (2 pcs, Tk 100) at the same moment: one return, Tk 100 refunded, stock +2")
    def test_full_twice(self, rt):
        def one(n):
            s = rt.sell()
            b = rt.snap()
            res = together(rt, ret_call(rt, s, 2, 100), ret_call(rt, s, 2, 100))
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (1, -100, 2), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-340: two users return more together than was sold (2 + 2 of 3 pcs) at the same moment: never more than 3 pcs come back")
    def test_parts_too_many(self, rt):
        def one(n):
            s = rt.sell(((TP, 3, 50),))
            b = rt.snap()
            res = together(rt, ret_call(rt, s, 2, 100), ret_call(rt, s, 2, 100))
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (1, -100, 2), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-341: five returns of 1 pc at the same moment for a sale of 2: at most 2 are accepted, and money and stock fit the number accepted")
    def test_five_for_two(self, rt):
        def one(n):
            s = rt.sell()
            b = rt.snap()
            res = together(rt, *[ret_call(rt, s, 1, 50) for _ in range(5)])
            k, got = good(res), diff(b, rt.snap())
            assert 1 <= k <= 2 and (got.get(CASH), got.get(STOCK)) == (-50 * k, k), f"{k} accepted, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-342: one user returns 1 of 2 pcs while another cancels the sale: only one of the two is done")
    def test_return_and_cancel_sale(self, rt):
        def one(n):
            s = rt.sell()
            b = rt.snap()
            calls = [ret_call(rt, s, 1, 50), ("PUT", f"sales/cancel/{s['id']}/{PID}", {})]
            res = together(rt, *calls, late=(0, 40, 120)[n - 1])      # alone the cancel is the faster one: let each side win once
            got = diff(b, rt.snap())
            want = (-50, 1) if res[0][0] < 300 else (-100, 2)
            assert good(res) == 1 and (got.get(CASH), got.get(STOCK)) == want, \
                f"return {res[0][0]}, cancel {res[1][0]}, sale {rt.sale(s['id'])['status']}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-343: one user returns 1 of 2 pcs while another saves an edit of the sale to 1 pc: only one of the two is done")
    def test_return_and_edit_sale(self, rt, page, sale_record):
        s = rt.sell()
        b = rt.snap()
        sent = _capture_update(SaleEditPage(page), sale_record, 1, 50)
        assert sent["items"][0].get("id") in (None, s["items"][0]["id"]), "set-up: another sale was opened for the edit"
        page.goto("/sale-return-record", wait_until="domcontentloaded")
        page.wait_for_timeout(4_000)
        expect(b, rt.snap(), {})
        res = together(rt, ret_call(rt, s, 1, 50), ("PUT", f"sales/update/{s['id']}/{PID}", sent))
        got, now = diff(b, rt.snap()), rt.sale(s["id"])
        attach("sale after", {k: now.get(k) for k in ("status", "netTotalAmount", "paidAmount", "items")})
        assert good(res) == 1 and (got.get(CASH), got.get(STOCK)) == (-50, 1), \
            f"return {res[0][0]}, edit {res[1][0]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"

    @allure.story("TC-SALE-RN-344: two users cancel the same return at the same moment: it is undone once")
    def test_cancel_return_twice(self, rt):
        def one(n):
            x = ok(rt.ret(rt.sell(), [1], refunds=[("CASH", 50)]))
            b = rt.snap()
            c = ("PUT", f"sales/return/cancel/{x['id']}/{PID}", {})
            res = together(rt, c, c)
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (1, 50, -1), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-345: returns of two different sales of one product at the same moment: both are done and both reach CASH and stock")
    @allure.issue("BUG-SALE-128")
    def test_two_sales(self, rt):
        def one(n):
            s, t = rt.sell(), rt.sell()
            b = rt.snap()
            res = together(rt, ret_call(rt, s, 1, 50), ret_call(rt, t, 2, 100))
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (2, -150, 3), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-359: two different returns (Tk 50 and Tk 100) are cancelled at the same moment: both amounts come back to CASH")
    @allure.issue("BUG-SALE-128")
    def test_two_cancels(self, rt):
        def one(n):
            x, y = (ok(rt.ret(rt.sell(), [q], refunds=[("CASH", 50 * q)])) for q in (1, 2))
            b = rt.snap()
            res = together(rt, *[("PUT", f"sales/return/cancel/{r['id']}/{PID}", {}) for r in (x, y)])
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (2, 150, -3), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-360: a return of Tk 50 and a new sale of Tk 100 at the same moment: CASH +50 and stock -1")
    def test_return_and_new_sale(self, rt):
        def one(n):
            s = rt.sell()
            line = rt._line(TP, 2, 50) | {"id": None, "lineId": "qa-0", "typedFields": ["qty", "retailPrice"]}
            new = {"customer": None, "walkInCustomerDetail": "", "saleMode": "RETAIL", "discountType": "PERCENTAGE", "discountValue": 0,
                   "cardCommissionPercent": 0, "payments": rt.pays(("CASH", 100)), "cashReceived": False, "cashReceivedAmount": 0, "note": "QA together",
                   "items": [line], "settlementType": None, "otpCode": "", "isRedeemPoints": False, "redeemedPoints": 0}
            b = rt.snap()
            res = together(rt, ("POST", f"sales/create/{PID}", new), ret_call(rt, s, 1, 50), late=(0, 60, 150)[n - 1])
            got = diff(b, rt.snap())
            assert (good(res), got.get(CASH), got.get(STOCK)) == (2, 50, -1), f"answers {[r[0] for r in res]}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)

    @allure.story("TC-SALE-RN-346: two returns of one customer to the wallet at the same moment: the wallet gets both amounts")
    def test_wallet_twice(self, rt, cust):
        cid = cust("together")

        def one(n):
            s, t = rt.sell(customer=cid), rt.sell(customer=cid)
            b = rt.snap(customer=cid)
            res = together(rt, ret_call(rt, s, 1, 0), ret_call(rt, t, 2, 0))
            got = diff(b, rt.snap(customer=cid))
            assert (good(res), abs(got.get("customer", 0)), got.get(CASH, 0), got.get(STOCK)) == (2, 150, 0, 3), \
                f"answers {[r[0] for r in res]}, wallet {got.get('customer')}, CASH {got.get(CASH)}, stock {got.get(STOCK)}"
        rounds(one)


@allure.epic("Sale")
@allure.feature("Sale Return - the page is out of date")
class TestOutOfDate:
    """One seller has the return checkout open while another changes the sale."""

    @pytest.mark.parametrize("change", ["returned", "cancelled"])
    @allure.story("TC-SALE-RN-347: the sale was returned / cancelled by somebody else while the checkout is open: Complete Sale Return is refused "
                  "with a message and nothing moves")
    def test_checkout_open(self, rt, scr, page, change):
        s = rt.sell()
        scr.open(s["id"])
        scr.set_qty(0, 2)
        scr.to_checkout()
        ok(rt.ret(s, [2], refunds=[("CASH", 100)]) if change == "returned" else rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {}))
        b = rt.snap()
        scr.complete_btn.click()
        seen = ""
        for _ in range(16):
            page.wait_for_timeout(500)
            seen += "".join(t + " | " for t in scr.toast_messages() if t not in seen)
        shot(page, "after Complete Sale Return")
        attach("message", seen)
        expect(b, rt.snap(), {}, ignore=())
        assert seen and "success" not in seen.lower(), f"message: {seen!r}"
        assert not re.search(r"exception|sql|null|constraint|internal server", seen, re.I), f"a technical message: {seen}"

    @allure.story("TC-SALE-RN-348: the return was cancelled by somebody else while the Sale Return Record is open: cancelling it again is refused "
                  "and nothing moves")
    def test_record_open(self, rt):
        x = ok(rt.ret(rt.sell(), [1], refunds=[("CASH", 50)]))
        ok(rt.cancel(x["id"]))
        b = rt.snap()
        refused(rt.cancel(x["id"]), "a cancelled return was cancelled again")
        expect(b, rt.snap(), {}, ignore=())


@allure.epic("Sale")
@allure.feature("Sale Return - login expires")
class TestLogin:

    @pytest.fixture()
    def ready(self, rt, scr):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        return s, b

    @allure.story("TC-SALE-RN-349: the login expires on the checkout and can be renewed: the site renews it by itself and makes exactly one return")
    def test_renewed(self, rt, scr, page, ready):
        s, b = ready
        tries: list = []
        head = {"access-control-allow-origin": settings.base_url.rstrip("/"), "access-control-allow-credentials": "true"}

        def once(route):
            if route.request.method != "POST":
                return route.continue_()
            tries.append(1)
            if len(tries) == 1:
                return route.fulfill(status=401, headers=head, content_type="application/json", body='{"message":"Unauthorized"}')
            route.continue_()
        page.route(RETURN_API, once)
        scr.complete_btn.click()
        page.wait_for_timeout(9_000)
        page.unroute(RETURN_API)
        shot(page, "after")
        expect(b, rt.snap(), {CASH: -50, STOCK: 1})
        assert len(tries) == 2 and "/login" not in page.url, f"{len(tries)} tries, {page.url}"

    @allure.story("TC-SALE-RN-350: the login is gone when Complete Sale Return is clicked: the seller goes to the login page, nothing is returned")
    def test_gone(self, rt, scr, page, ready):
        s, b = ready
        auth = dict(rt.api.auth)                                  # the figures are read with the old token: the page itself is signed out
        page.context.clear_cookies()
        scr.complete_btn.click()
        page.wait_for_timeout(8_000)
        shot(page, "after")
        url, text = page.url, page.locator("body").inner_text()[:500]
        attach("page", {"url": url, "text": text})
        rt.api.auth = auth
        expect(b, rt.snap(), {}, ignore=())
        assert "/login" in url, f"the seller was not sent to the login page: {url}"


@allure.epic("Sale")
@allure.feature("Sale Return - Back button")
class TestBack:

    @allure.story("TC-SALE-RN-351: Back from the checkout keeps the Return Qty, Forward opens the same checkout, and nothing is returned")
    def test_back_forward(self, rt, scr, page):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        page.go_back()
        page.wait_for_timeout(4_000)
        kept = scr.qty_boxes.first.input_value()
        page.go_forward()
        page.wait_for_timeout(4_000)
        assert (kept, "/checkout" in page.url, scr.figure("Final Price")) == ("1", True, 50), f"{kept} {page.url} {scr.figure('Final Price')}"
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-352: Back after a finished full return does not bring the old return back: it cannot be completed a second time")
    def test_back_after_done(self, rt, scr, page):
        s = rt.sell()
        scr.open(s["id"])
        scr.set_qty(0, 2)
        scr.to_checkout()
        done = scr.complete()
        assert done and done[0][0] < 300, done
        b = rt.snap()
        page.go_back()
        page.wait_for_timeout(5_000)
        shot(page, "after Back")
        if "/checkout" in page.url:
            assert not scr.complete_btn.count() or scr.complete_btn.is_disabled(), "the finished return can be completed again"
        elif scr.checkout_btn.count():
            assert scr.checkout_btn.is_disabled(), f"the finished return can go to the checkout again: {scr.flat()[:300]}"
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-353: leaving the checkout for another page and opening another sale: the second sale does not get the first one's return lines")
    def test_other_sale(self, rt, scr, page):
        s, t = rt.sell(((TP, 2, 50),)), rt.sell(((C3, 1, 420),))
        scr.open(s["id"])
        scr.set_qty(0, 2)
        scr.to_checkout()
        page.goto("/dashboard", wait_until="domcontentloaded")
        page.wait_for_timeout(3_000)
        scr.open(t["id"])
        text = scr.flat()
        shot(page, "second sale")
        assert scr.qty_boxes.count() == 1 and C3 in text and TP not in text, text[:400]
        assert scr.qty_boxes.first.input_value() in ("", "0"), scr.qty_boxes.first.input_value()


@allure.epic("Sale")
@allure.feature("Sale Return - notes")
class TestNotes:

    @allure.story("TC-SALE-RN-354: a return note in Bangla, with emoji and quotes, or on several lines is stored and shown as typed")
    @pytest.mark.parametrize("note", ["ঔষধ ফেরত, মেয়াদ শেষ", "Broken 💊 box", "He said \"no\" & it's 50% <off>", "line one\nline two"],
                             ids=["bangla", "emoji", "quotes", "two-lines"])
    def test_text(self, rt, scr, rec, page, note):
        s = rt.sell()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        page.get_by_role("button", name="Note").click()
        page.wait_for_timeout(1_200)
        page.locator("main textarea").last.fill(note)
        done = scr.complete()
        assert done and done[0][0] < 300, done
        x = json.loads(done[0][2])
        x = x.get("data", x)
        stored = rt.sale(x["id"])["note"]
        rec.open().action(x["saleNumber"], "View Details")
        shown = page.locator(".ant-modal:visible, .ant-drawer:visible, main").last.inner_text()
        shot(page, "View Details")
        assert stored == note, f"stored {stored!r}"
        assert re.sub(r"\s+", " ", note) in re.sub(r"\s+", " ", shown), f"not shown: {shown[-300:]!r}"

    @allure.story("TC-SALE-RN-355: a very long return note is saved whole or refused with a clear message (no limit is written anywhere): no half note, "
                  "no server error, and a refusal moves nothing")
    @pytest.mark.parametrize("size", [255, 256, 1_000, 5_000])
    def test_long(self, rt, size):
        s = rt.sell()
        b = rt.snap()
        note = ("return note " * 500)[:size - 1] + "."
        st, data = rt.ret(s, [1], refunds=[("CASH", 50)], note=note)
        a = rt.snap()
        assert st < 500, f"{size} characters: {st} {str(data)[:250]}"
        if st < 300:
            assert rt.sale(data["id"])["note"] == note, f"the note was cut: {len(rt.sale(data['id'])['note'])} of {size} characters"
            expect(b, a, {CASH: -50, STOCK: 1})
        else:
            expect(b, a, {}, ignore=())


@allure.epic("Sale")
@allure.feature("Sale Return - keyboard")
class TestKeyboard:

    @allure.story("TC-SALE-RN-356: a return is made with the keyboard only, from the Return Qty box to Complete Sale Return, and makes one return")
    def test_keyboard(self, rt, scr, page):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.qty_boxes.first.focus()
        page.keyboard.type("1")
        self._tab_to(page, "Go to Return Checkout", 5)
        page.keyboard.press("Enter")
        scr.complete_btn.wait_for(state="visible", timeout=60_000)
        page.wait_for_timeout(2_000)
        self._tab_to(page, "Complete Sale Return", 90)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8_000)
        shot(page, "after")
        expect(b, rt.snap(), {CASH: -50, STOCK: 1})

    @allure.story("TC-SALE-RN-357: Enter held down on Complete Sale Return makes one return")
    @allure.issue("BUG-SALE-125")
    def test_enter_held(self, rt, scr, page):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        scr.complete_btn.focus()
        for _ in range(4):
            page.keyboard.down("Enter")                           # repeated 'down' = the key is held
        page.keyboard.up("Enter")
        page.wait_for_timeout(9_000)
        expect(b, rt.snap(), {CASH: -50, STOCK: 1})

    def _tab_to(self, page, name: str, most: int) -> None:
        for _ in range(most):
            page.keyboard.press("Tab")
            if name in (page.evaluate("document.activeElement.innerText") or "") and page.evaluate("document.activeElement.tagName") == "BUTTON":
                return
        raise AssertionError(f"{name!r} was not reached with {most} Tab presses")
