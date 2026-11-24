"""The Python oracle ``utils/sale/sale_calc.py`` against the workbook it was written from (no browser).

The workbook ``Knowledge/PMS_Innventory Calculation (Non Rounded).xlsx`` keeps the results Excel calculated for its example sale in the
file; the oracle is fed the same inputs and must give the same Final Price, round off, deficit, settlement, COGS, profit per line, order
profit and points. A few extra scenarios pin the rules the example does not exercise (special discount, general discount, wholesale mode,
loyalty redemption, walk-in less / profit, Excel rounding).
"""
from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from datetime import date

from utils.sale.sale_calc import Line, compute, refund, usable_redeem_points, xl_round

pytestmark = [pytest.mark.sale, pytest.mark.calc]

WORKBOOK = Path(__file__).resolve().parents[3] / "Knowledge" / "PMS_Innventory Calculation (Non Rounded).xlsx"


def _sheet():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return openpyxl.load_workbook(WORKBOOK, data_only=True)["Sale"]


def _num(v):
    return 0 if v in (None, "") else v


def _date(v):
    return v.date() if hasattr(v, "date") else v


def test_oracle_equals_the_workbook_example():
    ws = _sheet()
    lines = []
    for r in range(13, 113):
        if ws.cell(r, 1).value in (None, ""):
            continue
        lines.append(Line(product=ws.cell(r, 1).value, stock=_num(ws.cell(r, 3).value), qty_in_box=ws.cell(r, 5).value, cost_per_pc=ws.cell(r, 6).value,
                          retail_box=ws.cell(r, 9).value, wholesale_box=ws.cell(r, 11).value, pcs=_num(ws.cell(r, 12).value),
                          boxes=_num(ws.cell(r, 13).value), special=_num(ws.cell(r, 16).value), expiry=_date(ws.cell(r, 4).value)))
    res = compute(lines, mode=ws["C6"].value, general_pct=ws["C2"].value, general_flat=ws["C3"].value, customer=ws["J2"].value,
                  wallet=ws["J3"].value, points=ws["J6"].value, redeem_points=ws["G9"].value, paid=ws["G8"].value,
                  redeem_rate=ws["C4"].value, earn_rate=ws["C5"].value, card_amount=_num(ws["C9"].value),
                  card_commission_pct=_num(ws["C8"].value))
    expect = {"total_items": ws["G2"].value, "total_qty": ws["N11"].value, "total_price": ws["G3"].value, "discount_amount": ws["G4"].value,
              "loyalty_discount": ws["G5"].value, "card_commission": ws["C10"].value, "round_off": ws["G6"].value,
              "final_price": ws["G7"].value, "deficit": ws["M3"].value, "surplus": ws["M4"].value, "customer_due": ws["J4"].value,
              "customer_advance": ws["J5"].value, "net_adjustment": ws["M6"].value, "net_profit": ws["M7"].value, "cogs": ws["W11"].value,
              "points_earned": ws["J7"].value, "new_points": ws["J8"].value, "sale_amount": ws["T11"].value}
    for key, value in expect.items():
        assert getattr(res, key) == pytest.approx(value, abs=1e-6), f"{key}: oracle {getattr(res, key)}, workbook {value}"
    assert res.settlement == ws["M5"].value
    books = {"Q2": res.treasury_in, "Q3": res.sale_amount, "Q4": res.customer_due, "Q5": res.net_profit, "Q6": -res.cogs, "Q7": -res.total_qty}
    for cell, delta in books.items():                                   # After Sale = Current + the change the oracle gives
        before = ws[cell.replace("Q", "P")].value
        assert ws[cell].value == pytest.approx(before + delta, abs=1e-6), f"{cell}: workbook {ws[cell].value}, oracle {before} + {delta}"
    below = {None: None, "OK": False}                                    # U: anything else is the warning text
    order = {None: None, "OK": True}                                     # V: anything else is the warning text
    rows = [r for r in range(13, 113) if ws.cell(r, 1).value not in (None, "")]
    for ln, r in zip(res.lines, rows):
        u, v = ws.cell(r, 21).value or None, ws.cell(r, 22).value or None
        assert ln.below_cost == below.get(u, True), f"Below Cost? of row {r}: workbook {u!r}, oracle {ln.below_cost}"
        assert ln.fefo_ok == order.get(v, False), f"FEFO Order of row {r}: workbook {v!r}, oracle {ln.fefo_ok}"
        if ln.qty:
            assert ln.profit == pytest.approx(ws.cell(r, 26).value, abs=1e-6), f"profit of row {r}"
            assert ln.cogs == pytest.approx(ws.cell(r, 23).value, abs=1e-6), f"COGS of row {r}"


def _a4(pcs=0, boxes=0, special=0):
    return Line("A4", cost_per_pc=20, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=pcs, boxes=boxes, special=special)


def test_retail_and_wholesale_prices():
    assert compute([_a4(pcs=10)]).total_price == 300                       # 30 per piece
    assert compute([_a4(pcs=10)], mode="Wholesale").total_price == 250     # 25 per piece
    assert compute([_a4(boxes=2)]).total_price == 600 and compute([_a4(boxes=2)], mode="Wholesale").total_price == 500


def test_special_discount_fraction_and_flat():
    assert compute([_a4(pcs=10, special=0.1)]).discount_amount == pytest.approx(30)       # 10 %
    assert compute([_a4(pcs=10, special=50)]).discount_amount == pytest.approx(50)        # Tk 50 flat
    two = compute([_a4(pcs=10, special=50), _a4(pcs=30)])                                  # one product: the flat Tk 50 is shared by value
    assert two.discount_amount == pytest.approx(50) and two.lines[0].discount == pytest.approx(50 * 300 / 1200)


def test_general_discount_skips_products_with_a_special_discount():
    a2 = Line("A2", cost_per_pc=40, qty_in_box=5, retail_box=250, wholesale_box=230, pcs=5)           # Tk 250
    res = compute([_a4(pcs=10, special=0.1), a2], general_pct=0.1, general_flat=0)
    assert res.lines[0].general == 0 and res.lines[1].general == pytest.approx(25)
    assert res.discount_amount == pytest.approx(30 + 25)


def test_general_discount_is_capped_at_the_discountable_total():
    res = compute([_a4(pcs=10)], general_pct=0.5, general_flat=1000)
    assert res.discount_amount == pytest.approx(300) and res.final_price == 0


def test_round_off_is_excel_rounding():
    assert xl_round(2.5) == 3 and xl_round(0.5) == 1 and xl_round(-2.5) == -3 and xl_round(145.35) == 145 and xl_round(161.5) == 162
    res = compute([Line("X", 10, 1, 33.4, 33.4, pcs=1)])
    assert res.final_price == 33 and res.round_off == pytest.approx(-0.4)


def test_registered_customer_wallet_pays_the_shortfall():
    # bill 300, advance wallet 100: paid 0 -> deficit 200 (Due & Sale); paid 250 -> wallet 100 covers 50 and leaves 50 advance
    res = compute([_a4(pcs=10)], customer="Mona", wallet=100, paid=0)
    assert (res.deficit, res.customer_due, res.settlement, res.new_wallet) == (200, 200, "Due & Sale", -200)
    res = compute([_a4(pcs=10)], customer="Mona", wallet=100, paid=250)
    assert (res.deficit, res.surplus, res.customer_advance, res.new_wallet) == (0, 50, 50, 50)
    res = compute([_a4(pcs=10)], customer="Mona", wallet=-100, paid=300)                  # an existing Tk 100 due stays due
    assert (res.deficit, res.new_wallet) == (100, -100)


def test_walk_in_less_and_profit_adjust_the_profit():
    base = compute([_a4(pcs=10)], paid=300).net_profit                                    # 300 - 200 cogs = 100
    assert base == pytest.approx(100)
    less = compute([_a4(pcs=10)], paid=250)
    assert less.settlement == "Less & Sale" and less.deficit == 50 and less.net_profit == pytest.approx(50)
    more = compute([_a4(pcs=10)], paid=350)
    assert more.settlement == "Profit & Sale" and more.surplus == 50 and more.net_profit == pytest.approx(150)
    assert less.customer_due == 0 and more.customer_advance == 0                          # a walk-in never carries a balance


def test_loyalty_redemption_and_points():
    res = compute([_a4(boxes=2)], customer="Manik", points=50, redeem_points=30, redeem_rate=10, earn_rate=100)   # gross 600
    assert res.loyalty_discount == 3 and res.final_price == 597 and res.points_earned == 6 and res.new_points == 26
    assert compute([_a4(boxes=2)], customer="Walk-in", points=50, redeem_points=30).loyalty_discount == 0
    assert compute([_a4(boxes=2)], customer="Manik", points=10, redeem_points=30).loyalty_discount == 1      # cannot redeem more than held


def test_model_edge_cases_written_in_the_rules_document():
    free = Line("A", cost_per_pc=0, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=5, boxes=2)
    res = compute([free])
    assert res.total_qty == 5 and res.total_price == 5 * 30 + 2 * 300, "boxes of a zero-cost batch: charged but not counted as stock"
    assert compute([Line("A", 10, 10, 300, 250, pcs=10, special=1)]).discount_amount == 300, "a special discount of 1 is 100 %, not Tk 1"
    assert compute([Line("A", 10, 10, 300, 250, pcs=10, special=1.5)]).discount_amount == pytest.approx(1.5), "above 1 it is Tk"
    assert compute([Line("A", 10, 10, 300, 250, pcs=10, stock=0)]).total_price == 0, "a batch without stock is ignored"
    only_special = compute([Line("A", 10, 10, 300, 250, pcs=10, special=0.1)], general_pct=0.5)
    assert only_special.discount_amount == pytest.approx(30), "every product has a special discount: no general discount"
    due = compute([Line("A", 10, 10, 300, 250, pcs=10)], customer="X", wallet=-100, paid=300)
    assert due.deficit == 100 and due.new_wallet == -100, "an old Due is not paid by paying exactly the new bill"
    cheap = compute([Line("A", 10, 10, 300, 250, pcs=1)], general_pct=0, general_flat=0)
    assert cheap.points_earned == 0


def test_card_commission_is_part_of_the_final_price_but_not_of_sale_or_profit():
    # bill 300, 1.75 % on the Tk 200 paid by card = 3.50: Final round(303.50) = 304, Round Off +0.50
    plain = compute([_a4(pcs=10)])
    res = compute([_a4(pcs=10)], card_amount=200, card_commission_pct=0.0175)
    assert res.card_commission == pytest.approx(3.5) and res.final_price == 304 and res.round_off == pytest.approx(0.5)
    assert res.sale_amount == plain.sale_amount == 300, "the commission is not a sale"
    assert res.net_profit == pytest.approx(plain.net_profit + 0.5), "only the round off reaches the profit, not the commission"
    assert res.treasury_in == 304 and res.settlement == "Completed Sale"
    short = compute([_a4(pcs=10)], card_amount=200, card_commission_pct=0.0175, paid=300)      # the bill paid without the commission
    assert short.settlement == "Less & Sale" and short.deficit == 4
    whole_card = compute([_a4(pcs=10)], card_amount=306.12, card_commission_pct=0.02)          # all on card: 2 % of 306.12 = 6.12
    assert whole_card.final_price == 306


def test_below_cost_flag_compares_the_price_of_one_piece_with_its_cost():
    res = compute([Line("A", cost_per_pc=31, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=1),
                   Line("B", cost_per_pc=29, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=1),
                   Line("C", cost_per_pc=29, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=0)])
    assert [ln.below_cost for ln in res.lines] == [True, False, None], "30 < 31 below cost; 30 > 29 OK; a line not sold is blank"
    whole = compute([Line("B", cost_per_pc=26, qty_in_box=10, retail_box=300, wholesale_box=250, pcs=1)], mode="Wholesale")
    assert whole.lines[0].below_cost is True, "wholesale: 25 a piece is under the cost of 26"


def test_fefo_order_check_flags_a_batch_that_expires_before_one_listed_above_it():
    lines = [Line("A", 10, 10, 300, 250, pcs=1, expiry=date(2027, 3, 1)),
             Line("A", 10, 10, 300, 250, pcs=1, expiry=date(2027, 1, 1)),        # expires before the batch sold above: wrong order
             Line("B", 10, 10, 300, 250, pcs=1, expiry=date(2026, 1, 1)),        # another product: its first line is always OK
             Line("A", 10, 10, 300, 250, pcs=1),                                  # no expiry: blank
             Line("A", 10, 10, 300, 250, pcs=1, expiry=date(2027, 3, 1))]        # same as the latest above: OK
    assert [ln.fefo_ok for ln in compute(lines).lines] == [True, False, True, None, True]


def test_refund_is_the_net_realised_price_of_the_srs_example():
    # SRS 7.2: A 2 pcs at 100, B 1 pc at 300, overall discount Tk 50 (40 % to A): returning 1 pc of A refunds 90, not 100
    a = Line("A", cost_per_pc=60, qty_in_box=1, retail_box=100, wholesale_box=100, pcs=2)
    b = Line("B", cost_per_pc=200, qty_in_box=1, retail_box=300, wholesale_box=300, pcs=1)
    res = compute([a, b], general_flat=50)
    assert res.final_price == 450
    assert refund(res, "A", 1) == pytest.approx(90) and refund(res, "A", 2) == pytest.approx(180)
    assert refund(res, "B", 1) == pytest.approx(270)
    assert refund(res, "A", 2) + refund(res, "B", 1) == pytest.approx(res.final_price), "a full return refunds exactly the bill"
    with pytest.raises(ValueError):
        refund(res, "A", 3)


def test_refund_shares_loyalty_walk_in_shortfall_and_round_off_but_not_the_commission():
    a = Line("A", cost_per_pc=10, qty_in_box=10, retail_box=333.30, wholesale_box=300, pcs=10)                # 333.30
    b = Line("B", cost_per_pc=10, qty_in_box=10, retail_box=166.70, wholesale_box=150, pcs=10, special=0.1)   # 150.03 after 10 %
    loyal = compute([a, b], customer="Mona", points=100, redeem_points=50, redeem_rate=10)                    # loyalty Tk 5
    total = refund(loyal, "A", 10) + refund(loyal, "B", 10)
    assert total == pytest.approx(loyal.final_price), "loyalty and round off are shared by the lines: a full return refunds the bill"
    walk = compute([Line("A", 10, 10, 300, 250, pcs=10), Line("B", 10, 10, 100, 80, pcs=10)], paid=360)       # bill 400, Less & Sale 40
    assert refund(walk, "A", 10) == pytest.approx(270) and refund(walk, "B", 10) == pytest.approx(90), "the waived Tk 40 is shared 3 : 1"
    card = compute([Line("A", 10, 10, 300, 250, pcs=10)], card_amount=300, card_commission_pct=0.02)         # 300 + 6 commission
    assert card.final_price == 306 and refund(card, "A", 10) == pytest.approx(300), "the card commission is not refunded"


def test_refund_of_a_product_sold_from_two_batches_uses_both_lines():
    lines = [Line("A", 20, 10, 300, 250, pcs=6), Line("A", 25, 10, 300, 250, pcs=4), Line("B", 10, 10, 200, 150, pcs=5)]
    res = compute(lines, general_pct=0.1)                                                 # 300 + 100 eligible, 10 % = 40
    assert refund(res, "A", 10) == pytest.approx(270) and refund(res, "A", 1) == pytest.approx(27)


# The worked example of the tester's report (BUG-SALE-071): it pins the pure rule with known answers. It is input data of the oracle
# function, not the Loyalty Config the website tests save (that comes from settings.loyalty).
REPORT_RULE = dict(redeem_rate=10, min_redeem=20, max_redeem=50)
REPORT_BILL = 750
REPORT_EARNING = 100            # Tk 100 = 1 point (BUG-SALE-072 example)


@pytest.mark.parametrize("points,used,left", [(19, 0, 19), (20, 20, 0), (21, 20, 1), (29, 20, 9), (35, 30, 5), (60, 50, 10)],
                         ids=["19-below-min", "20", "21", "29", "35", "60-max-limit"])
def test_redemption_takes_whole_blocks_of_the_rule(points, used, left):
    """TC-SALE-LY-16 example: 10 points = Tk 1, minimum 20, maximum 50 per transaction, bill Tk 750."""
    got = usable_redeem_points(points, bill=REPORT_BILL, **REPORT_RULE)
    rate = REPORT_RULE["redeem_rate"]
    assert (got, points - got, got / rate) == (used, left, used / rate)
    assert (got / rate) == int(got / rate), "a loyalty discount is always whole taka"


def test_redemption_is_capped_by_the_bill():
    """A Tk 3 bill at 10 points = Tk 1 can take at most 30 points, even from 45 available."""
    assert usable_redeem_points(45, bill=3, **REPORT_RULE) == 30


@pytest.mark.parametrize("redeemed,left", [(21, 7), (20, 8)], ids=["21-redeemed-today", "20-redeemed-after-BUG-SALE-071-fix"])
def test_a_redeeming_sale_still_earns(redeemed, left):
    """TC-SALE-LY-17: 21 points, Tk 750 less 3 % and the loyalty discount, Tk 100 = 1 point: 7 earned, balance 21 - redeemed + 7."""
    line = Line(product="A4", cost_per_pc=0, qty_in_box=1, retail_box=250, wholesale_box=250, pcs=3)
    res = compute([line], general_pct=0.03, customer="Sayed", points=21, redeem_points=redeemed,
                  redeem_rate=REPORT_RULE["redeem_rate"], earn_rate=REPORT_EARNING)
    assert (res.points_earned, res.new_points) == (7, left)
