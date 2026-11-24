"""What each Sale Config switch changes on the POS and at checkout (SRS 2.1).

Every test starts from the defaults (all OFF, Retail: ``default_config``), turns the switch under test ON through
``default_config.apply`` and reads the POS dropdown, the cart or the checkout. The Settings tests restore the configuration.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md, SC-xx).
Sales completed here are real: a 1-2 piece walk-in sale.
"""
from __future__ import annotations

import json
import os
import re

import allure
import pytest

from tests.sale.conftest import BELOW_COST_PRICE, PRODUCT
from tests.sale.helpers import my_products_row, term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

# a product the pharmacy holds with no stock: NAPA 500 MG TABLET in Manik Pharma B-1 / B-2 (imported by tools/setup_sale_pharmacy.py,
# never bought; below zero after the Out of Stock Sale test). Manik Pharma used NAPA 500 MG SUPPOSITORY (QA_ZERO_STOCK_NAMED=SUPPOSITORY).
ZERO_STOCK_TERM = os.getenv("QA_ZERO_STOCK_TERM", "napa 500")
ZERO_STOCK_NAMED = os.getenv("QA_ZERO_STOCK_NAMED", "TABLET")


def _need_zero_stock_product(page) -> None:
    """'Not offered' only proves something when the product exists: skip when My Products does not list it."""
    if not my_products_row(page, ZERO_STOCK_TERM, ZERO_STOCK_NAMED):
        pytest.skip(f"no {ZERO_STOCK_TERM!r} {ZERO_STOCK_NAMED} in My Products - set QA_ZERO_STOCK_TERM / QA_ZERO_STOCK_NAMED")


def _option(sale, search: str, named: str) -> str:
    """The first dropdown option that contains ``named`` ('' when there is none)."""
    for text in sale.product_options(search):
        if named.lower() in text.lower():
            return text
    return ""


def _pieces(option: str) -> float:
    m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*\|\s*pcs", option)
    assert m, f"no stock figure in the option: {option!r}"
    return float(m.group(1).replace(",", ""))


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@allure.epic("Sale")
@allure.feature("Sale Config effects")
class TestSaleConfigEffects:

    # ------------------------------------------------------------------ business type
    @allure.story("TC-SALE-SC-08: Business Type Wholesale makes Box the POS default unit")
    def test_wholesale_defaults_to_box(self, sale, default_config):
        default_config.apply({"retail": False})
        sale.open()
        unit = sale.page.locator("#qtyUnitType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]").inner_text()
        assert "box" in unit.lower(), f"default unit under Wholesale: {unit!r}"

    # ------------------------------------------------------------------ out of stock sale
    @allure.story("TC-SALE-SC-10: Out of Stock Sale OFF keeps a product with no stock out of the search")
    @allure.issue("BUG-SALE-001")
    def test_oos_off_hides_zero_stock_product(self, sale, default_config):
        _need_zero_stock_product(sale.page)
        hit = _option(sale.open(), ZERO_STOCK_TERM, ZERO_STOCK_NAMED)
        assert not hit, f"a product without stock is offered while Out of Stock Sale is OFF: {hit!r}"

    @allure.story("TC-SALE-SC-11: Out of Stock Sale OFF does not let a product without stock into the cart")
    @allure.issue("BUG-SALE-001")
    def test_oos_off_blocks_adding(self, sale, default_config):
        _need_zero_stock_product(sale.page)
        if not _option(sale.open(), ZERO_STOCK_TERM, ZERO_STOCK_NAMED):
            return                                          # not offered at all: nothing can be added
        sale.add_line(ZERO_STOCK_TERM, 5, price=50, named=ZERO_STOCK_NAMED)
        assert sale.cart_count() == 0, "5 pcs of a product with no stock were added to the cart"

    @allure.story("TC-SALE-SC-12: Out of Stock Sale ON lets the sale complete and the stock goes below zero")
    def test_oos_on_allows_sale_and_goes_negative(self, sale, checkout, default_config):
        default_config.apply({"outOfStockSale": True, "stockQty": True})     # the dropdown shows stock only with Stock Qty ON
        before = _pieces(_option(sale.open(), ZERO_STOCK_TERM, ZERO_STOCK_NAMED))
        sale.add_line(ZERO_STOCK_TERM, 2, price=50, named=ZERO_STOCK_NAMED)
        sale.go_to_checkout()
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        after = _pieces(_option(sale.open(), ZERO_STOCK_TERM, ZERO_STOCK_NAMED))
        assert after == before - 2, f"stock {before} -> {after}"

    # ------------------------------------------------------------------ allow loss sale
    @allure.story("TC-SALE-SC-13: Allow Loss Sale OFF blocks a price below the batch cost")
    def test_loss_sale_off_blocks(self, sale, checkout, default_config):
        sale.add_line(term(PRODUCT), 1, price=BELOW_COST_PRICE, named=PRODUCT)
        if sale.checkout_blocked():                               # blocked in the cart: Go to Sale Checkout stays disabled
            return
        sale.go_to_checkout()
        status, raw = checkout.complete_once()
        assert status == 400 and "below cost" in raw.lower(), f"{status} {raw[:200]}"

    @allure.story("TC-SALE-SC-15: Allow Loss Sale ON completes the sale at a loss")
    def test_loss_sale_on_allows(self, sale, checkout, default_config):
        default_config.apply({"allowLossSale": True})
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=BELOW_COST_PRICE, named=PRODUCT)
        sale.go_to_checkout()
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        assert json.loads(raw)["approximateProfit"] < 0, "a below-cost sale should show a negative profit"

    # ------------------------------------------------------------------ display switches
    @allure.story("TC-SALE-SC-18: Stock Qty ON shows pieces and boxes in the dropdown and the cart")
    def test_stock_qty_on_shows_stock(self, sale, default_config):
        default_config.apply({"stockQty": True})
        option = _option(sale.open(), "test product", PRODUCT)
        assert re.search(r"pcs", option) and re.search(r"box", option), option
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        assert "Stock" in sale.page.locator("thead").first.inner_text()

    @allure.story("TC-SALE-SC-17: Stock Qty OFF hides stock in the dropdown and the cart")
    @allure.issue("BUG-SALE-002")
    def test_stock_qty_off_hides_stock(self, sale, default_config):
        option = _option(sale, "test product", PRODUCT)
        assert "pcs" not in option, f"stock is shown in the dropdown while Stock Qty is OFF: {option!r}"
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        assert "Stock" not in sale.page.locator("thead").first.inner_text(), "the cart has a Stock column while Stock Qty is OFF"

    @allure.story("TC-SALE-SC-20: Company Name ON shows the company in the dropdown")
    def test_company_on_shows_company(self, sale, default_config):
        default_config.apply({"companyName": True})
        assert "A.R TRADERS" in _option(sale.open(), "test product", PRODUCT)

    @allure.story("TC-SALE-SC-19: Company Name OFF hides the company in the dropdown")
    @allure.issue("BUG-SALE-003")
    def test_company_off_hides_company(self, sale, default_config):
        option = _option(sale, "test product", PRODUCT)
        assert "A.R TRADERS" not in option, f"the company is shown while Company Name is OFF: {option!r}"

    @allure.story("TC-SALE-SC-23: Rack Number ON adds a Rack No column to the cart, OFF hides it")
    def test_rack_column_follows_switch(self, sale, default_config):
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        assert "Rack No" not in sale.page.locator("thead").first.inner_text(), "Rack No shown while Rack Number is OFF"
        default_config.apply({"rackNo": True})
        sale.open()
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        assert "Rack No" in sale.page.locator("thead").first.inner_text()
        assert "A1" in _flat(sale.page.locator("main tbody tr.ant-table-row").first.inner_text())

    @allure.story("TC-SALE-SC-29: Rack Number ON also shows the rack in the search dropdown (SRS 2.1.6)")
    @allure.issue("BUG-SALE-046")
    def test_rack_on_shows_rack_in_dropdown(self, sale, default_config):
        default_config.apply({"rackNo": True})
        assert "A1" in _option(sale.open(), "test product", PRODUCT), "the rack is not in the dropdown option"

    @allure.story("TC-SALE-SC-21/22: Profit Margin ON shows the estimated profit at checkout, OFF hides it")
    def test_profit_margin_follows_switch(self, sale, checkout, default_config):
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.page.wait_for_timeout(2_500)               # the summary figures arrive after the buttons
        assert "profit" not in checkout.page.locator("main").inner_text().lower(), "profit shown while Profit Margin is OFF"
        default_config.apply({"profitMargin": True})
        sale.open()
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.page.wait_for_timeout(2_500)
        m = re.search(r"Approximate Profit(?:/Loss)?\s*Tk\s*(-?[\d,]+(?:\.\d+)?)", _flat(checkout.page.locator("main").inner_text()))
        assert m, "no Approximate Profit at checkout while Profit Margin is ON"
        assert 0 < float(m.group(1).replace(",", "")) < 50

    # ------------------------------------------------------------------ cashier / combination
    @allure.story("TC-SALE-SC-24: Separate Cashier OFF - Complete Sale finishes the sale at once")
    def test_cashier_off_completes_immediately(self, sale, checkout, default_config):
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        status, raw = checkout.complete_once()
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        assert (body["status"], body["paymentStatus"]) == ("ACTIVE", "PAID")

    @allure.story("TC-SALE-SC-26: the six display / stock switches ON together persist and the POS still works")
    def test_toggle_combination_persists_and_pos_opens(self, sale, default_config):
        wanted = {"outOfStockSale": True, "allowLossSale": True, "stockQty": True, "companyName": True,
                  "profitMargin": True, "rackNo": True}
        persisted = default_config.apply(wanted)
        assert all(persisted[k] for k in wanted), persisted
        sale.open()
        sale.add_line("test product", 1, price=50, named=PRODUCT)
        assert sale.cart_count() == 1
        sale.go_to_checkout()
