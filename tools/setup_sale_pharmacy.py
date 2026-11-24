"""Prepare a fresh pharmacy for the Sale suite (tests/sale, tests/settings).

Usage:  python tools/setup_sale_pharmacy.py ["Manik Pharma B-2"]      (default: PHARMACY_NAME from .env)
The pharmacy is created on /pharmacies ("Add new pharmacy or clinic") when it does not exist yet; its id is printed (set PHARMACY_ID).

What the Sale tests expect, and what this adds when it is missing (safe to run again: existing items are kept):
  * a supplier (purchases need one)                                    - "QA Edit Supplier", "QA Edit Supplier B"
  * QA_SALE_PRODUCT "TEST PRODUCT" (custom product, 10 pcs a box)       - created, then 1,000 boxes bought at Tk 18 a box (Tk 1.80 a piece,
                                                                          above QA_BELOW_COST_PRICE 1.0)
  * QA_SALE_PRODUCT_2 "3-C" (catalogue product, sold at Tk 35 a piece)  - 50 boxes bought (retail Tk 420 a box = Tk 35 a piece)
  * QA_EXPIRED_PRODUCT "3 BION" whose only stock is expired              - one box bought with a past expiry (if the site accepts it)
  * loyalty member "Manik Hossain" (+880 1521503629)                    - created; Loyalty Member ON needs an SMS OTP, so it stays OFF
                                                                          until the pharmacy has SMS credit ("Insufficient SMS balance")
NAPA 500 MG (zero stock) and 3BIOTIC 100GM (FEFO tests, start at 0) are only imported. Sale Config starts all OFF / Retail on a new pharmacy.
Catalogue products (3-C, 3 BION, NAPA 500 MG TABLET, 3BIOTIC 100GM) are imported first. The purchases are bought on credit
("Due & Buy"): a new pharmacy has Tk 0 in Cash and a cash purchase is refused.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import sync_playwright  # noqa: E402

from config import settings  # noqa: E402
from pages.common.pharmacy_selection_page import PharmacySelectionPage  # noqa: E402
from pages.inventory.inventory_checkout_page import InventoryCheckoutPage  # noqa: E402
from pages.inventory.inventory_page import InventoryPage  # noqa: E402
from pages.products.product_catalog_page import ProductCatalogPage  # noqa: E402
from pages.products.my_products_page import MyProductsPage  # noqa: E402
from pages.sale.customer_page import CustomerPage  # noqa: E402
from tools.setup_return_pharmacy import add_suppliers  # noqa: E402
from utils import auth  # noqa: E402
from utils.inventory.inventory_scenarios import LineSpec  # noqa: E402

PRODUCT = os.getenv("QA_SALE_PRODUCT", "TEST PRODUCT")
PRODUCT_2 = os.getenv("QA_SALE_PRODUCT_2", "3-C")
EXPIRED_PRODUCT = os.getenv("QA_EXPIRED_PRODUCT", "3 BION")
MEMBER, MEMBER_PHONE = "Manik Hossain", "1521503629"

# the custom product as it is in Manik Pharma (598): retail Tk 6 / wholesale Tk 5 a piece (TC-SALE-PC-09, PC-25 rely on these defaults)
TEST_PRODUCT_FORM = {"product_name": PRODUCT, "strength": "1200", "product_type": "ORAL POWDER", "company": "A.R TRADERS",
                     "qty_per_box": 10, "cost_per_box": 33.3, "retail_price_per_box": 60, "wholesale_price_per_box": 50, "medicine": True,
                     "rack_no": "A1"}
# (product, boxes, cost per box, retail per box, wholesale per box, batch, expiry)
PURCHASES = [(PRODUCT, 1000, 18, 60, 50, "QA_SALE_TP_1", (31, "Dec", 2028)),
             (PRODUCT_2, 50, 369.6, 420, 400, "QA_SALE_3C_1", (31, "Dec", 2028))]
# catalogue products a new pharmacy does not have yet: (search term, pattern of the catalogue row text: NAME, STRENGTH, TYPE,
# GENERIC, joined with or without white space)
CATALOGUE = [(PRODUCT_2, rf"(^|\s){re.escape(PRODUCT_2)}(?![A-Za-z-])"), (EXPIRED_PRODUCT, rf"(^|\s){re.escape(EXPIRED_PRODUCT)}(?![A-Za-z-])"),
             ("napa", r"(^|\s)NAPA\s*500 MG\s*TABLET"), ("3BIOTIC", r"(^|\s)3BIOTIC 100GM")]
EXPIRED = (EXPIRED_PRODUCT, 1, 100, 150, 140, "QA_SALE_EXPIRED_1", (1, "Jan", 2024))


def in_my_products(pg, name: str) -> bool:
    pg.goto(settings.base_url + "my-products?size=10&searchKey=" + name.replace(" ", "%20"), wait_until="domcontentloaded")
    pg.wait_for_timeout(8_000)
    return pg.locator("tr.ant-table-row").filter(has_text=name).count() > 0


def stock_of(pg, name: str) -> float:
    """Pieces in stock from the My Products row, or 0."""
    if not in_my_products(pg, name):
        return 0.0
    text = pg.locator("tr.ant-table-row").filter(has_text=name).first.inner_text()
    m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*(?:pcs|Pcs|PCS)", text)
    return float(m.group(1).replace(",", "")) if m else 0.0


def import_catalogue(pg) -> None:
    """Import each CATALOGUE product, looking through up to 6 pages of the search results for the row."""
    cat = ProductCatalogPage(pg)
    cat.open()
    for term, pattern in CATALOGUE:
        cat.search(term)
        pg.wait_for_timeout(6_000)
        for _ in range(6):
            row = pg.locator("main tbody tr.ant-table-row").filter(has_text=re.compile(pattern)).first
            nxt = cat.pagination.next_btn
            if row.count() or not nxt.count() or "disabled" in (nxt.get_attribute("class") or ""):
                break
            nxt.click()
            pg.wait_for_timeout(5_000)
        if not row.count():
            print("  not in the catalogue:", term, pattern, flush=True)
        elif "imported" in row.inner_text().lower() and not row.get_by_role("button", name="Import").count():
            print("  already imported:", term, flush=True)
        else:
            row.get_by_role("button", name="Import").click()
            pg.wait_for_timeout(4_000)
            print("  imported", term, flush=True)


def create_test_product(pg) -> None:
    if in_my_products(pg, PRODUCT):
        print("  product exists", PRODUCT, flush=True)
        return
    drawer = MyProductsPage(pg).open().wait_loaded().open_add_product()
    drawer.fill_form(TEST_PRODUCT_FORM)
    with pg.expect_response(lambda r: "pharmacy-products/create/" in r.url, timeout=60_000) as info:
        drawer.submit()
    print("  product", PRODUCT, info.value.status, flush=True)
    assert info.value.status < 300, info.value.text()[:300]
    pg.wait_for_timeout(3_000)


def buy(pg, product, boxes, cost, retail, wholesale, batch, expiry) -> bool:
    inv = InventoryPage(pg)
    if not inv.soft_reset():
        inv.open("Default")
    if inv.cart_row_count():
        inv.clear_cart()
    inv.add_line(LineSpec(product=product, box_qty=boxes, btp_vat_per_box=cost, retail=retail, wholesale=wholesale,
                          batch=batch, expiry=expiry), batch)
    checkout = inv.go_to_checkout()
    checkout.select_first_supplier()
    checkout.reset_discount()
    checkout.set_payment_method("Cash")
    # a new pharmacy has Tk 0 in Cash ("Payment method 'CASH' has insufficient balance"): buy on credit, owed to the supplier
    checkout.set_paid_amount(0)
    status, body = checkout.complete_capturing_response(settle_ms=30_000, choice=InventoryCheckoutPage.DUE_BUY)
    print(f"  bought {boxes} box {product} batch {batch} expiry {expiry}: {status}", flush=True)
    return status is not None and status < 300


def add_member(pg) -> None:
    cust = CustomerPage(pg).open()
    try:
        record = cust.record(MEMBER)
    except Exception:
        record = None
    if record:
        print("  customer exists", MEMBER, "loyaltyMember", record.get("loyaltyMember"), flush=True)
        return
    cust.create(MEMBER, MEMBER_PHONE, loyalty=True)
    print("  customer", MEMBER, "created; loyaltyMember", cust.record(MEMBER).get("loyaltyMember"), flush=True)


def ensure_pharmacy(pg, name: str) -> None:
    """Create the pharmacy (business type Pharmacy) when the picker has no card with exactly this name; print its id."""
    picker = PharmacySelectionPage(pg).open()
    pg.wait_for_timeout(4_000)
    if pg.get_by_role("button").filter(has_text=re.compile(rf"(^|\s){re.escape(name)}(\s|$)")).count():
        return
    picker.add_new_card.click()
    pg.get_by_placeholder("e.g. Noor Pharma & Departmental Store").fill(name)
    pg.get_by_placeholder("Street, area, city, district etc").fill("Dhaka, Bangladesh (QA test pharmacy)")
    with pg.expect_response(lambda r: r.request.method == "POST" and "pharmacies/create" in r.url, timeout=120_000) as info:
        pg.get_by_role("button", name="Confirm New Pharmacy").click()
    assert info.value.status < 300, info.value.text()[:300]
    print(f"  created pharmacy {name!r}: id {info.value.json().get('id')} (set PHARMACY_ID)", flush=True)
    pg.wait_for_timeout(5_000)


def main(name: str) -> None:
    with sync_playwright() as p:
        b = p.chromium.launch(headless=os.getenv("HEADLESS", "true").lower() != "false")
        state = auth.ensure_state(b, settings.auth_state_path)
        ctx = b.new_context(base_url=settings.base_url, storage_state=str(state), viewport={"width": 1700, "height": 1000})
        ctx.set_default_navigation_timeout(300_000)
        ctx.set_default_timeout(60_000)
        pg = ctx.new_page()
        pg.goto(settings.base_url + "pharmacies", wait_until="domcontentloaded")
        if auth.ensure_logged_in(pg):
            pg.goto(settings.base_url + "pharmacies", wait_until="domcontentloaded")
        ensure_pharmacy(pg, name)
        PharmacySelectionPage(pg).open().select(name)
        pg.wait_for_timeout(5_000)
        print(name, flush=True)
        add_suppliers(pg)
        import_catalogue(pg)
        create_test_product(pg)
        for spec in PURCHASES:
            if stock_of(pg, spec[0]) >= spec[1] * 0.5:
                print("  stock already there:", spec[0], flush=True)
                continue
            buy(pg, *spec)
        if stock_of(pg, EXPIRED[0]) <= 0:
            try:
                buy(pg, *EXPIRED)
            except Exception as exc:                            # the date picker may refuse a past expiry
                print(f"  expired batch of {EXPIRED[0]} not bought: {exc}", flush=True)
        add_member(pg)
        b.close()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else settings.pharmacy_name)
