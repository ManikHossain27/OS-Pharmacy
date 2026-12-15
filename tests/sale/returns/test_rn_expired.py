"""Returns of pieces whose batch expired after the sale, TC-SALE-RN-297..306.

Each case has its own product 'QA RN EX <case>' (10 pcs a box, bought at Tk 10 a piece, sold at Tk 20). The first test buys and sells for all cases
from batches that expire a few minutes later and waits until they have expired; the others reuse those sales. The server counts a batch as expired from the minute in its expiry date; the owner's rule
(2026-12-14) is the day after. Once that is built these cases need a sale made on an earlier day (a part-sold batch's expiry cannot be edited)."""
from __future__ import annotations

import re
import time

import allure
import pytest

from tests.expired_products.ep import EP, day
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import TP
from tests.sale.returns.rt import PID, attach, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]
LIFE = 300                                  # seconds from the first purchase to the expiry: enough to buy and sell for every case
PRICE, COST = 20, 10
#       case      (pieces sold, a second batch valid for 200 days, registered customer)
CASES = {"CASH": (4, False, False), "SELL": (4, False, False), "TWO": (3, True, False), "EXCH": (4, False, False), "BOTH": (12, True, False),
         "DASH": (4, False, False), "NOINV": (4, False, False), "GONE": (4, False, False), "SCREEN": (4, False, False), "WALLET": (4, False, True)}
_made: dict = {}


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def refused(res, why: str) -> None:
    assert 400 <= res[0] < 500, f"{why}: {res[0]} {str(res[1])[:250]}"


class Case:
    def __init__(self, ep: EP, key: str):
        self.ep, self.name, self.d = ep, f"QA RN EX {key}", _made[key]
        self.old, self.valid, self.customer = self.d["old"], self.d["valid"], self.d["customer"]

    @property
    def sale(self) -> dict:
        return self.ep.sale(self.d["sale"])

    def state(self) -> dict:
        p = self.ep.product(self.name)
        s = {"stock": p["quantity"], "expired": p["expiredQuantity"], "old": (self.ep.batch(self.name, self.old) or {}).get("availableQuantity", 0),
             "valid": (self.ep.batch(self.name, self.valid) or {}).get("availableQuantity", 0) if self.valid else 0}
        attach(f"stock of {self.name}", s)
        return s


def _write_off(ep: EP, name: str) -> None:
    for b in ep.api.get(f"stock-batches/{ep.pid(name)}/{PID}?page=0&size=100")["content"]:
        if b["availableQuantity"] > 0:
            ok(ep.destroy(name, b["batchNo"], b["availableQuantity"]))


@pytest.fixture()
def case(rt, page, cust):
    """case('CASH') -> the case, its first batch already expired. Out of Stock Sale is OFF (put back by ``rt``)."""
    ep = EP(page)
    ep.api = rt.api
    rt.set_config(outOfStockSale=False, stockQty=False)
    if not _made:
        customer = cust("exp")
        like, supplier = ep.product(TP), next(s for s in ep.suppliers() if "QA" in s["supplierName"])["id"]
        for key in CASES:
            ep.ensure_product(f"QA RN EX {key}", like)
            _write_off(ep, f"QA RN EX {key}")
        tag, expiry, made = time.strftime("%m%d%H%M%S"), int((time.time() + LIFE) * 1000), {}
        for key, (qty, second, registered) in CASES.items():
            name, old, valid = f"QA RN EX {key}", f"XO{tag}_{key}", f"XV{tag}_{key}" if second else None
            ok(ep.buy([{"product": name, "batch": old, "expiry": expiry}], supplier))
            if valid:
                ok(ep.buy([{"product": name, "batch": valid, "expiry": day(200)}], supplier))
            s = ep.sell(((name, qty, PRICE),), customer=customer if registered else None)
            made[key] = {"sale": s["id"], "old": old, "valid": valid, "customer": customer if registered else None}
        assert time.time() * 1000 < expiry, "setting up took longer than the batches live"
        page.wait_for_timeout(max(0, expiry - time.time() * 1000) + 10_000)
        _made.update(made)
    return lambda key: Case(ep, key)


@allure.epic("Sale")
@allure.feature("Sale Return - expired batch")
class TestExpiredReturn:

    @allure.story("TC-SALE-RN-297: the batch expired after the sale: 1 of 4 returned -> Tk 20 back, the piece is in its own batch as expired; "
                  "cancelling the return takes both back")
    def test_return_and_cancel(self, rt, case):
        c = case("CASH")
        assert c.state() == {"stock": 6, "expired": 6, "old": 6, "valid": 0}
        b = rt.snap()
        x = ok(rt.ret(c.sale, [1], refunds=[("CASH", PRICE)]))
        assert c.state() == {"stock": 7, "expired": 7, "old": 7, "valid": 0}
        expect(b, rt.snap(), {"acct CASH": -PRICE})
        ok(rt.cancel(x["id"]))
        assert c.state() == {"stock": 6, "expired": 6, "old": 6, "valid": 0}
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-298: the returned expired piece cannot be sold again, nor given in an exchange")
    def test_not_sellable(self, rt, case):
        c = case("SELL")
        ok(rt.ret(c.sale, [1], refunds=[("CASH", PRICE)]))
        with pytest.raises(AssertionError, match="set-up sale failed: 4"):
            rt.sell(((c.name, 1, PRICE),))
        refused(rt.ret(c.sale, [1], exchange=[(c.name, 1, PRICE)]), "an expired piece was given in an exchange")
        assert c.state()["old"] == 7

    @allure.story("TC-SALE-RN-299: a valid batch exists too: the returned pieces go to the expired batch, the next sale takes the valid one")
    def test_valid_batch_beside(self, rt, case):
        c = case("TWO")
        assert c.state() == {"stock": 17, "expired": 7, "old": 7, "valid": 10}
        ok(rt.ret(c.sale, [2], refunds=[("CASH", 2 * PRICE)]))
        assert c.state() == {"stock": 19, "expired": 9, "old": 9, "valid": 10}
        s = rt.sell(((c.name, 1, PRICE),))
        assert [b["batchNo"] for b in s["items"][0]["batches"]] == [c.valid]
        assert c.state() == {"stock": 18, "expired": 9, "old": 9, "valid": 9}

    @allure.story("TC-SALE-RN-300: expired piece exchanged for another product: Tk 30 difference paid, the expired batch +1")
    def test_exchange(self, rt, case):
        c = case("EXCH")
        b = rt.snap()
        ok(rt.ret(c.sale, [1], exchange=[(TP, 1, 50)], payments=[("CASH", 30)]))
        expect(b, rt.snap(), {"acct CASH": 30, f"stock {TP}": -1})
        assert c.state() == {"stock": 7, "expired": 7, "old": 7, "valid": 0}

    @allure.story("TC-SALE-RN-301: 12 sold from an expiring batch (10) and a valid one (2): returned in two parts, each batch gets its own pieces back")
    def test_two_batches(self, rt, case):
        c = case("BOTH")
        assert c.state() == {"stock": 8, "expired": 0, "old": 0, "valid": 8}
        ok(rt.ret(c.sale, [5], refunds=[("CASH", 5 * PRICE)]))
        mid = c.state()
        assert mid["stock"] == 13 and mid["expired"] == mid["old"] and mid["old"] + mid["valid"] == 13, mid
        ok(rt.ret(c.sale, [7], refunds=[("CASH", 7 * PRICE)]))
        assert c.state() == {"stock": 20, "expired": 10, "old": 10, "valid": 10}

    @allure.story("TC-SALE-RN-302: Dashboard and Expired Products after an expired piece is returned: Customer Return 20, treasury -20, profit -10, "
                  "stock +1 pc / Tk 10, expired +1 pc / Tk 10")
    def test_dashboard(self, rt, page, case):
        from pages.sale.dashboard_page import DashboardPage
        c = case("DASH")
        a, e1 = DashboardPage(page).open().api(), c.ep.summary()["expired"]
        ok(rt.ret(c.sale, [1], refunds=[("CASH", PRICE)]))
        b, e2 = DashboardPage(page).open().api(), c.ep.summary()["expired"]
        got = {k: round(b[k] - a[k], 2) for k in ("profit", "customer_return", "treasury_total", "units_in_stock", "stock_value")}
        attach("change", {"dashboard": got, "expired before": e1, "expired after": e2})
        assert e2["quantity"] - e1["quantity"] == 1, (e1, e2)
        assert got == {"profit": -(PRICE - COST), "customer_return": PRICE, "treasury_total": -PRICE, "units_in_stock": 1, "stock_value": COST}, got

    @allure.story("TC-SALE-RN-303: No Invoice return into an expired batch, or into a new batch that is already expired: the pieces count as expired "
                  "and cannot be sold")
    @allure.issue("BUG-SALE-115")
    @pytest.mark.parametrize("new", [False, True], ids=["existing-batch", "new-batch"])
    def test_no_invoice(self, rt, case, new):
        c = case("NOINV")
        rt.set_config(noInvoiceReturn=True)
        a = c.state()
        target = {"new": {"batchNo": f"XN{int(time.time())}", "expiryDate": day(-5)}} if new else {"batch_id": c.ep.batch(c.name, c.old)["id"]}
        ok(rt.no_invoice(c.name, 1, COST, refunds=[("CASH", COST)], **target))
        b = c.state()
        assert (b["stock"] - a["stock"], b["expired"] - a["expired"], b["old"] - a["old"]) == (1, 1, 0 if new else 1), (a, b)
        with pytest.raises(AssertionError, match="set-up sale failed: 4"):
            rt.sell(((c.name, 1, PRICE),))

    @allure.story("TC-SALE-RN-304: the rest of the batch was written off after it expired: a later return still refunds and puts 1 expired piece in it")
    def test_batch_written_off(self, rt, case):
        c = case("GONE")
        ok(c.ep.destroy(c.name, c.old, 6))
        assert c.state()["stock"] == 0
        b = rt.snap()
        ok(rt.ret(c.sale, [1], refunds=[("CASH", PRICE)]))
        expect(b, rt.snap(), {"acct CASH": -PRICE})
        assert c.state() == {"stock": 1, "expired": 1, "old": 1, "valid": 0}

    @allure.story("TC-SALE-RN-305: the return screen marks the line 'Expired' and warns 'Expired items are coming back' before the checkout: "
                  "Go Back stays on the cart, Continue leads to the checkout and the return can be completed")
    def test_screen(self, rt, page, scr, case):
        c = case("SCREEN")
        scr.open(c.d["sale"])
        scr.set_qty(0, 1)
        assert re.search(r"Expired \d+d ago", scr.flat()), scr.flat()[:600]
        warn = page.locator(".ant-modal:visible").filter(has_text="Expired items are coming back")
        scr.checkout_btn.click()
        warn.wait_for(state="visible", timeout=15_000)
        allure.attach(page.screenshot(), "warning", allure.attachment_type.PNG)
        text = warn.inner_text()
        assert c.name in text and "can't be sold again" in text, text
        warn.get_by_role("button", name="Go Back").click()
        warn.wait_for(state="hidden", timeout=15_000)
        assert "/checkout" not in page.url and scr.qty_boxes.first.input_value() == "1"
        scr.checkout_btn.click()
        warn.get_by_role("button", name="Continue").click()
        page.wait_for_url("**/sale-return/checkout**", timeout=60_000)
        scr.complete_btn.wait_for(state="visible", timeout=60_000)
        page.wait_for_timeout(2_000)
        seen = scr.complete()
        assert seen and seen[0][0] < 300, seen
        assert c.state() == {"stock": 7, "expired": 7, "old": 7, "valid": 0}

    @allure.story("TC-SALE-RN-306: registered customer: the refund of an expired piece can stay in the wallet")
    def test_wallet(self, rt, case):
        c = case("WALLET")
        b = rt.snap(c.customer)
        ok(rt.ret(c.sale, [1]))
        expect(b, rt.snap(c.customer), {"customer": -PRICE})
        assert c.state()["old"] == 7
