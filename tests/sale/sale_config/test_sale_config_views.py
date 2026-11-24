"""Sale Config values and effects seen from the Sale screens (SC-01, SC-06, SC-28): the config page matches the API, a saved switch applies without re-login, Profit Margin OFF hides profit in Sale Record.
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@allure.epic("Sale")
@allure.feature("Sale Config effects")
class TestConfigViews:

    @allure.story("TC-SALE-SC-01: Sale Config shows the seven switches and Business Type exactly as the API stores them")
    def test_sale_config_matches_api(self, page, pharmacy):
        seen = {}
        page.on("response", lambda r: seen.update(cfg=r.json()) if r.request.method == "GET" and "/sales-configs/" in r.url else None)
        from pages.settings.sale_config_page import SaleConfigPage, TOGGLES
        cfg = SaleConfigPage(page).open()
        page.wait_for_timeout(3_000)
        api = seen.get("cfg")
        assert api, "no GET sales-configs response was seen"
        shown = cfg.state()
        for name in TOGGLES:
            assert shown[name] == bool(api[name]), f"{name}: screen {shown[name]}, API {api[name]}"
        assert shown["retail"] == (api["businessType"] == "RETAIL"), f"Business Type: screen retail={shown['retail']}, API {api['businessType']}"
        assert page.get_by_role("button", name="Save Changes").is_visible()

    @allure.story("TC-SALE-SC-06: a switch saved in Settings is in effect on the POS in the same session")
    def test_setting_applies_without_relogin(self, sale, default_config):
        default_config.apply({"stockQty": True})
        options = sale.open().product_options(term(PRODUCT))
        assert options and "pcs" in options[0], options[:1]

    @allure.story("TC-SALE-SC-28: with Profit Margin OFF the Cashier panel shows no profit for a queued sale")
    @allure.issue("BUG-SALE-043")
    def test_profit_hidden_in_cashier_panel(self, sale, checkout, cashier, default_config):
        default_config.apply({"separateCashier": True})              # Profit Margin stays OFF
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(50)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"the sale was not sent to the Cashier: {status} {body[:200]}"
        cashier.open()
        try:
            text = " ".join(cashier.page.locator("main").inner_text().split())
            assert "profit" not in text.lower(), (
                "profit is shown in the Cashier panel although Profit Margin is OFF: "
                + "; ".join(text[max(0, m.start() - 30):m.end() + 20] for m in re.finditer("profit", text, re.I)))
        finally:
            cashier.complete()                                          # approve it so the queue stays empty for the other tests

    @allure.story("TC-SALE-SC-28: with Profit Margin OFF the Sale Record shows no profit column or tile")
    @allure.issue("BUG-SALE-043")
    def test_profit_hidden_in_sale_record(self, sale_record, default_config):
        sale_record.open_range()
        text = sale_record.page.locator("main").inner_text()
        assert "Profit" not in " ".join(sale_record.headers()) and "Total Profit" not in text, "profit is shown although Profit Margin is OFF"
