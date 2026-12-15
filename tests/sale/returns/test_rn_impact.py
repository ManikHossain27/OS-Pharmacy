"""Sale Return, new process: every return case and what it changes on the Dashboard (tiles and report), payment accounts, product and batch
stock (API and My Products), the customer's wallet (API, Customer list, Customer Ledger closing balance), the original sale and the
Sale Return Record. TC-SALE-RN-200..224.

Each piece of TEST PRODUCT is sold at Tk 50 and costs the batch cost (QA_SALE_TP_1, Tk 1.80); 3-C sells at Tk 420 (batch QA_SALE_3C_1).
Profit of a return = -(refund value - cost); of an exchange item = price - cost.
"""
from __future__ import annotations

import datetime as dt
import json
import re

import allure
import pytest

from tests.sale.returns.impact import Impact
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import attach

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]
TPB, C3B = "QA_SALE_TP_1", "QA_SALE_3C_1"


@pytest.fixture()
def imp(page, rt) -> Impact:
    return Impact(page, rt)


@pytest.fixture()
def costs(imp) -> tuple[float, float]:
    return imp.cost(TP, TPB), imp.cost(C3, C3B)


def made(res) -> dict:
    assert res[0] < 300, f"the return was refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def name_of(cust, key: str) -> str:
    return cust.info[key]["customerName"]


def ui_return(scr, sale, qtys, refund=None, pay=None, exchange=(), method=None) -> tuple[dict, str, str]:
    """Do the return on the Sale Return screens; (return record, return screen text, checkout text)."""
    scr.open(sale["id"])
    for i, q in enumerate(qtys):
        if q:
            scr.set_qty(i, q)
    for e in exchange:
        scr.add_exchange(*e)
    screen = scr.flat()
    scr.to_checkout()
    if method:
        scr.method(method)
    if refund is not None or pay is not None:
        scr.amount(refund if refund is not None else pay)
    checkout = scr.flat()
    attach("screens", {"return screen": screen[-1200:], "checkout": checkout[-1500:]})
    seen = scr.complete()
    assert len(seen) == 1 and seen[0][0] < 300, f"Complete Sale Return: {[(s, r[:300]) for s, _, r in seen]}"
    data = json.loads(seen[0][2])
    return data.get("data", data), screen, checkout


def record_row(rec, number: str) -> str:
    rec.open().search(number)
    return re.sub(r"\s+", " ", rec.row(number).inner_text())


def ret_value(price, cost, qty=1):
    """Profit change of returning ``qty`` pieces sold at ``price``."""
    return round(-(price - cost) * qty, 2)


# --------------------------------------------------------------------------------------------------------------------- returns
@allure.epic("Sale")
@allure.feature("Sale Return - what a return changes")
class TestReturnImpact:

    @allure.story("TC-SALE-RN-200: walk-in returns 1 of 2 on the screens, Tk 50 cash back")
    def test_walkin_cash(self, rt, imp, scr, rec, costs):
        c, _ = costs
        s = rt.sell()
        b = imp.look()
        r, _, _ = ui_return(scr, s, [1])
        imp.check(b, imp.look(), {"cash": -50, "customer_return": 50, "profit": ret_value(50, c), "units_in_stock": 1, "stock_value": c,
                                  f"stock {TP}": 1, f"batch {TP} {TPB}": 1})
        assert rt.sale(s["id"])["status"] == "PARTIALLY_RETURNED"
        row = record_row(rec, r["saleNumber"])
        assert all(x in row for x in (s["saleNumber"], "Walk in", "Tk 50", "CASH", "Refunded")), row

    @allure.story("TC-SALE-RN-201: registered returns 1 on the screens: Tk 30 cash, Tk 20 to the wallet (Advance)")
    def test_registered_part_cash(self, rt, imp, scr, rec, cust, costs):
        c, _ = costs
        cust("r201")
        n = name_of(cust, "r201")
        s = rt.sell(customer=cust("r201"))
        b = imp.look(n)
        r, _, co = ui_return(scr, s, [1], refund=30)
        assert re.search(r"Advance", co), f"the checkout does not say the rest goes to the wallet: {co[-400:]}"
        imp.check(b, imp.look(n), {"cash": -30, "wallet": -20, "customer_return": 50, "profit": ret_value(50, c), "units_in_stock": 1,
                                   "stock_value": c, f"stock {TP}": 1, f"batch {TP} {TPB}": 1})
        row = record_row(rec, r["saleNumber"])
        assert "Tk 30" in row and "Advance" in row, row

    @allure.story("TC-SALE-RN-202: registered returns 1, nothing in cash: all Tk 50 to the wallet")
    def test_registered_all_wallet(self, rt, imp, cust, costs):
        c, _ = costs
        cid = cust("r202")
        n = name_of(cust, "r202")
        s = rt.sell(customer=cid)
        b = imp.look(n)
        made(rt.ret(s, [1]))
        imp.check(b, imp.look(n), {"wallet": -50, "customer_return": 50, "profit": ret_value(50, c), "units_in_stock": 1, "stock_value": c,
                                   f"stock {TP}": 1, f"batch {TP} {TPB}": 1})

    @allure.story("TC-SALE-RN-203: Due sale (Tk 0 of 100 paid): a return of 1 on the screens lowers the Due by 50")
    def test_due_sale(self, rt, imp, scr, cust, costs):
        c, _ = costs
        cid = cust("r203")
        n = name_of(cust, "r203")
        s = rt.sell(customer=cid, paid=0, settle="DUE")
        b = imp.look(n)
        ui_return(scr, s, [1])
        imp.check(b, imp.look(n), {"wallet": -50, "due_sale": -50, "customer_due": -50, "customer_return": 50, "profit": ret_value(50, c),
                                   "units_in_stock": 1, "stock_value": c, f"stock {TP}": 1, f"batch {TP} {TPB}": 1})

    @allure.story("TC-SALE-RN-204: part-paid sale (60 of 100): return 1 (50) clears the Due 40, Tk 10 goes to the wallet")
    def test_part_paid(self, rt, imp, cust, costs):
        c, _ = costs
        cid = cust("r204")
        n = name_of(cust, "r204")
        s = rt.sell(customer=cid, paid=60, settle="DUE")
        b = imp.look(n)
        made(rt.ret(s, [1]))
        imp.check(b, imp.look(n), {"wallet": -50, "due_sale": -40, "customer_due": -40, "customer_return": 50, "profit": ret_value(50, c),
                                   "units_in_stock": 1, "stock_value": c, f"stock {TP}": 1, f"batch {TP} {TPB}": 1})

    @allure.story("TC-SALE-RN-205: part-paid sale after the Due is cleared: the 2nd piece with Tk 10 cash back, 40 to the wallet")
    def test_part_paid_then_cash(self, rt, imp, cust, costs):
        c, _ = costs
        cid = cust("r205")
        n = name_of(cust, "r205")
        s = rt.sell(customer=cid, paid=60, settle="DUE")
        made(rt.ret(s, [1]))
        b = imp.look(n)
        made(rt.ret(rt.sale(s["id"]), [1], refunds=[("CASH", 10)]))
        imp.check(b, imp.look(n), {"cash": -10, "wallet": -40, "customer_return": 50, "profit": ret_value(50, c), "units_in_stock": 1,
                                   "stock_value": c, f"stock {TP}": 1, f"batch {TP} {TPB}": 1})
        assert rt.sale(s["id"])["status"] in ("RETURNED", "FULLY_RETURNED")

    @allure.story("TC-SALE-RN-206: 3 x 50 - Tk 10 = 140, return 1: screen Return Price 46.67, Return to Customer 47.00; checkout 46.67 + Round Off 0.33 = 47; Tk 47 back")
    def test_discount_rounding(self, rt, imp, scr, costs):
        c, _ = costs
        s = rt.sell(((TP, 3, 50),), disc_tk=10)
        b = imp.look()
        _, screen, co = ui_return(scr, s, [1])
        imp.check(b, imp.look(), {"cash": -47, "customer_return": 47, "profit": ret_value(47, c), "units_in_stock": 1, "stock_value": c,
                                  f"stock {TP}": 1, f"batch {TP} {TPB}": 1})
        assert re.search(r"Return Price Tk 46\.67 Round Off Tk 0\.33 Final Price \(Refunded to Customer\) Tk 47\.00", co), co[-500:]
        shown = re.findall(r"Return to Customer Tk ([\d.,]+)", screen)
        assert shown and shown[-1] == "47.00", f"the return screen shows Return to Customer Tk {shown[-1] if shown else '?'} (owner: rounded, 47.00)"
        assert re.search(r"Return Price Tk 46\.67", screen), "the return screen's Return Price is not the exact 46.67"

    @allure.story("TC-SALE-RN-207: 1 box (10 pcs) at Tk 60, return 3 pieces: Tk 18 back, stock +3")
    def test_box_pieces(self, rt, imp, costs):
        c, _ = costs
        s = rt.sell(((TP, 1, 60, "BOX"),))
        b = imp.look()
        made(rt.ret(s, [3], refunds=[("CASH", 18)]))
        imp.check(b, imp.look(), {"cash": -18, "customer_return": 18, "profit": ret_value(6, c, 3), "units_in_stock": 3, "stock_value": round(3 * c, 2),
                                  f"stock {TP}": 3, f"batch {TP} {TPB}": 3})

    @allure.story("TC-SALE-RN-208: card sale 100 + 2 % commission (paid 102): return 1, Tk 50 back to the card; commission kept")
    def test_card_commission(self, rt, imp, costs):
        c, _ = costs
        s = rt.sell(method="CARD", commission=2, paid=102)
        b = imp.look()
        made(rt.ret(s, [1], refunds=[("CARD", 50)]))
        imp.check(b, imp.look(), {"card": -50, "customer_return": 50, "profit": ret_value(50, c), "units_in_stock": 1, "stock_value": c,
                                  f"stock {TP}": 1, f"batch {TP} {TPB}": 1})

    @allure.story("TC-SALE-RN-209: part return after a part return: what is left is shown, over-return refused")
    def test_part_after_part(self, rt, imp, scr, costs):
        c, c3 = costs
        s = rt.sell(((TP, 3, 50), (C3, 1, 420)))
        made(rt.ret(s, [1, 0], refunds=[("CASH", 50)]))
        b = imp.look(screens=False)
        made(rt.ret(rt.sale(s["id"]), [1, 1], refunds=[("CASH", 470)]))
        imp.check(b, imp.look(screens=False), {"cash": -470, "customer_return": 470, "profit": round(ret_value(50, c) + ret_value(420, c3), 2),
                                               "units_in_stock": 2, "stock_value": round(c + c3, 2), f"stock {TP}": 1, f"batch {TP} {TPB}": 1,
                                               f"stock {C3}": 1, f"batch {C3} {C3B}": 1})
        st, data = rt.ret(rt.sale(s["id"]), [2, 0])
        assert st >= 400, f"2 pieces returned when 1 was left: {st} {str(data)[:200]}"


# --------------------------------------------------------------------------------------------------------------------- exchange
@allure.epic("Sale")
@allure.feature("Sale Return - what an exchange changes")
class TestExchangeImpact:

    @allure.story("TC-SALE-RN-210: walk-in on the screens: return TEST PRODUCT (50), take 3-C (420), pays exactly 370")
    def test_walkin_dearer(self, rt, imp, scr, costs):
        c, c3 = costs
        s = rt.sell()
        b = imp.look()
        _, screen, co = ui_return(scr, s, [1], exchange=[(C3, 1, 420)])
        assert re.search(r"Customer Need to Pay Tk 370\.00", screen) and re.search(r"Total Paid Tk 370\.00", co), co[-400:]
        imp.check(b, imp.look(), {"cash": 370, "sales": 420, "customer_return": 50, "profit": round(ret_value(50, c) + 420 - c3, 2),
                                  "units_in_stock": 0, "stock_value": round(c - c3, 2), f"stock {TP}": 1, f"batch {TP} {TPB}": 1,
                                  f"stock {C3}": -1, f"batch {C3} {C3B}": -1})

    @allure.story("TC-SALE-RN-211: registered on the screens pays 300 of 370: Due 70 on the wallet")
    def test_registered_pays_less(self, rt, imp, scr, rec, cust, costs):
        c, c3 = costs
        cid = cust("x211")
        n = name_of(cust, "x211")
        s = rt.sell(customer=cid)
        b = imp.look(n)
        r, _, co = ui_return(scr, s, [1], exchange=[(C3, 1, 420)], pay=300)
        assert re.search(r"Total Paid Tk 300\.00 Due Tk 70\.00", co), co[-400:]
        imp.check(b, imp.look(n), {"cash": 300, "wallet": 70, "customer_due": 70, "due_sale": 70, "sales": 420, "customer_return": 50,
                                   "profit": round(ret_value(50, c) + 420 - c3, 2), "units_in_stock": 0, "stock_value": round(c - c3, 2),
                                   f"stock {TP}": 1, f"batch {TP} {TPB}": 1, f"stock {C3}": -1, f"batch {C3} {C3B}": -1})
        assert "Due" in record_row(rec, r["saleNumber"])

    @allure.story("TC-SALE-RN-212: registered pays 400 of 370 (owner rule 6): Tk 30 Advance on the wallet")
    def test_registered_pays_more(self, rt, imp, cust, costs):
        c, c3 = costs
        cid = cust("x212")
        n = name_of(cust, "x212")
        s = rt.sell(customer=cid)
        b = imp.look(n)
        made(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 400)]))
        imp.check(b, imp.look(n), {"cash": 400, "wallet": -30, "sales": 420, "customer_return": 50, "profit": round(ret_value(50, c) + 420 - c3, 2),
                                   "units_in_stock": 0, "stock_value": round(c - c3, 2), f"stock {TP}": 1, f"batch {TP} {TPB}": 1,
                                   f"stock {C3}": -1, f"batch {C3} {C3B}": -1})

    @allure.story("TC-SALE-RN-213: cheaper item: return TEST PRODUCT (50), take 1 at Tk 6, Tk 44 back")
    def test_cheaper(self, rt, imp, costs):
        c, _ = costs
        s = rt.sell()
        b = imp.look()
        made(rt.ret(s, [1], exchange=[(TP, 1, 6)], refunds=[("CASH", 44)]))
        imp.check(b, imp.look(), {"cash": -44, "sales": 6, "customer_return": 50, "profit": -44, "units_in_stock": 0, "stock_value": 0})

    @allure.story("TC-SALE-RN-214: equal item (50 for 50): no money, profit unchanged")
    def test_equal(self, rt, imp):
        s = rt.sell()
        b = imp.look(screens=False)
        made(rt.ret(s, [1], exchange=[(TP, 1, 50)]))
        imp.check(b, imp.look(screens=False), {"sales": 50, "customer_return": 50, "profit": 0, "units_in_stock": 0, "stock_value": 0})

    @allure.story("TC-SALE-RN-215: the item taken in an exchange is returned from the exchange record (owner rule 8)")
    def test_return_exchanged_item(self, rt, imp, costs):
        _, c3 = costs
        s = rt.sell()
        ex = made(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        exs = rt.sale(ex["id"])
        qty = [1 if (i.get("productName") or (i.get("pharmacyProduct") or {}).get("productName")) == C3 else 0 for i in exs["items"]]
        assert any(qty), f"the exchange record has no 3-C line: {[i.get('productName') for i in exs['items']]}"
        b = imp.look(screens=False)
        made(rt.ret(exs, qty, refunds=[("CASH", 420)]))
        imp.check(b, imp.look(screens=False), {"cash": -420, "customer_return": 420, "profit": ret_value(420, c3), "units_in_stock": 1,
                                               "stock_value": c3, f"stock {C3}": 1, f"batch {C3} {C3B}": 1})

    @allure.story("TC-SALE-RN-216: the item taken in an exchange is exchanged again (owner rule 8)")
    def test_exchange_again(self, rt, imp, costs):
        c, c3 = costs
        s = rt.sell()
        ex = made(rt.ret(s, [1], exchange=[(TP, 1, 50)]))
        exs = rt.sale(ex["id"])
        qty = [1 if i.get("exchange") else 0 for i in exs["items"]]
        assert any(qty), f"no exchanged line in the exchange record: {[(i.get('productName'), i.get('exchange')) for i in exs['items']]}"
        b = imp.look(screens=False)
        made(rt.ret(exs, qty, exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        imp.check(b, imp.look(screens=False), {"cash": 370, "sales": 420, "customer_return": 50, "profit": round(ret_value(50, c) + 420 - c3, 2),
                                               "units_in_stock": 0, "stock_value": round(c - c3, 2), f"stock {TP}": 1, f"batch {TP} {TPB}": 1,
                                               f"stock {C3}": -1, f"batch {C3} {C3B}": -1})


# --------------------------------------------------------------------------------------------------------------------- cancel
@allure.epic("Sale")
@allure.feature("Sale Return - what Cancel Return changes")
class TestCancelImpact:

    @allure.story("TC-SALE-RN-217: cancel a return (30 cash + 20 wallet) from the Record: everything goes back")
    def test_cancel_return(self, rt, imp, rec, page, cust, costs):
        c, _ = costs
        cid = cust("c217")
        n = name_of(cust, "c217")
        s = rt.sell(customer=cid)
        r = made(rt.ret(s, [1], refunds=[("CASH", 30)]))
        b = imp.look(n)
        rec.open().search(r["saleNumber"])
        rec.action(r["saleNumber"], "Cancel Return")
        page.get_by_role("button", name="Yes, cancel it").click()
        page.wait_for_timeout(4_000)
        imp.check(b, imp.look(n), {"cash": 30, "wallet": 20, "customer_return": -50, "profit": -ret_value(50, c), "units_in_stock": -1,
                                   "stock_value": -c, f"stock {TP}": -1, f"batch {TP} {TPB}": -1})
        assert rt.sale(s["id"])["status"] == "ACTIVE", "the original sale is not back to a plain sale"

    @allure.story("TC-SALE-RN-218: cancel an exchange where the customer paid 300 of 370 (Due 70): everything goes back")
    def test_cancel_exchange(self, rt, imp, cust, costs):
        c, c3 = costs
        cid = cust("c218")
        n = name_of(cust, "c218")
        s = rt.sell(customer=cid)
        ex = made(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 300)]))
        b = imp.look(n)
        assert rt.cancel(ex["id"])[0] < 300
        imp.check(b, imp.look(n), {"cash": -300, "wallet": -70, "customer_due": -70, "due_sale": -70, "sales": -420, "customer_return": -50,
                                   "profit": -round(ret_value(50, c) + 420 - c3, 2), "units_in_stock": 0, "stock_value": round(c3 - c, 2),
                                   f"stock {TP}": -1, f"batch {TP} {TPB}": -1, f"stock {C3}": 1, f"batch {C3} {C3B}": 1})


# --------------------------------------------------------------------------------------------------------------------- No Invoice
@allure.epic("Sale")
@allure.feature("Sale Return - what a No Invoice return changes")
class TestNoInvoiceImpact:

    @allure.story("TC-SALE-RN-219: No Invoice on the screens, walk-in, own batch: refund price = batch cost, stock back into THAT batch")
    def test_own_batch_screen(self, no_inv, imp, scr, costs):
        c, _ = costs
        b = imp.look()
        scr.open(no_invoice=True)
        filled = scr.add_no_invoice(TP, 1, batch=TPB, price=c)
        scr.to_checkout()
        seen = scr.complete()
        assert seen and seen[0][0] < 300, seen
        after = imp.look()
        new = [k for k in after if k.startswith(f"batch {TP} ") and k not in b]
        imp.check(b, after, {"cash": -round(c), "customer_return": round(c), "profit": round(c - round(c), 2), "units_in_stock": 1, "stock_value": c,
                             f"stock {TP}": 1, f"batch {TP} {TPB}": 1})
        assert not new, f"the piece went into a new batch {new} instead of {TPB}"
        assert filled == pytest.approx(c), f"the refund price filled in is {filled}, the batch cost is {c}"

    @allure.story("TC-SALE-RN-220: No Invoice, New batch with a name and expiry: a batch with that name gets the piece, costed at the rounded refund (Tk 2)")
    def test_new_batch_named(self, no_inv, imp, run_tag, costs):
        c, _ = costs
        name = f"QA_RN_NB_{run_tag}"[-30:]
        expiry = int(dt.datetime(2028, 12, 31).timestamp() * 1000)
        b = imp.look(screens=False)
        made(no_inv.no_invoice(qty=1, price=c, new={"batchNo": name, "expiryDate": expiry}, refunds=[("CASH", round(c))]))
        imp.check(b, imp.look(screens=False), {"cash": -round(c), "customer_return": round(c), "profit": 0, "units_in_stock": 1,
                                               "stock_value": round(c), f"stock {TP}": 1, f"batch {TP} {name}": 1})   # owner: a new batch costs the rounded refund

    @allure.story("TC-SALE-RN-221: No Invoice, New batch without a name: the system makes one (owner rule 5), costed at the rounded refund")
    def test_new_batch_unnamed(self, no_inv, imp, costs):
        c, _ = costs
        b = imp.look(screens=False)
        made(no_inv.no_invoice(qty=1, price=c, refunds=[("CASH", round(c))]))
        after = imp.look(screens=False)
        new = [k for k in after if k.startswith(f"batch {TP} ") and k not in b]
        assert len(new) == 1 and after[new[0]] == 1, f"new batches: {new}"
        imp.check(b, after, {"cash": -round(c), "customer_return": round(c), "profit": 0, "units_in_stock": 1, "stock_value": round(c),
                             f"stock {TP}": 1, new[0]: 1})                                     # owner: a new batch costs the rounded refund

    @allure.story("TC-SALE-RN-222: No Invoice, registered, own batch, 2 pcs, nothing in cash: the value goes to the wallet")
    def test_registered_wallet(self, no_inv, imp, cust, costs):
        c, _ = costs
        cid = cust("n222")
        n = name_of(cust, "n222")
        bid = next(x["id"] for x in no_inv.batches(TP) if x["batchNo"] == TPB)
        b = imp.look(n)
        made(no_inv.no_invoice(qty=2, price=c, batch_id=bid, customer=cid))
        v = round(2 * c)
        imp.check(b, imp.look(n), {"wallet": -v, "customer_return": v, "profit": round(2 * c - v, 2), "units_in_stock": 2, "stock_value": round(2 * c, 2),
                                   f"stock {TP}": 2, f"batch {TP} {TPB}": 2})

    @allure.story("TC-SALE-RN-223: No Invoice + exchange: registered returns 1 (cost price), takes 3-C (420), pays 400, the rest is Due")
    def test_exchange_pays_less(self, no_inv, imp, cust, costs):
        c, c3 = costs
        cid = cust("n223")
        n = name_of(cust, "n223")
        bid = next(x["id"] for x in no_inv.batches(TP) if x["batchNo"] == TPB)
        b = imp.look(n)
        made(no_inv.no_invoice(qty=1, price=c, batch_id=bid, customer=cid, exchange=[(C3, 1, 420)], payments=[("CASH", 400)]))
        due = round(420 - c) - 400
        imp.check(b, imp.look(n), {"cash": 400, "wallet": due, "customer_due": due, "due_sale": due, "sales": 420, "customer_return": round(c),
                                   "profit": round(420 - c3 - (round(c) - c), 2), "units_in_stock": 0, "stock_value": round(c - c3, 2),
                                   f"stock {TP}": 1, f"batch {TP} {TPB}": 1, f"stock {C3}": -1, f"batch {C3} {C3B}": -1})

    @allure.story("TC-SALE-RN-224: No Invoice is never limited by the return days; a sale older than the limit is refused")
    def test_days(self, no_inv, rt):
        from tests.sale.returns.rt import days_ago, PID
        old = next((r for pg in range(8) for r in rt.api.get(f"sales/{PID}?page={pg}&size=50&saleType=SALE")["content"]
                    if r["status"] == "ACTIVE" and days_ago(r["createdAt"]) >= 2), None)
        if old is None:
            pytest.skip("no active sale 2 days old or more")
        rt.set_config(saleReturnDays=1)
        full = rt.sale(old["id"])
        st, data = rt.ret(full, [1] + [0] * (len(full["items"]) - 1))
        if st < 300:
            rt.cancel(data["id"])
        assert st >= 400 and "within 1 day" in str(data), f"a {days_ago(old['createdAt'])}-day-old sale was returned with a 1-day limit: {st}"
        bid = next(x["id"] for x in rt.batches(TP) if x["batchNo"] == TPB)
        st, data = rt.no_invoice(qty=1, price=2, batch_id=bid, refunds=[("CASH", 2)])
        assert st < 300, f"No Invoice refused under a return-days limit: {st} {str(data)[:200]}"
