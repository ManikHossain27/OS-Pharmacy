"""Checkout edge cases (TC-SALE-CK-42..45): card commission input boundaries, a very large bill, a decimal general discount at the
round-off half, and the largest percentage discount. Nothing is completed; each test leaves the checkout screen with the chips off.

Expected figures come from the workbook model ``utils.sale.sale_calc.compute`` (Round half away from zero, Final = round(net + commission)).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from utils.sale.sale_calc import Line, compute

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]


def _line(pcs, price) -> Line:
    return Line(product="X", cost_per_pc=0, qty_in_box=1, retail_box=price, wholesale_box=price, pcs=pcs)


def _to_checkout(sale, checkout, qty=2, price=50) -> None:
    sale.open()
    sale.add_line(term(PRODUCT), qty, price=price, named=PRODUCT)
    sale.go_to_checkout()
    sale.page.wait_for_timeout(2_000)
    checkout.switch_off_chips()


@allure.epic("Sale")
@allure.feature("Checkout")
class TestCheckoutEdgeCases:

    @allure.story("TC-SALE-CK-42: card commission -1 %, text and 150 % are refused; 0 % adds nothing (Tk 100 bill by card)")
    def test_card_commission_input_boundaries(self, sale, checkout):
        _to_checkout(sale, checkout)
        problems = []
        try:
            checkout.set_tender(0, "CARD")
            for value in ("0", "-1", "abc", "150"):
                checkout.set_card_commission(value)
                summary = checkout.summary()
                commission = summary.get("Card Commission", 0.0)
                commission = 0.0 if commission != commission else commission          # nan (no row) counts as 0
                if commission < 0:
                    problems.append(f"{value!r}: negative commission {commission:g}, Final {summary.get('Final Price')}")
                if value in ("0", "abc") and commission != 0:
                    problems.append(f"{value!r}: commission {commission:g}, expected 0")
                if value == "150" and commission > 100:
                    problems.append(f"150 % accepted: commission {commission:g}, Final {summary.get('Final Price')}")
                if summary.get("Final Price", 100) < 100 - 0.5:
                    problems.append(f"{value!r}: Final Price {summary.get('Final Price')} fell below the Tk 100 bill")
        finally:
            checkout.switch_off_chips()
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-CK-43: a large bill (999 pcs at Tk 999.99 = 998,990.01) is totalled and rounded exactly")
    def test_large_bill(self, sale, checkout, default_config):
        default_config.apply({"outOfStockSale": True})                         # the quantity may exceed the stock
        _to_checkout(sale, checkout, qty=999, price=999.99)
        want = compute([_line(999, 999.99)])
        summary = checkout.summary()
        assert summary["Total Price"] == pytest.approx(want.total_price, abs=0.011), summary
        assert summary["Final Price"] == want.final_price, f"Final {summary['Final Price']}, expected {want.final_price:g}: {summary}"
        assert summary.get("Round Off", 0) == pytest.approx(want.round_off, abs=0.011), summary

    @allure.story("TC-SALE-CK-44: a general discount of Tk 10.50 on Tk 100 gives Final 90 and Round Off +0.50 (half rounds up)")
    def test_decimal_flat_discount_at_the_half(self, sale, checkout):
        _to_checkout(sale, checkout)
        checkout.set_overall_discount(10.5, unit="Tk")
        want = compute([_line(2, 50)], general_flat=10.5)
        summary = checkout.summary()
        assert summary["Final Price"] == want.final_price and summary.get("Round Off") == pytest.approx(want.round_off, abs=0.011), \
            f"expected Final {want.final_price:g}, Round Off {want.round_off:+.2f}; checkout {summary}"

    @allure.story("TC-SALE-CK-45: a 99.99 % general discount on Tk 100 leaves a Final Price of 0 that is never negative")
    def test_largest_percentage_discount(self, sale, checkout):
        _to_checkout(sale, checkout)
        checkout.set_overall_discount(99.99)
        want = compute([_line(2, 50)], general_pct=0.9999)
        summary = checkout.summary()
        assert summary["Final Price"] >= 0, summary
        assert summary["Final Price"] == want.final_price, f"expected Final {want.final_price:g}; checkout {summary}"

    @allure.story("TC-SALE-CK-47: a fractional line discount is rounded to the paisa (half up) before the line total; Final Price is the "
                  "rounded line totals rounded to the taka, the difference shown as Round Off")
    @pytest.mark.parametrize("qty, pct", [(3, 3.33), (7, 1.11), (1, 0.99)], ids=["4.995", "3.885", "0.495"])
    def test_line_discount_rounded_to_paisa(self, sale, checkout, qty, pct):
        from decimal import ROUND_HALF_UP, Decimal
        gross = Decimal(qty * 50)
        disc = (gross * Decimal(str(pct)) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)          # e.g. 4.995 -> 5.00
        net = gross - disc
        final = net.quantize(Decimal("1"), ROUND_HALF_UP)
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), qty, price=50, discount_pct=pct, named=PRODUCT)
        assert sale.cart_total() == pytest.approx(float(net), abs=0.001), f"cart Tk {sale.cart_total()}, expected {net}"
        sale.go_to_checkout()
        sale.page.wait_for_timeout(2_000)
        s = checkout.summary()
        assert s.get("Line Discount") == pytest.approx(float(disc), abs=0.001), f"Line Discount expected {disc}: {s}"
        assert s["Final Price"] == pytest.approx(float(final)) and s.get("Round Off", 0.0) == pytest.approx(float(final - net), abs=0.001), \
            f"Final {final}, Round Off {final - net} expected: {s}"

    @allure.story("TC-SALE-PC-29: the cart shows the line discount percentage as typed (3.33 %, not '3%')")
    @allure.issue("BUG-SALE-084")
    def test_cart_shows_typed_discount_pct(self, sale):
        import re
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 3, price=50, discount_pct=3.33, named=PRODUCT)
        row = re.sub(r"\s+", " ", sale.page.locator("main tbody tr.ant-table-row").first.inner_text())
        shown = re.findall(r"(\d+(?:\.\d+)?)\s*%", row)
        assert "3.33" in shown, f"the cart line shows {shown} % for a 3.33 % discount: {row}"
