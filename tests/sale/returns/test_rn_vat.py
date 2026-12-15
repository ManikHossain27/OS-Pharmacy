"""Returns of a sale with VAT, TC-SALE-RN-307..316. No screen of the site sets a sale's VAT (looked for on 2026-12-14), but the server takes
``vatPercent`` and the Sale Record, return screen and receipts show it, so these sales are made through the API: 2 pcs of TEST PRODUCT + 5 % VAT."""
from __future__ import annotations

import allure
import pytest

from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import TP
from tests.sale.returns.rt import attach, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def sold(rt, price=100, paid=210, **kw) -> dict:
    """2 pcs + 5 % VAT; the default is 200 + 10 = Tk 210."""
    s = rt.sell(((TP, 2, price),), paid=paid, vat=5, **kw)
    attach("sale", {k: s.get(k) for k in ("saleNumber", "vatPercent", "vatAmount", "discountAmount", "roundOffAmount", "finalPrice", "dueAmount")})
    return s


@allure.epic("Sale")
@allure.feature("Sale Return - VAT")
class TestVatReturn:

    @allure.story("TC-SALE-RN-307: sale of Tk 200 + 5 % VAT = 210: a full return gives Tk 210 back, the VAT included")
    def test_full(self, rt):
        s = sold(rt)
        assert (s["vatAmount"], s["finalPrice"]) == (10, 210)
        b = rt.snap()
        x = ok(rt.ret(s, [2], refunds=[("CASH", 210)]))
        expect(b, rt.snap(), {"acct CASH": -210, f"stock {TP}": 2, "sum totalRefunded": 210})
        i = rt.sale(s["id"])["items"][0]
        assert (i["refundedAmount"], i["refundedVatAmount"]) == (200, 10), i
        assert rt.sale(x["id"])["finalPrice"] == 210

    @allure.story("TC-SALE-RN-308: returned one by one: Tk 105 each time (100 + 5 VAT), a third piece is refused")
    def test_parts(self, rt):
        s = sold(rt)
        b = rt.snap()
        for _ in range(2):
            ok(rt.ret(s, [1], refunds=[("CASH", 105)]))
        assert 400 <= rt.ret(s, [1], refunds=[("CASH", 105)])[0] < 500
        expect(b, rt.snap(), {"acct CASH": -210, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-309: a walk-in gets exactly the price with VAT: without the VAT (100) or above it (106) is refused")
    @pytest.mark.parametrize("amount", [100, 106])
    def test_exact(self, rt, amount):
        st, data = rt.ret(sold(rt), [1], refunds=[("CASH", amount)])
        assert 400 <= st < 500, f"Tk {amount} for a Tk 105 piece: {st} {str(data)[:200]}"

    @allure.story("TC-SALE-RN-310: VAT and a Tk 20 discount: the VAT is on the discounted Tk 180 (9) = 189; a full return gives the whole bill back")
    def test_discount(self, rt):
        s = sold(rt, paid=189, disc_tk=20)
        assert (s["vatAmount"], s["finalPrice"]) == (9, 189)
        b = rt.snap()
        ok(rt.ret(s, [2], refunds=[("CASH", 189)]))
        expect(b, rt.snap(), {"acct CASH": -189, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-311: 2 x 50 + 5 % = 105, returned one by one (52.50 each): together not more than the Tk 105 paid")
    @allure.issue("BUG-SALE-079")
    def test_rounding(self, rt):
        s = sold(rt, price=50, paid=105)
        ok(rt.ret(s, [1], refunds=[("CASH", 53)]))
        st, data = rt.ret(s, [1], refunds=[("CASH", 52)])
        assert st < 300, f"53 + 52 = 105 is refused: {st} {str(data)[:200]}"

    @allure.story("TC-SALE-RN-312: exchange: a Tk 100 + 5 VAT piece for a new one of Tk 105: nothing to pay or refund")
    def test_exchange(self, rt):
        s = sold(rt)
        b = rt.snap()
        ok(rt.ret(s, [1], exchange=[(TP, 1, 105)]))
        expect(b, rt.snap(), {})

    @allure.story("TC-SALE-RN-313: cancelling the return brings the VAT back too; the sale can be returned again in full")
    def test_cancel(self, rt):
        s = sold(rt)
        b = rt.snap()
        ok(rt.cancel(ok(rt.ret(s, [1], refunds=[("CASH", 105)]))["id"]))
        expect(b, rt.snap(), {}, ignore=())
        assert rt.sale(s["id"])["items"][0]["refundedVatAmount"] == 0
        ok(rt.ret(s, [2], refunds=[("CASH", 210)]))

    @allure.story("TC-SALE-RN-314: Due sale with VAT (210 unpaid): returning 1 pc lowers the Due by 105")
    def test_due(self, rt, cust):
        c = cust("vat")
        s = sold(rt, paid=0, customer=c, settle="DUE")
        b = rt.snap(c)
        ok(rt.ret(s, [1]))
        expect(b, rt.snap(c), {"customer": -105, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-315: Dashboard: a VAT sale and its full return leave profit, treasury and stock as they were")
    def test_dashboard(self, rt, page):
        from pages.sale.dashboard_page import DashboardPage
        a = DashboardPage(page).open().api()
        s = sold(rt)
        mid = DashboardPage(page).open().api()
        ok(rt.ret(s, [2], refunds=[("CASH", 210)]))
        b = DashboardPage(page).open().api()
        keys = ("profit", "customer_return", "treasury_total", "units_in_stock", "stock_value")
        got = {k: round(b[k] - a[k], 2) for k in keys}
        attach("change", {"after the sale": {k: round(mid[k] - a[k], 2) for k in keys}, "after the return": got})
        assert got == {"profit": 0, "customer_return": 210, "treasury_total": 0, "units_in_stock": 0, "stock_value": 0}, got
        assert round(mid["profit"] - a["profit"], 2) == pytest.approx(200 - 3.6, abs=0.02), "the VAT was counted as profit"

    @allure.story("TC-SALE-RN-316: return screen of a VAT sale: Return Price and Return to Customer Tk 105 for 1 pc, and the screen's return books it")
    def test_screen(self, rt, page, scr):
        s = sold(rt)
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        allure.attach(page.screenshot(), "return screen", allure.attachment_type.PNG)
        assert scr.figure("Return Price") == 105, scr.flat()[-600:]
        scr.to_checkout()
        allure.attach(page.screenshot(), "checkout", allure.attachment_type.PNG)
        attach("checkout", scr.flat())
        seen = scr.complete()
        assert seen and seen[0][0] < 300, seen
        expect(b, rt.snap(), {"acct CASH": -105, f"stock {TP}": 1})
