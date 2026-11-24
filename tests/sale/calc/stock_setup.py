"""Create QA products and buy batches of them with known costs, for the sale calculation checks on the website.

Uses the page objects the framework already has: My Products > Add New Product, Inventory (Default mode) > cart > checkout, and the
Product Details batch list. A product is named ``QA SC <key> <run tag>`` so it can never be mixed up with real stock. Costs are given per
**box**; the cost per piece the sale will use is read back from the stock-batches API, never assumed.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date

from pages.inventory.inventory_checkout_page import InventoryCheckoutPage
from pages.inventory.inventory_page import InventoryPage
from pages.products.my_products_page import MyProductsPage
from utils.helpers import money
from utils.inventory.inventory_scenarios import LineSpec
from utils.sale.fefo import Batch, ProductInfo

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass(frozen=True)
class ProductSpec:
    key: str                 # A4, A2 ... (the workbook's names)
    qty_in_box: int
    retail_box: float
    wholesale_box: float
    cost_box: float          # the product's default cost per box (the Cost/Box field of the product form)


@dataclass(frozen=True)
class BatchSpec:
    product: str             # ProductSpec.key
    boxes: int
    cost_box: float          # purchase price per box of this batch
    expiry: date | None


def product_name(key: str, run_tag: str) -> str:
    return f"QA SC {key} {run_tag}"


def create_product(page, spec: ProductSpec, run_tag: str, product_type: str, company: str) -> str:
    """Add the product through My Products > Add New Product; returns its name."""
    name = product_name(spec.key, run_tag)
    drawer = MyProductsPage(page).open().wait_loaded().open_add_product()
    drawer.fill_form({"product_name": name, "strength": "QA", "product_type": product_type, "company": company,
                      "qty_per_box": spec.qty_in_box, "cost_per_box": spec.cost_box, "retail_price_per_box": spec.retail_box,
                      "wholesale_price_per_box": spec.wholesale_box, "medicine": True})
    with page.expect_response(lambda r: "pharmacy-products/create/" in r.url, timeout=60_000) as info:
        drawer.submit()
    assert info.value.status < 300, f"creating {name} failed: {info.value.status} {info.value.text()[:200]}"
    page.wait_for_timeout(2_000)
    return name


def buy_stock(page, run_tag: str, products: dict, batches: list[BatchSpec]) -> list[str]:
    """One purchase (Inventory, Default mode, paid in full in cash; on credit with QA_NO_CASH=1 for a new pharmacy with no Cash balance) per batch: the app keeps only the first batch of a product when several are
    put into one cart. Returns the batch numbers in order."""
    numbers = []
    for index, batch in enumerate(batches, start=1):
        spec = products[batch.product]
        number = f"QA_SC_{run_tag}_{batch.product}_{index}"
        inv = InventoryPage(page)
        if not inv.soft_reset():
            inv.open("Default")
        if inv.cart_row_count():
            inv.clear_cart()
        line = LineSpec(product=product_name(batch.product, run_tag), box_qty=batch.boxes, btp_vat_per_box=batch.cost_box,
                        retail=spec.retail_box, wholesale=spec.wholesale_box, batch=number,
                        expiry=(batch.expiry.day, MONTHS[batch.expiry.month - 1], batch.expiry.year) if batch.expiry else None)
        inv.add_line(line, number)
        checkout = inv.go_to_checkout()
        checkout.select_first_supplier()
        checkout.reset_discount()
        final = money(checkout.final_price())
        checkout.set_payment_method("Cash")
        if os.getenv("QA_NO_CASH"):
            # a new pharmacy has Tk 0 in Cash and refuses a cash purchase: buy on credit (Due & Buy); the batch cost is the same
            checkout.set_paid_amount(0)
            status, body = checkout.complete_capturing_response(settle_ms=30_000, choice=InventoryCheckoutPage.DUE_BUY)
        else:
            checkout.set_paid_amount(final)
            status, body = checkout.complete_capturing_response(settle_ms=30_000)
        assert status is not None and status < 300, f"the purchase of {number} was not created: {status} {body[:300]}"
        numbers.append(number)
    return numbers


def read_batches(page, name: str) -> list[dict]:
    """The raw ``stock-batches`` rows of a product (Product Details > batches), every field the API gives."""
    captured: dict = {}

    def on_response(resp):
        try:
            if resp.request.method == "GET" and "/stock-batches/" in resp.url and "page=0" in resp.url and "rows" not in captured:
                captured["rows"] = resp.json()
        except Exception:
            pass

    page.on("response", on_response)
    try:
        page.goto("/my-products?size=10&searchKey=" + name.replace(" ", "%20"))
        row = page.locator("tr.ant-table-row").filter(has_text=name).first
        row.wait_for(state="visible", timeout=120_000)
        page.wait_for_timeout(2_000)
        row.locator("td").last.locator("div[style*='cursor']").first.click()
        dialog = page.get_by_role("dialog")
        dialog.wait_for(state="visible", timeout=30_000)
        dialog.locator("tbody tr.ant-table-row").first.wait_for(state="visible", timeout=120_000)
        page.wait_for_timeout(2_500)
    finally:
        page.remove_listener("response", on_response)
    rows = captured.get("rows") or {}
    return rows.get("content", rows) if isinstance(rows, dict) else rows


def batch_cost_per_piece(row: dict, qty_in_box: int) -> float:
    """Purchase cost of one piece from a stock-batches row (``cost.price``)."""
    cost = row.get("cost") or {}
    if cost.get("price") is None:
        raise KeyError(f"no cost.price in the stock-batches row: {sorted(row)}")
    if cost.get("total") is not None and cost.get("quantity"):
        return float(cost["total"]) / float(cost["quantity"])      # exact: the API's cost.price is this rounded to cents
    return float(cost["price"])                                    # purchase price of ONE PIECE (225 per box / 10 pcs = 22.5)


def to_product_info(spec: ProductSpec, name: str, rows: list[dict]) -> ProductInfo:
    batches = []
    for row in rows:
        expiry = row.get("expiryDate") or row.get("expiry")
        when = None
        if expiry:
            when = date.fromtimestamp(expiry / 1000) if isinstance(expiry, (int, float)) else date.fromisoformat(str(expiry)[:10])
        batches.append(Batch(label=row.get("batchNo"), expiry=when, available=float(row.get("availableQuantity", 0)),
                             cost_per_pc=batch_cost_per_piece(row, spec.qty_in_box)))
    return ProductInfo(name=name, qty_in_box=spec.qty_in_box, retail_box=spec.retail_box, wholesale_box=spec.wholesale_box, batches=batches)
