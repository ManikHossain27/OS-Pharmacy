"""Expired Products: what is listed, in which bucket, with which figures (TC-EXP-001..029)."""
from __future__ import annotations

import datetime as dt
import re

import allure
import pytest

from tests.expired_products.conftest import ALPHA, BETA, GAMMA, LADDER
from tests.expired_products.ep import BUCKETS, PID, day

pytestmark = [pytest.mark.regression]
CHIP = {"expired": "Expired", "7": "≤ 1 week", "14": "≤ 2 weeks", "30": "≤ 1 month"}


def _query(key):
    return {"expired": True} if key == "expired" else {"expired": False, "days": int(key)}


def _expected(key):
    """The batch that expires today (offset 0) has its own case, TC-EXP-096."""
    return {o for o in LADDER if o is not None and (o < 0 if key == "expired" else 0 < o <= int(key))}


def _offsets(stock, batches) -> set[int]:
    return {o for o, no in stock.ladder.items() if no in batches and o != 0}


@allure.epic("Expired Products")
@allure.feature("List and buckets")
class TestList:

    @allure.story("TC-EXP-001: the sidebar link opens the page with its title, tiles, filters, chips and columns, without errors")
    def test_opens(self, page, xp, stock):
        page.goto("/dashboard", wait_until="domcontentloaded")
        page.locator("aside a[href='/expired-products']").first.wait_for(state="attached", timeout=90_000)
        page.locator("aside").get_by_text("Expired Products", exact=True).first.click()
        xp.wait_loaded()
        assert xp.headers() == ["Product Details", "Batch / Company Name", "Qty / Total Value", "Supplier Info", "Status / Expiry", "Action"]
        assert [t["label"] for t in xp.tiles()] == ["Expired", "Expiring in ≤ 1 week", "Expiring in ≤ 2 weeks", "Expiring in ≤ 1 month"]
        assert xp.selected_chips() == ["Expired"] and xp.days_box.input_value() == ""
        assert not page._qa_console_errors, page._qa_console_errors

    @allure.story("TC-EXP-002: every bucket holds exactly the batches inside its limit (each side of 0, 7, 14, 30 days)")
    @pytest.mark.parametrize("key", list(BUCKETS))
    def test_bucket_limits(self, ep, stock, key):
        listed = {r["batchNo"] for r in ep.rows(**_query(key))}
        got = _offsets(stock, listed)
        assert got == _expected(key), f"missing {_expected(key) - got}, extra {got - _expected(key)}"

    @allure.story("TC-EXP-003: the chips show the same batches on the screen")
    @pytest.mark.parametrize("key", list(BUCKETS))
    def test_chip_rows(self, xp, stock, key):
        xp.open("size=100").choose(CHIP[key])
        shown = {r.batch for r in xp.data()}
        assert _offsets(stock, shown) == _expected(key)
        assert xp.selected_chips() == [CHIP[key]]

    @allure.story("TC-EXP-004: tiles and chips equal the sum of the listed batches (batches, pieces, cost)")
    @pytest.mark.parametrize("key", list(BUCKETS))
    def test_tiles_equal_rows(self, ep, xp, stock, key):
        rows, summ = ep.rows(**_query(key)), ep.summary()[BUCKETS[key][0]]
        want = (len(rows), sum(r["availableQuantity"] for r in rows), round(sum(r["cost"]["total"] for r in rows), 2))
        assert (summ["batchCount"], summ["quantity"], pytest.approx(want[2], abs=0.005)) == (want[0], want[1], summ["costValue"])
        xp.open()
        tile = xp.tiles()[list(BUCKETS).index(key)]
        assert (tile["batches"], tile["pieces"], tile["value"]) == (want[0], want[1], want[2]), tile
        assert xp.chip_counts()[CHIP[key]] == want[0]

    @allure.story("TC-EXP-005: a row shows product, strength, type, generic, batch, company, pieces, cost, supplier and phone")
    def test_row_content(self, ep, xp, stock):
        xp.open("size=100&searchKey=QA%20EXP%20BETA")
        api = {r["batchNo"]: r for r in ep.rows(expired=True)}
        row = next(r for r in xp.data() if r.batch == stock.beta[0])
        a = api[stock.beta[0]]
        assert row.product == BETA and {"10 MG", "TABLET", a["pharmacyProduct"]["generic"]["name"]} <= set(row.details), row.details
        assert (row.company, row.supplier) == (a["pharmacyProduct"]["company"]["name"], stock.suppliers[1]["supplierName"])
        assert row.phone == a["supplierPhone"] and (row.qty, row.value) == (12, 200.0)

    @allure.story("TC-EXP-006: free pieces count in the quantity while the value stays the paid cost")
    def test_free_pieces(self, ep, stock):
        r = next(r for r in ep.rows(expired=True) if r["batchNo"] == stock.beta[2])
        assert (r["availableQuantity"], r["cost"]["total"]) == (13, 200.0)

    @allure.story("TC-EXP-007: the status label counts calendar days and the date is the batch's expiry date")
    def test_labels(self, xp, stock):
        seen = {r.batch: r for c in ("Expired", "≤ 1 month") for r in xp.open("size=100").choose(c).data()}
        for o, want in {-400: "Expired 400d ago", -30: "Expired 30d ago", -1: "Expired 1d ago", 1: "1d left", 7: "7d left", 30: "30d left"}.items():
            r, d = seen[stock.ladder[o]], dt.date.today() + dt.timedelta(days=o)
            assert (r.status, r.expiry) == (want, f"{d.day} {d:%b %Y}"), f"{o}: {r}"

    @allure.story("TC-EXP-008: the server's daysLeft agrees with the date (tomorrow = 1), as the Dashboard prints it")
    @allure.issue("BUG-EXP-003")
    def test_server_days_left(self, ep, stock):
        by = {r["batchNo"]: r["daysLeft"] for r in ep.rows(expired=False, days=30) + ep.rows(expired=True)}
        got = {o: by[stock.ladder[o]] for o in (-30, -1, 1, 7, 30)}
        assert got == {o: o for o in got}, f"expiry offset -> daysLeft: {got}"

    @allure.story("TC-EXP-009: rows are ordered by expiry date, soonest first")
    @pytest.mark.parametrize("q", [{"expired": True}, {"expired": False, "days": 365}])
    def test_order(self, ep, stock, q):
        dates = [r["expiryDate"] for r in ep.rows(**q)]
        assert dates == sorted(dates)

    @allure.story("TC-EXP-010: a batch without an expiry date is in no bucket")
    def test_no_expiry(self, ep, stock):
        every = ep.rows(expired=True) + ep.rows(expired=False, days=365)
        assert stock.ladder[None] not in {r["batchNo"] for r in every} and all(r["expiryDate"] for r in every)

    @allure.story("TC-EXP-011: only batches with stock are listed, each once")
    def test_stock_and_unique(self, ep, stock):
        every = ep.rows(expired=True) + ep.rows(expired=False, days=365)
        assert all(r["availableQuantity"] > 0 for r in every) and len({r["id"] for r in every}) == len(every)

    @allure.story("TC-EXP-012: the sidebar badge equals the number of different products with expired stock")
    def test_badge(self, ep, page, xp, stock):
        want = len({r["pharmacyProduct"]["id"] for r in ep.rows(expired=True)})
        xp.open()
        item = re.sub(r"\s+", " ", page.locator("aside [role=menuitem]").filter(has_text="Expired Products").first.inner_text())
        assert ep.nav_count() == want and item == f"Expired Products {want}", item

    @allure.story("TC-EXP-013: Expires within N days lists the batches of that window")
    @pytest.mark.parametrize("days", [1, 8, 90, 365])
    def test_within(self, xp, stock, days):
        xp.open("size=100").within(days)
        shown = {r.batch for r in xp.data()}
        assert _offsets(stock, shown) == {o for o in LADDER if o is not None and 0 < o <= days}
        assert xp.days_box.input_value() == str(days)

    @allure.story("TC-EXP-014: typing 7, 14 or 30 lights the chip; clearing the box goes back to Expired")
    def test_within_and_chips(self, xp, stock):
        xp.open()
        for d in (7, 14, 30):
            assert xp.within(d).selected_chips() == [CHIP[str(d)]]
        assert xp.within(10).selected_chips() == []
        assert xp.within(None).selected_chips() == ["Expired"] and "withinDays" not in xp.params()

    @allure.story("TC-EXP-015: 0, a negative number and letters do not give a wrong window")
    @pytest.mark.parametrize("typed,box", [("0", ("1",)), ("-3", ("", "1")), ("abc", ("",))])
    def test_within_invalid(self, xp, stock, typed, box):
        xp.open().within(typed)
        shown = xp.days_box.input_value()
        assert shown in box and (xp.selected_chips() == ["Expired"]) == (shown == "")

    @allure.story("TC-EXP-016: a number above 365 becomes 365 (or is refused), not its first digits")
    @allure.issue("BUG-EXP-004")
    @pytest.mark.parametrize("typed", ["366", "400", "1000"])
    def test_within_above_max(self, xp, stock, typed):
        xp.open().within(typed)
        err = xp.main.locator(".ant-form-item-explain-error").count()
        assert xp.days_box.input_value() in ("365", "") or err, f"typed {typed}: the page shows {xp.days_box.input_value()} days"

    @allure.story("TC-EXP-027: typing 365 again over 365 keeps 365")
    @allure.issue("BUG-EXP-004")
    def test_within_retyped(self, xp, stock):
        xp.open("withinDays=365").within(365)
        assert xp.days_box.input_value() == "365", f"the box and the list now use {xp.params().get('withinDays')} days"

    @allure.story("TC-EXP-028: while another bucket loads, the old rows are not shown as if they belonged to it")
    @allure.issue("BUG-EXP-013")
    def test_no_stale_rows(self, page, xp, stock):
        xp.open("size=100")
        pat, held = re.compile(r"/pharmacy-products/expired/\d+\?"), []
        page.route(pat, lambda r: held.append(r))
        try:
            xp.chip("≤ 1 week").click()
            page.wait_for_timeout(2_500)
            rows, busy = [r.status for r in xp.data()], page.locator("main .ant-spin-spinning").count()
        finally:
            for r in held:
                r.continue_()
            page.unroute(pat)
            xp.settle()
        assert busy or not [t for t in rows if t.startswith("Expired")], f"'≤ 1 week' is lit over {len(rows)} expired rows, with no loading sign"

    @allure.story("TC-EXP-029: after a failed load the page does not go on to say 0 and 'No expired products found'")
    @allure.issue("BUG-EXP-014")
    def test_failure_not_zero(self, page, xp, stock):
        pat = re.compile(r"/pharmacy-products/expired/")
        page.route(pat, lambda r: r.abort())
        try:
            page.goto("/expired-products", wait_until="domcontentloaded")
            xp.title.wait_for(state="visible", timeout=120_000)
            page.wait_for_timeout(8_000)
            assert not xp.empty.count(), f"nothing was loaded, but the page reads {xp.tiles()[0]['text']!r} and 'No expired products found'"
        finally:
            page.unroute(pat)

    @allure.story("TC-EXP-017: a decimal number of days gives no technical error")
    @allure.issue("BUG-EXP-002")
    def test_within_decimal(self, xp, stock):
        xp.open().within("2.5")
        text = " ".join(xp.toast_messages())
        assert "java" not in text.lower() and not xp.empty.count(), f"toast {text!r}; the box holds {xp.days_box.input_value()}"

    @allure.story("TC-EXP-018: the list API checks its parameters")
    def test_api_params(self, ep, stock):
        assert ep.raw_list(expired="abc")[0] == 400 and ep.raw_list(expired=False, days="abc")[0] == 400
        assert ep.raw_list(expired=False, days=-5)[1]["totalElements"] == 0

    @allure.story("TC-EXP-019: page size 0 and a negative page are refused with 400, not a server error")
    @allure.issue("BUG-EXP-006")
    @pytest.mark.parametrize("q", [{"size": 0}, {"page": -1}])
    def test_api_paging_params(self, ep, stock, q):
        st, body = ep.raw_list(expired=True, **q)
        assert st == 400, f"{q} answered {st}: {body}"

    @allure.story("TC-EXP-020: an expiry moment later today is still sellable stock, not expired")
    def test_expiry_time_of_day(self, ep, stock, fresh):
        late = int((dt.datetime.now() + dt.timedelta(minutes=20)).timestamp() * 1000)
        if dt.datetime.now().hour == 23:
            pytest.skip("too close to midnight")
        no = fresh(0, expiry=late)
        assert no not in {r["batchNo"] for r in ep.rows(expired=True)} and no in {r["batchNo"] for r in ep.rows(expired=False, days=1)}

    @allure.story("TC-EXP-096: a batch that expires today is valid for the whole day: not in Expired, but in the 1 week range (owner, 2026-12-14)")
    @allure.issue("BUG-EXP-015")
    def test_expires_today(self, ep, stock):
        no = stock.ladder[0]
        expired = no in {r["batchNo"] for r in ep.rows(expired=True)}
        soon = no in {r["batchNo"] for r in ep.rows(expired=False, days=7)}
        assert (expired, soon) == (False, True), f"listed as expired: {expired}; in the 1 week range: {soon}"

    @allure.story("TC-EXP-021: the empty state shows when a bucket has no batch")
    def test_empty_state(self, xp, stock):
        xp.open("searchKey=NO-SUCH-PRODUCT-XYZ")
        assert xp.empty.is_visible() and not xp.data() and not xp.bar_visible()

    @allure.story("TC-EXP-022: a server error or no network shows a message, the page does not go blank")
    @pytest.mark.parametrize("how", ["500", "offline"])
    def test_list_failure(self, page, xp, stock, how):
        pat = re.compile(r"/pharmacy-products/expired/")
        handler = (lambda r: r.fulfill(status=500, content_type="application/json", body='{"message":"boom"}',
                                       headers={"access-control-allow-origin": "*"})) if how == "500" else (lambda r: r.abort())
        page.route(pat, handler)
        try:
            page.goto("/expired-products", wait_until="domcontentloaded")
            xp.title.wait_for(state="visible", timeout=120_000)
            toast = ""
            for _ in range(40):                              # a message stays for a few seconds only
                page.wait_for_timeout(500)
                toast = toast or " ".join(xp.toast_messages())
            assert xp.title.is_visible() and not page._qa_console_errors
            assert toast or not xp.empty.count(), "the failed list looks like 'No expired products found' without any message"
        finally:
            page.unroute(pat)

    @allure.story("TC-EXP-023: no horizontal overflow of the page at laptop, tablet and phone width")
    @pytest.mark.parametrize("w,h", [(1366, 768), (768, 1024), (390, 844)])
    def test_widths(self, page, xp, stock, w, h):
        page.set_viewport_size({"width": w, "height": h})
        try:
            xp.open()
            allure.attach(page.screenshot(), f"{w}px", allure.attachment_type.PNG)
            assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
            clipped = page.evaluate("""() => [...document.querySelectorAll('main .stat-card, main button.app-chip')].filter(e => {
                const r = e.getBoundingClientRect(); return r.right > innerWidth + 1 || r.width < 30; }).map(e => e.innerText.slice(0, 30))""")
            assert not clipped, f"cut off at {w}px: {clipped}"
        finally:
            page.set_viewport_size({"width": 1920, "height": 1000})

    @allure.story("TC-EXP-024: the row's Return to supplier icon can be reached and named by keyboard / screen reader")
    @allure.issue("BUG-EXP-007")
    def test_icon_accessible(self, xp, stock):
        xp.open()
        cell = xp.rows.first.locator("td").last
        assert cell.locator("button, a, [role=button], [tabindex='0']").count(), "the icon is a plain <div>: no role, no name, no keyboard focus"


@allure.epic("Expired Products")
@allure.feature("Security")
@pytest.mark.security
class TestSecurity:

    @allure.story("TC-EXP-025: the list and the totals are refused without a login")
    def test_no_token(self, page, xp, stock):
        xp.open()
        for p in (f"expired/{PID}?expired=true", f"expired/total-count/{PID}"):
            st = page.evaluate("async u => (await fetch(u)).status", f"https://pms-sql-api.ems24.co/api/1.0.0/secured/pharmacy-products/{p}")
            assert st == 401, f"{p} answered {st}"

    @allure.story("TC-EXP-026: an unknown pharmacy id gives 404 and no data; SQL text in the search finds nothing")
    def test_foreign_and_injection(self, ep, stock):
        assert ep.call("GET", "pharmacy-products/expired/99999999?expired=true")[0] in (403, 404)
        assert ep.raw_list(expired=True, searchKey="' OR 1=1 --")[1]["totalElements"] == 0
