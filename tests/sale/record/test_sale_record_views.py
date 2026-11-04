"""Sale Record: layout, paging, search, status filter, View Details, Print Receipt and cancel-after-return (SR-01, 03, 04, 05, 06, 11, 14).

Paging / search / filter tests only read the existing sales (the last 60 days, opened through the URL). The View Details, Print
Receipt and cancel-after-return tests first complete a real 1-2 piece walk-in sale of TEST PRODUCT.
Verified by hand 2026-10-27..11-01 (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.helpers import sell

pytestmark = [pytest.mark.sale, pytest.mark.regression]

COLUMNS = ["Sale Id/Date", "Customer Info", "Qty", "Bill Amount", "Paid Amount", "Status", "Sold By", "Profit", "Action"]


@allure.epic("Sale")
@allure.feature("Sale Record")
class TestSaleRecordViews:

    @allure.story("TC-SALE-SR-01: the grid has the nine documented columns and the four tiles")
    def test_columns_and_tiles(self, sale_record, default_config):
        sale_record.open_range()               # the default view lists only today's sales (BUG-SALE-047)
        assert sale_record.headers()[:9] == COLUMNS, sale_record.headers()
        text = sale_record.page.locator("main").inner_text()
        for label in ("Total Sales", "Total Collected", "Total Profit", "Total Due"):
            assert label in text, f"tile {label!r} missing"

    @allure.story("TC-SALE-SR-05: page sizes 10 / 20 / 50, the last page and the page contents are consistent")
    def test_paging(self, sale_record, default_config):
        def ids(size, page_no):
            sale_record.open_range(size=size, page_no=page_no)
            return [r.sale_id for r in sale_record.all_rows()], sale_record.footer_total()

        p1, total = ids(10, 1)
        if total < 21:
            pytest.skip(f"only {total} sales in the last 60 days; paging needs at least 21")
        p2, _ = ids(10, 2)
        assert len(p1) == 10 and len(p2) == 10 and not set(p1) & set(p2), "pages 1 and 2 overlap or are not full"
        p20, _ = ids(20, 1)
        assert p20 == p1 + p2, "20 per page must equal pages 1 and 2 at 10 per page"
        p50, _ = ids(50, 1)
        assert len(p50) == min(50, total)
        last_page = (total + 9) // 10
        last, _ = ids(10, last_page)
        assert len(last) == total - (last_page - 1) * 10, f"last page has {len(last)} rows of {total}"

    @allure.story("TC-SALE-SR-03: searching a customer name lists only that customer's sales; an unknown text lists none")
    def test_search_by_customer(self, sale_record, default_config):
        sale_record.open_range()
        sale_record.search("Manik Hossain")
        rows = sale_record.all_rows()
        assert rows, "no sale found for the customer Manik Hossain"
        assert all("Manik" in r.customer for r in rows), [r.customer for r in rows]
        sale_record.search("zzzqq9nomatch")
        assert sale_record.row_count() == 0, "an unknown search text should list nothing"

    @allure.story("TC-SALE-SR-04: the Due status filter lists only Due sales")
    @allure.issue("BUG-SALE-048")
    def test_status_filter_due(self, sale_record, default_config):
        sale_record.open_range()
        sale_record.choose_status("Due")
        rows = sale_record.all_rows()
        assert rows, "no Due sale listed (there are Due sales: the Due tile is not zero)"
        assert all(r.status == "Due" for r in rows), [r.status for r in rows]

    @allure.story("TC-SALE-SR-06: View Details shows the sale id, pricing breakdown and the sold line")
    def test_view_details_content(self, sale, checkout, sale_record, default_config):
        sell(sale, checkout, qty=2, price=60)
        sale_record.open()
        top = sale_record.top_row()
        sale_record.open_details(0)
        text = " ".join(sale_record.details_text().split())
        assert top.sale_id in text, text[:300]
        for label in ("Pricing Breakdown", "Total Items 1", "Final Price Tk 120", "Payment Status Paid", "Sold By"):
            assert label in text, f"{label!r} missing from the details: {text[:500]}"
        items = sale_record.details_items()
        assert len(items) == 1 and "Tk 120" in " ".join(items[0]), items

    @allure.story("TC-SALE-SR-14: Print Receipt generates the receipt PDF")
    def test_print_receipt_generates_pdf(self, sale_record, default_config):
        sale_record.open().open_details(0)
        pdfs = []
        sale_record.page.on("response", lambda r: pdfs.append(r.url) if "pdf" in (r.headers.get("content-type") or "") else None)
        sale_record.page.locator("[role=dialog]:visible").last.get_by_text("Print Receipt").first.click()
        sale_record.page.wait_for_timeout(8_000)
        assert pdfs, "no PDF was produced by Print Receipt"

    @allure.story("TC-SALE-SR-11: a sale that has a return can no longer be cancelled (cancel the return first)")
    @allure.issue("BUG-SALE-039")
    def test_cancel_refused_after_return(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2, price=60)
        sale_return.open_from_record(sale_record.open(), 0)
        sale_return.set_return_qty(0, 1).go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"set-up return failed: {status} {body[:200]}"
        sale_record.open()
        assert not sale_record.action_enabled(0, "Cancel Sale"), "Cancel Sale is still offered for a sale with a return"
