"""Returns of negative (out-of-stock) sales, TC-SALE-RN-270..284 (answer 17: with Out of Stock Sale ON a product is sold into negative stock;
its cost may stay Pending, and the next inventory first covers the pieces still owed).

Each test has its own product 'QA NEG <time>' (no stock, default cost Tk 8, sold at Tk 20, 10 pcs a box; bought at Tk 12 a piece)."""
from __future__ import annotations

import allure
import pytest

from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import TP
from tests.sale.returns.rt import PID, attach, expect
from tests.sale.stock.test_negative_sale_profit import ACTUAL_PC, PRICE, _buy, neg  # noqa: F401

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def state(rt, name: str) -> tuple[float, float]:
    """(stock of the product, pieces in its batches)."""
    return float(rt.product(name)["quantity"]), sum(float(b["availableQuantity"]) for b in rt.batches(name))


def stock_is(rt, name: str, want: float, when: str) -> None:
    stock, batches = state(rt, name)
    attach(when, {"stock": stock, "in batches": batches})
    assert stock == want, f"{when}: stock {stock:g}, expected {want:g}"
    assert batches == max(want, 0), f"{when}: the batches hold {batches:g} pcs while the stock is {want:g}"


@pytest.fixture()
def owed(rt, neg):  # noqa: F811
    """(product, its sale of 3 pcs with no stock): stock -3."""
    rt.set_config(outOfStockSale=True)
    s = rt.sell(((neg, 3, PRICE),))
    stock_is(rt, neg, -3, "after the negative sale")
    return neg, s


@allure.epic("Sale")
@allure.feature("Sale Return - negative selling")
class TestNegativeReturn:

    @allure.story("TC-SALE-RN-270: negative sale of 3: return 1 -> stock -2 and Tk 20 back; return the other 2 -> stock 0, Tk 60 back in all")
    def test_part_then_rest(self, rt, owed):
        name, s = owed
        b = rt.snap()
        ok(rt.ret(s, [1], refunds=[("CASH", 20)]))
        stock_is(rt, name, -2, "after returning 1")
        ok(rt.ret(s, [2], refunds=[("CASH", 40)]))
        stock_is(rt, name, 0, "after returning all 3")
        expect(b, rt.snap(), {"acct CASH": -60})

    @allure.story("TC-SALE-RN-271: cancelling the return of a negative sale brings the negative stock and the cash back")
    def test_cancel(self, rt, owed):
        name, s = owed
        b = rt.snap()
        x = ok(rt.ret(s, [3], refunds=[("CASH", 60)]))
        ok(rt.cancel(x["id"]))
        stock_is(rt, name, -3, "after cancelling the return")
        expect(b, rt.snap(), {}, ignore=())

    @allure.story("TC-SALE-RN-272: more than was sold cannot be returned from a negative sale")
    def test_over_return(self, rt, owed):
        name, s = owed
        st, data = rt.ret(s, [4], refunds=[("CASH", 80)])
        assert 400 <= st < 500, f"4 of 3 pcs returned: {st} {str(data)[:200]}"
        stock_is(rt, name, -3, "after the refused return")

    @allure.story("TC-SALE-RN-273: Out of Stock Sale switched OFF afterwards does not stop the return of a negative sale")
    def test_switched_off(self, rt, owed):
        name, s = owed
        rt.set_config(outOfStockSale=False)
        ok(rt.ret(s, [1], refunds=[("CASH", 20)]))
        stock_is(rt, name, -2, "after returning 1")

    @allure.story("TC-SALE-RN-274: profit: after a negative sale is returned in full the Dashboard profit, Customer Return and treasury balance out")
    def test_dashboard(self, rt, page, neg):  # noqa: F811
        from pages.sale.dashboard_page import DashboardPage
        rt.set_config(outOfStockSale=True)
        a = DashboardPage(page).open().api()
        s = rt.sell(((neg, 3, PRICE),))
        ok(rt.ret(s, [3], refunds=[("CASH", 60)]))
        b = DashboardPage(page).open().api()
        got = {k: round(b[k] - a[k], 2) for k in ("profit", "customer_return", "treasury_total", "units_in_stock", "stock_value")}
        attach("change", got)
        assert got == {"profit": 0, "customer_return": 60, "treasury_total": 0, "units_in_stock": 0, "stock_value": 0}, got

    @allure.story("TC-SALE-RN-275: 1 of 3 returned, then 10 bought: the purchase covers the 2 pieces still owed, stock 8")
    def test_part_return_then_buy(self, rt, page, run_tag, owed):
        name, s = owed
        ok(rt.ret(s, [1], refunds=[("CASH", 20)]))
        _buy(page, run_tag, name)
        stock_is(rt, name, 8, "after buying 10")

    @allure.story("TC-SALE-RN-276: all 3 returned, then 10 bought: nothing is owed any more, stock 10")
    def test_full_return_then_buy(self, rt, page, run_tag, owed):
        name, s = owed
        ok(rt.ret(s, [3], refunds=[("CASH", 60)]))
        _buy(page, run_tag, name)
        stock_is(rt, name, 10, "after buying 10")

    @allure.story("TC-SALE-RN-277: 10 bought (Tk 12 a pc) after the negative sale, then 1 returned: stock 7 -> 8 in the bought batch, "
                  "profit taken back at the real cost (20 - 12 = Tk 8)")
    def test_buy_then_return(self, rt, page, run_tag, owed):
        name, s = owed
        _buy(page, run_tag, name)
        stock_is(rt, name, 7, "after buying 10")
        x = ok(rt.ret(rt.sale(s["id"]), [1], refunds=[("CASH", 20)]))
        stock_is(rt, name, 8, "after returning 1")
        assert len([b for b in rt.batches(name) if b["availableQuantity"]]) == 1, f"the piece went into another batch: {rt.batches(name)}"
        profit = float(rt.sale(x["id"])["approximateProfit"])
        assert profit == pytest.approx(-(PRICE - ACTUAL_PC), abs=0.02), f"profit of the return {profit}, expected {-(PRICE - ACTUAL_PC):g}"

    @allure.story("TC-SALE-RN-278: 10 in stock, 12 sold (stock -2): return 1 -> -1; return the other 11 -> all 10 back in their batch")
    def test_partly_covered(self, rt, page, run_tag, neg):  # noqa: F811
        rt.set_config(outOfStockSale=True)
        _buy(page, run_tag, neg)
        s = rt.sell(((neg, 12, PRICE),))
        stock_is(rt, neg, -2, "after selling 12 of 10")
        ok(rt.ret(s, [1], refunds=[("CASH", 20)]))
        stock_is(rt, neg, -1, "after returning 1")
        ok(rt.ret(s, [11], refunds=[("CASH", 220)]))
        stock_is(rt, neg, 10, "after returning the rest")

    @allure.story("TC-SALE-RN-279: two negative sales (3 and 2 pcs): returning the newer one leaves the older one owed, stock -3")
    def test_two_sales(self, rt, owed):
        name, _ = owed
        s2 = rt.sell(((name, 2, PRICE),))
        stock_is(rt, name, -5, "after the second negative sale")
        ok(rt.ret(s2, [2], refunds=[("CASH", 40)]))
        stock_is(rt, name, -3, "after returning the second sale")

    @allure.story("TC-SALE-RN-280: negative Due sale: returning 1 pc lowers the Due by Tk 20 and the owed pieces by 1")
    def test_due(self, rt, cust, neg):  # noqa: F811
        rt.set_config(outOfStockSale=True)
        c = cust("negdue")
        s = rt.sell(((neg, 3, PRICE),), customer=c, paid=0, settle="DUE")
        b = rt.snap(c)
        ok(rt.ret(s, [1]))
        expect(b, rt.snap(c), {"customer": -20})
        stock_is(rt, neg, -2, "after returning 1")

    @allure.story("TC-SALE-RN-281: a box of 10 sold into negative stock, 4 pieces returned: stock -6, Tk 80 back")
    def test_box(self, rt, neg):  # noqa: F811
        rt.set_config(outOfStockSale=True)
        s = rt.sell(((neg, 1, PRICE * 10, "BOX"),))
        stock_is(rt, neg, -10, "after selling a box")
        b = rt.snap()
        ok(rt.ret(s, [4], refunds=[("CASH", 80)]))
        stock_is(rt, neg, -6, "after returning 4 pcs")
        expect(b, rt.snap(), {"acct CASH": -80})

    @allure.story("TC-SALE-RN-282: a product with no stock taken in an exchange goes to -1; returning it again brings it to 0")
    def test_exchange_into_negative(self, rt, neg):  # noqa: F811
        rt.set_config(outOfStockSale=True)
        x = ok(rt.ret(rt.sell(), [1], exchange=[(neg, 1, PRICE)], refunds=[("CASH", 30)]))
        stock_is(rt, neg, -1, "after taking 1 in exchange")
        full = rt.sale(x["id"])
        item = next(i for i in full["items"] if i.get("exchange"))
        ok(rt.ret(full, [1], refunds=[("CASH", 20)], ids=[item["id"]]))
        stock_is(rt, neg, 0, "after returning the exchanged piece")

    @allure.story("TC-SALE-RN-283: a negative sale exchanged for another product: the owed piece is gone, the new product leaves its stock")
    def test_exchange_negative_item(self, rt, owed):
        name, s = owed
        b = rt.snap()
        ok(rt.ret(s, [1], exchange=[(TP, 1, 50)], payments=[("CASH", 30)]))
        stock_is(rt, name, -2, "after the exchange")
        expect(b, rt.snap(), {"acct CASH": 30, f"stock {TP}": -1})

    @allure.story("TC-SALE-RN-284: No Invoice return of 1 pc of a product with stock -3: stock -2")
    def test_no_invoice(self, rt, owed):
        name, _ = owed
        rt.set_config(noInvoiceReturn=True)
        ok(rt.no_invoice(name, qty=1, price=20, refunds=[("CASH", 20)]))
        stock, _b = state(rt, name)
        assert stock == -2, f"stock {stock:g}, expected -2"
