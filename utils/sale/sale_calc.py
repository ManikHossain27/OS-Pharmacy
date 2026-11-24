"""The Sale calculation of ``Knowledge/PMS_Innventory Calculation (Non Rounded).xlsx`` (sheet "Sale") as plain Python.

Every rule is written down in ``Knowledge/Sale Management/Sale calculation rules.md``; the cell each statement comes from is named in the
comments (G7 = Final Price, M3 = deficit, ...: the layout of the workbook revision that added the Card Commission block C8:C10).
``tests/sale/calc/test_sale_calc_oracle.py`` proves this module gives the workbook's own numbers for the sheet's example. Sign convention
here: ``wallet`` is the customer's balance as the sheet keeps it (Advance positive, Due negative, the opposite of the Customer List).
No browser, no I/O: the website tests compare screens and APIs with these results.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date


def xl_round(value: float, digits: int = 0) -> float:
    """Excel ROUND: halves go away from zero (Python's round() goes to even)."""
    factor = 10 ** digits
    return math.copysign(math.floor(abs(value) * factor + 0.5) / factor, value)


@dataclass
class Line:
    product: str
    cost_per_pc: float               # F: purchase price per piece of the batch the pieces come from
    qty_in_box: int                  # E
    retail_box: float                # I: retail price of one box
    wholesale_box: float             # K
    pcs: float = 0                   # L
    boxes: float = 0                 # M
    special: float = 0               # P: line ("special") discount: <= 1 is a fraction (0.1 = 10 %), above 1 a flat Tk amount for the product
    stock: float = 1                 # C: a line whose batch has no stock counts as zero
    expiry: date | None = None       # D: expiry of the batch (only used by the FEFO-order check)

    # results
    qty: float = field(default=0, init=False)           # N
    gross: float = field(default=0, init=False)         # O
    general: float = field(default=0, init=False)       # Q
    discount: float = field(default=0, init=False)      # S
    net: float = field(default=0, init=False)           # T
    below_cost: bool | None = field(default=None, init=False)   # U: None = line not sold ("" in the sheet)
    fefo_ok: bool | None = field(default=None, init=False)      # V: None = no expiry or no product ("" in the sheet)
    cogs: float = field(default=0, init=False)          # W
    base_profit: float = field(default=0, init=False)   # X
    weight: float = field(default=0, init=False)        # Y = AA
    profit: float = field(default=0, init=False)        # Z

    @property
    def realized(self) -> float:
        """What the line really brought in: its net price less its share of the order adjustment, plus its share of the round off
        (= profit + COGS). The basis of the SRS 7.2 proportional refund."""
        return self.profit + self.cogs


@dataclass
class SaleResult:
    lines: list
    total_items: int            # G2
    total_qty: float            # N11
    total_price: float          # G3 = O11: before any discount
    discount_amount: float      # G4 = S11: line + general discounts
    loyalty_discount: float     # G5
    card_commission: float      # C10 = card amount x commission %
    round_off: float            # G6
    final_price: float          # G7
    paid: float                 # G8
    settlement: str             # M5
    deficit: float              # M3
    surplus: float              # M4
    customer_due: float         # J4
    customer_advance: float     # J5
    net_adjustment: float       # M6
    net_profit: float           # M7
    cogs: float                 # W11
    points_earned: int          # J7
    new_points: float           # J8
    treasury_in: float          # Q2 - P2 = paid
    sale_amount: float          # Q3 - P3 = T11 (net of line and general discounts)
    new_wallet: float           # wallet after the sale (Advance positive)


def usable_redeem_points(points: float, redeem_rate: float, min_redeem: float = 0, max_redeem: float | None = None,
                         bill: float | None = None) -> int:
    """Points "Apply Max Loyalty Points" may take (Loyalty Config, redemption rule ``redeem_rate`` points = Tk 1).

    The available points, capped by the Max Redeem Limit per transaction and by the bill (Tk x rule), rounded DOWN to a whole
    multiple of the rule so the discount is always whole taka; 0 when that is below the Minimum Redeem Points (the button is not
    offered). 10 points = Tk 1, min 20, max 50: 19 -> 0, 20 -> 20, 21 -> 20, 29 -> 20, 35 -> 30, 60 -> 50 (TC-SALE-LY-16).
    """
    if redeem_rate <= 0:
        return 0
    cap = float(points)
    if max_redeem:
        cap = min(cap, float(max_redeem))
    if bill is not None:
        cap = min(cap, float(bill) * redeem_rate)
    usable = int(math.floor(cap / redeem_rate + 1e-9) * redeem_rate)
    return usable if usable >= (min_redeem or 0) else 0


def compute(lines: list[Line], *, mode: str = "Retail", general_pct: float = 0.0, general_flat: float = 0.0, customer: str = "Walk-in",
            wallet: float = 0.0, points: float = 0, redeem_points: float = 0, paid: float | None = None,
            redeem_rate: float = 10, earn_rate: float = 100, card_amount: float = 0.0, card_commission_pct: float = 0.0,
            unit_price_decimals: int | None = None) -> SaleResult:
    """``card_commission_pct`` is a fraction (0.0175 = 1.75 %) of ``card_amount``, the part of the payment made by card (C8, C9).
    ``unit_price_decimals``: None = the workbook (price per piece not rounded); 2 = the website, which prices pieces at the rounded per-piece price."""
    wholesale = mode == "Wholesale"
    registered = customer not in ("", "Walk-in")                                  # M2
    wallet = wallet if registered else 0.0                                        # J3
    points = points if registered else 0.0                                        # J6

    for ln in lines:                                                              # N, O
        live = ln.product and ln.stock not in (0, "", None)
        # N = L + M * IFERROR(G / F, 0) with G = F * E: with a purchase cost of 0 the division fails and the boxes count as 0 pieces
        ln.qty = ln.pcs + (ln.boxes * ln.qty_in_box if ln.cost_per_pc else 0) if live else 0
        per_pc_retail = ln.retail_box / ln.qty_in_box if ln.qty_in_box else 0
        per_pc_wholesale = ln.wholesale_box / ln.qty_in_box if ln.qty_in_box else 0
        if unit_price_decimals is not None:
            per_pc_retail, per_pc_wholesale = round(per_pc_retail, unit_price_decimals), round(per_pc_wholesale, unit_price_decimals)
        ln.gross = (ln.pcs * (per_pc_wholesale if wholesale else per_pc_retail)
                    + ln.boxes * (ln.wholesale_box if wholesale else ln.retail_box)) if live else 0
        # U: below cost when the price of one piece (H or J) is under the purchase cost of one piece (F)
        ln.below_cost = (per_pc_wholesale if wholesale else per_pc_retail) < ln.cost_per_pc if live and ln.qty else None

    # V: a batch may not expire before a batch of the same product listed above it (MAXIFS of the earlier expiries; none = OK)
    latest: dict[str, date] = {}
    for ln in lines:
        if not ln.product or ln.expiry is None:
            ln.fefo_ok = None
            continue
        earlier = latest.get(ln.product)
        ln.fefo_ok = earlier is None or ln.expiry >= earlier
        latest[ln.product] = max(earlier or ln.expiry, ln.expiry)

    special_sum, gross_sum = {}, {}
    for ln in lines:                                                              # R, AB: per product, over its lines
        special_sum[ln.product] = special_sum.get(ln.product, 0) + ln.special
        gross_sum[ln.product] = gross_sum.get(ln.product, 0) + ln.gross
    r = {id(ln): (special_sum[ln.product] if ln.qty else 0) for ln in lines}
    ab = {id(ln): (gross_sum[ln.product] if ln.qty else 0) for ln in lines}

    p10 = sum(ln.gross for ln in lines if r[id(ln)] == 0)                         # P10: gross of the lines that have no special discount
    for ln in lines:
        rr = r[id(ln)]
        if rr == 0 and p10:                                                       # Q: general discount, only on lines without a special one
            ln.general = min(max(p10 * general_pct + general_flat, 0), p10) * ln.gross / p10
        else:
            ln.general = 0
        if rr <= 1:                                                               # S: special as a fraction ...
            special = ln.gross * rr
        else:                                                                     # ... or a flat Tk amount shared by the product's lines
            special = ln.gross / ab[id(ln)] * rr if ab[id(ln)] else 0
        ln.discount = special + ln.general
        ln.net = max(ln.gross - ln.discount, 0)                                   # T

    t11 = sum(ln.net for ln in lines)
    g3 = sum(ln.gross for ln in lines)
    loyalty = min(redeem_points, points) / redeem_rate if registered else 0.0     # G5
    commission = card_amount * card_commission_pct                                # C10
    payable = t11 - loyalty + commission
    final = xl_round(payable)                                                     # G7
    round_off = final - payable                                                   # G6
    paid = final if paid is None else paid                                        # G8 (the screen pre-fills the Final Price)
    deficit = max(final - paid - wallet, 0)                                       # M3
    surplus = max(paid + wallet - final, 0)                                       # M4
    if paid == final:                                                             # M5
        settlement = "Completed Sale"
    elif paid < final:
        settlement = "Less & Sale" if not registered else "Due & Sale"
    else:
        settlement = "Profit & Sale" if not registered else "Advance & Sale"
    net_adjustment = loyalty + (deficit if not registered else 0) - (surplus if not registered else 0)   # M6

    for ln in lines:                                                              # W, X, Y, Z (the commission is not profit: it is not in Z)
        ln.cogs = ln.qty * ln.cost_per_pc
        ln.base_profit = ln.net - ln.cogs
        ln.weight = ln.net / t11 if t11 else 0
        ln.profit = ln.base_profit - net_adjustment * ln.weight + round_off * ln.weight

    earned = math.floor(g3 / earn_rate) if registered and earn_rate else 0        # J7: on the gross total, whole points
    return SaleResult(
        lines=lines,
        total_items=len({ln.product for ln in lines if ln.qty > 0}),
        total_qty=sum(ln.qty for ln in lines), total_price=g3, discount_amount=sum(ln.discount for ln in lines),
        loyalty_discount=loyalty, card_commission=commission, round_off=round_off, final_price=final, paid=paid, settlement=settlement,
        deficit=deficit, surplus=surplus, customer_due=deficit if registered else 0.0, customer_advance=surplus if registered else 0.0,
        net_adjustment=net_adjustment, net_profit=sum(ln.profit for ln in lines), cogs=sum(ln.cogs for ln in lines),
        points_earned=earned, new_points=(points - min(redeem_points, points) + earned) if registered else 0.0,
        treasury_in=paid, sale_amount=t11, new_wallet=(wallet + paid - final) if registered else 0.0)


def refund(result: SaleResult, product: str, returned_qty: float) -> float:
    """SRS 7.2 proportional refund for ``returned_qty`` pieces of ``product``: the product's net realised price per piece (line net
    less its share of the order adjustment, plus its share of the round off) times the pieces returned. A product sold from several
    batches is priced over all of its lines. The card commission is not refunded (it is not part of any line)."""
    lines = [ln for ln in result.lines if ln.product == product and ln.qty]
    sold = sum(ln.qty for ln in lines)
    if not sold:
        raise ValueError(f"{product!r} was not sold")
    if returned_qty > sold + 1e-9:
        raise ValueError(f"cannot return {returned_qty:g} of {sold:g} pieces")
    return sum(ln.realized for ln in lines) / sold * returned_qty
