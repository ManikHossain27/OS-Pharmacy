"""Expired Products: what the rest of the system changes on it, and the same figures elsewhere (TC-EXP-080..099)."""
from __future__ import annotations

import re

import allure
import pytest

from config import settings
from tests.expired_products.conftest import ALPHA, BETA, GAMMA
from tests.expired_products.ep import PID, day

pytestmark = [pytest.mark.regression, pytest.mark.integration]


def _row(ep, no, **q):
    return next((r for r in ep.rows(**(q or {"expired": True})) if r["batchNo"] == no), None)


@allure.epic("Expired Products")
@allure.feature("Integration")
class TestIntegration:

    @allure.story("TC-EXP-080: buying a batch with a past expiry puts it on the list, the tile and the badge count")
    def test_purchase(self, ep, stock, fresh):
        a = ep.summary()["expired"]
        no = fresh(-9, boxes=3)
        b = ep.summary()["expired"]
        assert _row(ep, no)["availableQuantity"] == 18
        assert (b["batchCount"] - a["batchCount"], b["quantity"] - a["quantity"], round(b["costValue"] - a["costValue"], 2)) == (1, 18, 300.0)

    @allure.story("TC-EXP-081: cancelling the purchase takes its batch off the list")
    def test_cancel_purchase(self, ep, stock, fresh):
        no = fresh(-10)
        assert _row(ep, no) and ep.call("PUT", f"inventories/cancel/{stock.purchases.pop()[0]}/{PID}", {})[0] == 200
        assert _row(ep, no) is None

    @allure.story("TC-EXP-082: Stock Adjust (Missing / Destroyed) lowers the quantity and value; all pieces take the row away")
    @pytest.mark.parametrize("kind", ["MISSING", "DESTROYED"])
    def test_adjust(self, ep, stock, fresh, kind):
        no = fresh(-11, boxes=2)
        assert ep.destroy(BETA, no, 5, kind)[0] < 300
        r = _row(ep, no)
        assert r["availableQuantity"] == 7 and r["cost"]["total"] == pytest.approx(116.67, abs=0.02)
        assert ep.destroy(BETA, no, 7, kind)[0] < 300 and _row(ep, no) is None

    @allure.story("TC-EXP-083: correcting the expiry in Edit Inventory moves the batch to the right bucket")
    def test_edit_expiry(self, ep, stock, fresh):
        no = fresh(-12)
        inv = stock.purchases[-1][0]
        d = ep.call("GET", f"inventories/id/{inv}/{PID}")[1]
        it = d["items"][0]
        keep = ("id", "boxQty", "btpVatPerBox", "retailPricePerBox", "wholesalePricePerBox", "quantityInBox", "totalQty", "freeQty", "batchNo",
                "storageType", "minQty", "totalItemPrice")
        line = {k: it.get(k) for k in keep} | {"pharmacyProduct": {"id": it["pharmacyProduct"]["id"]}, "expiryDate": day(5), "rackNo": "", "volume": "",
                                               "barcodeValue": None, "specialDiscountType": None, "specialDiscountValue": None}
        st, body = ep.call("PUT", f"inventories/update/{inv}/{PID}", {
            "type": d["type"], "mode": "DEFAULT", "supplierId": d["supplierId"], "invoiceNumber": "", "discountType": "PERCENTAGE", "discountValue": 0,
            "note": "", "payments": [], "items": [line]})
        assert st == 200, str(body)[:200]
        assert _row(ep, no) is None and _row(ep, no, expired=False, days=7)

    @allure.story("TC-EXP-084: a sale takes the near-expiry batch first and lowers its row; the expired batch is not touched")
    def test_sale(self, ep, stock, fresh):
        near = fresh(4, GAMMA, boxes=3, cost=10)
        later = fresh(200, GAMMA, boxes=3, cost=10)
        sale = ep.sell(lines=((GAMMA, 2, 500),))
        try:
            assert _row(ep, near, expired=False, days=7)["availableQuantity"] == 1
            assert ep.batch(GAMMA, later)["availableQuantity"] == 3 and _row(ep, stock.gamma)["availableQuantity"] == 1
        finally:
            assert ep.call("PUT", f"sales/cancel/{sale['id']}/{PID}", {})[0] < 300
        assert _row(ep, near, expired=False, days=7)["availableQuantity"] == 3, "the cancelled sale did not give the pieces back"

    @allure.story("TC-EXP-097: a batch is still sold on its expiry date, before later batches (owner, 2026-12-14)")
    def test_sale_on_expiry_date(self, ep, stock, fresh):
        today, later = fresh(0, GAMMA, boxes=3, cost=10), fresh(200, GAMMA, boxes=3, cost=10)
        sale = ep.sell(lines=((GAMMA, 2, 500),))
        try:
            left = {"today": ep.batch(GAMMA, today)["availableQuantity"], "later": ep.batch(GAMMA, later)["availableQuantity"]}
            assert left == {"today": 1, "later": 3}, f"2 pieces sold; left of 3 each: {left}"
        finally:
            assert ep.call("PUT", f"sales/cancel/{sale['id']}/{PID}", {})[0] < 300

    @allure.story("TC-EXP-085: My Products shows the same expired pieces")
    def test_my_products_expired(self, ep, page, stock):
        want = ep.summary()["expired"]["quantity"]
        assert sum(r["availableQuantity"] for r in ep.rows(expired=True, searchKey=BETA)) == ep.find_product(BETA)["expiredQuantity"]
        assert _card(page, "Expired") == want

    @allure.story("TC-EXP-086: the My Products 'Expiring' card names the days set in Product Config (owner, 2026-12-14)")
    @allure.issue("BUG-EXP-012")
    def test_my_products_label(self, page, stock, product_config):
        assert product_config(30)[0] < 300
        page.goto("/my-products", wait_until="domcontentloaded")
        page.get_by_text(re.compile(r"^Expiring ≤")).first.wait_for(timeout=120_000)
        label = page.get_by_text(re.compile(r"^Expiring ≤")).first.inner_text().strip()
        assert label == "Expiring ≤30d", f"the setting is 30 days, the card is called {label!r}"

    @allure.story("TC-EXP-087: Product Config > Expired Notification Days drives the Dashboard 'Expiring Soon' count, not this page")
    def test_notification_days(self, ep, stock, product_config):
        before = ep.summary()
        seen = {}
        for d in (0, 7, 30):
            assert product_config(d)[0] < 300
            rows = ep.rows(expired=False, days=d) if d else []
            seen[d] = (ep.call("GET", f"reports/stock-alert-counts/{PID}")[1]["expiringSoonCount"],
                       {len(rows), sum(r["availableQuantity"] for r in rows), len({r["pharmacyProduct"]["id"] for r in rows})})
            allure.attach(str(ep.call("GET", f"pharmacy-products/total-count/{PID}")[1]), f"My Products totals with {d} days", allure.attachment_type.TEXT)
        assert ep.summary() == before and all(v in o for v, o in seen.values()), seen

    @allure.story("TC-EXP-088: Dashboard Expiring Stock lists the soonest batches with the same label as this page")
    @allure.issue("BUG-EXP-003")
    def test_dashboard_label(self, ep, stock):
        rows = ep.call("GET", f"reports/expiring-stock/{PID}")[1]
        allure.attach(str([(r["batchNo"], r["daysLeft"], r["status"]) for r in rows]), "reports/expiring-stock", allure.attachment_type.TEXT)
        assert [r["expiryDate"] for r in rows] == [r["expiryDate"] for r in ep.rows(expired=True)][:len(rows)]


def _card(page, label) -> float:
    if "/my-products" not in page.url:
        page.goto("/my-products", wait_until="domcontentloaded")
    page.get_by_text(label, exact=True).first.wait_for(timeout=120_000)
    page.wait_for_timeout(4_000)
    text = re.sub(r"\s+", " ", page.locator("main").inner_text())
    return float(re.search(re.escape(label) + r" ([\d,]+)", text).group(1).replace(",", ""))
