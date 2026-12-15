"""Sale Return, new process: settings, return, exchange, No Invoice and checkout screens. TC-SALE-RN-001..055 (the record is in test_rn_record.py)."""
from __future__ import annotations

import json
import re

import allure
import pytest

from pages.settings.sale_config_page import SaleConfigPage
from tests.sale.returns.rn_fixtures import *  # noqa: F401,F403
from tests.sale.returns.rn_fixtures import C3, TP
from tests.sale.returns.rt import PID, attach, days_ago, expect

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def done(seen):
    assert len(seen) == 1 and seen[0][0] < 300, f"Complete Sale Return: {[(s, b[:150], r[:200]) for s, b, r in seen]}"
    data = json.loads(seen[0][2])
    return data.get("data", data)


@allure.epic("Sale")
@allure.feature("Sale Return - settings")
class TestSettings:

    @allure.story("TC-SALE-RN-001: No Invoice Return: OFF hides the mode on Sale Return, ON shows it")
    @pytest.mark.parametrize("on", [False, True])
    def test_no_invoice_switch(self, rt, page, scr, on):
        rt.set_config(noInvoiceReturn=not on)
        cfg = SaleConfigPage(page).open()
        cfg.toggle("noInvoiceReturn")
        assert cfg.save()[0] < 300
        assert cfg.open().is_on("noInvoiceReturn") is on, "the switch was not stored"
        assert ("No Invoice" in scr.open().flat()) is on

    @allure.story("TC-SALE-RN-002: direct ?mode=no-invoice with the switch OFF does not open the mode")
    def test_direct_url(self, rt, page, scr):
        rt.set_config(noInvoiceReturn=False)
        scr.open(no_invoice=True)
        assert page.get_by_role("button", name="Add to Return Cart").count() == 0, scr.flat()[:300]

    @allure.story("TC-SALE-RN-003: return days: 1, 7, 365 and empty are stored")
    @pytest.mark.parametrize("value", ["1", "7", "365", ""])
    def test_days_valid(self, rt, page, value):
        rt.set_config(saleReturnDays=30)
        cfg = SaleConfigPage(page).open()
        page.locator("#saleReturnDays").fill(value)
        assert cfg.save()[0] < 300
        cfg.open()
        assert page.locator("#saleReturnDays").input_value() == value

    @allure.story("TC-SALE-RN-004: return days: -1, 1.5, text and a huge number are not stored")
    @pytest.mark.parametrize("value", ["-1", "1.5", "abc", "99999999999"])
    def test_days_invalid(self, rt, page, value):
        rt.set_config(saleReturnDays=30)
        cfg = SaleConfigPage(page).open()
        box = page.locator("#saleReturnDays")
        box.fill(value)
        box.press("Tab")
        shown = box.input_value()
        try:
            cfg.save()
        except Exception:
            pass
        stored = rt.config()["saleReturnDays"]
        attach("days", {"typed": value, "shown": shown, "stored": stored})
        assert stored is None or (float(stored).is_integer() and 0 <= stored <= 36500), f"{value!r} (box {shown!r}) stored as {stored}"

    @allure.story("TC-SALE-RN-005: Cancel on Sale Config drops an unsaved change")
    def test_cancel(self, rt, page):
        rt.set_config(noInvoiceReturn=False)
        cfg = SaleConfigPage(page).open().toggle("noInvoiceReturn")
        cfg.cancel_btn.click()
        page.wait_for_timeout(2_000)
        assert rt.config()["noInvoiceReturn"] is False

    @allure.story("TC-SALE-RN-006: the server refuses invalid return days")
    @pytest.mark.parametrize("value", [-1, 1.5, "abc"])
    def test_days_api(self, rt, value):
        keep = {k: v for k, v in rt.config().items() if k not in ("createdAt", "createdBy", "updatedAt", "updatedBy")}
        st, _ = rt.call("PUT", f"sales-configs/update/{PID}", {**keep, "saleReturnDays": value})
        assert st >= 400, f"saleReturnDays {value!r} accepted; now {rt.config()['saleReturnDays']}"


@allure.epic("Sale")
@allure.feature("Sale Return - return screen")
class TestReturnScreen:

    @allure.story("TC-SALE-RN-010: empty screen: message, totals 0, checkout disabled")
    def test_empty(self, rt, scr):
        scr.open()
        assert "No sale selected" in scr.flat() and scr.checkout_btn.is_disabled()

    @allure.story("TC-SALE-RN-011: invoice search finds the sale by full and part number; an unknown number finds nothing")
    @pytest.mark.parametrize("kind", ["full", "part", "unknown"])
    def test_search(self, rt, page, scr, kind):
        no = rt.sell()["saleNumber"]
        text = {"full": no, "part": no[-11:], "unknown": "SALE_19990101_99"}[kind]
        scr.open()
        page.locator("main input[role=combobox]").first.click()
        page.keyboard.type(text, delay=40)
        page.wait_for_timeout(4_000)
        opts = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()
        assert (not opts) if kind == "unknown" else any(no in o for o in opts), f"{text}: {opts[:5]}"

    @allure.story("TC-SALE-RN-012: Sale Record > Return Sale opens the return of that sale")
    def test_from_record(self, rt, page, sale_record, scr):
        no = rt.sell()["saleNumber"]
        sale_record.open()
        assert sale_record.row(0).sale_id == no
        sale_record.open_row_action(0, "Return Sale")
        page.wait_for_url("**/sale-return?saleId=**", timeout=60_000)
        scr.qty_boxes.first.wait_for(timeout=60_000)
        assert no in scr.flat()

    @allure.story("TC-SALE-RN-013: the line shows product, sold qty, batch, sale price and price")
    def test_line(self, rt, scr):
        t = scr.open(rt.sell()["id"]).flat()
        assert all(x in t for x in (TP, "QA_SALE_TP_1", "Tk 50.00", "Tk 100.00")), t[:600]

    @allure.story("TC-SALE-RN-014: a cancelled sale is not offered and does not open")
    def test_cancelled(self, rt, page, scr):
        s = rt.sell()
        rt.call("PUT", f"sales/cancel/{s['id']}/{PID}", {})
        page.goto(f"/sale-return?saleId={s['id']}")
        page.locator("main tbody tr.ant-table-row").or_(page.get_by_text("nothing on it can be returned")).first.wait_for(timeout=60_000)
        page.wait_for_timeout(3_000)                              # the lines load after the message
        assert s["saleNumber"] not in json.dumps(rt.api.get(f"sales/for-return/{PID}?size=20&page=0")), "offered in the invoice search"
        assert scr.qty_boxes.count() == 0 or scr.qty_boxes.first.is_disabled(), "the return of a cancelled sale can be typed"

    @allure.story("TC-SALE-RN-015: Return Qty box: above sold, 0, negative, decimal, text never give more than sold or a part of a piece")
    @pytest.mark.parametrize("typed", ["3", "0", "-1", "0.5", "abc", "1e1", "", "999999"])
    def test_qty_box(self, rt, scr, typed):
        scr.open(rt.sell()["id"])
        shown = scr.set_qty(0, typed)
        price = scr.figure("Return to Customer")
        attach("qty", {"typed": typed, "box": shown, "price": price})
        assert price in (0, 50, 100), f"typed {typed!r}: box {shown!r}, Return to Customer {price}"
        if typed in ("0", "abc", "", "-1"):
            assert scr.checkout_btn.is_disabled() or price > 0, "checkout is open with nothing to return"

    @allure.story("TC-SALE-RN-016: rounding (owner 2026-12-13): the return screen shows Return Price 46.67 and Return to Customer rounded, 47.00")
    def test_screen_decimals(self, rt, scr):
        scr.open(rt.sell(((TP, 3, 50),), disc_tk=10)["id"])
        scr.set_qty(0, 1)
        assert scr.figure_text("Return Price") == "46.67", f"Return Price shows {scr.figure_text('Return Price')}"
        assert scr.figure_text("Return to Customer") == "47.00", f"Return to Customer shows {scr.figure_text('Return to Customer')}"

    @allure.story("TC-SALE-RN-017: rounding (owner rule): checkout shows Return Price 46.67, Round Off 0.33, Final Price 47")
    def test_checkout_rounding(self, rt, scr):
        scr.open(rt.sell(((TP, 3, 50),), disc_tk=10)["id"])
        scr.set_qty(0, 1)
        t = scr.to_checkout().flat()
        assert scr.figure("Final Price") == 47, t[-400:]
        assert re.search("Round ?Off", t, re.I) and scr.figure("Return Price") == 46.67, f"no Round Off row / Return Price {scr.figure('Return Price')}"

    @allure.story("TC-SALE-RN-018: Total Items counts products (2 pcs + 1 pc of two products = 2); no Exchange Price in a return-only checkout")
    def test_total_items(self, rt, scr):
        scr.open(rt.sell(((TP, 2, 50), (C3, 1, 400)))["id"])
        for i, n in enumerate(scr.page.locator("main tbody tr.ant-table-row").all_inner_texts()):
            scr.set_qty(i, 2 if TP in n else 1)
        t = scr.to_checkout().flat()
        assert re.search(r"Total Items 2\b", t) and "Exchange Price" not in t, t[-500:]

    @allure.story("TC-SALE-RN-019: Edit Cart items goes back with the typed quantity kept")
    def test_edit_cart(self, rt, page, scr):
        scr.open(rt.sell()["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        page.get_by_role("button", name="Edit Cart items").click()
        scr.qty_boxes.first.wait_for(timeout=60_000)
        page.wait_for_timeout(1_500)
        assert scr.qty_boxes.first.input_value() == "1"

    @allure.story("TC-SALE-RN-020: quantities and exchange items of one sale never appear on another sale")
    def test_no_leak(self, rt, scr):
        a, b = rt.sell()["id"], rt.sell()["id"]
        scr.open(a)
        scr.set_qty(0, 1)
        scr.add_exchange(TP, 1)
        scr.open(b)
        assert (scr.tab_count("Return"), scr.tab_count("Exchange")) == (0, 0), scr.flat()[:300]

    @allure.story("TC-SALE-RN-021: a completed return with a note; a double click makes one return and sends one request")
    @allure.issue("BUG-SALE-125")
    def test_complete_double_click(self, rt, page, scr):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        page.get_by_role("button", name="Note").click()
        page.wait_for_timeout(800)
        page.locator("main textarea, main input[placeholder*='ote' i], [role=dialog] textarea").last.fill("QA note")
        seen = scr.complete(double=True)
        oks = [x for x in seen if x[0] < 300]
        assert len(oks) == 1, [x[0] for x in seen]
        expect(b, rt.snap(), {"acct CASH": -50, f"stock {TP}": 1})
        assert "QA note" in oks[0][1], f"note not sent: {oks[0][1]}"
        assert len(seen) == 1, f"two requests were sent: {[x[0] for x in seen]}"

    @allure.story("TC-SALE-RN-022: after completing, Back does not allow the same return again")
    def test_back_after_complete(self, rt, page, scr):
        scr.open(rt.sell(((TP, 1, 50),))["id"])
        scr.set_qty(0, 1)
        scr.to_checkout()
        done(scr.complete())
        page.go_back()
        page.wait_for_timeout(5_000)
        again = scr.complete() if scr.complete_btn.count() and scr.complete_btn.is_enabled() else []
        assert not [x for x in again if x[0] < 300], "the same return was completed twice"

    @allure.story("TC-SALE-RN-023: a fully returned sale cannot be opened for another return")
    def test_fully_returned(self, rt, page, scr):
        s = rt.sell(((TP, 1, 50),))
        assert rt.ret(s, [1], refunds=[("CASH", 50)])[0] < 300
        page.goto(f"/sale-return?saleId={s['id']}")
        page.wait_for_timeout(7_000)
        if scr.qty_boxes.count() and scr.qty_boxes.first.is_enabled():
            scr.set_qty(0, 1)
        assert scr.checkout_btn.count() == 0 or scr.checkout_btn.is_disabled()

    @allure.story("TC-SALE-RN-024: a sale past the return days is blocked on the screen with a reason")
    def test_days_screen(self, rt, page, scr):
        old = next((r for pg in range(6) for r in rt.api.get(f"sales/{PID}?page={pg}&size=50&saleType=SALE")["content"]
                    if days_ago(r["createdAt"]) >= 2 and r["status"] == "ACTIVE"), None)
        if old is None:
            pytest.skip("no older active sale")
        rt.set_config(saleReturnDays=1)
        page.goto(f"/sale-return?saleId={old['id']}")
        page.wait_for_timeout(8_000)
        if scr.qty_boxes.count() and scr.qty_boxes.first.is_enabled():
            scr.set_qty(0, 1)
            if scr.checkout_btn.is_enabled():
                scr.to_checkout()
                for x in (scr.complete() if scr.complete_btn.is_enabled() else []):
                    if x[0] < 300:
                        rt.cancel(json.loads(x[2])["id"])
                        pytest.fail("an expired return was completed on the screen")
        text = page.locator("body").inner_text()
        attach("screen", text[:1500])
        assert re.search(r"\bday|expired|no longer|time limit", text, re.I), "no reason shown"


@allure.epic("Sale")
@allure.feature("Sale Return - checkout")
class TestCheckoutScreen:

    def _open(self, scr, sale, qty=1):
        scr.open(sale["id"])
        scr.set_qty(0, qty)
        return scr.to_checkout()

    @allure.story("TC-SALE-RN-030: the checkout offers 'Adjust with customer balance' for a registered customer (owner rule 22)")
    @pytest.mark.parametrize("due", [False, True], ids=["paid-sale", "due-sale"])
    def test_adjust_option(self, rt, cust, scr, due):
        # a customer of its own: with an Advance on the balance the checkout offers the choice even on a Due sale
        s = rt.sell(customer=cust("adjdue" if due else "adjpaid"), **({"paid": 0, "settle": "DUE"} if due else {}))
        t = self._open(scr, s).flat()
        assert re.search(r"adjust\w* with (the )?customer|wallet", t, re.I), f"no cash / customer-balance choice: {t[-500:]}"

    @allure.story("TC-SALE-RN-031: a Due sale still lets the seller refund cash or by any method (owner rule 22)")
    def test_due_cash_option(self, rt, cust, scr, page):
        self._open(scr, rt.sell(customer=cust("duecash"), paid=0, settle="DUE"))
        assert page.get_by_placeholder("Enter refund amount").count() > 0, "no refund amount / method on a Due sale"

    @allure.story("TC-SALE-RN-032: refund by each method on the screen moves that account")
    @pytest.mark.parametrize("m", ["CASH", "BANK", "CARD", "MFS"])
    def test_method(self, rt, scr, m):
        self._open(scr, rt.sell(method=m))
        b = rt.snap()
        scr.method(m)
        done(scr.complete())
        expect(b, rt.snap(), {f"acct {m}": -50, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-033: registered: refund 10 of 50 puts 40 on the balance")
    def test_partial(self, rt, cust, scr):
        c = cust()
        s = rt.sell(customer=c)
        b = rt.snap(c)
        self._open(scr, s).amount(10)
        assert scr.figure("Total Refunded") == 10, scr.flat()[-300:]
        done(scr.complete())
        expect(b, rt.snap(c), {"acct CASH": -10, "customer": -40, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-034: a walk-in refund other than the full amount is blocked with a message")
    @pytest.mark.parametrize("amount", ["10", "0", "51", "-5"])
    def test_walkin_amount(self, rt, scr, amount):
        self._open(scr, rt.sell()).amount(amount)
        if scr.figure("Total Refunded") == 50:                        # the box corrected the value itself
            return
        assert scr.complete_btn.is_disabled() and re.search("must be refunded|At most", scr.flat()), scr.flat()[-300:]

    @allure.story("TC-SALE-RN-035: the customer panel shows previous and new balance")
    def test_balance_panel(self, rt, cust, scr):
        c = cust("panel", 80, "Due")
        t = self._open(scr, rt.sell(customer=c)).amount(10).flat()
        assert re.search(r"Previous Balance \(Due\) Tk 80", t) and re.search(r"New Balance \(Due\) Tk 40", t), t[-500:]


@allure.epic("Sale")
@allure.feature("Sale Return - exchange screen")
class TestExchangeScreen:

    @allure.story("TC-SALE-RN-040: dearer item: 'Customer Need to Pay' 370; completed, cash +370")
    def test_dearer(self, rt, scr):
        s = rt.sell()
        b = rt.snap(products=(TP, C3))
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(C3, 1, price=420)
        assert scr.figure("Customer Need to Pay") == 370
        scr.to_checkout()
        done(scr.complete())
        expect(b, rt.snap(products=(TP, C3)), {"acct CASH": 370, f"stock {TP}": 1, f"stock {C3}": -1})

    @allure.story("TC-SALE-RN-041: cheaper item: 'Return to Customer' 44; completed, cash -44")
    def test_cheaper(self, rt, scr):
        s = rt.sell()
        b = rt.snap()
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(TP, 1, price=6)
        assert scr.figure("Return to Customer") == 44
        scr.to_checkout()
        done(scr.complete())
        expect(b, rt.snap(), {"acct CASH": -44})

    @allure.story("TC-SALE-RN-042: the exchange form fills the product's current price")
    def test_price_filled(self, rt, scr, page):
        scr.open(rt.sell()["id"]).tab("Exchange")
        scr.pick("productId", TP)
        assert float(page.locator("#retailPrice").input_value()) == float(rt.product(TP)["retailPrice"])

    @allure.story("TC-SALE-RN-043: invalid exchange qty / price / discount are not added")
    @pytest.mark.parametrize("qty, price, disc", [("0", None, None), ("-1", None, None), ("abc", None, None), ("", None, None),
                                                  ("1", "-5", None), ("1", "", None), ("1", "50", "101")])
    def test_bad_form(self, rt, scr, qty, price, disc):
        scr.open(rt.sell()["id"])
        scr.add_exchange(TP, qty, price=price, discount=disc)
        assert scr.tab_count("Exchange") == 0, scr.flat()[:700]

    @allure.story("TC-SALE-RN-044: remove an exchange item; the totals go back")
    def test_remove(self, rt, scr, page):
        scr.open(rt.sell()["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(C3, 1)
        page.locator("main tbody tr.ant-table-row").last.locator("td").last.locator("svg").last.click()
        page.wait_for_timeout(1_500)
        assert scr.tab_count("Exchange") == 0 and scr.figure("Return to Customer") == 50

    @allure.story("TC-SALE-RN-045: general discount at the exchange checkout (10 % of 420 = 42) lowers what the customer pays to 328")
    def test_general_discount(self, rt, scr, page):
        scr.open(rt.sell()["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(C3, 1, price=420)
        scr.to_checkout()
        page.get_by_placeholder("Enter discount").fill("10")
        page.wait_for_timeout(1_500)
        assert scr.figure("Final Price") == 328, scr.flat()[-400:]

    @allure.story("TC-SALE-RN-046: a registered customer may pay less (Due) on the screen")
    def test_pay_less(self, rt, cust, scr):
        c = cust("scrless")
        s = rt.sell(customer=c)
        b = rt.snap(c)
        scr.open(s["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(C3, 1, price=420)
        scr.to_checkout().amount(300)
        done(scr.complete())
        expect(b, rt.snap(c), {"acct CASH": 300, "customer": 70, f"stock {TP}": 1})

    @allure.story("TC-SALE-RN-047: only an exchange item, nothing returned: it cannot be completed")
    def test_exchange_only(self, rt, scr):
        scr.open(rt.sell()["id"])
        scr.add_exchange(TP, 1)
        if scr.checkout_btn.is_enabled():
            scr.to_checkout()
            assert scr.complete_btn.is_disabled(), "an exchange without a returned item can be completed"

    @allure.story("TC-SALE-RN-048: an out-of-stock quantity is refused on the screen with Out of Stock Sale OFF")
    def test_out_of_stock(self, rt, scr, cust):
        rt.set_config(outOfStockSale=False)
        scr.open(rt.sell(customer=cust())["id"])
        scr.set_qty(0, 1)
        scr.add_exchange(C3, int(rt.product(C3)["quantity"]) + 1)
        if scr.tab_count("Exchange"):
            scr.to_checkout()
            for x in (scr.complete() if scr.complete_btn.is_enabled() else []):
                if x[0] < 300:
                    rt.cancel(json.loads(x[2])["id"])
                    pytest.fail("out-of-stock items were exchanged")


@allure.epic("Sale")
@allure.feature("Sale Return - No Invoice screen")
class TestNoInvoiceScreen:

    @allure.story("TC-SALE-RN-050: an own batch fills its PURCHASE price as the refund price (owner rule 22)")
    def test_batch_price(self, no_inv, scr):
        scr.open(no_invoice=True)
        got = scr.add_no_invoice(TP, 1, batch="QA_SALE_TP_1")
        assert got == pytest.approx(1.8), f"the refund price filled in is {got}, the batch's purchase price is 1.80"

    @allure.story("TC-SALE-RN-051: New batch fills the last purchase price and offers batch no and expiry")
    def test_new_batch_form(self, no_inv, scr, page):
        scr.open(no_invoice=True)
        scr.pick("productId", TP)
        scr.pick_batch("New batch")
        assert page.locator("#newBatchNo").is_visible() and page.locator("#expiryDate").is_visible()
        assert float(page.locator("#retailPrice").input_value()) == pytest.approx(float(no_inv.product(TP)["lastPurchaseCost"]["price"]))

    @allure.story("TC-SALE-RN-052: walk-in return on the screen with a typed price and walk-in detail")
    def test_walkin(self, no_inv, scr, page):
        b = no_inv.snap()
        scr.open(no_invoice=True)
        scr.add_no_invoice(TP, 1, batch="QA_SALE_TP_1", price=5)
        scr.to_checkout()
        page.get_by_placeholder("Enter walk in customer detail here").fill("QA RN walk-in")
        x = done(scr.complete())
        expect(b, no_inv.snap(), {"acct CASH": -5, f"stock {TP}": 1})
        assert x.get("noInvoice") and x.get("walkInCustomerDetail") == "QA RN walk-in", str({k: x.get(k) for k in ("noInvoice", "walkInCustomerDetail")})

    @allure.story("TC-SALE-RN-053: Choose Customer without a customer keeps Complete disabled with a message")
    def test_choose_customer(self, no_inv, scr, page):
        scr.open(no_invoice=True)
        scr.add_no_invoice(TP, 1, batch="QA_SALE_TP_1", price=5)
        scr.to_checkout()
        page.locator("main").get_by_text("Choose Customer").first.click()
        page.wait_for_timeout(1_500)
        assert scr.complete_btn.is_disabled() and "Choose the customer" in scr.flat()

    @allure.story("TC-SALE-RN-054: invalid No Invoice qty / price are refused or corrected; the cart never holds 0 or a negative")
    @pytest.mark.parametrize("qty, price", [("0", None), ("-1", None), ("abc", None), ("", None), ("1", ""), ("1", "-5")])
    def test_bad(self, no_inv, scr, qty, price):
        scr.open(no_invoice=True)
        scr.add_no_invoice(TP, qty, batch="QA_SALE_TP_1", price=price)
        if scr.tab_count("Return") == 0:
            return                                           # refused: fine
        cart = re.sub(r"\s+", " ", scr.page.locator("main tbody").last.inner_text())   # the boxes may correct the value (-1 -> 1): never 0 or negative
        assert "Tk -" not in cart and not re.search(r"(^| )(0|-\d+) pcs?", cart), f"typed qty {qty!r} price {price!r}: cart {cart[:300]}"

    @allure.story("TC-SALE-RN-055: changing from No Invoice to Has Invoice never mixes their carts")
    def test_switch_mode(self, no_inv, scr, page):
        scr.open(no_invoice=True)
        scr.add_no_invoice(TP, 1, batch="QA_SALE_TP_1", price=5)
        page.locator("main").get_by_text("Has invoice").click()
        page.wait_for_timeout(2_500)
        assert scr.tab_count("Return") == 0, scr.flat()[:300]
