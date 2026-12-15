"""Sale Return with Separate Cashier ON, TC-SALE-RN-285..295 (product owner, 2026-12-14, answer 28 / BUG-SALE-123; return, exchange,
No Invoice and cancelling a completed return): the seller only SENDS the return; nothing moves until the cashier completes it; the cashier may also reject it. The old build completes every return at once.

Written before the feature exists: the 'awaitingCashier' flag and the queue API are those of a queued SALE, and the Reject button name is a
guess (Reject / Cancel). Check these against the new build first when a test fails after the fix."""
from __future__ import annotations

import json
import re

import allure
import pytest

from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import TP
from tests.sale.returns.rt import PID, attach, diff, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]
BUG = "BUG-SALE-123"


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def queue(rt) -> str:
    st, data = rt.call("GET", f"sales/pending-cash-receipt/{PID}?page=0&size=100")
    assert st == 200, f"the cashier queue API answered {st}"
    return json.dumps(data, default=str)


@pytest.fixture()
def made(rt):
    """Returns made by the test: whatever is still live or waiting at the end is cancelled, so the cashier queue stays clean."""
    ids: list[int] = []
    yield ids
    rt.set_config(separateCashier=False)                       # with it ON a cancel waits for the cashier too
    left = [i for i in ids if rt.sale(i)["status"] != "CANCELLED" and rt.cancel(i)[0] >= 300]
    assert not left, f"CLEAN-UP: returns {left} could not be cancelled"


@pytest.fixture()
def sent(rt, cust, made):
    """A paid sale of 2 x 50 made with Separate Cashier OFF, then 1 pc returned with it ON: (figures before, the return, customer)."""
    c = cust("cashier")
    s = rt.sell(customer=c)
    rt.set_config(separateCashier=True)
    before = rt.snap(c)
    x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
    made.append(x["id"])
    return before, rt.sale(x["id"]), c


def must_wait(x: dict) -> None:
    assert x.get("awaitingCashier"), f"{x['saleNumber']} was completed at once (status {x['status']}), it must wait for the cashier"


def open_in_cashier(cashier, x: dict):
    cashier.open()
    card = cashier.page.locator("main").get_by_text(x["saleNumber"]).first
    assert card.count(), f"the Cashier screen does not list {x['saleNumber']}"
    card.click()
    cashier.page.wait_for_timeout(2_500)
    return cashier.page


@allure.epic("Sale")
@allure.feature("Sale Return - Separate Cashier")
@allure.issue(BUG)
class TestReturnNeedsCashier:

    @allure.story("TC-SALE-RN-285: Separate Cashier ON: a return is saved as waiting; cash, stock, customer balance and return totals do not move")
    def test_nothing_moves(self, rt, sent):
        before, x, c = sent
        moved = diff(before, rt.snap(c))
        attach("moved before approval", moved)
        assert x.get("awaitingCashier") and not moved, \
            f"waiting for the cashier: {x.get('awaitingCashier')}, status {x['status']}; changed without approval: {moved or 'nothing'}"

    @allure.story("TC-SALE-RN-286: Separate Cashier ON: the return checkout button is 'Send to Cashier', not 'Complete Sale Return'")
    def test_button(self, rt, cust, scr):
        s = rt.sell(customer=cust("cashier"))
        rt.set_config(separateCashier=True)
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.checkout_btn.click()
        scr.page.wait_for_url("**/sale-return/checkout**", timeout=60_000)
        scr.page.get_by_role("button", name=re.compile("Send to Cashier|Complete Sale Return", re.I)).first.wait_for(timeout=60_000)
        scr.page.wait_for_timeout(2_000)
        names = [n.strip() for n in scr.page.locator("main button").all_inner_texts() if n.strip()]
        assert any("send to cashier" in n.lower() for n in names) and "Complete Sale Return" not in names, f"buttons: {names}"

    @allure.story("TC-SALE-RN-287: the waiting return is in the cashier queue and is marked as a return")
    def test_in_queue(self, rt, sent, cashier):
        _, x, _c = sent
        in_api = x["saleNumber"] in queue(rt)
        text = cashier.open().page.locator("main").inner_text()
        attach("cashier screen", text[:3000])
        assert in_api and x["saleNumber"] in text, f"{x['saleNumber']}: in the queue API {in_api}, on the screen {x['saleNumber'] in text}"
        assert re.search(r"\breturn\b", text, re.I), "the card is not marked as a return"

    @allure.story("TC-SALE-RN-288: the Sale Return Record shows the return as 'Waiting for Cashier'")
    def test_record_status(self, sent, rec):
        _, x, _c = sent
        rows = [r for r in rec.open().search(x["saleNumber"]) if x["saleNumber"] in r]
        assert rows and "waiting for cashier" in rows[0].lower(), f"record row: {rows}"

    @allure.story("TC-SALE-RN-289: the cashier completes the return: only now Tk 50 leaves the cash and 1 pc comes back; the queue is empty of it")
    def test_approve(self, rt, sent, cashier):
        before, x, c = sent
        must_wait(x)
        page = open_in_cashier(cashier, x)
        page.get_by_role("button", name=re.compile(r"^Complete (?!all)", re.I)).first.click()
        page.wait_for_timeout(6_000)
        expect(before, rt.snap(c), {"acct CASH": -50, f"stock {TP}": 1})
        assert not rt.sale(x["id"]).get("awaitingCashier") and x["saleNumber"] not in queue(rt), "still waiting after the approval"

    @allure.story("TC-SALE-RN-290: the cashier rejects the return: status Canceled, nothing moved, and the sale can be returned again")
    def test_reject(self, rt, sent, cashier):
        before, x, c = sent
        must_wait(x)
        page = open_in_cashier(cashier, x)
        button = page.locator("main").get_by_role("button", name=re.compile("reject|cancel", re.I))
        assert button.count(), "the cashier has no Reject / Cancel for a return"
        button.first.click()
        page.wait_for_timeout(1_500)
        confirm = page.locator(".ant-modal:visible, .ant-popover:visible").get_by_role("button", name=re.compile("yes|confirm|reject|cancel sale", re.I))
        if confirm.count():
            confirm.first.click()
        page.wait_for_timeout(5_000)
        assert rt.sale(x["id"])["status"] == "CANCELLED", rt.sale(x["id"])["status"]
        expect(before, rt.snap(c), {}, ignore=())

    @allure.story("TC-SALE-RN-291: a No Invoice return waits for the cashier as well, and the batch stock does not move")
    def test_no_invoice(self, rt, no_inv, made):
        rt.set_config(separateCashier=True)
        before = rt.snap()
        x = ok(rt.no_invoice(TP, qty=1, price=2, refunds=[("CASH", 2)]))
        made.append(x["id"])
        moved = diff(before, rt.snap())
        assert rt.sale(x["id"]).get("awaitingCashier") and not moved, f"completed at once; changed without approval: {moved}"

    @allure.story("TC-SALE-RN-292: the same pieces cannot be returned twice while the first return waits for the cashier")
    def test_no_second_return(self, rt, cust, made):
        s = rt.sell(((TP, 1, 50),), customer=cust("cashier"))
        rt.set_config(separateCashier=True)
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        made.append(x["id"])
        must_wait(rt.sale(x["id"]))
        st, data = rt.ret(s, [1], refunds=[("CASH", 50)])
        if st < 300:
            made.append(data["id"])
        assert 400 <= st < 500, f"1 pc sold, returned twice while waiting: {st} {str(data)[:200]}"

    @allure.story("TC-SALE-RN-293: a Due sale: the Due stays as it was until the cashier completes the return")
    def test_due_waits(self, rt, cust, made):
        c = cust("cashdue")
        s = rt.sell(customer=c, paid=0, settle="DUE")
        rt.set_config(separateCashier=True)
        before = rt.snap(c)
        x = ok(rt.ret(s, [1]))
        made.append(x["id"])
        moved = diff(before, rt.snap(c))
        assert rt.sale(x["id"]).get("awaitingCashier") and not moved, f"completed at once; changed without approval: {moved}"

    @allure.story("TC-SALE-RN-295: Separate Cashier ON: cancelling a completed return waits for the cashier: the return stays live, nothing "
                  "moves, and its sale stays locked")
    def test_cancel_waits(self, rt, cust, made):
        c = cust("cashier")
        rt.set_config(separateCashier=False)
        s = rt.sell(customer=c)
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        made.append(x["id"])
        rt.set_config(separateCashier=True)
        before = rt.snap(c)
        ok(rt.cancel(x["id"]))
        moved, status = diff(before, rt.snap(c)), rt.sale(x["id"])["status"]
        assert status != "CANCELLED" and not moved, f"the return is {status}; changed without approval: {moved or 'nothing'}"
        st, data = rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})
        assert 400 <= st < 500, f"the sale was cancelled while the cancel of its return waits: {st} {str(data)[:200]}"


@allure.epic("Sale")
@allure.feature("Sale Return - Separate Cashier")
class TestCashierOff:

    @allure.story("TC-SALE-RN-294: Separate Cashier OFF: the return completes at once, as before")
    def test_completes_at_once(self, rt, cust, made):
        c = cust("cashier")
        rt.set_config(separateCashier=False)
        s = rt.sell(customer=c)
        before = rt.snap(c)
        x = ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        made.append(x["id"])
        assert not rt.sale(x["id"]).get("awaitingCashier")
        expect(before, rt.snap(c), {"acct CASH": -50, f"stock {TP}": 1})
