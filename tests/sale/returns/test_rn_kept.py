"""Checks kept from the old Sale Return tests (test_sale_return*.py, removed 2026-12-15) that no other TC-SALE-RN case has: TC-SALE-RN-317..324."""
from __future__ import annotations

import datetime as dt
import re

import allure
import pytest

from tests.sale.record.test_sale_edit_gaps import _set_customer_active
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, attach, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


def ok(res) -> dict:
    assert res[0] < 300, f"refused: {res[0]} {str(res[1])[:300]}"
    return res[1]


def name_of(cust, key: str) -> str:
    return cust.info[key]["customerName"]


@allure.epic("Sale")
@allure.feature("Sale Return - kept checks")
class TestKeptChecks:

    @allure.story("TC-SALE-RN-317: a sale edited from 3 to 2 pcs: 3 pcs are refused, the 2 left can be returned for Tk 100")
    def test_edited_down(self, rt, page):
        from pages.sale.sale_edit_page import SaleEditPage
        s = rt.sell(((TP, 3, 50),))
        edit = SaleEditPage(page).open_by_id(s["id"])
        edit.edit_line(0, qty=2)
        edit.to_checkout().set_paid(100)
        st, body = edit.update()
        assert st is not None and st < 300, f"set-up edit failed: {st} {body[:200]}"
        s = rt.sale(s["id"])
        b = rt.snap()
        res = rt.ret(s, [3], refunds=[("CASH", 150)])
        assert 400 <= res[0] < 500, f"3 pcs of a sale of 2 returned: {res[0]} {str(res[1])[:200]}"
        ok(rt.ret(s, [2], refunds=[("CASH", 100)]))
        expect(b, rt.snap(), {"acct CASH": -100, f"stock {TP}": 2})

    @allure.story("TC-SALE-RN-318: returning a piece of a sale of an earlier day leaves that day's closed Cash Closer entry unchanged; the cash "
                  "goes out today")
    def test_earlier_closed_day(self, rt):
        def closers() -> dict:
            d = rt.api.get(f"cash-closers/all/{PID}")
            out: dict = {}
            for e in d.get("content", d) if isinstance(d, dict) else d:
                out.setdefault(e.get("date"), []).append(e)
            return out
        before, today = closers(), dt.date.today()
        target = None
        for pg in range(40):
            rows = rt.api.get(f"sales/{PID}?page={pg}&size=50&saleType=SALE")["content"]
            for r in rows:
                day = dt.date.fromtimestamp(r["createdAt"] / 1000)
                if day < today and day.strftime("%d-%m-%Y") in before and r["status"] == "ACTIVE" and not r.get("customer") and not r.get("dueAmount"):
                    s = rt.sale(r["id"])
                    if len(s["items"]) == 1 and s["items"][0]["productName"] == TP and s["finalPrice"] == s["items"][0]["netAmount"]:
                        target = s
                        break
            if target or not rows:
                break
        if not target:
            pytest.skip("no plain walk-in sale on an earlier day that has a Cash Closer entry")
        day = dt.date.fromtimestamp(target["createdAt"] / 1000).strftime("%d-%m-%Y")
        price = round(target["finalPrice"] / target["items"][0]["quantity"])
        b = rt.snap()
        x = ok(rt.ret(target, [1], refunds=[("CASH", price)]))
        try:
            after = closers()
            attach("closed day", {"sale": target["saleNumber"], "day": day, "before": before[day], "after": after.get(day)})
            expect(b, rt.snap(), {"acct CASH": -price, f"stock {TP}": 1})
            assert after.get(day) == before[day], f"the Cash Closer entry of {day} changed"
        finally:
            ok(rt.cancel(x["id"]))

    @allure.story("TC-SALE-RN-319: Total Profit on the Sale Record goes down by the returned piece's profit (50 - 1.80 = Tk 48.20)")
    def test_sale_record_profit(self, rt, sale_record):
        # a fixed range (today): with a range that ends 'now minus 24 hours' an older sale can leave it between the two readings
        start = int(dt.datetime.combine(dt.date.today(), dt.time()).timestamp() * 1000)

        def profit():
            sale_record.goto_ready(f"{sale_record.ROUTE}?size=10&from={start}&to={start + 86_399_999}&page=1",
                                   sale_record.page.locator("main tbody tr.ant-table-row").first, state="visible", timeout=120_000)
            sale_record.page.wait_for_timeout(3_000)
            return sale_record.tiles()["profit"]
        s = rt.sell()
        before = profit()
        ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        after = profit()
        assert before is not None and after is not None, (before, after)
        assert after - before == pytest.approx(-48.2, abs=1), f"Total Profit {before} -> {after}"

    @allure.story("TC-SALE-RN-320: a registered customer's cash refund lowers today's expected cash in the Cash Closer by Tk 50")
    def test_cash_closer_registered(self, rt, page, cust):
        from pages.sale.cash_closer_page import CashCloserPage
        s = rt.sell(customer=cust())
        before = CashCloserPage(page).open().expected()["cash"]
        ok(rt.ret(s, [1], refunds=[("CASH", 50)]))
        after = CashCloserPage(page).open().expected()["cash"]
        assert after - before == pytest.approx(-50, abs=1), f"expected cash {before} -> {after}"

    @allure.story("TC-SALE-RN-321: the Customer Ledger lists the sale and its return")
    @allure.issue("BUG-SALE-007")
    def test_ledger(self, rt, customers, cust):
        c = cust("ledger")
        s = rt.sell(customer=c)
        x = rt.sale(ok(rt.ret(s, [1], refunds=[("CASH", 50)]))["id"])
        text = re.sub(r"\s+", " ", customers.open().search(name_of(cust, "ledger")).ledger_text(name_of(cust, "ledger")))
        attach("ledger", text)
        missing = [n for n in (s["saleNumber"], x["saleNumber"]) if n not in text]
        assert not missing, f"not in the ledger: {missing}; it shows: {text[:500]}"

    @allure.story("TC-SALE-RN-322: a plain return cannot itself be returned (only an item taken in an exchange can): the server refuses it with a 4xx")
    @pytest.mark.parametrize("with_exchange", [False, True], ids=["plain-return", "returned-line-of-an-exchange"])
    def test_return_of_return(self, rt, with_exchange):
        res = rt.ret(rt.sell(), [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]) if with_exchange \
            else rt.ret(rt.sell(), [1], refunds=[("CASH", 50)])
        doc = rt.sale(ok(res)["id"])
        item = next(i for i in doc["items"] if not i.get("exchange"))
        b = rt.snap(products=(TP, C3))
        st, data = rt.ret(doc, [1], ids=[item["id"]], refunds=[("CASH", 50)])
        assert 400 <= st < 500, f"a returned line was returned again: {st} {str(data)[:250]}"
        expect(b, rt.snap(products=(TP, C3)), {}, ignore=())

    @allure.story("TC-SALE-RN-323: Due sale of a customer deactivated afterwards: the return is done and the Due falls by Tk 50, or it is refused and "
                  "nothing moves; never half of it")
    def test_deactivated_customer(self, rt, customers, cust):
        c = cust("inactive")
        s = rt.sell(customer=c, paid=0, settle="DUE")
        _set_customer_active(customers, name_of(cust, "inactive"), False)
        try:
            b = rt.snap(c)
            st, data = rt.ret(s, [1])
            attach("answer", [st, str(data)[:400]])
            assert st < 500, f"{st} {str(data)[:250]}"
            expect(b, rt.snap(c), {"customer": -50, f"stock {TP}": 1} if st < 300 else {})
        finally:
            _set_customer_active(customers, name_of(cust, "inactive"), True)

    @allure.story("TC-SALE-RN-324: 3 x 50 - Tk 10 = 140, return 1: the line shows the price paid per pc (46.67), no Disc. column, and its own return amount")
    @allure.issue("BUG-SALE-108")
    def test_line_net_price(self, rt, page, scr):
        scr.open(rt.sell(((TP, 3, 50),), disc_tk=10)["id"])
        scr.set_qty(0, 1)
        heads = [re.sub(r"\s+", " ", h).strip() for h in page.locator("main thead th").all_inner_texts()]
        cells = [re.sub(r"\s+", " ", t).strip() for t in page.locator("main tbody tr.ant-table-row").first.locator("td").all_inner_texts()]
        row = dict(zip(heads, cells))
        attach("line", row)
        bad = []
        if "46.67" not in row.get("Return Price", ""):
            bad.append(f"no return amount of 46.67 on the line: {row.get('Return Price')}")
        if "46.67" not in row.get("Sale Price", ""):
            bad.append(f"Sale Price is not the 46.67 paid: {row.get('Sale Price')}")
        if any(h.lower().startswith("disc") for h in heads):
            bad.append("there is a Disc. column")
        assert not bad, "; ".join(bad)
