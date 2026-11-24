"""Card Commission at checkout against the workbook rule (``Knowledge/Sale Management/Sale calculation rules.md``, Step 5).

Workbook (sheet Sale, C8:C10): Card commission = Card amount x Commission %, and Final Price = round(Net Total - Loyalty + Card commission).
The commission is charged on the part of the payment made BY CARD only; the workbook's own example pays Tk 980 of which Tk 880 by card.
Each test puts 2 pcs of TEST PRODUCT at Tk 50 (bill Tk 100) in the cart and works on the checkout screen; nothing is completed.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from utils.sale.sale_calc import Line, compute

pytestmark = [pytest.mark.sale, pytest.mark.regression]

BILL_LINE = dict(product="X", cost_per_pc=0, qty_in_box=1, retail_box=50, wholesale_box=50, pcs=2)     # Tk 100, as typed on the POS


def _expected(card_amount: float, pct: float):
    return compute([Line(**BILL_LINE)], card_amount=card_amount, card_commission_pct=pct / 100)


def _to_checkout(sale, checkout) -> None:
    sale.open()
    sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
    sale.go_to_checkout()
    sale.page.wait_for_timeout(2_000)
    checkout.switch_off_chips()


@allure.epic("Sale")
@allure.feature("Checkout")
class TestCardCommission:

    @allure.story("TC-SALE-CK-17: whole bill by card - the commission is the card amount x %, and the card amount carries its own commission")
    @pytest.mark.parametrize("pct", [2, 1.75])
    def test_whole_bill_by_card(self, sale, checkout, pct):
        _to_checkout(sale, checkout)
        try:
            checkout.set_tender(0, "CARD")
            checkout.set_card_commission(pct)
            summary, rows = checkout.summary(), checkout.tenders()
            card = float(rows[0][1])                                        # the CARD row is re-filled with the new Final Price
            want = _expected(card, pct)
            assert rows[0][0] == "CARD" and len(rows) == 1, rows
            assert summary.get("Card Commission") == pytest.approx(want.card_commission, abs=0.011), (summary, rows)
            assert summary["Final Price"] == want.final_price and card == pytest.approx(want.final_price), (summary, rows)
            assert summary["Round Off"] == pytest.approx(want.round_off, abs=0.011), (summary, rows)
            assert summary["Total Paid"] == pytest.approx(want.final_price) and summary["Due"] == pytest.approx(0.0), summary
        finally:
            checkout.switch_off_chips()                                     # the commission stays on the cart otherwise

    @allure.story("TC-SALE-CK-41: split payment CARD 60 + CASH 40 at 2 % - the commission is on the Tk 60 card part only and the CASH row stays CASH")
    @allure.issue("BUG-SALE-069")
    def test_split_card_and_cash(self, sale, checkout):
        _to_checkout(sale, checkout)
        try:
            if checkout.paid_rows.count() < 2:
                checkout.add_payment_row()
            checkout.paid_rows.nth(0).fill("60")
            checkout.paid_rows.nth(1).fill("40")
            checkout.set_tender(0, "CARD").set_tender(1, "CASH")
            assert [m for m, _ in checkout.tenders()] == ["CARD", "CASH"], f"set-up: {checkout.tenders()}"
            checkout.set_card_commission(2)
            problems = []
            rows = checkout.tenders()
            if [m for m, _ in rows] != ["CARD", "CASH"]:
                second = checkout.tender_selects.nth(1)
                locked = second.count() and "ant-select-disabled" in (second.get_attribute("class") or "")
                problems.append(f"switching Card Commission on changed the payment rows from CARD 60 + CASH 40 to {rows}"
                                + (" and locked the second row's method" if locked else ""))
            assert checkout.paid_rows.count() >= 2, f"the payment rows are gone: {sale.page.locator('main').inner_text()[-600:]!r}"
            checkout.paid_rows.nth(0).fill("60")
            sale.page.wait_for_timeout(1_000)
            want = _expected(60, 2)                                         # 60 x 2 % = 1.20, Final round(101.20) = 101
            checkout.paid_rows.nth(1).fill(f"{want.final_price - 60:g}")    # the cash part pays the rest
            sale.page.wait_for_timeout(1_500)
            summary, rows = checkout.summary(), checkout.tenders()
            if summary.get("Card Commission") != pytest.approx(want.card_commission, abs=0.011):
                problems.append(f"Card Commission {summary.get('Card Commission')}, expected {want.card_commission:.2f} (2 % of the Tk 60 card part)")
            if summary.get("Final Price") != want.final_price:
                problems.append(f"Final Price {summary.get('Final Price')}, expected {want.final_price:g}")
            if summary.get("Total Paid") != pytest.approx(want.final_price) or summary.get("Due") != pytest.approx(0.0):
                problems.append(f"Total Paid {summary.get('Total Paid')} / Due {summary.get('Due')} for rows {rows}, expected {want.final_price:g} / 0")
            assert not problems, "; ".join(problems) + f". Checkout: {summary}, rows {rows}"
        finally:
            checkout.switch_off_chips()
