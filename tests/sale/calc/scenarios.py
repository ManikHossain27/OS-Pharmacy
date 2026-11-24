"""Products, batches and sale scenarios of the sale calculation checks on the website.

The prices are deliberately awkward (box sizes of 7, 12, 24 and 30 pieces, prices with cents) so that price per piece, cost per piece,
discount shares and the round-off are all fractional: a rule that is only "almost" right shows up. The workbook's own products (A4, A2) are
only an example; these are our own. Every scenario is computed by the oracle (``utils/sale/sale_calc.py``) and compared with the website.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from tests.sale.calc.stock_setup import BatchSpec, ProductSpec
from utils.sale.fefo import CartLine

# One line per product in a cart (pieces OR boxes): adding the same product again replaces its line (answer 13, as designed).
PRODUCTS = {
    "AL": ProductSpec("AL", qty_in_box=12, retail_box=347.60, wholesale_box=312.35, cost_box=262.00),
    "BR": ProductSpec("BR", qty_in_box=7, retail_box=189.90, wholesale_box=171.45, cost_box=131.00),
    "CH": ProductSpec("CH", qty_in_box=30, retail_box=612.50, wholesale_box=560.00, cost_box=431.17),
    "DE": ProductSpec("DE", qty_in_box=24, retail_box=845.35, wholesale_box=790.10, cost_box=625.00),
}

# two batches per product (except Charlie) with different costs and expiry dates, so FEFO has to cross them
BATCHES = [
    BatchSpec("AL", 5, 258.75, date(2027, 1, 10)),     # 60 pcs at 21.5625
    BatchSpec("AL", 25, 241.37, date(2027, 3, 5)),     # 300 pcs at 20.1141667 (17 boxes until S09-S11 were added)
    BatchSpec("BR", 6, 128.64, date(2027, 2, 15)),     # 42 pcs at 18.3771429
    BatchSpec("BR", 10, 133.19, date(2027, 5, 20)),    # 70 pcs at 19.0271429 (6 boxes until S09-S11 were added)
    BatchSpec("CH", 10, 431.17, date(2027, 4, 30)),    # 300 pcs at 14.3723333
    BatchSpec("DE", 3, 612.88, date(2027, 2, 1)),      # 72 pcs at 25.5366667
    BatchSpec("DE", 5, 648.41, date(2027, 6, 30)),     # 120 pcs at 27.0170833
]


@dataclass(frozen=True)
class Scenario:
    id: str
    cart: tuple                              # tuple[CartLine]
    mode: str = "Retail"                     # Retail | Wholesale
    general: tuple | None = None             # (value, "%" | "Tk"): ONE general discount, as the checkout box takes it
    customer: str = "walk-in"                # walk-in | advance | due | none (registered, no balance)
    opening: float = 0.0                     # opening balance of a registered customer (Advance or Due, whole taka: BUG-SALE-053 rounds cents)
    paid_offset: float = 0.0                 # paid = Final Price + paid_offset (0 = exact)
    card: tuple | None = None                # (commission %, card amount): a CARD tender with a commission; amount None = the whole bill by card,
                                             # otherwise that many Tk by card and the rest in cash (commission = card amount x %)
    returns: tuple = ()                      # ((product, pieces), ...): after the sale, the Return screen must refund the model's refund()
    note: str = ""


def _c(product, pcs=0, boxes=0, pct=None, flat=None) -> CartLine:
    return CartLine(product=product, pcs=pcs, boxes=boxes, discount_pct=pct, discount_flat=flat)


SCENARIOS = [
    Scenario("S01-retail-walkin-exact-2-products",
             (_c("AL", pcs=30), _c("BR", pcs=17)), note="no discount; within one batch each"),
    Scenario("S02-retail-walkin-fefo-crossing-special-and-general",
             (_c("AL", pcs=75, pct=7.5), _c("CH", pcs=17)), general=(4, "%"),
             note="75 pcs of Alpha cross the 60-piece first batch; the 7.5 % special product is skipped by the general 4 %"),
    Scenario("S03-wholesale-walkin-less",
             (_c("DE", boxes=1), _c("AL", boxes=2)), mode="Wholesale", general=(6.5, "%"), paid_offset=-23,
             note="wholesale prices; the customer pays Tk 23 less (Less & Sale)"),
    Scenario("S04-retail-walkin-flat-special-profit",
             (_c("BR", pcs=9), _c("CH", boxes=1, flat=17.35)), paid_offset=41,
             note="flat Tk 17.35 special on Charlie; the customer pays Tk 41 more (Profit & Sale)"),
    Scenario("S05-retail-advance-customer-three-products",
             (_c("AL", pcs=29), _c("BR", pcs=11), _c("DE", pcs=20)), general=(5, "%"), customer="advance", opening=639,
             paid_offset=-300, note="the Advance wallet of Tk 639 covers part of the bill"),
    Scenario("S06-retail-due-customer-special",
             (_c("CH", pcs=14), _c("DE", boxes=1, pct=12.5)), customer="due", opening=211,
             note="an old Due of Tk 211 stays when the new bill is paid exactly"),
    Scenario("S07-wholesale-registered-flat-special-and-flat-general-advance-sale",
             (_c("AL", boxes=3, flat=40.25), _c("BR", boxes=1), _c("CH", pcs=9)), mode="Wholesale", general=(55, "Tk"),
             customer="none", paid_offset=120, note="overpayment becomes the customer's Advance"),
    Scenario("S08-retail-all-products-mixed",
             (_c("AL", pcs=61, pct=10), _c("BR", pcs=19, flat=12.5), _c("CH", boxes=2), _c("DE", pcs=73)),
             general=(8, "%"), customer="advance", opening=1000, paid_offset=-150,
             note="every product, a batch crossing for Alpha (61 > 60) and Delta (73 > 72), specials and a general discount"),
    # Added 2026-11-16 for the workbook revision with the Card Commission block (C8:C10) and for the SRS 7.2 refund (refund() of the model)
    Scenario("S09-retail-walkin-whole-bill-by-card-with-commission",
             (_c("AL", pcs=13), _c("CH", pcs=7)), general=(3, "%"), card=(1.75, None),
             note="whole bill on CARD at 1.75 %: the card amount includes its own commission (net / (1 - 1.75 %))"),
    Scenario("S10-retail-registered-split-card-and-cash-with-commission",
             (_c("BR", pcs=10), _c("DE", pcs=5)), customer="none", card=(2, 150),
             note="Tk 150 by CARD at 2 % (= Tk 3) and the rest in CASH; the commission is in the Final Price but not in Sale or Profit"),
    Scenario("S11-retail-walkin-partial-returns-after-discounts",
             (_c("AL", pcs=70, pct=5), _c("BR", pcs=12), _c("CH", pcs=9)), general=(6, "%"), returns=(("AL", 15), ("BR", 4)),
             note="return 15 of 70 Alpha (sold from two batches, special 5 %) and 4 of 12 Bravo (general 6 %): refund = net realised price"),
]
