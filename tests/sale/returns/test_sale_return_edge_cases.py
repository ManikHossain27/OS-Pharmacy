"""Sale Return edge cases (TC-SALE-RT-19..24) not covered by the other return files.

The refund rule is SRS 7.2: each returned piece gets back its share of what the customer really paid (line net less its share of the
order adjustment, plus its share of the round off). ``utils.sale.sale_calc.refund`` is the oracle; the Return screen pays it rounded to a
whole taka. Every test first completes a real sale of TEST PRODUCT (10 pcs per box) and finds that sale in Sale Record by its id, because
each completed return adds its own row on top of the grid.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import re

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term
from utils.sale.sale_calc import Line, compute, refund, xl_round

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]


def _line(pcs=0, boxes=0, price=50) -> Line:
    return Line(product="X", cost_per_pc=1, qty_in_box=1, retail_box=price, wholesale_box=price, pcs=pcs, boxes=boxes)


def _top_sale_id(sale_record) -> str:
    return sale_record.open().top_row().sale_id


def _open_return_for(sale_record, sale_return, sale_id: str):
    """Open Return Sale for the Sale Record row whose id is ``sale_id`` (returns add rows above it)."""
    sale_record.open()
    for i in range(min(sale_record.row_count(), 10)):
        if sale_record.row(i).sale_id == sale_id:
            return sale_return.open_from_record(sale_record, i)
    raise AssertionError(f"sale {sale_id} is not among the first 10 Sale Record rows: {[r.sale_id for r in sale_record.all_rows()]}")


def _complete(sale_return) -> None:
    sale_return.go_to_return_checkout()
    status, body = sale_return.complete_once()
    assert status is not None and status < 300, f"return failed: {status} {body[:200]}"


def _reset_card_chips(sale, checkout) -> None:
    """The Card Commission chip stays on the server-held cart and locks the next one to CARD: open a cart, switch it off, empty it."""
    try:
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.page.wait_for_timeout(2_000)
        checkout.switch_off_chips()
        sale.open().clear_cart()
    except Exception:
        pass


@allure.epic("Sale")
@allure.feature("Sale Return")
class TestSaleReturnEdgeCases:

    @allure.story("TC-SALE-RT-19: three one-piece returns of a 3 pc sale with a Tk 10 general discount refund exactly the Tk 140 paid")
    def test_repeated_partial_returns_add_up_to_the_bill(self, sale, checkout, sale_record, sale_return, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 3, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_overall_discount(10, unit="Tk")
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        model = compute([_line(pcs=3)], general_flat=10)
        assert model.final_price == 140
        sale_id = _top_sale_id(sale_record)
        refunds = []
        for _ in range(3):
            _open_return_for(sale_record, sale_return, sale_id)
            sale_return.set_return_qty(0, 1)
            refunds.append(sale_return.refund_preview())
            _complete(sale_return)
        exact = refund(model, "X", 1)                                      # 46.67 a piece
        assert all(abs(r - exact) <= 1 for r in refunds), f"refunds {refunds}, the model gives {exact:.2f} a piece"
        assert sum(refunds) == pytest.approx(model.final_price), \
            f"the three refunds {refunds} add up to {sum(refunds):g}, but the customer paid {model.final_price:g} (a whole-taka rounding of each refund " \
            "must not refund more, or less, than was paid)"

    @allure.story("TC-SALE-RT-20: after a sale is edited from 3 to 2 pcs only 2 pcs can be returned")
    def test_return_after_edit_is_limited_to_the_edited_quantity(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=3)
        sale_id = _top_sale_id(sale_record)
        toast = sale_record.open().edit_first_line_qty(0, 2)
        assert toast, "set-up: the edit gave no message"
        _open_return_for(sale_record, sale_return, sale_id)
        sale_return.set_return_qty(0, 3)
        kept = sale_return.qty_value(0)
        enabled = sale_return.checkout_btn.is_enabled()
        assert kept != "3" or not enabled, f"3 pcs can be returned from a sale edited to 2 pcs (refund preview {sale_return.refund_preview()})"
        sale_return.set_return_qty(0, 2)
        assert sale_return.checkout_btn.is_enabled(), "the 2 pcs left on the edited sale cannot be returned"

    @allure.story("TC-SALE-RT-21: the card commission is not refunded (Tk 100 bill by card at 2 %, paid 102; full return refunds Tk 100)")
    def test_card_commission_is_not_refunded(self, sale, checkout, sale_record, sale_return, default_config):
        try:
            sale.open()
            sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
            sale.go_to_checkout()
            checkout.page.wait_for_timeout(2_000)
            checkout.switch_off_chips()
            checkout.set_tender(0, "CARD").set_card_commission(2)
            paid = float(checkout.tenders()[0][1])
            status, body = checkout.complete_once()
            assert status is not None and status < 300, f"set-up card sale failed: {status} {body[:200]}"
        finally:
            _reset_card_chips(sale, checkout)
        model = compute([Line(product="X", cost_per_pc=0, qty_in_box=1, retail_box=50, wholesale_box=50, pcs=2)],
                        card_amount=paid, card_commission_pct=0.02)
        _open_return_for(sale_record, sale_return, _top_sale_id(sale_record))
        sale_return.set_return_qty(0, 2)
        got, want = sale_return.refund_preview(), xl_round(refund(model, "X", 2))
        assert got == pytest.approx(want), f"full return of a card sale (paid {paid:g}, commission {model.card_commission:.2f}) refunds {got:g}, expected {want:g}"

    @allure.story("TC-SALE-RT-22: a walk-in Profit & Sale (paid 120 on Tk 100) refunds the price plus the share of the extra paid: 1 pc "
                  "Tk 60, 2 pcs Tk 120 (answer 14)")
    @allure.issue("BUG-SALE-080")
    def test_profit_and_sale_refund_includes_the_surplus(self, sale, checkout, sale_record, sale_return, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(120)
        checkout.complete_btn.click()
        checkout.page.wait_for_timeout(2_000)
        status, body = checkout.settle("Profit & Sale")
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        model = compute([_line(pcs=2)], paid=120)
        _open_return_for(sale_record, sale_return, _top_sale_id(sale_record))
        got = {}
        for qty in (1, 2):
            sale_return.set_return_qty(0, qty)
            got[qty] = sale_return.refund_preview()
        want = {q: xl_round(refund(model, "X", q)) for q in (1, 2)}
        assert got == want, f"refund previews {got}, SRS 7.2 net realised price {want} (the Tk 20 surplus was booked as profit on the lines)"

    @allure.story("TC-SALE-RT-23: odd return quantities ('01', ' 1', '+1', '1e1', '1.0') never allow more than the 2 pcs sold")
    def test_odd_quantity_text(self, sale, checkout, sale_record, sale_return, default_config):
        sell(sale, checkout, qty=2)                                         # Tk 100
        _open_return_for(sale_record, sale_return, _top_sale_id(sale_record))
        problems = []
        for text in ("01", " 1", "+1", "1e1", "1.0"):
            sale_return.qty_inputs.nth(0).fill("")
            sale_return.qty_inputs.nth(0).press_sequentially(text, delay=40)
            sale_return.page.wait_for_timeout(1_500)
            value, preview = sale_return.qty_value(0), sale_return.refund_preview()
            number = float(re.sub(r"[^\d.]", "", value) or 0) if re.search(r"\d", value) else 0
            if preview > 100 or number > 2:
                problems.append(f"{text!r} -> box {value!r}, refund {preview:g}")
            if text == "01" and preview != pytest.approx(50.0):
                problems.append(f"'01' should be 1 pc (Tk 50): box {value!r}, refund {preview:g}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-RT-24: a sale of 1 box (10 pcs at Tk 500 a box) refunds Tk 500 when the whole box comes back, Tk 50 a piece")
    def test_box_sale_return(self, sale, checkout, sale_record, sale_return, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 1, unit="box", price=500, named=PRODUCT)
        sale.go_to_checkout()
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        _open_return_for(sale_record, sale_return, _top_sale_id(sale_record))
        line_text = sale_return.page.locator("main tr").filter(has=sale_return.page.locator("input[placeholder='0']")).first.inner_text().replace("\n", " ")
        sale_return.set_return_qty(0, 1)
        one = sale_return.refund_preview()
        assert one in (pytest.approx(50.0), pytest.approx(500.0)), f"returning 1 (a piece or the box) refunds {one:g}; line: {line_text!r}"
        whole = 10 if one == pytest.approx(50.0) else 1                     # the unit the return screen counts in
        sale_return.set_return_qty(0, whole)
        assert sale_return.refund_preview() == pytest.approx(500.0), \
            f"returning the whole box ({whole} {'pcs' if whole == 10 else 'box'}) refunds {sale_return.refund_preview():g}; line: {line_text!r}"
        sale_return.set_return_qty(0, whole + 1)
        assert sale_return.qty_value(0) != str(whole + 1) or not sale_return.checkout_btn.is_enabled(), \
            f"{whole + 1} can be returned from a 1-box sale (refund {sale_return.refund_preview():g})"
