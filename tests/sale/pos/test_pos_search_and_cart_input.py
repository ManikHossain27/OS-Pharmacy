"""POS search, cart input rules and sale mode (PC-02..PC-26, SC-01, SC-06, SC-28, CU-01).

Covers the product-cart cases the first POS suite (test_pos_cart.py) did not: search by brand / generic / variants, auto-fill,
required fields, quantity / price / discount boundaries, unit conversion, edit line, same product twice, two tabs, keyboard,
responsive widths, the Retail / Wholesale mode and the Sale Config effects on the Sale Record. Nothing here completes a sale
except the box-conversion test (1 box of TEST PRODUCT).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from playwright.sync_api import expect

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _pick(sale, name: str = PRODUCT, search: str | None = None) -> None:
    sale.select_product(search or term(name), named=name)


def _fill_and_add(sale, qty=None, price=None, discount=None, discount_unit: str | None = None) -> None:
    """Fill the add-to-cart form of an already selected product and press Add to Cart (no waiting for success)."""
    page = sale.page
    if qty is not None:
        sale.qty_input.fill(str(qty))
    if price is not None:
        page.locator("#retailPrice, #retailPricePerBox").first.fill(str(price))
    if discount_unit:
        select = page.locator("#discountType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
        if discount_unit not in select.inner_text():
            select.click()
            page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option") \
                .filter(has_text=discount_unit).first.click()
    if discount is not None:
        page.locator("#discountValue").fill(str(discount))
    sale.add_btn.click()
    page.wait_for_timeout(1_800)


def _rejected(sale) -> bool:
    """True when the last Add to Cart put nothing into the cart, or told the user why."""
    return sale.cart_count() == 0 or bool(sale.form_errors() or sale.toast_messages())


@allure.epic("Sale")
@allure.feature("POS")
class TestPosSearch:

    @allure.story("TC-SALE-PC-02: searching a brand lists matching products")
    def test_search_brand(self, sale):
        options = sale.product_options("test prod")
        assert options and any(PRODUCT in o.upper() for o in options), options[:5]

    @allure.story("TC-SALE-PC-03: searching a generic lists products of that generic")
    def test_search_generic(self, sale):
        options = sale.product_options("paracetamol")
        if not options:
            pytest.skip("this pharmacy has no in-stock paracetamol product to search by generic")
        assert any("PARACETAMOL" in o.upper() for o in options), options[:5]

    @allure.story("TC-SALE-PC-04: search ignores case and padding, and odd characters do not break the POS")
    def test_search_variants(self, sale):
        upper, lower = sale.product_options(PRODUCT), sale.product_options(PRODUCT.lower())
        assert upper and upper == lower, "upper and lower case must give the same list"
        assert sale.product_options("  " + PRODUCT.lower() + "  "), "leading / trailing spaces broke the search"
        for odd in ("%", "'", "<b>", "x" * 200, "1"):
            sale.product_options(odd)
            assert sale.product_input.is_visible(), f"the POS broke after searching {odd[:10]!r}"
        assert sale.product_options("zzzqq9nomatch") == []

    @allure.story("TC-SALE-PC-05: selecting a product fills the sale price and shows the pack size and last purchase price")
    def test_select_product_autofills(self, sale):
        _pick(sale)
        text = re.sub(r"\s+", " ", sale.page.locator("main").inner_text())
        assert sale.page.locator("#retailPrice").input_value() not in ("", "0"), "sale price was not filled in"
        assert re.search(r"Qty/Box 10\b", text), text[:400]
        assert re.search(r"Last Purchase/pc Tk [\d.]+", text), text[:400]
        assert re.search(r"Sale Price/pc Tk [\d.]+", text), text[:400]

    @allure.story("TC-SALE-PC-07: adding with no product, no quantity or no price puts nothing in the cart and says why")
    def test_required_fields(self, sale):
        sale.add_btn.click()
        sale.page.wait_for_timeout(1_200)
        assert sale.cart_count() == 0 and (sale.form_errors() or sale.toast_messages()), "an empty form added a line or gave no message"
        _pick(sale)
        sale.add_btn.click()
        sale.page.wait_for_timeout(1_200)
        assert sale.cart_count() == 0, "a line without a quantity was added"
        _fill_and_add(sale, qty=1, price="")
        assert sale.cart_count() == 0, "a line without a price was added"


@allure.epic("Sale")
@allure.feature("POS")
class TestPosCartInput:

    @allure.story("TC-SALE-PC-08: invalid quantities (0, -1, 0.5, 2.5, text, more than the stock) are not silently accepted or reshaped")
    @allure.issue("BUG-SALE-016")
    def test_quantity_boundaries(self, sale):
        problems = []
        for qty in ("0", "-1", "0.5", "2.5", "abc", "99999999"):
            sale.open()
            _pick(sale)
            _fill_and_add(sale, qty=qty, price=50)
            if sale.cart_count() and not (sale.form_errors() or sale.toast_messages()):
                problems.append(f"{qty!r}: a line was added (cart total Tk {sale.cart_total():g}) with no message")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-PC-09 and TC-SALE-IV-04: switching to Box prices a box at pieces-per-box x piece price and selling 1 box takes 10 pieces")
    def test_box_unit_conversion(self, sale, checkout, default_config):
        default_config.apply({"stockQty": True})
        before = sale.open().stock_in_dropdown(term(PRODUCT))[0]
        _pick(sale)
        sale.set_unit("box")
        box_price = float(sale.page.locator("main input[id*='rice' i]:visible").first.input_value())
        assert box_price == pytest.approx(60.0), f"box price {box_price} (6 per piece x 10 pieces per box)"
        _fill_and_add(sale, qty=1)
        assert sale.cart_total() == pytest.approx(60.0)
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        assert sale.open().stock_in_dropdown(term(PRODUCT))[0] == before - 10, "1 box must take 10 pieces out of stock"

    @allure.story("TC-SALE-PC-10: a price of 0 or below is rejected and more than two decimals are not kept")
    def test_price_boundaries(self, sale):
        for price in ("0", "-1"):
            sale.open()
            _pick(sale)
            _fill_and_add(sale, qty=1, price=price)
            assert sale.cart_count() == 0 or sale.cart_total() > 0, f"price {price!r} gave a cart total of Tk {sale.cart_total():g}"
        sale.open()
        _pick(sale)
        _fill_and_add(sale, qty=1, price="7.123")
        if sale.cart_count():
            row = re.sub(r"\s+", " ", sale.page.locator("main tbody tr.ant-table-row").first.inner_text())
            assert not re.search(r"\d+\.\d{3,}", row), f"more than 2 decimals kept: {row}"

    @allure.story("TC-SALE-PC-12: a flat Tk line discount comes off the line (Tk 1 on Tk 6 = Tk 5)")
    def test_line_discount_flat(self, sale):
        _pick(sale)
        _fill_and_add(sale, qty=1, price=6, discount=1, discount_unit="Tk")
        assert sale.cart_count() == 1 and sale.cart_total() == pytest.approx(5.0)

    @allure.story("TC-SALE-PC-13: line discounts of -1 %, over 100 %, 100 % and more than the line are not accepted")
    @allure.issue("BUG-SALE-016")
    def test_discount_boundaries(self, sale):
        problems = []
        for value, unit in (("-1", "%"), ("100.01", "%"), ("100", "%"), ("7", "Tk"), ("-1", "Tk")):
            sale.open()
            _pick(sale)
            _fill_and_add(sale, qty=1, price=6, discount=value, discount_unit=unit)
            if sale.cart_count() and not (sale.form_errors() or sale.toast_messages()):
                problems.append(f"{value} {unit}: accepted, cart total Tk {sale.cart_total():g}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-PC-14: adding the same product again replaces its cart line (one line per product - answer 13, as designed)")
    def test_same_product_twice(self, sale):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        assert sale.cart_count() == 1, f"the same product is in the cart {sale.cart_count()} times; adding it again replaces its line"
        assert sale.cart_total() == pytest.approx(100.0), \
            f"1 pc then 2 pcs of the same product: the second add replaces the line (2 x Tk 50), cart total Tk {sale.cart_total():g}"

    @allure.story("TC-SALE-PC-15: editing a cart line updates the row and the total")
    def test_edit_cart_line(self, sale):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.page.locator("main tbody tr.ant-table-row").first.locator("td").last.locator("div:has(> svg), svg").first.click()
        sale.qty_input.wait_for(state="visible", timeout=15_000)      # the line is loaded back into the add-to-cart form
        expect(sale.qty_input).to_have_value("1", timeout=15_000)      # wait for the loaded "1": typing earlier gave "13"
        sale.qty_input.fill("3")
        expect(sale.qty_input).to_have_value("3", timeout=5_000)
        sale.page.get_by_role("button", name="Save Changes").click()
        sale.page.wait_for_timeout(2_500)
        assert sale.cart_total() == pytest.approx(150.0), f"cart total Tk {sale.cart_total():g} after editing the quantity to 3"

    @allure.story("TC-SALE-PC-19: the cart is held on the server, so a second tab shows it and cannot sell it twice")
    def test_two_tabs(self, sale, checkout, page):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        tab2 = page.context.new_page()
        try:
            tab2.goto("/sale")
            tab2.get_by_text("Cart Items: 1").first.wait_for(timeout=90_000)
            sale.go_to_checkout()
            status, body = checkout.complete_once()
            assert status is not None and status < 300, f"{status} {body[:200]}"
            tab2.reload()
            tab2.get_by_text("Cart Items: 0").first.wait_for(timeout=90_000)
        finally:
            tab2.close()

    @allure.story("TC-SALE-PC-23: Enter in the quantity box adds the line without the mouse")
    def test_keyboard_add(self, sale):
        _pick(sale)
        sale.qty_input.fill("2")
        sale.page.locator("#retailPrice").fill("50")
        sale.page.locator("#retailPrice").press("Enter")
        sale.page.wait_for_timeout(2_000)
        assert sale.cart_count() == 1, "Enter in the price box did not add the line"

    @allure.story("TC-SALE-PC-24: the POS has no horizontal overflow at 1366, 1024, 768 and 390 px")
    @allure.issue("BUG-SALE-032")
    def test_responsive_widths(self, sale, page):
        original = page.viewport_size
        problems = []
        try:
            for width, height in ((1366, 768), (1024, 768), (768, 1024), (390, 844)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(1_200)
                overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                narrow = page.evaluate("""() => {
                    const el = document.querySelector('main'); if (!el) return 0;
                    return [...el.querySelectorAll('span,div,p')].filter(e => e.children.length === 0 && e.innerText && e.innerText.length > 6
                        && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().width < 28).length; }""")
                if overflow > 1 or narrow > 3:
                    problems.append(f"{width}px: overflow {overflow}px, {narrow} squeezed text boxes")
        finally:
            if original:
                page.set_viewport_size(original)
        assert not problems, "; ".join(problems)


@allure.epic("Sale")
@allure.feature("POS sale mode")
class TestSaleMode:

    @allure.story("TC-SALE-PC-20 / TC-SALE-PC-27: switching the Sale page to Wholesale applies only to this user - the "
                  "pharmacy-wide Business Type in Sale Config does not change (answer 12)")
    @allure.issue("BUG-SALE-014")
    def test_pos_toggle_is_not_pharmacy_wide(self, sale, sale_config):
        sale.open()
        sale.page.locator("main label", has_text="Wholesale").first.click()
        sale.page.wait_for_timeout(4_000)
        assert sale_config.open().state()["retail"] is True, "clicking Wholesale on the POS saved Business Type = Wholesale for the pharmacy"

    @allure.story("TC-SALE-PC-25: in Wholesale mode the default unit is Box and the wholesale price is filled in (50 per box, not 60)")
    def test_wholesale_price_schedule(self, sale, default_config):
        default_config.apply({"retail": False})
        sale.open()
        _pick(sale)
        unit = sale.page.locator("#qtyUnitType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]").inner_text()
        assert "box" in unit.lower(), f"default unit {unit!r}"
        price = float(sale.page.locator("main input[id*='rice' i]:visible").first.input_value())
        assert price == pytest.approx(50.0), f"wholesale box price {price}"

    @allure.story("TC-SALE-PC-26: price per box = price per piece x pieces per box (typed 50 per piece shows Sale/bx 500)")
    def test_price_per_box_follows_piece_price(self, sale):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        row = re.sub(r"\s+", " ", sale.page.locator("main tbody tr.ant-table-row").first.inner_text())
        assert "Sale/bx Tk 500.00" in row, row


