"""Expired Products: search, filters, URL, paging (TC-EXP-030..049)."""
from __future__ import annotations

import allure
import pytest

from tests.expired_products.conftest import ALPHA, BETA, GAMMA

pytestmark = [pytest.mark.regression]


@allure.epic("Expired Products")
@allure.feature("Search and filters")
class TestFilters:

    @allure.story("TC-EXP-030: search by product name: full, part, any case, spaces around")
    @pytest.mark.parametrize("text", [BETA, "exp bet", "qa exp beta", f"  {BETA}  "])
    def test_search_name(self, xp, stock, text):
        rows = xp.open("size=100").search(text).data()
        assert rows and {r.product for r in rows} == {BETA} and set(stock.beta) <= {r.batch for r in rows}

    @allure.story("TC-EXP-031: search finds a product that has no generic name")
    @allure.issue("BUG-EXP-001")
    def test_search_without_generic(self, xp, stock):
        before = {r.product for r in xp.open("size=100").data()}
        assert ALPHA in before
        assert ALPHA in {r.product for r in xp.search(ALPHA).data()}, f"{ALPHA} is in the list but searching its exact name finds nothing"

    @allure.story("TC-EXP-032: search by generic, strength and type, as the box promises")
    @pytest.mark.parametrize("field", ["generic", "strength", "type"])
    def test_search_other_fields(self, ep, xp, stock, field):
        prods = [r["pharmacyProduct"] for r in ep.rows(expired=True)]
        g = next(p for p in prods if p["productName"] == BETA)["generic"]["name"]
        same_generic = {p["productName"] for p in prods if (p["generic"] or {}).get("name") == g}
        rows = xp.open("size=100").search({"generic": g, "strength": "10 MG", "type": "tablet"}[field]).data()
        assert (same_generic if field == "generic" else {BETA, GAMMA}) <= {r.product for r in rows}

    @allure.story("TC-EXP-048: search finds a batch number (owner, 2026-12-14)")
    @allure.issue("BUG-EXP-016")
    def test_search_batch(self, xp, stock):
        no = stock.beta[3]
        assert {r.batch for r in xp.open("size=100").search(no).data()} == {no}, f"searching batch {no} does not find it"

    @allure.story("TC-EXP-033: '%' in the search does not break the page")
    @allure.issue("BUG-SEARCH-001")
    def test_search_percent(self, page, xp, stock):
        xp.open()
        xp.search_box.fill("%")
        page.wait_for_timeout(4_000)
        assert xp.title.count(), f"the page is blank: {page._qa_console_errors[:1]}"

    @allure.story("TC-EXP-034: '_' is searched as a character, not as 'any character'")
    @allure.issue("BUG-EXP-005")
    def test_search_underscore(self, xp, stock):
        assert not xp.open().search("_").data(), "'_' lists products that have no underscore"

    @allure.story("TC-EXP-035: quotes, HTML, Bangla and very long text give an empty list without an error")
    @pytest.mark.parametrize("text", ["'", "<b>x</b>", "নাপা", "x" * 500], ids=["quote", "html", "bangla", "500"])
    def test_search_odd(self, page, xp, stock, text):
        xp.open().search(text)
        assert xp.empty.is_visible() and not xp.toast_messages() and not page._qa_console_errors

    @allure.story("TC-EXP-036: Company filter")
    def test_company(self, ep, xp, stock):
        name = next(r for r in ep.rows(expired=True) if r["batchNo"] == stock.gamma)["pharmacyProduct"]["company"]["name"]
        rows = xp.open("size=100").pick("Company", name).data()
        assert stock.gamma in {r.batch for r in rows} and {r.company for r in rows} == {name}

    @allure.story("TC-EXP-037: Supplier filter, one and two suppliers")
    def test_supplier(self, xp, stock):
        a, b = stock.suppliers[0]["supplierName"], stock.suppliers[1]["supplierName"]
        rows = xp.open("size=100").pick("Supplier", b).data()
        assert {r.supplier for r in rows} == {b} and set(stock.beta[:2]) <= {r.batch for r in rows} and stock.beta[5] not in {r.batch for r in rows}
        both = {r.batch for r in xp.pick("Supplier", a).data()}
        assert set(stock.beta) <= both

    @allure.story("TC-EXP-038: search, supplier and a bucket work together")
    def test_combined(self, ep, xp, stock, fresh):
        mine = fresh(5, supplier=1)
        other = fresh(5, supplier=0)
        rows = xp.open("size=100").choose("≤ 1 week").search(BETA).pick("Supplier", stock.suppliers[1]["supplierName"]).data()
        shown = {r.batch for r in rows}
        assert mine in shown and other not in shown and {r.product for r in rows} == {BETA}

    @allure.story("TC-EXP-039: Reset Filters clears every filter, the bucket and the page")
    def test_reset(self, xp, stock):
        xp.open(f"size=10&page=2&withinDays=365&searchKey=QA&supplierId={stock.suppliers[0]['id']}").reset()
        assert {k: v for k, v in xp.params().items() if k not in ("page", "size")} == {} and xp.params().get("page", "1") == "1"
        assert xp.search_box.input_value() == "" and xp.days_box.input_value() == "" and xp.selected_chips() == ["Expired"]
        assert xp.filter_text("Supplier") == "All suppliers" and xp.filter_text("Company") == "All companies"

    @allure.story("TC-EXP-040: filters survive a reload and the Company filter still shows the company's name")
    @allure.issue("BUG-EXP-008")
    def test_reload_keeps_filters(self, ep, page, xp, stock):
        lst = ep.api.get(f"companies/for-pharmacy/{ep_pid()}?page=0&size=100")["content"]
        far = lst[60]                                              # not among the first 20 the box loads
        xp.open(f"companyId={far['id']}&withinDays=14&searchKey=QA")
        page.reload()
        xp.wait_loaded()
        assert xp.days_box.input_value() == "14" and xp.search_box.input_value() == "QA"
        assert xp.filter_text("Company") == far["companyName"], f"the box shows {xp.filter_text('Company')!r}"

    @allure.story("TC-EXP-041: changing a filter goes back to page 1")
    def test_filter_resets_page(self, xp, stock):
        xp.open("size=10&page=2")
        assert xp.showing()[0] == 11
        assert xp.search(BETA).showing()[0] == 1

    @allure.story("TC-EXP-042: hand-edited URL values do not break the page")
    @pytest.mark.parametrize("q", ["withinDays=abc", "withinDays=-1", "page=-1", "page=abc", "size=0", "companyId=abc", "supplierId=abc"])
    def test_url_values(self, page, xp, stock, q):
        xp.open(q)
        assert xp.title.is_visible() and not page._qa_console_errors


def ep_pid():
    from tests.expired_products.ep import PID
    return PID


@allure.epic("Expired Products")
@allure.feature("Paging")
class TestPaging:

    @allure.story("TC-EXP-043: pages do not overlap or skip rows; the pager text is right")
    def test_pages(self, ep, page, xp, stock):
        total, seen, n = len(ep.rows(expired=True)), [], 1
        while len(seen) < total:
            xp.open(f"size=10&page={n}")
            a, b, t = xp.showing()
            rows = xp.data()
            assert (a, b, t) == (10 * (n - 1) + 1, min(10 * n, total), total) and len(rows) == b - a + 1
            seen += [(r.product, r.batch) for r in rows]
            n += 1
        assert len(set(seen)) == total

    @allure.story("TC-EXP-044: Next / Previous and the page size")
    def test_pager_controls(self, page, xp, stock):
        xp.open()
        assert xp.showing()[:2] == (1, 10)
        xp.main.get_by_text("Next", exact=True).click()
        assert xp.settle().showing()[0] == 11
        xp.main.get_by_text("Previous", exact=True).click()
        assert xp.settle().showing()[0] == 1
        xp.main.locator(".table-pinned-footer .ant-select, .table-footer-section .ant-select").last.click()
        page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text="20").first.click()
        assert xp.settle().showing()[:2] == (1, min(20, xp.showing()[2])) and xp.params()["size"] == "20"

    @allure.story("TC-EXP-045: a page past the end shows the last page (or page 1), not an empty table")
    @allure.issue("BUG-EXP-009")
    def test_page_past_end(self, xp, stock):
        xp.open("size=10&page=99")
        assert xp.data(), f"'Showing' reads {xp.showing()} over an empty table ({'No expired products found' if xp.empty.count() else ''})"
