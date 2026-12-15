"""Negative / Out-of-Stock sale and the later cost adjustment (product-owner answer 17), IV-15..IV-24.

Answer 17: with Out of Stock Sale ON a product can be sold with no or too little stock. The sale's first profit uses the current sale
price and the product's DEFAULT cost price - or the cost stays 'Pending' until stock arrives, which the product owner accepts
(2026-11-30). When inventory of the product arrives, the negative quantity is taken from it, the profit
is recalculated with the actual inventory cost and the sale is updated with the adjusted profit - several negative sales in FIFO
order (oldest first). Only the profit changes; price, customer, payment and details stay as they were.

Each test creates its own product 'QA NEG <timestamp>' (Cost/Box Tk 80, 10 pcs a box -> default cost Tk 8 a piece, no stock), sells it
at Tk 20 a piece, then buys it through Inventory (Default mode, BTP+VAT Tk 120 a box -> Tk 12 a piece).
"""
from __future__ import annotations

import time

import allure
import pytest

from pages.inventory.inventory_flow import InventoryFlow
from pages.inventory.inventory_page import InventoryPage
from pages.products.my_products_page import MyProductsPage
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, effective_profit
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale
from utils.inventory.inventory_scenarios import LineSpec, Scenario

pytestmark = [pytest.mark.sale, pytest.mark.regression]

QPB, COST_BOX, BUY_BOX, PRICE = 10, 80.0, 120.0, 20
DEFAULT_PC, ACTUAL_PC = COST_BOX / QPB, BUY_BOX / QPB          # 8, 12


def _create_product(page, name: str) -> None:
    drawer = MyProductsPage(page).open().wait_loaded().open_add_product()
    drawer.fill_form({"product_name": name, "strength": "20", "product_type": "ORAL POWDER", "company": "A.R TRADERS",
                      "qty_per_box": QPB, "cost_per_box": COST_BOX, "retail_price_per_box": PRICE * QPB,
                      "wholesale_price_per_box": PRICE * QPB, "medicine": True, "rack_no": "A1"})
    with page.expect_response(lambda r: "pharmacy-products/create/" in r.url, timeout=60_000) as info:
        drawer.submit()
    assert info.value.status < 300, f"product not created: {info.value.status} {info.value.text()[:200]}"
    page.wait_for_timeout(3_000)


def _buy(page, run_tag, name: str, boxes: int = 1, box_cost: float = BUY_BOX, free: int = 0) -> None:
    inv = InventoryPage(page)
    InventoryPage.product_catalogue = [name]
    if not inv.soft_reset():
        inv.open("Default")
    if inv.cart_row_count():
        inv.clear_cart()
    flow = InventoryFlow(inv, run_tag)
    j = flow.fill_cart(Scenario("neg", (LineSpec("P0", box_qty=boxes, btp_vat_per_box=box_cost, free_qty=free,
                                                 retail=PRICE * QPB, wholesale=PRICE * QPB, expiry=(31, "Dec", 2028)),)))
    co = flow.open_checkout(j)
    flow.pay(co, j, flow.oracle(j).final_price)
    flow.complete_and_open_details(co, j)
    page.wait_for_timeout(5_000)                       # the server adjusts the negative sales after the purchase


def _stock(sale, name) -> float:
    return sale.open().stock_in_dropdown(term(name))[0]


@pytest.fixture()
def neg(page, run_tag, default_config):
    """A fresh product with no stock; Out of Stock Sale and Stock Qty ON."""
    default_config.apply({"outOfStockSale": True, "stockQty": True})
    name = f"QA NEG {time.strftime('%m%d%H%M%S')}"           # run_tag is per session: each test needs its own product
    _create_product(page, name)
    return name


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


@allure.epic("Sale")
@allure.feature("Negative sale")
class TestNegativeSale:

    @allure.story("TC-SALE-IV-15: a negative sale (3 pcs at Tk 20, no stock) is profited at the product's default cost (60 - 3 x 8 = "
                  "Tk 36) or left cost Pending until stock arrives (accepted, product owner 2026-11-30)")
    def test_first_profit_uses_default_cost(self, sale, checkout, api, neg):
        created = make_sale(sale, checkout, qty=3, price=PRICE, product=neg)
        s = api.sale(created["id"])
        if s.get("costPending"):
            return                                                 # Pending is accepted; IV-16 checks it is resolved by the inventory
        assert effective_profit(s) == pytest.approx(3 * (PRICE - DEFAULT_PC), abs=0.02), \
            f"profit {s.get('approximateProfit')} (+{s.get('adjustedProfit')}), expected {3 * (PRICE - DEFAULT_PC):g}"

    @allure.story("TC-SALE-IV-16/IV-21: inventory of 1 box (Tk 12 a pc) after a 3-pc negative sale leaves stock 7, re-profits the sale at "
                  "the actual cost (60 - 36 = Tk 24) and the Sale Record Profit tile follows")
    def test_inventory_adjusts_the_sale(self, page, sale, checkout, sale_record, api, run_tag, neg):
        created = make_sale(sale, checkout, qty=3, price=PRICE, product=neg)
        tile_before = sale_record.open_range(days=1).tiles()["profit"]
        profit_before = effective_profit(api.sale(created["id"]))
        _buy(page, run_tag, neg)
        assert _stock(sale, neg) == QPB - 3, f"stock after buying {QPB} pcs: {_stock(sale, neg)}"
        s = api.sale(created["id"])
        assert not s.get("costPending"), "the sale's cost is still Pending after the inventory arrived"
        want = 3 * (PRICE - ACTUAL_PC)
        assert effective_profit(s) == pytest.approx(want, abs=0.02), \
            f"profit {s.get('approximateProfit')} (+{s.get('adjustedProfit')}) after the inventory, expected {want:g}"
        tile_after = sale_record.open_range(days=1).tiles()["profit"]
        assert tile_after == pytest.approx(tile_before + (want - profit_before), abs=0.05), \
            f"Profit tile {tile_before} -> {tile_after}, the sale's profit {profit_before} -> {effective_profit(s)}"

    @allure.story("TC-SALE-IV-17: the adjustment changes only the profit - price, paid, due, status, customer, items and payments stay")
    def test_only_profit_changes(self, page, sale, checkout, api, run_tag, neg):
        created = make_sale(sale, checkout, qty=3, price=PRICE, product=neg)
        before = api.sale(created["id"])
        _buy(page, run_tag, neg)
        after = api.sale(created["id"])
        keep = ("totalPrice", "finalPrice", "paidAmount", "dueAmount", "paymentStatus", "customer", "saleNumber", "status",
                "discountAmount", "roundOffAmount", "createdAt")
        changed = {k: (before.get(k), after.get(k)) for k in keep if before.get(k) != after.get(k)}
        items = lambda s: [(i["productName"], i["qty"], i["retailPrice"], i["netAmount"]) for i in s["items"]]   # noqa: E731
        pays = lambda s: [(p["paymentMethod"]["name"], p["amount"]) for p in s["payments"]]                       # noqa: E731
        assert not changed and items(before) == items(after) and pays(before) == pays(after), \
            f"changed besides the profit: {changed or ''} {items(before)} -> {items(after)} {pays(before)} -> {pays(after)}"

    @allure.story("TC-SALE-IV-18/IV-19: two negative sales (6 + 6 pcs) and 1 box (10 pcs) bought: the OLDER sale is adjusted in full "
                  "(120 - 6 x 12 = 48), the newer one for 4 pcs only (120 - 4 x 12 - 2 x 8 = 56); stock -2")
    def test_fifo_oldest_first_and_partial(self, page, sale, checkout, api, run_tag, neg):
        older = make_sale(sale, checkout, qty=6, price=PRICE, product=neg)["id"]
        newer = make_sale(sale, checkout, qty=6, price=PRICE, product=neg)["id"]
        _buy(page, run_tag, neg)
        s_old, s_new = api.sale(older), api.sale(newer)
        p_old, p_new = effective_profit(s_old), effective_profit(s_new)
        want_old = 6 * PRICE - 6 * ACTUAL_PC
        want_new = 6 * PRICE - 4 * ACTUAL_PC - 2 * DEFAULT_PC         # 2 pcs still uncovered: default cost, or the sale stays Pending
        assert not s_old.get("costPending") and p_old == pytest.approx(want_old, abs=0.02), \
            f"the OLDER sale should be fully re-costed first: profit {p_old}, pending {s_old.get('costPending')}, expected {want_old:g}"
        assert s_new.get("costPending") or p_new == pytest.approx(want_new, abs=0.02), \
            f"the newer sale (4 of 6 pcs covered): profit {p_new}, expected {want_new:g} or still Pending"
        stock = _stock(sale, neg)
        assert stock == QPB - 12, f"stock {stock}: 12 pcs sold, 10 bought - the 2 uncovered pieces must still show as -2"

    @allure.story("TC-SALE-IV-20: a negative sale of 1 box (Tk 200) is re-profited at the per-piece cost of a purchase with free pieces "
                  "(1 box Tk 120 + 10 free = Tk 6 a pc): 200 - 60 = Tk 140")
    def test_box_sale_and_free_pieces(self, page, sale, checkout, api, run_tag, neg):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(neg), 1, unit="box", price=PRICE * QPB, named=neg)
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        from pages.sale.sale_edit_page import body_json
        pk = body_json(body)["id"]
        first = api.sale(pk)
        assert first.get("costPending") or effective_profit(first) == pytest.approx(PRICE * QPB - COST_BOX, abs=0.02), "first profit not at the default cost"
        _buy(page, run_tag, neg, free=QPB)
        assert effective_profit(api.sale(pk)) == pytest.approx(PRICE * QPB - QPB * BUY_BOX / (2 * QPB), abs=0.02), \
            f"profit {effective_profit(api.sale(pk))} after a purchase of 1 box + {QPB} free"

    @allure.story("TC-SALE-IV-22: the adjustment of a registered customer's Due sale leaves the sale's Due and the customer's balance alone")
    def test_customer_due_untouched(self, page, sale, checkout, customers, api, run_tag, neg):
        name = f"QA NEG Cust {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=3, price=PRICE, customer=name, paid=30, settle="Due & Sale", product=neg)["id"]
        _buy(page, run_tag, neg)
        assert api.sale(pk)["dueAmount"] == pytest.approx(30)
        assert customers.open().search(name).balance(name) == pytest.approx(30)

    @allure.story("TC-SALE-IV-23: 1 of 3 negative pieces returned before the inventory arrives: buying 1 box leaves stock 8")
    def test_return_before_arrival(self, page, sale, checkout, sale_record, sale_return, api, run_tag, neg):
        make_sale(sale, checkout, qty=3, price=PRICE, product=neg)
        sale_return.open_from_record(sale_record.open(), 0)
        sale_return.set_return_qty(0, 1).go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"return failed: {status} {body[:200]}"
        assert _stock(sale, neg) == -2
        _buy(page, run_tag, neg)
        assert _stock(sale, neg) == QPB - 2, f"stock {_stock(sale, neg)}"

    @allure.story("TC-SALE-IV-24: a negative sale edited 3 -> 2 pcs before the inventory arrives is adjusted for 2 pcs: stock 8, profit "
                  "40 - 2 x 12 = Tk 16")
    def test_edit_before_arrival(self, page, sale, checkout, sale_record, api, run_tag, neg):
        pk = make_sale(sale, checkout, qty=3, price=PRICE, product=neg)["id"]
        edit = SaleEditPage(page)
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=2)
        edit.to_checkout().set_paid(2 * PRICE)
        status, body = edit.update()
        assert status is not None and status < 300, f"edit failed: {status} {body[:200]}"
        _buy(page, run_tag, neg)
        assert _stock(sale, neg) == QPB - 2, f"stock {_stock(sale, neg)}"
        assert effective_profit(api.sale(pk)) == pytest.approx(2 * (PRICE - ACTUAL_PC), abs=0.02), effective_profit(api.sale(pk))
