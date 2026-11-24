"""Regression tests for the remaining High Sale bugs of 2026-10-27 (docs/SALE_MANAGEMENT.md): BUG-SALE-030 expired batch,
BUG-SALE-034 cashier discount, BUG-SALE-008 walk-in overpayment.

Each test asserts the CORRECT behaviour, so it fails while the bug exists and carries ``allure.issue``. The sales are real
(1-2 pieces) and show up in Sale Record.
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import EXPIRED_PRODUCT, PRODUCT

pytestmark = [pytest.mark.sale, pytest.mark.regression]

PRICE = 50
OVERPAID = 80        # BUG-SALE-008: a walk-in pays Tk 30 more than the Tk 50 bill


def _money(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", (text or "").replace("Tk", ""))
    return float(m.group().replace(",", "")) if m else float("nan")


def _term(name: str) -> str:
    return name.lower()


def _stock_in_my_products(page, name: str) -> float:
    """Pieces of ``name`` My Products lists (expired batches included); 0 when the product is not there."""
    from pages.products.my_products_page import MyProductsPage
    page.goto("/my-products?size=10&searchKey=" + name.split()[0])
    products = MyProductsPage(page).wait_loaded()
    page.locator("tr.ant-table-row").first.wait_for(state="visible", timeout=90_000)
    if not products.has_product(name):
        return 0.0
    m = re.search(r"(-?[\d,]+(?:\.\d+)?)\s*pcs", products.row(name).inner_text())   # Stock Status '60 pcs 1 box'
    return float(m.group(1).replace(",", "")) if m else 0.0


@allure.epic("Sale")
@allure.feature("Sale - High severity regressions")
class TestHighBugs:

    @allure.story("BUG-SALE-030: an expired batch is skipped, blocked or at least warned about - never sold silently")
    @allure.issue("BUG-SALE-030")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_expired_batch_is_not_sold_silently(self, sale, checkout, default_config):
        if not sale.product_options(_term(EXPIRED_PRODUCT)):
            # the POS does not offer it: that blocks the sale, as long as the pharmacy really holds (expired) stock of it
            stock = _stock_in_my_products(sale.page, EXPIRED_PRODUCT)
            if not stock:
                pytest.skip(f"expired product {EXPIRED_PRODUCT!r} has no stock in this pharmacy (tools/setup_sale_pharmacy.py buys one "
                            f"expired box) - set QA_EXPIRED_PRODUCT")
            return                                                             # held, but not offered for sale: blocked
        sale.add_line(_term(EXPIRED_PRODUCT), 1, named=EXPIRED_PRODUCT)
        seen = [sale.page.locator("main").inner_text()]                       # cart
        sale.go_to_checkout()
        seen.append(sale.page.locator("main").inner_text())                   # checkout
        status, body = checkout.complete_once()
        seen += [checkout.toast(), body]
        warned = any("expir" in text.lower() for text in seen)
        blocked = status is None or status >= 400
        assert blocked or warned, (
            f"1 piece of {EXPIRED_PRODUCT} (expired stock) was sold (status {status}) with no expiry warning anywhere")

    @allure.story("TC-SALE-CA-03 / BUG-SALE-034: a discount typed by the cashier is applied when the queued sale is approved")
    @allure.issue("BUG-SALE-034")
    @allure.severity(allure.severity_level.CRITICAL)
    def test_cashier_discount_is_applied_on_approval(self, sale, checkout, cashier, sale_record, sale_config):
        sale_config.apply({"separateCashier": True})
        if cashier.open().queue_count():
            pytest.skip("the Cashier queue is not empty - approve or clear it first (the queue search does not work, BUG-SALE-018)")
        sale.open()
        sale.add_line(_term(PRODUCT), 2, price=PRICE, named=PRODUCT)          # Tk 100
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"sending the sale to the cashier failed: {status} {body[:200]}"

        assert cashier.open().queue_count() == 1, "the sent sale should be the only one in the queue"
        approved = False
        try:
            cashier.set_discount(10)                                          # panel shows Final Price Tk 90
            cashier.page.get_by_placeholder("Enter paid amount").first.fill("90")      # the customer pays the discounted bill (else an Excess Payment dialog opens)
            cashier.page.wait_for_timeout(1_000)
            toast = cashier.complete()
            assert "checked out" in toast.lower(), f"approval failed: {toast!r}"
            approved = True
        finally:
            if not approved:                                                  # leave the queue as it was found
                try:
                    cashier.open().complete()
                except Exception:
                    pass

        top = sale_record.open().top_row()
        assert top.bill == pytest.approx(90.0), f"the 10% cashier discount was not saved: Sale Record bill Tk {top.bill} ({top.raw})"

    @allure.story("TC-SALE-CK-10 / TC-SALE-CK-20 / TC-SALE-IV-13 / BUG-SALE-008: a walk-in overpayment settled as 'Profit & Sale' is "
                  "saved as Overpaid (not Advance) and the extra amount counts in the sale's profit")
    @allure.issue("BUG-SALE-008")
    @allure.issue("BUG-SALE-063")
    def test_walk_in_overpayment_is_not_an_advance(self, sale, checkout, sale_record, default_config):
        sale.add_line(_term(PRODUCT), 1, price=PRICE, named=PRODUCT)          # Tk 50
        sale.go_to_checkout()
        checkout.set_paid(OVERPAID)
        status, _ = checkout.complete_once()
        assert status is None, "paying more than the bill should open the Excess Payment dialog, not complete the sale"
        status, body = checkout.settle("Profit & Sale")
        assert status is not None and status < 300, f"settling failed: {status} {body[:200]}"

        top = sale_record.open().top_row()
        assert top.customer.lower().startswith("walk"), f"expected the walk-in sale at the top: {top.raw}"
        # product owner (2026-11-23): a walk-in's extra payment is Profit & Sale - the sale's status is Overpaid (a walk-in has no
        # account to hold an Advance) and the extra amount is part of the sale's profit
        extra = OVERPAID - PRICE
        cost = _money(sale_record.open_details(0).details_items()[0][5])        # the line's total cost (Sale Details, Cost column)
        shown_profit = _money(top.raw.rstrip(" |").split("|")[-1])              # Sale Record, Profit column
        problems = []
        if top.status != "Overpaid":
            problems.append(f"status {top.status!r}, expected 'Overpaid'")
        if abs(shown_profit - (PRICE - cost + extra)) > 0.011:
            problems.append(f"profit Tk {shown_profit:g}, expected Tk {PRICE - cost + extra:g} (Tk {PRICE} - cost {cost:g} + the Tk {extra} extra)")
        assert not problems, f"walk-in Tk {PRICE} bill paid Tk {OVERPAID}, Profit & Sale: " + "; ".join(problems) + f" ({top.raw})"
