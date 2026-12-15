"""Sale Return Record and the other screens a return touches. TC-SALE-RN-060..082."""
from __future__ import annotations

import datetime as dt
import re

import allure
import pytest

from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import attach, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def made(res) -> dict:
    assert res[0] < 300, f"set-up return failed: {res[0]} {str(res[1])[:200]}"
    return res[1]


@allure.epic("Sale")
@allure.feature("Sale Return Record")
class TestRecord:

    @allure.story("TC-SALE-RN-060: a new return is the top row with its ids, customer, price, method, status; tiles +1 / +50")
    def test_row_and_tiles(self, rt, rec, cust):
        s = rt.sell(customer=cust())
        t0 = rec.open().tiles()
        x = made(rt.ret(s, [1], refunds=[("CASH", 50)]))
        t1, top = rec.open().tiles(), rec.rows()[0]
        for part in (x["saleNumber"], s["saleNumber"], cust.info["main"]["phoneNumber"], "1 item", "Tk 50", "CASH", "Refunded"):
            assert part in top, f"{part!r} missing: {top}"
        assert (t1["Total Returns"][0] - t0["Total Returns"][0], t1["Total Refunded"][1] - t0["Total Refunded"][1]) == (1, 50), f"{t0} -> {t1}"

    @allure.story("TC-SALE-RN-061: a return has its own SALE_RET_ number (BUG-SALE-011)")
    def test_number(self, rt, cust):
        x = made(rt.ret(rt.sell(customer=cust()), [1]))
        assert x["saleNumber"].startswith("SALE_RET_"), f"the return is numbered {x['saleNumber']}"

    @allure.story("TC-SALE-RN-062: search by return id, original invoice, product, customer, phone; unknown finds nothing")
    @pytest.mark.parametrize("by", ["return", "invoice", "product", "customer", "phone", "unknown"])
    def test_search(self, rt, rec, cust, by):
        s = rt.sell(customer=cust())
        x = made(rt.ret(s, [1]))
        info = cust.info["main"]
        text = {"return": x["saleNumber"], "invoice": s["saleNumber"], "product": TP, "customer": info["customerName"],
                "phone": info["phoneNumber"][-10:], "unknown": "zzz-no-such"}[by]
        rows = rec.open().search(text)
        assert (any(x["saleNumber"] in r for r in rows) if by != "unknown" else not rows), f"{by} {text!r}: {rows[:3]}"

    @allure.story("TC-SALE-RN-063: '%' in the search does not blank the page (BUG-SEARCH-001)")
    def test_search_percent(self, rt, rec, page):
        rec.open().search("50% off")
        assert page.get_by_text("Total Returns").count(), "the page went blank"

    @allure.story("TC-SALE-RN-064: the Status filter shows only rows of that status")
    @pytest.mark.parametrize("status", ["Refunded", "Exchanged", "Due", "Advance", "Canceled"])
    def test_status(self, rt, rec, cust, status):
        s = rt.sell(customer=cust("status"))
        x = made({"Refunded": lambda: rt.ret(s, [1], refunds=[("CASH", 50)]), "Exchanged": lambda: rt.ret(s, [1], exchange=[(TP, 1, 50)]),
                  "Due": lambda: rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 100)]), "Advance": lambda: rt.ret(s, [1]),
                  "Canceled": lambda: rt.ret(s, [1])}[status]())
        if status == "Canceled":
            rt.cancel(x["id"])
        rec.open()
        mine = rec.row(x["saleNumber"])
        shown = re.sub(r"\s+", " ", mine.inner_text()) if mine.count() else "(not listed)"
        rows = rec.choose(0, status)
        attach("rows", {"mine": shown, "rows": rows})
        assert any(x["saleNumber"] in r for r in rows), f"{x['saleNumber']} ({shown}) is not under {status}"
        assert all(status in r for r in rows), [r for r in rows if status not in r][:3]

    @allure.story("TC-SALE-RN-065: Reset Filters clears the search; the staff filter offers everyone who made a listed return (Owner included)")
    def test_staff_and_reset(self, rt, rec, page):
        n = len(rec.open().rows())
        rec.search("zzz-no-such")
        page.get_by_role("button", name="Reset Filters").click()
        page.wait_for_timeout(4_000)
        assert len(rec.rows()) == n and page.get_by_placeholder(re.compile("Search by return id")).input_value() == ""
        page.locator("main .ant-select").nth(1).click()
        page.wait_for_timeout(2_000)
        offered = [o.strip() for o in page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]
        page.keyboard.press("Escape")
        shown = {r.rsplit(" ", 2)[-2] + " " + r.rsplit(" ", 2)[-1] for r in rec.rows()}     # the Updated By column ends each row
        assert shown <= set(offered), f"'All staff' offers {offered}; returns in the list were made by {sorted(shown)}"

    @allure.story("TC-SALE-RN-066: date range: today lists only today's returns; a future range lists none")
    @pytest.mark.parametrize("when", ["today", "future"])
    def test_dates(self, rt, rec, page, cust, when):
        made(rt.ret(rt.sell(customer=cust()), [1]))
        day = dt.date.today() if when == "today" else dt.date.today() + dt.timedelta(days=30)
        rec.open()
        for ph in ("Start date", "End date"):
            page.get_by_placeholder(ph).click()
            page.get_by_placeholder(ph).fill(day.isoformat())
            page.keyboard.press("Enter")
            page.wait_for_timeout(800)
        page.wait_for_timeout(4_000)
        rows = rec.rows()
        assert (rows and all(day.strftime("%d %b %Y") in r for r in rows)) if when == "today" else not rows, rows[:3]

    @allure.story("TC-SALE-RN-067: page 2 shows other rows; page size 50 works")
    def test_paging(self, rt, rec):
        a, b = rec.open("?page=1&size=10").rows(), rec.open("?page=2&size=10").rows()
        assert a and b and not set(a) & set(b), (a[:2], b[:2])
        assert len(rec.open("?size=50").rows()) > 10

    @allure.story("TC-SALE-RN-068: View Details: ids, returned and exchanged items, money")
    def test_details(self, rt, rec, page, cust):
        s = rt.sell(customer=cust())
        x = made(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        rec.open().action(x["saleNumber"], "View Details")
        t = re.sub(r"\s+", " ", page.locator("[role=dialog]:visible").last.inner_text())
        for part in (x["saleNumber"], s["saleNumber"], TP, C3, "420", "370"):
            assert part in t, f"{part!r} missing: {t[:900]}"

    @allure.story("TC-SALE-RN-069: a No Invoice return shows no original sale id")
    def test_no_invoice_row(self, no_inv, rec):
        x = made(no_inv.no_invoice(refunds=[("CASH", 2)], batch_id=no_inv.batches(TP)[0]["id"]))
        row = rec.open().row(x["saleNumber"]).locator("td").all_inner_texts()
        assert "SALE_" not in row[1] and "undefined" not in " ".join(row) and "null" not in " ".join(row), row

    @allure.story("TC-SALE-RN-070: Cancel Return: 'Keep it' changes nothing; 'Yes, cancel it' reverses it and marks it Canceled")
    def test_cancel(self, rt, rec, page, cust):
        c = cust()
        s = rt.sell(customer=c)
        b = rt.snap(c)
        x = made(rt.ret(s, [1], refunds=[("CASH", 20)]))
        rec.open().action(x["saleNumber"], "Cancel Return")
        page.get_by_role("button", name="Keep it").click()
        page.wait_for_timeout(1_500)
        assert rt.sale(x["id"])["status"] == "ACTIVE"
        rec.action(x["saleNumber"], "Cancel Return")
        page.get_by_role("button", name="Yes, cancel it").click()
        page.wait_for_timeout(4_000)
        expect(b, rt.snap(c), {}, ignore=())
        rec.open()
        assert "Cancel" in rec.row(x["saleNumber"]).inner_text()
        assert "Cancel Return" not in rec.actions(x["saleNumber"]), "Cancel Return is still offered"

    @allure.story("TC-SALE-RN-071: returns are not counted as sales: Sale Record Total Sales unchanged by a return (BUG-SALE-011)")
    def test_sale_record_tiles(self, rt, sale_record, cust):
        s = rt.sell(customer=cust())
        n0 = sale_record.open().tiles()
        made(rt.ret(s, [1], refunds=[("CASH", 50)]))
        n1 = sale_record.open().tiles()
        assert n0["sales"] == n1["sales"], f"Total Sales {n0} -> {n1}"

    @allure.story("TC-SALE-RN-072: the print icon works without a page error")
    def test_print(self, rt, rec, page, cust):
        x = made(rt.ret(rt.sell(customer=cust()), [1]))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        rec.open().row(x["saleNumber"]).locator("td").last.locator("svg").first.click()
        page.wait_for_timeout(4_000)
        assert not errors, errors[:2]


@allure.epic("Sale")
@allure.feature("Sale Return - other screens")
class TestOtherScreens:

    @allure.story("TC-SALE-RN-080: after a cash return of 50: Customer Return +50, Profit -48.20, Treasury -50, Cash Closer -50, stock +1")
    def test_dashboard(self, rt, page, cust):
        from pages.sale.cash_closer_page import CashCloserPage
        from pages.sale.dashboard_page import DashboardPage
        s = rt.sell(customer=cust())

        def read():
            d = DashboardPage(page).open().api()
            return {**{k: d[k] for k in ("customer_return", "profit", "treasury_total", "units_in_stock", "sales")},
                    "closer": CashCloserPage(page).open().expected()["cash"]}
        a = read()
        made(rt.ret(s, [1], refunds=[("CASH", 50)]))
        b = read()
        got = {k: round(b[k] - a[k], 2) for k in a}
        attach("dashboard", {"before": a, "after": b, "change": got})
        want = {"customer_return": 50, "profit": -48.2, "treasury_total": -50, "units_in_stock": 1, "closer": -50}
        bad = {k: (got[k], v) for k, v in want.items() if abs(got[k] - v) > 0.2}
        assert not bad, f"(got, expected): {bad}"

    @allure.story("TC-SALE-RN-081: Dashboard after an exchange (Treasury +370, units unchanged)")
    def test_dashboard_exchange(self, rt, page):
        from pages.sale.dashboard_page import DashboardPage
        s = rt.sell()
        a = DashboardPage(page).open().api()
        made(rt.ret(s, [1], exchange=[(C3, 1, 420)], payments=[("CASH", 370)]))
        b = DashboardPage(page).open().api()
        got = {k: round(b[k] - a[k], 2) for k in ("treasury_total", "units_in_stock", "sales", "customer_return", "profit")}
        attach("change", got)
        assert (got["treasury_total"], got["units_in_stock"]) == (370, 0), got

    def _menu(self, sale_record, page, number: str) -> dict[str, bool]:
        """The row menu of a sale in Sale Record: {option: enabled}."""
        sale_record.open()
        i = next(i for i in range(sale_record.row_count()) if sale_record.row(i).sale_id == number)
        page.locator("main tbody tr.ant-table-row").nth(i).locator(".ant-dropdown-trigger").last.click()
        page.wait_for_timeout(1_200)
        items = page.locator(".ant-dropdown:visible li.ant-dropdown-menu-item")
        out = {t.strip(): "disabled" not in (items.nth(n).get_attribute("class") or "") for n, t in enumerate(items.all_inner_texts())}
        page.keyboard.press("Escape")
        attach("menu", out)
        return out

    @allure.story("TC-SALE-RN-082: a sale with a return: Edit Sale, Cancel Sale (and Delete, if offered) are shown DISABLED; once the return is "
                  "cancelled they are enabled again (answer 27; BUG-SALE-105)")
    @pytest.mark.parametrize("qty", [1, 2], ids=["part-return", "full-return"])
    def test_sale_record(self, rt, sale_record, page, qty):
        s = rt.sell()
        x = made(rt.ret(s, [qty], refunds=[("CASH", 50 * qty)]))
        locked = self._menu(sale_record, page, s["saleNumber"])
        made(rt.cancel(x["id"]))
        free = self._menu(sale_record, page, s["saleNumber"])
        bad = [f"{o}: {'enabled' if o in locked else 'not shown'} while the sale has a return" for o in ("Edit Sale", "Cancel Sale") if locked.get(o) is not False]
        bad += [f"{o}: enabled while the sale has a return" for o, on in locked.items() if "Delete" in o and on]
        bad += [f"{o}: not available after the return was cancelled" for o in ("Edit Sale", "Cancel Sale") if not free.get(o)]
        assert not bad, "; ".join(bad) + f" | with return {locked} | return cancelled {free}"

    @allure.story("TC-SALE-RN-083: the server refuses to edit or cancel a sale with a return, and nothing moves; after the return is cancelled the "
                  "sale can be edited and then cancelled (answer 27)")
    def test_locked_until_return_cancelled(self, rt, page):
        from pages.sale.sale_edit_page import SaleEditPage
        from tests.sale.returns.rt import PID
        start = rt.snap()
        s = rt.sell()
        x = made(rt.ret(s, [1], refunds=[("CASH", 50)]))
        b = rt.snap()
        st, data = rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})
        assert 400 <= st < 500, f"Cancel Sale with a return: {st} {str(data)[:200]}"
        edit = SaleEditPage(page)
        opened, crash = True, ""
        try:
            edit.open_by_id(s["id"])
        except Exception:
            opened = False                                        # the edit screen does not open at all: also right
        if opened and not edit.save_blocked():
            edit.to_checkout()
            st, body = edit.update()
            assert st is None or st >= 400, f"a sale with a return was edited: {st} {body[:200]}"
            crash = f"Update Sale with a return is refused as a server error: {st} {body[:200]}" if (st or 0) >= 500 else ""
        expect(b, rt.snap(), {}, ignore=())
        made(rt.cancel(x["id"]))
        edit.open_by_id(s["id"]).edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        st, body = edit.update()
        assert st is not None and st < 300, f"Edit Sale after the return was cancelled: {st} {body[:200]}"
        made(rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {}))
        expect(start, rt.snap(), {})
        assert not crash, crash                                    # last, so the rest of the rule is checked first
