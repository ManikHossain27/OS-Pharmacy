"""Sale Record > Edit Sale with Separate Cashier OFF (product-owner answer 17): any user with Sale Edit permission edits every field,
the paid amount included. SR-29..SR-39.

Every test makes its own sale (TEST PRODUCT at Tk 50 unless stated), edits it through the UI and checks the server's copy of the
sale (GET sales/id/{id}/{pharmacy}) plus the screen that should follow (stock, customer balance, tiles, dashboard, history).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import math
import re

import allure
import pytest

from config.settings import settings
from pages.sale.dashboard_page import DashboardPage
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json
from tests.sale.conftest import PRODUCT, PRODUCT_2, PRODUCT_2_PRICE
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]

EARN = settings.loyalty.as_dict()
EARN_TK = settings.loyalty.earning
LY_PRICE = EARN_TK * 5.25                       # 2 pcs = 10.5 x the rule -> 10 points; 1 pc -> 5 points


def _item(sale: dict, name: str) -> dict | None:
    return next((i for i in sale.get("items", []) if i.get("productName") == name), None)


def _stock(sale: dict, name: str) -> float:
    return float(_item(sale, name)["pharmacyProduct"]["quantity"])


def _ok(status, body) -> dict:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"
    return body_json(body)


def _history(sale_record) -> str:
    """Sale Edit History of the newest sale with every entry expanded (an entry shows Field / From / To only when opened)."""
    page = sale_record.page
    sale_record.open().open_row_action(0, "Sale Edit History")
    page.get_by_text("Total Changes").first.wait_for(timeout=60_000)
    page.wait_for_timeout(2_000)
    dialog = page.locator("[role=dialog]:visible").last
    entries = dialog.locator("div[style*='cursor: pointer']").filter(has_text=re.compile(r"by "))   # date / Edit / by ... rows
    texts = []
    for i in range(entries.count()):                               # one entry opens at a time (accordion): read each in turn
        entries.nth(i).locator("svg").last.click()                 # the blue arrow opens the entry
        page.wait_for_timeout(1_500)
        texts.append(re.sub(r"\s+", " ", dialog.inner_text()))
        entries.nth(i).locator("svg").last.click()
        page.wait_for_timeout(800)
    return " || ".join(texts) or re.sub(r"\s+", " ", dialog.inner_text())


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


@allure.epic("Sale")
@allure.feature("Sale Edit")
class TestSaleEditCashierOff:

    # ------------------------------------------------------------------ cart changes
    @allure.story("TC-SALE-SR-29: editing a quantity up (2 -> 3 pcs) takes one more piece from stock and bills Tk 150")
    def test_quantity_up_takes_more_stock(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        after = api.sale(pk)
        assert after["finalPrice"] == pytest.approx(150) and _item(after, PRODUCT)["qty"] == 3, after
        assert _stock(after, PRODUCT) == _stock(before, PRODUCT) - 1, f"stock {_stock(before, PRODUCT)} -> {_stock(after, PRODUCT)}"
        batches = _item(after, PRODUCT).get("batches") or []
        assert sum(b["quantity"] for b in batches) == 3, f"the batches of the line hold {batches}"
        assert {b["stockBatchId"] for b in _item(before, PRODUCT)["batches"]} <= {b["stockBatchId"] for b in batches}, \
            f"the extra piece came from another batch while the first one still had stock: {batches}"

    @allure.story("TC-SALE-SR-30: with Out of Stock Sale OFF an edit to more pieces than the stock is refused and the sale is unchanged")
    def test_quantity_above_stock_refused(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=1, price=50)["id"]
        before = api.sale(pk)
        too_many = int(_stock(before, PRODUCT)) + 50
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=too_many)
        if not edit.save_blocked() and too_many in [int(float(re.sub(r"[^\d.]", "", t) or 0)) for t in
                                                   edit.rows().first.locator("td").nth(1).all_inner_texts()]:
            edit.to_checkout().set_paid(too_many * 50)
            status, body = edit.update()
            assert status is None or status >= 400, f"{too_many} pcs (stock {_stock(before, PRODUCT):g}) was saved: {status} {body[:200]}"
        after = api.sale(pk)
        assert _item(after, PRODUCT)["qty"] == 1 and after["finalPrice"] == before["finalPrice"], after

    @allure.story("TC-SALE-SR-31: editing the price of a line (Tk 50 -> 60 / 40) re-bills the sale and moves the profit by the difference")
    @pytest.mark.parametrize("new_price", [60, 40], ids=["up", "down"])
    def test_price_change(self, sale, checkout, sale_record, edit, api, default_config, new_price):
        created = make_sale(sale, checkout, qty=2, price=50)
        pk = created["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, price=new_price)
        edit.to_checkout().set_paid(2 * new_price)
        _ok(*edit.update())
        after = api.sale(pk)
        assert after["finalPrice"] == pytest.approx(2 * new_price), after["finalPrice"]
        assert after["approximateProfit"] == pytest.approx(created["approximateProfit"] + 2 * (new_price - 50), abs=0.02), \
            f"profit {created['approximateProfit']} -> {after['approximateProfit']} for a price change of {new_price - 50} on 2 pcs"

    @allure.story("TC-SALE-SR-32: adding a product in Edit Sale adds the line, bills it and takes it from stock")
    def test_add_product(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        assert edit.line_count() == 2, "the second product was not added to the edit cart"
        edit.to_checkout().set_paid(100 + PRODUCT_2_PRICE)
        _ok(*edit.update())
        after = api.sale(pk)
        assert _item(after, PRODUCT_2) and _item(after, PRODUCT_2)["qty"] == 1, after.get("items")
        assert after["finalPrice"] == pytest.approx(100 + PRODUCT_2_PRICE)

    @allure.story("TC-SALE-SR-33: removing a line in Edit Sale drops it from the bill")
    def test_remove_line(self, sale, checkout, sale_record, edit, api, default_config):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        sale.go_to_checkout()
        checkout.set_paid(100 + PRODUCT_2_PRICE)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        idx = next(i for i in range(edit.line_count()) if PRODUCT_2.lower() in edit.rows().nth(i).inner_text().lower())
        edit.remove_line(idx)
        edit.to_checkout().set_paid(100)
        _ok(*edit.update())
        after = api.sale(pk)
        assert _item(after, PRODUCT_2) is None and after["finalPrice"] == pytest.approx(100), after.get("items")
        assert after["itemCount"] == 1, after["itemCount"]
        assert _item(before, PRODUCT_2)["qty"] == 1

    @allure.story("TC-SALE-SR-34: discount edits re-bill the sale: add a 10 % line discount, add a 10 % general discount, a 1.11 % "
                  "line discount on 7 pcs (Round Off -0.11), remove a line discount")
    @pytest.mark.parametrize("case", ["line10", "general10", "line1.11", "remove"])
    def test_discount_edits(self, sale, checkout, sale_record, edit, api, default_config, case):
        qty = 7 if case == "line1.11" else 2
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), qty, price=50, named=PRODUCT, discount_pct=10 if case == "remove" else None)
        sale.go_to_checkout()
        checkout.set_paid(90 if case == "remove" else qty * 50)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        edit.open_from_record(sale_record.open())
        want_final, want_round = {"line10": (90, 0), "general10": (90, 0), "line1.11": (346, -0.11), "remove": (100, 0)}[case]
        if case == "line10":
            edit.edit_line(0, discount_pct=10)
        elif case == "line1.11":
            edit.edit_line(0, discount_pct=1.11)
        elif case == "remove":
            edit.edit_line(0, discount_pct=0)
        co = edit.to_checkout()
        if case == "general10":
            co.set_overall_discount(10)
        co.set_paid(want_final)
        _ok(*edit.update())
        after = api.sale(pk)
        assert after["finalPrice"] == pytest.approx(want_final) and after["roundOffAmount"] == pytest.approx(want_round, abs=0.001), \
            f"{case}: final {after['finalPrice']} round off {after['roundOffAmount']}, expected {want_final} / {want_round}"

    # ------------------------------------------------------------------ payment changes
    @allure.story("TC-SALE-SR-35a: a registered customer's sale edited from paid 100 to paid 60 leaves Due 40 on the sale and the customer")
    def test_paid_less_leaves_due(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Less {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=100)["id"]
        edit.open_from_record(sale_record.open())
        edit.to_checkout().set_paid(60)
        _ok(*edit.update("Due & Sale"))
        after = api.sale(pk)
        assert after["paidAmount"] == pytest.approx(60) and after["dueAmount"] == pytest.approx(40), after
        assert customers.open().search(name).balance(name) == pytest.approx(40), "the customer's Due is not 40"

    @allure.story("TC-SALE-SR-35b: a registered customer's sale edited to paid 150 of Tk 100 keeps the extra Tk 50 as the customer's Advance")
    def test_paid_more_gives_advance(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE More {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=100)["id"]
        edit.open_from_record(sale_record.open())
        edit.to_checkout().set_paid(150)
        _ok(*edit.update("Advance & Sale"))
        after = api.sale(pk)
        assert after["paidAmount"] == pytest.approx(150), after
        assert customers.open().search(name).balance(name) == pytest.approx(-50), "the customer's Advance is not 50"

    @allure.story("TC-SALE-SR-35c: a cash sale edited to Card with 2 % commission is saved as CARD; the commission is 2 % of the card "
                  "amount (it carries its own commission, CK-17: Tk 102 by card -> Tk 2.04) and the Final Price is the bill plus it, rounded")
    def test_cash_to_card(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.set_tender(0, "CARD")
        co.set_card_commission(2)
        co.set_paid(102)
        _ok(*edit.update())
        after = api.sale(pk)
        methods = [p["paymentMethod"]["name"] for p in after["payments"] if not p.get("cancelled")]
        assert methods == ["CARD"], f"payments {methods}"
        card = sum(p["amount"] for p in after["payments"] if not p.get("cancelled") and p["paymentMethod"]["name"] == "CARD")
        want = round(card * 0.02, 2)
        assert after["cardCommissionAmount"] == pytest.approx(want, abs=0.011), f"commission {after['cardCommissionAmount']}, 2 % of {card} = {want}"
        assert after["finalPrice"] == pytest.approx(round(100 + want)), f"final {after['finalPrice']}, expected {round(100 + want)}"

    @allure.story("TC-SALE-SR-35d: a Due sale (paid 40 of 100) edited to paid 100 becomes Paid and the customer's Due goes back to 0")
    def test_due_sale_paid_in_full(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Due {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        edit.open_from_record(sale_record.open())
        edit.to_checkout().set_paid(100)
        _ok(*edit.update())
        after = api.sale(pk)
        assert after["dueAmount"] == pytest.approx(0) and after["paymentStatus"] == "PAID", after
        assert customers.open().search(name).balance(name) == pytest.approx(0)

    @allure.story("TC-SALE-SR-35e: a walk-in sale (2 pcs, paid 100) edited to 1 pc with the paid amount kept is Overpaid, Profit & Sale, and "
                  "the extra Tk 50 counts in the profit (answer 11)")
    @allure.issue("BUG-SALE-008")
    def test_walk_in_edited_below_paid(self, sale, checkout, sale_record, edit, api, default_config):
        created = make_sale(sale, checkout, qty=2, price=50)
        pk = created["id"]
        unit_profit = created["approximateProfit"] / 2
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(100)
        _ok(*edit.update("Profit & Sale"))
        after = api.sale(pk)
        assert after["paidAmount"] == pytest.approx(100) and after["finalPrice"] == pytest.approx(50), after
        assert after["paymentStatus"] == "OVERPAID", f"status {after['paymentStatus']}"
        assert after["approximateProfit"] == pytest.approx(unit_profit + 50, abs=0.02), \
            f"profit {after['approximateProfit']}, expected {unit_profit:g} + the extra 50"

    # ------------------------------------------------------------------ customer changes
    @allure.story("TC-SALE-SR-36a: a walk-in sale edited to a registered customer paying 60 of 100 puts Due 40 on that customer")
    def test_walk_in_to_registered(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE W2R {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.choose_customer(name)
        co.set_paid(60)
        _ok(*edit.update("Due & Sale"))
        after = api.sale(pk)
        assert after.get("customer") and name in str(after["customer"]), f"customer {after.get('customer')}"
        assert after["dueAmount"] == pytest.approx(40)
        assert customers.open().search(name).balance(name) == pytest.approx(40)

    @allure.story("TC-SALE-SR-36b: a registered customer's Due sale edited to Walk-in paid in full takes the Due off the customer")
    def test_registered_to_walk_in(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE R2W {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=60, settle="Due & Sale")["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        edit.page.get_by_text("Walk in Customer", exact=True).first.click()
        edit.page.wait_for_timeout(1_500)
        co.set_paid(100)
        _ok(*edit.update())
        after = api.sale(pk)
        assert not after.get("customer") and after["dueAmount"] == pytest.approx(0), f"customer {after.get('customer')}, due {after['dueAmount']}"
        assert customers.open().search(name).balance(name) == pytest.approx(0), "the old customer still carries the Due"

    # ------------------------------------------------------------------ knock-on effects
    @allure.issue("BUG-SALE-004")
    @allure.story("TC-SALE-SR-37a: after an edit (2 -> 1 pc, paid 100 -> 50) the Sale Record tiles drop by Tk 50 sales, Tk 50 collected "
                  "and one piece's profit, and the Dashboard's Sales equals the Sale Record")
    def test_tiles_and_dashboard_follow_the_edit(self, page, sale, checkout, sale_record, edit, api, default_config):
        created = make_sale(sale, checkout, qty=2, price=50)
        before = sale_record.open_range(days=1).tiles()
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(50)
        _ok(*edit.update())
        after = sale_record.open_range(days=1).tiles()
        assert after["sales_amount"] == pytest.approx(before["sales_amount"] - 50), (before, after)
        assert after["collected"] == pytest.approx(before["collected"] - 50), (before, after)
        assert after["profit"] == pytest.approx(before["profit"] - created["approximateProfit"] / 2, abs=1.0), (before, after)   # tile is whole taka
        dash = DashboardPage(page).open().ui()
        assert dash["sales"] == pytest.approx(after["sales_amount"], abs=1.0), f"Dashboard Sales {dash['sales']}, Sale Record {after['sales_amount']}"

    @allure.story("TC-SALE-SR-37b: the customer ledger follows an edit (Due 60 -> 10 after 2 -> 1 pc): Closing Balance Tk 10 Dr")
    def test_ledger_follows_the_edit(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Led {run_tag}"
        customers.open().create(name)
        created = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(40)
        _ok(*edit.update("Due & Sale"))
        assert customers.open().search(name).balance(name) == pytest.approx(10), "the customer's Due should be 50 - 40 = 10"
        ledger = re.sub(r"\s+", " ", customers.open().ledger_text(name))
        assert re.search(r"Closing Balance Tk 10(\.00)? Dr", ledger), f"the ledger's closing balance is not Tk 10 Dr: {ledger[-300:]}"
        del created

    @allure.story("TC-SALE-SR-37c: a loyalty member's sale edited from 2 pcs to 1 pc earns the points of the new bill (10 -> 5)")
    def test_loyalty_points_follow_the_edit(self, sale, checkout, sale_record, customers, loyalty_config, edit, api, run_tag,
                                            default_config):
        loyalty_config.open().set(**EARN)
        status, _, text = loyalty_config.save()
        assert status is not None and status < 300, text
        name = f"QA SE Ly {run_tag}"
        customers.open().create(name, loyalty=True)
        if not customers.record(name).get("loyaltyMember"):
            pytest.skip("Blocked: a loyalty member cannot be created in this pharmacy (no SMS credit for the OTP), as for LY-01")
        pk = make_sale(sale, checkout, qty=2, price=LY_PRICE, customer=name)["id"]
        assert customers.record(name)["loyaltyPoint"] == math.floor(2 * LY_PRICE / EARN_TK)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(LY_PRICE)
        _ok(*edit.update())
        want = math.floor(LY_PRICE / EARN_TK)
        assert api.sale(pk)["earnedPoints"] == want, f"sale earnedPoints {api.sale(pk)['earnedPoints']}, expected {want}"
        assert customers.record(name)["loyaltyPoint"] == want, f"member points {customers.record(name)['loyaltyPoint']}, expected {want}"

    # ------------------------------------------------------------------ history
    @allure.story("TC-SALE-SR-38: a sale edited twice (3 -> 2 -> 1 pc) shows both changes in Sale Edit History")
    def test_edited_twice(self, sale, checkout, sale_record, edit, api, default_config):
        make_sale(sale, checkout, qty=3, price=50)
        for qty in (2, 1):
            edit.open_from_record(sale_record.open())
            edit.edit_line(0, qty=qty)
            edit.to_checkout().set_paid(qty * 50)
            _ok(*edit.update())
        text = _history(sale_record)
        assert re.search(r"Total Changes\s*2\b", text), f"history: {text[:400]}"
        assert re.search(r"150(\.0+)?\D+100(\.0+)?", text) and re.search(r"100(\.0+)?\D+50(\.0+)?", text), \
            f"history should show Total Price 150 -> 100 and 100 -> 50: {text[:600]}"

    @allure.story("TC-SALE-SR-39: one edit of quantity, price, line discount, paid amount and customer lists each changed field in history")
    def test_history_lists_every_field(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Hist {run_tag}"
        customers.open().create(name)
        make_sale(sale, checkout, qty=2, price=50)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3, price=60, discount_pct=10)               # 3 x 60 less 10 % = 162
        co = edit.to_checkout()
        co.choose_customer(name)
        co.set_paid(150)
        _ok(*edit.update("Due & Sale"))
        text = _history(sale_record).lower()
        missing = [f for f, pat in {"quantity": r"qty: ?2.*qty: ?3", "unit price 50 -> 60": r"(price|rate)[^a-z]*(tk )?50.*60",
                                    "line discount 10 %": r"discount[^a-z]*(0|-)?[^a-z]*10 ?%?", "paid amount": r"paid amount",
                                    "due amount": r"due amount", "customer": r"customer"}.items() if not re.search(pat, text)]
        assert not missing, f"Sale Edit History does not list: {missing} ({text[:600]})"
