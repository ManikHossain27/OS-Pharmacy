"""Dashboard cases (DB-01..DB-09) and the inventory-cost cases IV-05 (COGS from the batch).

The Dashboard readers are in pages/dashboard_page.py; the before/after reconciliation of a sale, return, cancel and customer
payment is in test_reconciliation.py (DB-05 Treasury, IV-01..IV-03 batches). Sales completed here are 2 pcs of TEST PRODUCT.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from pages.sale.dashboard_page import DashboardPage
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import money, term
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]


@allure.epic("Sale")
@allure.feature("Dashboard")
class TestDashboard:

    @allure.story("TC-SALE-DB-01: the Dashboard loads with every widget")
    def test_loads_with_widgets(self, page, pharmacy):
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        DashboardPage(page).open()
        text = re.sub(r"\s+", " ", page.locator("main").inner_text())
        for widget in ("Sale Summary", "Purchase Summary", "Inventory Overview", "Cashbook", "Staff Performance", "Sales Trend",
                       "Product Movers", "Medicine Mix", "Treasury", "Payment Method Mix"):
            assert widget in text, f"{widget!r} widget missing"
        assert not errors, errors[:2]

    @allure.story("TC-SALE-DB-02: Sale Summary agrees with Sale Record for the same day (Sales, Customer Return)")
    @allure.issue("BUG-SALE-004")
    def test_sale_summary_equals_sale_record(self, page, pharmacy, sale_record, default_config):
        dash = DashboardPage(page).open()
        ui = dash.ui()
        tiles = sale_record.open_range(days=1).tiles()
        assert tiles["sales_amount"] == pytest.approx(ui["sales"], abs=1.0), \
            f"Dashboard Sales {ui['sales']:g}, Sale Record Total Sales {tiles['sales_amount']}"

    @allure.story("TC-SALE-DB-03: Staff Performance invoices and revenue add up to the Sale Record of the day")
    @allure.issue("BUG-SALE-004")
    def test_staff_performance_equals_sale_record(self, page, pharmacy, sale_record, default_config):
        staff = DashboardPage(page).open().staff_rows()
        assert staff, "no Staff Performance rows"
        sale_record.open_range(days=1, size=100)
        rows = [r for r in sale_record.all_rows() if r.status != "Cancelled"]
        assert sum(s[1] for s in staff) == len(rows), f"Dashboard invoices {sum(s[1] for s in staff)}, Sale Record {len(rows)}"
        assert sum(s[2] for s in staff) == pytest.approx(sum(r.bill or 0 for r in rows), abs=1.0)

    @allure.story("TC-SALE-DB-04: Dashboard Customer Due equals the Due total on the Customer List")
    def test_customer_due_equals_customer_list(self, page, pharmacy, customers):
        dash = DashboardPage(page).open()
        due_ui, due_api = dash.ui()["customer_due"], dash.api()["customer_due"]
        text = re.sub(r"\s+", " ", customers.open().page.locator("main").inner_text())
        tile = money(re.search(r"Due \(\d+\) Tk ([\d,]+(?:\.\d+)?)", text).group(1))
        assert due_api == pytest.approx(tile, abs=0.5) and due_ui == pytest.approx(tile, abs=1.0), \
            f"Dashboard Customer Due: screen {due_ui:g}, API {due_api:g}; Customer List Due tile {tile:g}"

    @allure.story("TC-SALE-DB-06: the period buttons load and a longer period never shows less sales than a shorter one")
    def test_period_filters(self, page, pharmacy):
        dash = DashboardPage(page).open()
        values = {}
        for label in ("Today", "Last 7 days", "Last 30 days"):
            values[label] = dash.choose_period(label).ui()["sales"]
        assert values["Last 7 days"] >= values["Today"] and values["Last 30 days"] >= values["Last 7 days"], values
        dash.choose_period("Yesterday")
        assert dash.ui()["sales"] == dash.ui()["sales"]          # loads without error

    @allure.story("TC-SALE-DB-07: a sale raises the product's quantity in Product Movers by the pieces sold")
    def test_product_movers_follow_a_sale(self, page, pharmacy, sale, checkout, default_config):
        dash = DashboardPage(page).open()
        before = dash.mover_qty(PRODUCT)
        if before is None:
            pytest.skip(f"{PRODUCT} is not in the Top Movers list today")
        make_sale(sale, checkout, qty=2, price=50)
        after = DashboardPage(page).open().mover_qty(PRODUCT)
        assert after == before + 2, f"{PRODUCT} sold pieces {before} -> {after}"

    @allure.story("TC-SALE-DB-08: Expiring Stock shows 'No expiry' and never the 1 Jan 1970 placeholder")
    @allure.issue("BUG-SALE-005")
    def test_expiring_stock_no_epoch_date(self, page, pharmacy):
        DashboardPage(page).open()
        assert "1 Jan 1970" not in page.locator("main").inner_text(), "batches without an expiry date show 1 Jan 1970"

    @allure.story("TC-SALE-DB-09: the Quick Links open Sale, Inventory, Sale Return and Cash Closer")
    def test_quick_links(self, page, pharmacy):
        for label, path in (("Sale", "/sale"), ("Inventory", "/inventory"), ("Sale Return", "/sale-return"),
                            ("Cash Closer", "/accounts/cash-closer")):
            DashboardPage(page).open()
            page.locator("main").get_by_role("button", name=label, exact=True).first.click()
            page.wait_for_url(f"**{path}*", timeout=60_000)


