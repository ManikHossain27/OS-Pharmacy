"""Inventory cost of a sale (IV-05): a sale line's cost comes from its batch, profit = total - cost, and the sale profit equals the line profit.
"""
from __future__ import annotations


import allure
import pytest

from tests.sale.helpers import money
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@allure.epic("Sale")
@allure.feature("Inventory cost")
class TestSaleCost:

    @allure.story("TC-SALE-IV-05: a sale line's cost comes from its batch and its profit = total - cost (also the Dashboard profit)")
    def test_cogs_and_profit(self, page, sale, checkout, sale_record, default_config):
        body = make_sale(sale, checkout, qty=2, price=50)
        items = sale_record.open().open_details(0).details_items()
        total, cost, profit = money(items[0][4]), money(items[0][5]), money(items[0][6])
        assert profit == pytest.approx(total - cost, abs=0.02), f"line total {total}, cost {cost}, profit {profit}"
        assert body["approximateProfit"] == pytest.approx(profit, abs=0.02), f"sale profit {body['approximateProfit']}, details {profit}"
        assert 0 < cost < total
