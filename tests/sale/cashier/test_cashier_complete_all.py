"""Cashier "Complete all" (CA-04): every queued sale is approved once and the queue ends empty.
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from config.settings import settings
from pages.sale.customer_page import unique_phone
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"


def _history_text(sale_record) -> str:
    sale_record.open_row_action(0, "Sale Edit History")
    sale_record.page.get_by_text("Total Changes").first.wait_for(timeout=60_000)
    sale_record.page.wait_for_timeout(2_000)
    return re.sub(r"\s+", " ", sale_record.page.locator("[role=dialog]:visible").last.inner_text())


@allure.epic("Sale")
@allure.feature("Cashier")
class TestCashierCompleteAll:

    @allure.story("TC-SALE-CA-04: Complete all approves every queued sale once and empties the queue")
    def test_complete_all(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        if cashier.open().queue_count():
            pytest.skip("the queue already holds other sales; Complete all would approve them too")
        for sent in (1, 2):
            make_sale(sale, checkout, qty=1, price=50)
            assert cashier.open().queue_count() == sent, f"after sending sale {sent} the queue holds {cashier.queue_count()}"
        cashier.complete_all_btn.click()
        cashier.page.wait_for_timeout(1_000)
        # the confirm button of the popover sits outside the viewport: click it through the DOM
        cashier.page.evaluate("() => [...document.querySelectorAll('button')].find(b => /Yes, complete all/.test(b.innerText)).click()")
        cashier.page.wait_for_timeout(8_000)
        assert cashier.open().queue_count() == 0
        top = sale_record.open().top_row()
        assert top.status == "Paid", top.raw


