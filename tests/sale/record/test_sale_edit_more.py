"""Sale Edit - the remaining cases (SR-45..SR-47, SR-49..SR-65; SR-48 is in tests/user_management/permissions/test_sale_screens_by_role.py).

Answer 16 (Cashier Mode ON: the paid amount stays, only the Cashier changes it) and the general edit rules. SR-45 and SR-46 record what the app
does where the product owner has not given a rule yet ('rule to confirm'): they assert only what answer 16 already says.
Every test makes its own sale; tests assert the CORRECT behaviour and ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from pages.products.my_products_page import MyProductsPage
from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json
from pages.settings.sale_config_page import TOGGLES
from tests.sale.conftest import BELOW_COST_PRICE, PRODUCT
from tests.sale.helpers import term
from tests.sale.record.test_sale_edit_cashier_mode import _empty_queue, _queue_and_approve
from tests.sale.record.test_sale_edit_flows import _history, _item, _stock
from tests.sale.reconcile import make_sale
from tests.sale.stock.test_negative_sale_profit import _create_product

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _ok(status, body) -> dict:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"
    return body_json(body)


def _paid(sale: dict) -> list:
    return [(p["paymentMethod"]["name"], p["amount"]) for p in sale["payments"] if not p.get("cancelled")]


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


@pytest.fixture()
def cashier_on(sale_config, cashier):
    sale_config.apply({**{t: False for t in TOGGLES}, "retail": True, "separateCashier": True})
    yield
    _empty_queue(cashier)


@pytest.fixture()
def fresh_product(page, default_config):
    """A new product with no stock (Cost/Box 80, 10 pcs, Tk 20 a pc); Out of Stock Sale and Stock Qty ON."""
    default_config.apply({"outOfStockSale": True, "stockQty": True})
    name = f"QA EDIT {time.strftime('%m%d%H%M%S')}"
    _create_product(page, name)
    return name


@allure.epic("Sale")
@allure.feature("Sale Edit - Cashier Mode")
class TestEditCashierModeMore:

    @allure.story("TC-SALE-SR-45: Cashier Mode ON - an edit that LOWERS the bill (3 -> 2 pcs, paid 150) is saved with the earlier payment kept "
                  "(answer 16); what happens to the extra is a rule to confirm")
    def test_lower_bill_keeps_payment(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        pk = _queue_and_approve(sale, checkout, cashier, qty=3)
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=2)
        edit.to_checkout()
        status, body = edit.update(settle=("Profit & Sale", "Advance & Sale"))      # never 'Less & Sale': that would change the price
        assert status is not None and status < 300, f"the lowered edit could not be saved with the payment kept: {status} {body[:300]}"
        after = api.sale(pk)
        assert _paid(after) == _paid(before), f"payments {_paid(before)} -> {_paid(after)}"
        allure.attach(f"status {after['paymentStatus']}, settlement {after.get('settlementType')}, paid {after['paidAmount']}, "
                      f"final {after['finalPrice']}", "what the app did with the extra Tk 50")

    @allure.story("TC-SALE-SR-46: Cashier Mode ON - a sale still waiting in the Cashier queue: if Sale Record offers Edit Sale, the edit "
                  "(2 -> 3 pcs) shows in the queue as the new total (whether it should be editable is a rule to confirm)")
    def test_edit_while_waiting_in_queue(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(100)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        if not sale_record.open().action_enabled(0, "Edit Sale"):
            allure.attach("Edit Sale is disabled for a sale waiting in the Cashier queue", "observed")
            return
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        status, body = edit.update(settle=("Due & Sale", "Profit & Sale"))
        if status is None or status >= 400:
            allure.attach(f"the edit of a waiting sale is refused: {status} {body[:200]}", "observed")
            return
        queue_text = cashier.open().page.locator("main").inner_text()
        number = api.sale(pk)["saleNumber"]
        assert number in queue_text and re.search(r"150", queue_text), \
            f"the waiting sale {number} was edited to Tk 150 but the queue shows: {queue_text[:300]!r}"

    @allure.story("TC-SALE-SR-47: Cashier Mode ON - Edit Sale Checkout shows a split payment (CASH 60 + CARD 40) and an MFS payment as "
                  "Customer Paid with every method")
    @pytest.mark.parametrize("split", [(("CASH", 60), ("CARD", 40)), (("MFS", 100),)], ids=["cash+card", "mfs"])
    def test_split_and_mfs_shown(self, sale, checkout, cashier, sale_record, edit, cashier_on, split):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        for i, (method, amount) in enumerate(split):
            if i and checkout.paid_rows.count() <= i:
                checkout.add_payment_row()
            checkout.paid_rows.nth(i).fill(str(amount))
            checkout.set_tender(i, method)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        cashier.open().complete()
        edit.open_from_record(sale_record.open())
        edit.to_checkout()
        text = edit.checkout_text()
        part = text.split("Customer Paid", 1)[1][:300] if "Customer Paid" in text else text[:300]
        missing = [f"{m} {a}" for m, a in split if m not in part.upper() and m not in [t.upper() for t in
                                                                                     edit.page.locator("main .ant-select").all_inner_texts()]]
        assert "Customer Paid" in text and not missing, f"Customer Paid does not show {missing}: {part!r}"

    @allure.story("TC-SALE-SR-49: Cashier Mode ON - the cashier changing the payment method (CASH -> BANK) on approval is recorded in "
                  "Sale Edit History")
    def test_history_records_cashier_change(self, sale, checkout, cashier, sale_record, cashier_on):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(100)
        checkout.complete_once()
        page = cashier.open().page
        page.locator("main .ant-select").filter(has_text=re.compile("^(CASH|BANK|CARD|MFS)$")).first.click()
        page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text="BANK").last.click()
        page.wait_for_timeout(800)
        cashier.complete()
        text = _history(sale_record)
        assert re.search(r"Total Changes\s*[1-9]", text) and "BANK" in text, f"the cashier's change to BANK is not in the history: {text[:500]}"


@allure.epic("Sale")
@allure.feature("Sale Edit")
class TestEditMore:

    @allure.story("TC-SALE-SR-50: double-clicking Update Sale saves the edit once (one PUT, one history entry)")
    def test_double_click_update(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        puts: list = []
        edit.page.on("request", lambda r: puts.append(r.url) if r.method == "PUT" and "/sales/update/" in r.url else None)
        edit.page.get_by_role("button", name="Update Sale").dblclick()
        edit.page.wait_for_timeout(8_000)
        assert len(puts) == 1, f"double-click sent {len(puts)} updates"
        assert api.sale(pk)["finalPrice"] == pytest.approx(150)
        assert re.search(r"Total Changes\s*1\b", _history(sale_record)), "more than one history entry after a double-click"

    @allure.story("TC-SALE-SR-51: leaving Edit Sale without Update Sale changes nothing: the sale stays 2 pcs / Tk 100 and the POS cart and "
                  "Hold List are untouched")
    def test_leave_without_update(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        sale.open()
        holds = sale.hold_count()
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=5)
        sale.open()
        assert sale.cart_count() == 0, f"the abandoned edit left {sale.cart_count()} line(s) in the POS cart"
        assert sale.hold_count() == holds, f"Hold List {holds} -> {sale.hold_count()}"
        s = api.sale(pk)
        assert _item(s, PRODUCT)["qty"] == 2 and s["finalPrice"] == pytest.approx(100), "the sale changed without Update Sale"

    @allure.story("TC-SALE-SR-52: a cancelled sale cannot be edited (Edit Sale disabled or the update refused)")
    def test_cancelled_sale_not_editable(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        sale_record.open().cancel_row(0)
        sale_record.page.wait_for_timeout(3_000)
        if sale_record.open().action_enabled(0, "Edit Sale"):
            edit.open_from_record(sale_record.open())
            edit.edit_line(0, qty=3)
            edit.to_checkout().set_paid(150)
            status, body = edit.update()
            assert status is None or status >= 400, f"a cancelled sale was edited: {status} {body[:200]}"
        assert api.sale(pk)["status"] in ("CANCELLED", "CANCELED"), api.sale(pk)["status"]

    @allure.story("TC-SALE-SR-53: removing every line in Edit Sale cannot be saved; the sale is unchanged")
    def test_remove_every_line_refused(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.remove_line(0)
        if not edit.save_blocked():
            edit.to_checkout().set_paid(0)
            status, body = edit.update()
            if status is not None and status < 300:
                s = api.sale(pk)
                pytest.fail(f"an empty sale was saved ({status}): items {[(i['productName'], i['qty']) for i in s.get('items', [])]}, "
                            f"total {s['totalPrice']}, final {s['finalPrice']}, paid {s['paidAmount']}, profit {s['approximateProfit']}, status {s['status']}")
        s = api.sale(pk)
        assert _item(s, PRODUCT) and s["finalPrice"] == pytest.approx(100),             f"the sale changed: items {[(i['productName'], i['qty']) for i in s.get('items', [])]}, final {s['finalPrice']}, profit {s['approximateProfit']}"

    @allure.story("TC-SALE-SR-54: editing a quantity down (2 -> 1) returns the piece to stock and to the batch it came from")
    def test_quantity_down_back_to_batch(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        before = api.sale(pk)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(50)
        _ok(*edit.update())
        after = api.sale(pk)
        b0 = {b["stockBatchId"]: b["quantity"] for b in _item(before, PRODUCT)["batches"]}
        b1 = {b["stockBatchId"]: b["quantity"] for b in _item(after, PRODUCT)["batches"]}
        assert _stock(after, PRODUCT) == _stock(before, PRODUCT) + 1, f"stock {_stock(before, PRODUCT)} -> {_stock(after, PRODUCT)}"
        assert set(b1) <= set(b0) and sum(b1.values()) == 1, f"batches {b0} -> {b1}"

    @allure.story("TC-SALE-SR-55: Out of Stock Sale ON - a negative sale edited 1 -> 3 pcs takes the stock to -3 (cost default or Pending)")
    def test_edit_above_stock_oos_on(self, page, sale, checkout, sale_record, edit, api, fresh_product):
        pk = make_sale(sale, checkout, qty=1, price=20, product=fresh_product)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(60)
        _ok(*edit.update())
        assert sale.open().stock_in_dropdown(term(fresh_product))[0] == -3
        assert _item(api.sale(pk), fresh_product)["qty"] == 3

    @allure.story("TC-SALE-SR-56: Allow Loss Sale ON - an edit to a price below cost is saved and the profit is negative")
    def test_edit_below_cost_loss_on(self, sale, checkout, sale_record, edit, api, default_config):
        default_config.apply({"allowLossSale": True})
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, price=BELOW_COST_PRICE)
        edit.to_checkout().set_paid(2 * BELOW_COST_PRICE)
        _ok(*edit.update())
        s = api.sale(pk)
        assert s["finalPrice"] == pytest.approx(round(2 * BELOW_COST_PRICE)) and s["approximateProfit"] < 0, \
            f"final {s['finalPrice']}, profit {s['approximateProfit']}"

    @allure.story("TC-SALE-SR-57: changing an edited line from 1 pc to 1 box (10 pcs) bills the box (Tk 500)")
    def test_unit_pc_to_box(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=1, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, unit="box", qty=1, price=500)
        edit.to_checkout().set_paid(500)
        _ok(*edit.update())
        it = _item(api.sale(pk), PRODUCT)
        assert it["qtyUnitType"] == "BOX" and api.sale(pk)["finalPrice"] == pytest.approx(500), f"line {it['qty']} {it['qtyUnitType']}"

    @allure.story("TC-SALE-SR-58: a Retail sale edited after the global Business Type is switched to Wholesale keeps its Retail mode and "
                  "price (2 -> 3 pcs at the retail price)")
    def test_mode_kept_after_global_change(self, sale, checkout, sale_record, edit, api, default_config):
        created = make_sale(sale, checkout, qty=2, price=None)
        pk, unit = created["id"], created["finalPrice"] / 2
        default_config.apply({"retail": False})
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(round(3 * unit))
        _ok(*edit.update())
        s = api.sale(pk)
        assert s["saleMode"] == "RETAIL" and s["totalPrice"] == pytest.approx(3 * unit, abs=0.01), \
            f"mode {s['saleMode']}, total {s['totalPrice']} (retail {3 * unit:g})"

    @allure.story("TC-SALE-SR-59: the product's retail price changed in My Products after the sale (Tk 20 -> 30 a pc): editing the sale's "
                  "quantity keeps the sale's own price (3 x 20 = Tk 60)")
    def test_product_price_change_after_sale(self, page, sale, checkout, sale_record, edit, api, fresh_product):
        pk = make_sale(sale, checkout, qty=2, price=None, product=fresh_product)["id"]
        unit = _item(api.sale(pk), fresh_product)["retailPrice"]
        products = MyProductsPage(page).open().wait_loaded()
        products.search(fresh_product)
        page.wait_for_timeout(2_500)
        products.edit_product(fresh_product)
        page.wait_for_timeout(2_000)
        drawer = page.locator(".ant-drawer-open").last
        fields = [(i.get_attribute("id") or "", i.is_enabled()) for i in drawer.locator("input").all()]
        retail = [f for f, on in fields if re.search(r"retail", f, re.I) and on]
        assert retail, f"no editable retail price field in the product edit drawer: {fields}"
        drawer.locator(f"#{retail[0]}").fill("300")
        with page.expect_response(lambda r: r.request.method in ("PUT", "POST") and "pharmacy-products" in r.url, timeout=60_000) as info:
            page.get_by_role("button", name=re.compile(r"update|save|confirm", re.I)).last.click()
        assert info.value.status < 300, f"product not updated: {info.value.status} {info.value.text()[:200]}"
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(round(3 * unit))
        _ok(*edit.update())
        s = api.sale(pk)
        assert _item(s, fresh_product)["retailPrice"] == pytest.approx(unit) and s["totalPrice"] == pytest.approx(3 * unit), \
            f"price {_item(s, fresh_product)['retailPrice']}, total {s['totalPrice']} (sale's own price {unit})"

    @allure.story("TC-SALE-SR-60: a card sale with 2 % commission edited 2 -> 3 pcs recalculates the commission on the new card amount")
    def test_card_commission_recalculated(self, sale, checkout, sale_record, edit, api, default_config):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_tender(0, "CARD")
        checkout.set_card_commission(2)
        checkout.set_paid(102)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        co = edit.to_checkout()
        co.set_paid(153)
        _ok(*edit.update())
        s = api.sale(pk)
        card = sum(a for m, a in _paid(s) if m == "CARD")
        want = round(card * 0.02, 2)
        assert s["cardCommissionAmount"] == pytest.approx(want, abs=0.011) and s["finalPrice"] == pytest.approx(round(150 + want)), \
            f"commission {s['cardCommissionAmount']} (2 % of {card} = {want}), final {s['finalPrice']}"

    @allure.story("TC-SALE-SR-61: switching an edited walk-in sale to a customer with a 10 % default discount applies it (Tk 100 -> 90)")
    def test_default_customer_discount_on_switch(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Disc {run_tag}"
        customers.open().create(name, discount=10)
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.choose_customer(name)
        edit.page.wait_for_timeout(1_500)
        shown = co.summary().get("Final Price")
        co.set_paid(90)
        _ok(*edit.update())
        assert api.sale(pk)["finalPrice"] == pytest.approx(90), f"final {api.sale(pk)['finalPrice']} (screen showed {shown})"

    @allure.story("TC-SALE-SR-62: View Details of an edited sale (2 -> 3 pcs) shows the new quantity and total")
    def test_details_after_edit(self, sale, checkout, sale_record, edit, api, default_config):
        make_sale(sale, checkout, qty=2, price=50)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        sale_record.open().open_details(0)
        items = sale_record.details_items()
        text = re.sub(r"\s+", " ", sale_record.details_text())
        assert any(re.search(r"\b3\b", " ".join(r)) for r in items) and re.search(r"150", text), f"details: {items} / {text[:300]}"

    @allure.story("TC-SALE-SR-63: a registered customer's sale (2 pcs, paid 100) edited to 1 pc with the paid amount kept puts Tk 50 on the "
                  "customer's Advance")
    def test_lowered_below_paid_gives_advance(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SE Adv {run_tag}"
        customers.open().create(name)
        make_sale(sale, checkout, qty=2, price=50, customer=name, paid=100)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(100)
        _ok(*edit.update("Advance & Sale"))
        assert customers.open().search(name).balance(name) == pytest.approx(-50), "the customer's Advance is not Tk 50"

    @allure.story("TC-SALE-SR-64: two users edit the same sale at once (A: 2 -> 3 pcs, B from the old copy: 2 -> 1 pc): the sale ends "
                  "consistent - one result, history matching the saved edits, no duplicate sale")
    def test_two_editors_at_once(self, page, sale, checkout, sale_record, edit, api, default_config):
        created = make_sale(sale, checkout, qty=2, price=50)
        pk = created["id"]
        other = SaleEditPage(page.context.new_page())
        try:
            edit.open_by_id(pk)
            other.open_by_id(pk)
            edit.edit_line(0, qty=3)
            edit.to_checkout().set_paid(150)
            first = edit.update()
            other.edit_line(0, qty=1)
            other.to_checkout().set_paid(50)
            second = other.update(settle=("Profit & Sale",))
        finally:
            other.page.close()
        saved = sum(1 for st, _ in (first, second) if st is not None and st < 300)
        s = api.sale(pk)
        qty = _item(s, PRODUCT)["qty"]
        assert s["finalPrice"] == pytest.approx(qty * 50), f"items and bill disagree: {qty} pcs, Tk {s['finalPrice']}"
        top = sale_record.open().top_row().sale_id.lstrip("#")          # a duplicate would be a newer sale above this one
        assert top == created["saleNumber"], f"a new sale {top} appeared after {created['saleNumber']} during the two edits"
        assert re.search(rf"Total Changes\s*{saved}\b", _history(sale_record)), f"{saved} edit(s) saved but the history count differs"

    @allure.story("TC-SALE-SR-65: the Cash Closer expected cash follows a paid change in an edit (sale paid 100 CASH, edited to 1 pc paid 50: "
                  "expected cash +50 overall)")
    def test_cash_closer_follows_paid_change(self, page, sale, checkout, sale_record, edit, api, default_config):
        def total():
            return CashCloserPage(page).open().expected()["total"]

        def wait_for(want, secs=60):
            end, value = time.time() + secs, float("nan")
            while time.time() < end:
                value = total()
                if abs(value - want) < 0.5:
                    return value
                page.wait_for_timeout(3_000)
            return value

        start = total()
        make_sale(sale, checkout, qty=2, price=50, paid=100)
        assert wait_for(start + 100) == pytest.approx(start + 100, abs=0.5), "set-up: the Tk 100 cash sale did not reach the Cash Closer"
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=1)
        edit.to_checkout().set_paid(50)
        _ok(*edit.update())
        got = wait_for(start + 50)
        assert got == pytest.approx(start + 50, abs=0.5), f"Cash Closer expected {start:g} -> {got:g} after paid 100 -> 50 (want {start + 50:g})"
