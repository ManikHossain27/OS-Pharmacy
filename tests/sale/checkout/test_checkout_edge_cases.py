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
