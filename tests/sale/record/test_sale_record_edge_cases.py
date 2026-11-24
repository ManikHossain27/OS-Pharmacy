"""Sale Record edge cases (TC-SALE-SR-19..22): date ranges at the edges, search text variants, and the tiles after a cancel.

The grid takes ``from`` / ``to`` (ms) and ``size`` / ``page`` from the URL. Sales are real 1 pc walk-in sales of TEST PRODUCT at Tk 50.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import time

import allure
import pytest

from pages.sale.dashboard_page import DashboardPage
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]

DAY = 86_400_000


def _goto(sale_record, start_ms: int, end_ms: int) -> str:
    sale_record.page.goto(f"{sale_record.ROUTE}?size=10&page=1&from={start_ms}&to={end_ms}")
    sale_record.page.get_by_placeholder("Search by sale id or customer").wait_for(state="visible", timeout=120_000)
    sale_record.page.wait_for_timeout(8_000)
    return sale_record.page.locator("main").inner_text()


@allure.epic("Sale")
@allure.feature("Sale Record")
class TestSaleRecordEdgeCases:

    @allure.story("TC-SALE-SR-19: a date range wholly in the future lists no sale and the tiles show 0")
    def test_future_range_is_empty(self, sale_record):
        now = int(time.time() * 1000)
        text = _goto(sale_record, now + 10 * DAY, now + 20 * DAY)
        tiles = sale_record.tiles()
        assert sale_record.row_count() == 0, f"{sale_record.row_count()} rows for a future range: {[r.sale_id for r in sale_record.all_rows()]}"
        assert tiles["sales"] in (0, -1) and (tiles["sales_amount"] or 0) == 0, f"tiles for a future range: {tiles}"
        assert "went wrong" not in text.lower(), text[:300]

    @allure.story("TC-SALE-SR-20: a start date after the end date does not crash; the grid is empty or the range is swapped, and the tiles agree")
    def test_start_after_end(self, sale_record):
        now = int(time.time() * 1000)
        text = _goto(sale_record, now, now - 30 * DAY)
        assert "went wrong" not in text.lower(), text[:300]
        rows, tiles, total = sale_record.row_count(), sale_record.tiles(), sale_record.footer_total()
        if rows == 0:
            assert (tiles["sales_amount"] or 0) == 0, f"no rows listed but the tiles show {tiles}"
        else:
            assert tiles["sales"] == total, f"{rows} rows, footer total {total}, Total Sales tile {tiles['sales']}"

    @allure.story("TC-SALE-SR-21: the search finds a sale by its id - full, with #, part of it, lower case, spaces around it")
    @allure.issue("BUG-SALE-018")
    def test_search_variants_find_the_sale(self, sale, checkout, sale_record, default_config):
        sell(sale, checkout, qty=1)
        sale_id = sale_record.open().top_row().sale_id.lstrip("#")    # e.g. SALE_20261117_05
        problems = []
        for text in (sale_id, f"#{sale_id}", sale_id.split("_", 1)[1], sale_id.lower(), f"  {sale_id}  "):
            sale_record.open().search(text)
            ids = [r.sale_id.lstrip("#") for r in sale_record.all_rows()]
            if sale_id not in ids:
                problems.append(f"{text!r} -> {len(ids)} rows")
        assert not problems, f"searching for {sale_id} did not find it: " + "; ".join(problems)

    @allure.story("TC-SALE-SR-23: searching 'Walk-in Customer' or 'walk' lists the walk-in sales")
    @allure.issue("BUG-SALE-018")
    def test_search_walk_in_customer(self, sale, checkout, sale_record, default_config):
        sell(sale, checkout, qty=1)                                   # a walk-in sale today
        problems = []
        for text in ("Walk-in Customer", "walk"):
            sale_record.open().search(text)
            rows = sale_record.all_rows()
            if not rows or not all(r.customer.lower().startswith("walk") for r in rows):
                problems.append(f"{text!r} -> {[r.customer for r in rows][:5]}")
        assert not problems, "the walk-in sales are not found: " + "; ".join(problems)

    @allure.story("TC-SALE-SR-22: a cancelled sale is taken out of the Total Sales and Total Collected tiles")
    def test_cancel_leaves_the_tiles(self, sale, checkout, sale_record, default_config):
        sell(sale, checkout, qty=1)                                   # Tk 50 walk-in, paid
        sale_record.open()
        with_sale = sale_record.tiles()
        sale_record.cancel_row(0)
        sale_record.page.wait_for_timeout(3_000)
        after = sale_record.open().tiles()
        assert after["sales_amount"] == pytest.approx(with_sale["sales_amount"] - 50), \
            f"Total Sales went {with_sale['sales_amount']} -> {after['sales_amount']} after cancelling a Tk 50 sale"
        assert after["collected"] == pytest.approx(with_sale["collected"] - 50), \
            f"Total Collected went {with_sale['collected']} -> {after['collected']} after cancelling a Tk 50 sale"

    @allure.story("TC-SALE-SR-28: cancelling a walk-in 'Profit & Sale' (paid Tk 120 on a Tk 100 bill) gives back everything paid, the "
                  "extra Tk 20 included: CASH falls by Tk 120, the sale and its profit leave the totals")
    def test_cancel_profit_and_sale_refunds_all_paid(self, page, sale, checkout, sale_record, default_config):
        bill, paid = 100, 120
        cash = lambda: DashboardPage(page).open().api()["cash"]                     # noqa: E731  - Dashboard treasury, CASH group
        before = cash()
        sale.open()
        sale.add_line(term(PRODUCT), 2, price=bill / 2, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(paid)
        checkout.complete_btn.click()
        checkout.page.wait_for_timeout(2_000)
        status, body = checkout.settle("Profit & Sale")
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        after_sale = cash()
        top = sale_record.open().top_row()
        assert top.customer.lower().startswith("walk"), f"expected the walk-in sale at the top: {top.raw}"
        sale_record.cancel_row(0)
        sale_record.page.wait_for_timeout(3_000)
        after_cancel = cash()
        problems = []
        if abs((after_sale - before) - paid) > 0.01:
            problems.append(f"the sale added Tk {after_sale - before:g} to CASH, expected Tk {paid}")
        if abs((after_sale - after_cancel) - paid) > 0.01:
            problems.append(f"the cancel took Tk {after_sale - after_cancel:g} out of CASH, expected the full Tk {paid} paid "
                            f"(Tk {bill} bill + Tk {paid - bill} extra)")
        assert not problems, f"walk-in Profit & Sale {top.sale_id} (bill Tk {bill}, paid Tk {paid}): " + "; ".join(problems)
