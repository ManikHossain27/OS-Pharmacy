"""The sale calculation on the website against the model of the workbook (``Knowledge/Sale Management/Sale calculation rules.md``).

Each scenario of ``scenarios.py`` sells several QA products with complex prices (FEFO batches, special and general discounts, Retail and
Wholesale, walk-in and registered customers with an Advance, a Due or no balance, exact / less / more payment) and compares, with the
oracle ``utils/sale/sale_calc.py``: the checkout summary, the sale response, Sale Details, the customer balance on the Customer List and
the API, the Dashboard (Sales, Due Sale, Profit, Stock Value, Units in Stock, Total Treasury), the Cash Closer, and the stock of every
product (My Products, Product Details, POS dropdown, products API) and of every batch. Run ``test_sale_calc_00_setup.py`` first.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.calc.sale_site import run
from tests.sale.calc.scenarios import SCENARIOS

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.integration]


@allure.epic("Sale")
@allure.feature("Sale calculation on the website")
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s.id for s in SCENARIOS])
def test_sale_matches_the_calculation_model(scenario, page, sale, checkout, sale_record, sale_return, customers, sale_config,
                                            default_config, catalogue, run_tag):
    allure.dynamic.story(f"TC-SALE-CALC-{scenario.id.split('-')[0][1:]}: {scenario.id} - {scenario.note}")
    if scenario.card and scenario.card[1] is not None:
        allure.dynamic.issue("BUG-SALE-069")
    if scenario.card:
        allure.dynamic.issue("BUG-SALE-070")
    run(scenario, page=page, sale=sale, checkout=checkout, sale_record=sale_record, customers=customers, sale_config=sale_config,
        default_config=default_config, catalogue=catalogue, run_tag=run_tag, sale_return=sale_return)
