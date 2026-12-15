"""Sale Return, new process: what a return, exchange or cancel moves (stock, batch, accounts, customer, record) and the refund sums. TC-SALE-RN-101.."""
from __future__ import annotations

import pytest
import allure

from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, diff, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


def ok(res):
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def refused(res, why: str = ""):
    assert 400 <= res[0] < 500, f"{why or 'must be refused (4xx)'}: {res[0]} {str(res[1])[:250]}"


B = f"batch {TP} QA_SALE_TP_1"


@allure.epic("Sale")
@allure.feature("Sale Return - money and stock")
class TestRefund:

    @allure.story("TC-SALE-RN-101: walk-in refund by each payment method leaves that account only; stock and batch +1")
    @pytest.mark.parametrize("m", ["CASH", "BANK", "CARD", "MFS"])
    def test_walkin_refund_by_method(self, rt, m):
        s = rt.sell(method=m)
        b = rt.snap()
        ok(rt.ret(s, [1], refunds=[(m, 50)]))
        expect(b, rt.snap(), {f"acct {m}": -50, f"stock {TP}": 1, B: 1, "sum totalReturned": 50, "sum totalRefunded": 50})

    @allure.story("TC-SALE-RN-102: refund by a method other than the sale's")
    def test_refund_by_other_method(self, rt):
        s = rt.sell(method="BANK")
        b = rt.snap()
        ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        expect(b, rt.snap(), {"acct CASH": -50, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-103: refund split over two methods")
    def test_split_refund(self, rt):
        s = rt.sell()
        b = rt.snap()
        ok(rt.ret(s, [2], refunds=[("CASH", 60), ("MFS", 40)]))
        expect(b, rt.snap(), {"acct CASH": -60, "acct MFS": -40, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-104: registered customer: all cash / all to balance / part each")
    @pytest.mark.parametrize("cash", [50, 0, 10])
    def test_registered_refund(self, rt, cust, cash):
        c = cust()
        s = rt.sell(customer=c)
        b = rt.snap(c)
        ok(rt.ret(s, [1], refunds=[("CASH", cash)]))
        expect(b, rt.snap(c), {"acct CASH": -cash, "customer": -(50 - cash), f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-105: refund above the return price is refused")
    @pytest.mark.parametrize("amount", [50.5, 51, 100, 10**9])
    def test_refund_above_price(self, rt, cust, amount):
        refused(rt.ret(rt.sell(customer=cust()), [1], refunds=[("CASH", amount)]))

    @allure.story("TC-SALE-RN-106: a walk-in must get exactly the refund (less / none refused)")
    @pytest.mark.parametrize("amount", [0, 10, 49])
    def test_walkin_exact(self, rt, amount):
        refused(rt.ret(rt.sell(), [1], refunds=[("CASH", amount)]))

    @allure.story("TC-SALE-RN-107: negative or tampered refund amounts are refused")
    @pytest.mark.parametrize("pairs", [[("CASH", -50)], [("CASH", 100), ("CASH", -50)]])
    def test_negative_refund(self, rt, cust, pairs):
        refused(rt.ret(rt.sell(customer=cust()), [1], refunds=pairs))

    @allure.story("TC-SALE-RN-108: a Due sale: the seller may refund cash (owner rule 22)")
    @pytest.mark.parametrize("paid", [0, 40])
    def test_due_sale_cash(self, rt, cust, paid):
        c = cust()
        s = rt.sell(customer=c, paid=paid, settle="DUE")
        b = rt.snap(c)
        res = rt.ret(s, [1], refunds=[("CASH", 50)])
        assert res[0] < 300, f"cash refund on a Due sale refused: {res[0]} {res[1].get('message') if isinstance(res[1], dict) else res[1]}"
        expect(b, rt.snap(c), {"acct CASH": -50, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-109: a Due sale adjusted: customer and the sale's Due fall by the refund, no cash")
    def test_due_sale_adjust(self, rt, cust):
        c = cust()
        s = rt.sell(customer=c, paid=0, settle="DUE")
        b = rt.snap(c)
        ok(rt.ret(s, [1]))
        expect(b, rt.snap(c), {"customer": -50, f"stock {TP}": 1})
        assert rt.sale(s["id"])["dueAmount"] == pytest.approx(50), "the sale's Due did not fall to 50"

    @allure.story("TC-SALE-RN-110: full return of a part-paid sale: Due cleared, the paid part refunded")
    def test_part_paid_full_return(self, rt, cust):
        c = cust()
        s = rt.sell(customer=c, paid=40, settle="DUE")
        b = rt.snap(c)
        ok(rt.ret(s, [2], refunds=[("CASH", 40)]))
        expect(b, rt.snap(c), {"acct CASH": -40, "customer": -60, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-111: a sale paid from the customer's Advance goes back to the Advance")
    def test_advance_sale(self, rt, cust):
        c = cust("adv", 100, "Advance")
        s = rt.sell(customer=c, paid=0, settle="DUE")
        b = rt.snap(c)
        ok(rt.ret(s, [2]))
        expect(b, rt.snap(c), {"customer": -100, f"stock {TP}": 2})


@allure.epic("Sale")
@allure.feature("Sale Return - quantities")
class TestQuantity:

    @allure.story("TC-SALE-RN-120: invalid return quantities are refused by the server")
    @pytest.mark.parametrize("q", [3, -1, 0.5, 10**9])
    def test_bad_qty(self, rt, cust, q):
        c = cust()
        s = rt.sell(customer=c)
        b = rt.snap(c)
        refused(rt.ret(s, [q]), f"return of {q} of 2 pcs accepted")
        expect(b, rt.snap(c), {})

    @allure.story("TC-SALE-RN-121: no item, zero quantity, unknown or foreign sale item are refused")
    @pytest.mark.parametrize("kind", ["empty", "zero", "unknown", "foreign"])
    def test_bad_items(self, rt, cust, kind):
        s, other = rt.sell(customer=cust()), rt.sell(customer=cust())
        item = {"empty": None, "zero": (s["items"][0]["id"], 0), "unknown": (99999999, 1), "foreign": (other["items"][0]["id"], 1)}[kind]
        body = {"items": [{"saleItemId": item[0], "quantity": item[1]}] if item else [], "exchangeItems": [], "discountType": "PERCENTAGE",
                "discountValue": 0, "cardCommissionPercent": 0, "payments": [], "refunds": [], "note": ""}
        refused(rt.call("POST", f"sales/return/{s['id']}/{PID}", body))

    @allure.story("TC-SALE-RN-122: the same line sent twice cannot return more than was sold")
    def test_duplicate_line(self, rt, cust):
        s = rt.sell(customer=cust())
        i = s["items"][0]["id"]
        refused(rt.ret(s, [2, 2], ids=[i, i]), "2 + 2 of 2 pcs accepted")

    @allure.story("TC-SALE-RN-123: after a part return only the rest can be returned; a full one closes the sale")
    def test_remaining(self, rt, cust):
        s = rt.sell(customer=cust())
        ok(rt.ret(s, [1]))
        refused(rt.ret(s, [2]), "2 of 1 remaining accepted")
        ok(rt.ret(s, [1]))
        refused(rt.ret(s, [1]), "a fully returned sale was returned again")
        assert "RETURNED" in rt.sale(s["id"])["status"] and "PARTIALLY" not in rt.sale(s["id"])["status"]

    @allure.story("TC-SALE-RN-124: a box sale: at most its 10 pieces; 1 piece = a tenth")
    def test_box_sale(self, rt):
        s = rt.sell(((TP, 1, 500, "BOX"),))
        refused(rt.ret(s, [11], refunds=[("CASH", 550)]), "11 pcs of a 10-pc box accepted")
        b = rt.snap()
        ok(rt.ret(s, [10], refunds=[("CASH", 500)]))
        expect(b, rt.snap(), {"acct CASH": -500, f"stock {TP}": 10})

    @allure.story("TC-SALE-RN-125: a cancelled sale cannot be returned")
    def test_cancelled_sale(self, rt, cust):
        s = rt.sell(customer=cust())
        ok(rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {}))
        refused(rt.ret(s, [1]), "a cancelled sale was returned")

    @allure.story("TC-SALE-RN-126: two identical returns at the same moment: only one is accepted")
    def test_race(self, rt, page, cust):
        c = cust()
        s = rt.sell(((TP, 1, 50),), customer=c)
        b = rt.snap(c)
        body = {"items": [{"saleItemId": s["items"][0]["id"], "quantity": 1}], "exchangeItems": [], "discountType": "PERCENTAGE", "discountValue": 0,
                "cardCommissionPercent": 0, "payments": [], "refunds": [], "note": ""}
        from pages.sale.sale_edit_page import API
        import json
        got = page.evaluate("""async ([u,h,b]) => (await Promise.all([1,2,3].map(() => fetch(u,{method:'POST',headers:h,credentials:'include',body:b})))).map(r => r.status)""",
                            [API + f"sales/return/{s['id']}/{PID}", {**rt.api.auth, "Content-Type": "application/json"}, json.dumps(body)])
        assert sum(x < 300 for x in got) == 1, f"three identical returns answered {got}"
        expect(b, rt.snap(c), {"customer": -50, f"stock {TP}": 1})


@allure.epic("Sale")
@allure.feature("Sale Return - refund calculation")
class TestCalculation:

    @allure.story("TC-SALE-RN-130: line discount: 2 x 50 less 10 % -> 1 pc = 45")
    def test_line_discount(self, rt):
        s = rt.sell(((TP, 2, 50, "PIECE", 10),), paid=90)
        assert ok(rt.ret(s, [1], refunds=[("CASH", 45)]))["finalPrice"] == pytest.approx(45)

    @allure.story("TC-SALE-RN-131: general discount shared by price: A 2 x 50 + B 1 x 400, less 50 -> A 1 pc = 45, B = 360")
    def test_general_discount_share(self, rt):
        s = rt.sell(((TP, 2, 50), (C3, 1, 400)), disc_tk=50)
        a, b_ = [i["id"] for i in s["items"]] if s["items"][0]["productName"] == TP else [i["id"] for i in s["items"]][::-1]
        ok(rt.ret(s, [1], refunds=[("CASH", 45)], ids=[a]))
        ok(rt.ret(s, [1], refunds=[("CASH", 360)], ids=[b_]))

    @allure.story("TC-SALE-RN-132: Less & Sale (bill 100, paid 80) -> 1 pc = 40")
    def test_less_sale(self, rt):
        ok(rt.ret(rt.sell(paid=80, settle="LESS"), [1], refunds=[("CASH", 40)]))

    @allure.story("TC-SALE-RN-133: Profit & Sale (bill 100, paid 120): the whole extra Tk 20 goes back with the first return "
                  "(answer 26): 2 pcs -> 120; 1 pc -> 70, then 1 pc -> 50")
    @pytest.mark.parametrize("steps", [[(2, 120)], [(1, 70), (1, 50)]], ids=["all-at-once", "one-by-one"])
    def test_profit_sale(self, rt, steps):
        s = rt.sell(paid=120, settle="PROFIT")
        b = rt.snap()
        for qty, amount in steps:
            ok(rt.ret(s, [qty], refunds=[("CASH", amount)]))
        expect(b, rt.snap(), {"acct CASH": -120, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-134: the card commission is not refunded (bill 100, 2 %, paid 102 -> 100)")
    def test_card_commission(self, rt):
        ok(rt.ret(rt.sell(paid=102, method="CARD", commission=2), [2], refunds=[("CARD", 100)]))

    @allure.story("TC-SALE-RN-135: three one-piece returns of a Tk 140 sale never refund more than Tk 140")
    def test_part_returns_total(self, rt, cust):
        c = cust()
        s = rt.sell(((TP, 3, 50),), customer=c, disc_tk=10)
        b = rt.customer(c)
        for _ in range(3):
            ok(rt.ret(s, [1]))
        assert b - rt.customer(c) == pytest.approx(140), f"three returns gave back {b - rt.customer(c):g} on a Tk 140 sale"

    @allure.story("TC-SALE-RN-136: the final refund is a whole taka (46.67 -> 47)")
    def test_rounded(self, rt):
        assert ok(rt.ret(rt.sell(((TP, 3, 50),), disc_tk=10), [1], refunds=[("CASH", 47)]))["finalPrice"] == 47

    @allure.story("TC-SALE-RN-137: profit of the return document = the returned pieces' profit")
    def test_profit(self, rt):
        assert float(ok(rt.ret(rt.sell(), [1], refunds=[("CASH", 50)]))["approximateProfit"]) == pytest.approx(-48.2, abs=0.2)


@allure.epic("Sale")
@allure.feature("Sale Return - exchange")
class TestExchange:

    @allure.story("TC-SALE-RN-140: dearer item, walk-in pays the difference (50 -> 420: pays 370)")
    def test_dearer(self, rt):
        s = rt.sell()
        b = rt.snap(products=(TP, C3))
        ok(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        expect(b, rt.snap(products=(TP, C3)), {"acct CASH": 370, f"stock {TP}": 1, f"stock {C3}": -1, "sum exchangeCount": 1, "sum totalExchanged": 420})

    @allure.story("TC-SALE-RN-141: walk-in paying less or more than the difference is refused")
    @pytest.mark.parametrize("paid", [0, 369, 371])
    def test_walkin_wrong_payment(self, rt, paid):
        refused(rt.ret(rt.sell(), [1], exchange=[(C3, 1, 420)], payments=[("CASH", paid)]))

    @allure.story("TC-SALE-RN-142: registered customer pays less (Due) / more (Advance) / nothing")
    @pytest.mark.parametrize("paid", [0, 300, 370, 400])
    def test_registered_payment(self, rt, cust, paid):
        c = cust(f"ex{paid}")
        s = rt.sell(customer=c)
        b = rt.snap(c, (TP, C3))
        ok(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", paid)]))
        expect(b, rt.snap(c, (TP, C3)), {"acct CASH": paid, "customer": 370 - paid, f"stock {TP}": 1, f"stock {C3}": -1})

    @allure.story("TC-SALE-RN-143: cheaper item: the rest back in cash or to the balance")
    @pytest.mark.parametrize("cash", [44, 0, 20])
    def test_cheaper(self, rt, cust, cash):
        c = cust()
        s = rt.sell(customer=c)
        b = rt.snap(c)
        ok(rt.ret(s, [1], exchange=[(TP, 1, 6)], refunds=[("CASH", cash)]))
        expect(b, rt.snap(c), {"acct CASH": -cash, "customer": -(44 - cash)})

    @allure.story("TC-SALE-RN-144: equal price: no money moves")
    def test_equal(self, rt):
        s = rt.sell()
        b = rt.snap()
        ok(rt.ret(s, [1], exchange=[(TP, 1, 50)]))
        expect(b, rt.snap(), {})

    @allure.story("TC-SALE-RN-145: several items back, several taken; line discount on the new item")
    def test_many(self, rt):
        s = rt.sell(((TP, 2, 50), (C3, 1, 400)))
        b = rt.snap(products=(TP, C3))
        ok(rt.ret(s, [1, 1], exchange=[(TP, 3, 50, "PIECE", 10), (C3, 1, 420)], payments=[("CASH", 105)]))
        expect(b, rt.snap(products=(TP, C3)), {"acct CASH": 105, f"stock {TP}": -2})

    @allure.story("TC-SALE-RN-146: the new item is paid by each method")
    @pytest.mark.parametrize("m", ["BANK", "CARD", "MFS"])
    def test_pay_by_method(self, rt, m):
        s = rt.sell()
        b = rt.snap(products=(TP, C3))
        ok(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[(m, 370)]))
        expect(b, rt.snap(products=(TP, C3)), {f"acct {m}": 370, f"stock {TP}": 1, f"stock {C3}": -1})

    @allure.story("TC-SALE-RN-147: out-of-stock quantity: refused with Out of Stock Sale OFF, allowed with ON")
    @pytest.mark.parametrize("on", [False, True])
    def test_out_of_stock(self, rt, cust, on):
        rt.set_config(outOfStockSale=on)
        qty = int(rt.product(C3)["quantity"]) + 1
        s = rt.sell(customer=cust("oos"))
        res = rt.ret(s, [1], exchange=[(C3, qty, 420)])
        if res[0] < 300:
            assert rt.cancel(res[1]["id"])[0] < 300, f"CLEAN-UP: return {res[1]['id']} could not be cancelled"
        assert (res[0] < 300) is on, f"Out of Stock Sale {on}: {qty} pcs in exchange -> {res[0]} {str(res[1])[:200]}"

    @allure.story("TC-SALE-RN-148: Allow Loss Sale applies to an exchange: OFF refuses an item below its batch cost (owner 2026-12-13), "
                  "at cost is allowed, ON allows the loss")
    @pytest.mark.parametrize("loss, price, allowed", [(False, 100, False), (False, 369.59, False), (False, 369.6, True), (True, 100, True)],
                             ids=["off-100", "off-1-paisa-below", "off-at-cost", "on-100"])
    def test_below_cost(self, rt, cust, loss, price, allowed):
        s = rt.sell(customer=cust())
        rt.set_config(allowLossSale=loss)
        res = rt.ret(s, [1], exchange=[(C3, 1, price)])
        if res[0] < 300:
            assert rt.cancel(res[1]["id"])[0] < 300, f"CLEAN-UP: return {res[1]['id']} could not be cancelled"
        msg = res[1].get("message") if isinstance(res[1], dict) else str(res[1])[:200]
        assert (res[0] < 300) is allowed, f"Allow Loss Sale {loss}, 3-C at Tk {price} in exchange: {res[0]} {msg}"
        if not allowed:
            assert res[0] == 400 and "below cost" in (msg or ""), f"refused, but not by the cost rule: {res[0]} {msg}"

    @allure.story("TC-SALE-RN-149: Separate Cashier ON: an exchange waits for the cashier like a return (answer 28)")
    @allure.issue("BUG-SALE-123")
    def test_separate_cashier(self, rt, cust):
        c = cust()
        s = rt.sell(customer=c)
        rt.set_config(separateCashier=True)
        before = rt.snap(c, products=(TP, C3))
        x = ok(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        moved = diff(before, rt.snap(c, products=(TP, C3)))
        rt.set_config(separateCashier=False)                       # with it ON a cancel waits for the cashier too
        assert rt.cancel(x["id"])[0] < 300, f"CLEAN-UP: return {x['id']} could not be cancelled"
        assert x["awaitingCashier"] and not moved, f"waiting for the cashier: {x['awaitingCashier']}; changed without approval: {moved or 'nothing'}"

    @allure.story("TC-SALE-RN-150: invalid exchange lines are refused (qty 0 / -1 / 0.5, price -1, discount 101 %)")
    @pytest.mark.parametrize("line", [(TP, 0, 50), (TP, -1, 50), (TP, 0.5, 50), (TP, 1, -1), (TP, 1, 50, "PIECE", 101)], ids=str)
    def test_bad_line(self, rt, cust, line):
        refused(rt.ret(rt.sell(customer=cust()), [1], exchange=[line]))

    @allure.story("TC-SALE-RN-151: an exchange without a returned item is refused")
    def test_exchange_only(self, rt, cust):
        refused(rt.ret(rt.sell(customer=cust()), [], exchange=[(TP, 1, 50)]))

    @allure.story("TC-SALE-RN-152: an exchanged item can be returned or exchanged again (owner rule 22)")
    @pytest.mark.parametrize("how", ["return", "exchange"])
    def test_again(self, rt, cust, how):
        c = cust()
        x = ok(rt.ret(rt.sell(customer=c), [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        doc = rt.sale(x["id"])
        item = next(i for i in doc["items"] if i.get("exchange"))
        b = rt.snap(c, (TP, C3))
        ok(rt.ret(doc, [1], ids=[item["id"]], refunds=[("CASH", 420)]) if how == "return"
           else rt.ret(doc, [1], ids=[item["id"]], exchange=[(TP, 1, 420)]))
        want = {"acct CASH": -420, f"stock {C3}": 1} if how == "return" else {f"stock {TP}": -1, f"stock {C3}": 1}
        expect(b, rt.snap(c, (TP, C3)), want)


@allure.epic("Sale")
@allure.feature("Sale Return - No Invoice")
class TestNoInvoice:

    def _batch(self, rt):
        return next(b for b in rt.batches(TP) if b["batchNo"] == "QA_SALE_TP_1")["id"]

    @allure.story("TC-SALE-RN-160: switched OFF, the No Invoice API is refused")
    def test_off(self, rt):
        rt.set_config(noInvoiceReturn=False)
        refused(rt.no_invoice(refunds=[("CASH", 2)], batch_id=self._batch(rt)))

    @allure.story("TC-SALE-RN-161: walk-in, own batch: cash out, that batch +1")
    def test_walkin(self, no_inv):
        rt = no_inv
        b = rt.snap()
        ok(rt.no_invoice(refunds=[("CASH", 2)], batch_id=self._batch(rt), detail="QA walk-in"))
        expect(b, rt.snap(), {"acct CASH": -2, f"stock {TP}": 1, B: 1})

    @allure.story("TC-SALE-RN-162: registered customer: refund to balance / part cash")
    @pytest.mark.parametrize("cash", [0, 4])
    def test_registered(self, no_inv, cust, cash):
        rt, c = no_inv, cust()
        b = rt.snap(c)
        ok(rt.no_invoice(price=10, customer=c, refunds=[("CASH", cash)], batch_id=self._batch(rt)))
        expect(b, rt.snap(c), {"acct CASH": -cash, "customer": -(10 - cash), f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-163: new batch named by the seller / generated by the system; its stock is 1")
    @pytest.mark.parametrize("named", [True, False])
    def test_new_batch(self, no_inv, run_tag, named):
        rt = no_inv
        old = {b["id"] for b in rt.batches(TP)}
        exp = 1893456000000                                           # 2030-01-01
        x = ok(rt.no_invoice(refunds=[("CASH", 2)], new={"batchNo": f"QA_RN_{run_tag}" if named else None, "expiryDate": exp if named else None}))
        new = [b for b in rt.batches(TP) if b["id"] not in old]
        rt.cancel(x["id"])
        assert len(new) == 1 and new[0]["availableQuantity"] == 1 and new[0]["batchNo"], f"new batches: {new}"
        if named:
            assert new[0]["batchNo"] == f"QA_RN_{run_tag}" and new[0]["expiryDate"], str(new[0])

    @allure.story("TC-SALE-RN-164: the same batch name twice does not make two batches")
    def test_duplicate_batch(self, no_inv):
        rt = no_inv
        res = rt.no_invoice(refunds=[("CASH", 2)], new={"batchNo": "QA_SALE_TP_1", "expiryDate": None})
        same = [b for b in rt.batches(TP) if b["batchNo"] == "QA_SALE_TP_1"]
        if res[0] < 300:
            rt.cancel(res[1]["id"])
        assert len(same) == 1, f"two batches named QA_SALE_TP_1 ({res[0]})"

    @allure.story("TC-SALE-RN-165: invalid quantity or price is refused")
    @pytest.mark.parametrize("qty, price", [(0, 2), (-1, 2), (0.5, 2), (1, -1)])   # price 0 is allowed: the seller may type any price (answer 22)
    def test_bad(self, no_inv, cust, qty, price):
        rt = no_inv
        refused(rt.no_invoice(qty=qty, price=price, customer=cust(), batch_id=self._batch(rt)))

    @allure.story("TC-SALE-RN-166: the seller may type any refund price (Tk 5 for a Tk 1.80 batch)")
    def test_any_price(self, no_inv):
        ok(no_inv.no_invoice(price=5, refunds=[("CASH", 5)], batch_id=self._batch(no_inv)))

    @allure.story("TC-SALE-RN-167: a batch of another product is refused")
    def test_foreign_batch(self, no_inv, cust):
        refused(no_inv.no_invoice(customer=cust(), batch_id=no_inv.batches(C3)[0]["id"]))

    @allure.story("TC-SALE-RN-168: No Invoice exchange: the difference is paid")
    def test_exchange(self, no_inv):
        rt = no_inv
        b = rt.snap(products=(TP, C3))
        ok(rt.no_invoice(price=20, batch_id=self._batch(rt), exchange=[(C3, 1, 420)], payments=[("CASH", 400)]))
        expect(b, rt.snap(products=(TP, C3)), {"acct CASH": 400, f"stock {TP}": 1, f"stock {C3}": -1})

    @allure.story("TC-SALE-RN-169: a walk-in must get the exact refund; more than the price is refused")
    @pytest.mark.parametrize("amount", [0, 5, 11])
    def test_walkin_exact(self, no_inv, amount):
        refused(no_inv.no_invoice(price=10, refunds=[("CASH", amount)], batch_id=self._batch(no_inv)))

    @allure.story("TC-SALE-RN-170: cancelling a No Invoice return reverses it")
    def test_cancel(self, no_inv, cust):
        rt, c = no_inv, cust()
        b = rt.snap(c)
        ok(rt.cancel(ok(rt.no_invoice(price=10, customer=c, refunds=[("CASH", 4)], batch_id=self._batch(rt)))["id"]))
        expect(b, rt.snap(c), {}, ignore=())


@allure.epic("Sale")
@allure.feature("Sale Return - return days")
class TestReturnDays:

    def _old(self, rt, days_min=2):
        from tests.sale.returns.rt import days_ago
        for pg in range(40):
            rows = rt.api.get(f"sales/{PID}?page={pg}&size=50&saleType=SALE")["content"]
            if not rows:
                break
            for r in rows:
                if days_ago(r["createdAt"]) >= days_min and r["status"] == "ACTIVE" and r.get("customer"):
                    d = rt.sale(r["id"])
                    if any(i["productName"] == TP and (i["returnedQty"] or 0) < i["qty"] for i in d["items"]):
                        return d, days_ago(r["createdAt"])
        pytest.skip("no older returnable sale")

    @allure.story("TC-SALE-RN-180: the last day (sale date + N) is allowed, the day after is blocked, the Owner included")
    @pytest.mark.parametrize("extra, allowed", [(0, True), (-1, False)], ids=["last-day", "one-day-late"])
    def test_boundary(self, rt, extra, allowed):
        s, age = self._old(rt)
        rt.set_config(saleReturnDays=age + extra)
        item = next(i for i in s["items"] if i["productName"] == TP and (i["returnedQty"] or 0) < i["qty"])
        res = rt.ret(s, [1], ids=[item["id"]])
        if res[0] < 300:
            rt.cancel(res[1]["id"])
        assert (res[0] < 300) is allowed, f"sale {age} days old, limit {age + extra}: {res[0]} {str(res[1])[:200]}"

    @allure.story("TC-SALE-RN-296: 0 return days = no limit: a sale 10 or more days old can still be returned (answer 29)")
    def test_zero_is_no_limit(self, rt):
        s, age = self._old(rt, days_min=10)
        rt.set_config(saleReturnDays=0)
        item = next(i for i in s["items"] if i["productName"] == TP and (i["returnedQty"] or 0) < i["qty"])
        res = rt.ret(s, [1], ids=[item["id"]])
        if res[0] < 300:
            assert rt.cancel(res[1]["id"])[0] < 300, f"CLEAN-UP: return {res[1]['id']} could not be cancelled"
        assert res[0] < 300, f"sale {age} days old, 0 return days: {res[0]} {str(res[1])[:200]}"

    @allure.story("TC-SALE-RN-181: the limit also blocks an exchange")
    def test_exchange_blocked(self, rt):
        s, age = self._old(rt)
        rt.set_config(saleReturnDays=age - 1)
        item = next(i for i in s["items"] if i["productName"] == TP)
        refused(rt.ret(s, [1], ids=[item["id"]], exchange=[(TP, 1, 50)]))

    @allure.story("TC-SALE-RN-182: a sale made today is inside a 1-day limit")
    def test_today(self, rt, cust):
        rt.set_config(saleReturnDays=1)
        ok(rt.ret(rt.sell(customer=cust()), [1]))

    @allure.story("TC-SALE-RN-183: No Invoice is never limited")
    def test_no_invoice_unlimited(self, rt):
        rt.set_config(saleReturnDays=1, noInvoiceReturn=True)
        ok(rt.no_invoice(refunds=[("CASH", 2)], batch_id=next(b for b in rt.batches(TP))["id"]))


@allure.epic("Sale")
@allure.feature("Sale Return - cancel")
class TestCancel:

    @allure.story("TC-SALE-RN-190: cancel puts everything back: cash, balance and exchange returns")
    @pytest.mark.parametrize("kind", ["cash", "balance", "dearer", "cheaper", "due"])
    def test_reverses(self, rt, cust, kind):
        c = cust()
        s = rt.sell(customer=c, **({"paid": 0, "settle": "DUE"} if kind == "due" else {}))
        b, d0 = rt.snap(c, (TP, C3)), rt.sale(s["id"])
        x = ok({"cash": lambda: rt.ret(s, [1], refunds=[("CASH", 50)]), "balance": lambda: rt.ret(s, [1]), "due": lambda: rt.ret(s, [1]),
                "dearer": lambda: rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]),
                "cheaper": lambda: rt.ret(s, [1], exchange=[(TP, 1, 6)], refunds=[("CASH", 44)])}[kind]())
        ok(rt.cancel(x["id"]))
        expect(b, rt.snap(c, (TP, C3)), {}, ignore=())
        d1 = rt.sale(s["id"])
        for k in ("status", "dueAmount", "paidAmount", "finalPrice", "approximateProfit"):
            assert d0.get(k) == d1.get(k), f"the sale's {k}: {d0.get(k)} -> {d1.get(k)}"

    @allure.story("TC-SALE-RN-191: cancelling twice changes nothing the second time")
    def test_twice(self, rt, cust):
        c = cust()
        x = ok(rt.ret(rt.sell(customer=c), [1]))
        ok(rt.cancel(x["id"]))
        b = rt.snap(c)
        refused(rt.cancel(x["id"]))
        expect(b, rt.snap(c), {}, ignore=())

    @allure.story("TC-SALE-RN-192: after a cancel the sale can be returned again")
    def test_return_again(self, rt, cust):
        s = rt.sell(customer=cust())
        ok(rt.cancel(ok(rt.ret(s, [2]))["id"]))
        ok(rt.ret(s, [2]))

    @allure.story("TC-SALE-RN-193: refused when the returned stock was sold (No Invoice new batch, then all stock of it sold)")
    def test_stock_sold(self, no_inv, cust, run_tag):
        rt, c = no_inv, cust()
        x = ok(rt.no_invoice(customer=c, price=2, new={"batchNo": f"QA_RN_S{run_tag}", "expiryDate": (__import__("time").time_ns() // 10**6) + 86_400_000 * 3}))
        sold = rt.sell(((TP, 1, 50),), customer=c)                    # the nearest expiry is sold first: this takes the new batch
        took = [b["batchNo"] for b in sold["items"][0]["batches"]]
        res = rt.cancel(x["id"])
        rt.call("PUT", f"sales/cancel/{sold['id']}/{PID}", {})
        if res[0] >= 300:
            rt.cancel(x["id"])
        assert took == [f"QA_RN_S{run_tag}"], f"set-up: the sale took {took}"
        refused(res, "a return whose stock was sold was cancelled")

    @allure.story("TC-SALE-RN-194: refused when the exchanged item was returned")
    def test_exchange_returned(self, rt, cust):
        x = ok(rt.ret(rt.sell(customer=cust()), [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        doc = rt.sale(x["id"])
        item = next(i for i in doc["items"] if i.get("exchange"))
        ok(rt.ret(doc, [1], ids=[item["id"]]))
        refused(rt.cancel(x["id"]))

    @allure.story("TC-SALE-RN-195: a sale with a return cannot be cancelled (answer 6)")
    def test_cancel_sale_with_return(self, rt, cust):
        s = rt.sell(customer=cust())
        ok(rt.ret(s, [1]))
        refused(rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {}), "a sale with a return was cancelled")

    @allure.story("TC-SALE-RN-196: unknown return id and a normal sale's id are refused")
    def test_bad_id(self, rt, cust):
        refused(rt.cancel(99999999))
        refused(rt.cancel(rt.sell(customer=cust())["id"]), "a normal sale was cancelled through the return API")
