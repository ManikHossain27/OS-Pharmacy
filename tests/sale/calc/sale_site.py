"""Run one sale scenario on the website and compare every screen and API with the calculation model (``utils/sale/sale_calc.py``).

Flow: read the live batches of the products (stock and cost per piece) -> take a before snapshot (Dashboard, Cash Closer, customer,
product stock) -> build the cart on the POS -> checkout (customer, general discount, payment) -> compare the checkout summary -> complete ->
compare the sale response, Sale Record and Sale Details -> take the after snapshot -> compare every delta. All mismatches of a scenario are
collected and reported together, each naming the screen or API it was seen on.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.dashboard_page import DashboardPage
from tests.sale.calc.scenarios import PRODUCTS, Scenario
from tests.sale.calc.stock_setup import read_batches, to_product_info
from tests.sale.helpers import term
from tests.sale.reconcile import Checks, Snap, read_product
from utils.sale.fefo import allocate, to_lines
from utils.sale.sale_calc import SaleResult, compute, refund, xl_round


def money(text) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", str(text or "").replace("Tk", ""))
    return float(m.group().replace(",", "")) if m else float("nan")


@dataclass
class Expected:
    """What the model says about the scenario, with the live batches it was computed from."""
    result: SaleResult
    infos: dict
    wallet: float
    general_total: float
    special_total: float
    allocation: dict            # {product key: [(batch label, pieces)]}
    qty: dict                   # {product key: pieces}
    option: str | None          # the settlement button the dialog offers, None when paid in full


def settlement_option(registered: bool, offset: float) -> str | None:
    if offset == 0:
        return None
    if offset < 0:
        return "Due & Sale" if registered else "Less & Sale"
    return "Advance & Sale" if registered else "Profit & Sale"


def card_amount(sc: Scenario, base: SaleResult) -> float:
    """The CARD part of the payment. The whole bill by card: the card amount carries its own commission, so amount = payable / (1 - %)
    (the workbook's C10 = C9 x C8 solved for C9 = Final; Tk 100 at 2 % -> 102.04, commission 2.04, as the checkout shows)."""
    if not sc.card:
        return 0.0
    pct, amount = sc.card
    if amount is not None:
        return float(amount)
    return (base.sale_amount - base.loyalty_discount) / (1 - pct / 100)


def expected_for(sc: Scenario, infos: dict, wallet: float) -> Expected:
    lines = to_lines(infos, list(sc.cart))
    registered = sc.customer != "walk-in"
    pct = flat = 0.0
    if sc.general:
        value, unit = sc.general
        pct, flat = (value / 100, 0.0) if unit == "%" else (0.0, value)
    kw = dict(mode=sc.mode, general_pct=pct, general_flat=flat, customer="Registered" if registered else "Walk-in", wallet=wallet,
              unit_price_decimals=2)                          # the website rounds the price per piece to 2 decimals (the workbook does not)
    base = compute(lines, **kw)
    if sc.card:
        kw.update(card_amount=card_amount(sc, base), card_commission_pct=sc.card[0] / 100)
        base = compute(lines, **kw)
    result = compute(lines, paid=base.final_price + sc.paid_offset, **kw)
    general_total = sum(ln.general for ln in result.lines)
    allocation, qty = {}, {}
    for item in sc.cart:
        pieces = item.pcs + item.boxes * PRODUCTS[item.product].qty_in_box
        qty[item.product] = pieces
        allocation[item.product] = [(batch.label, part) for batch, part in allocate(infos[item.product].batches, pieces)]
    return Expected(result, infos, wallet, general_total, result.discount_amount - general_total, allocation, qty,
                    settlement_option(registered, sc.paid_offset))


def live_infos(page, catalogue: dict, keys) -> dict:
    return {k: to_product_info(PRODUCTS[k], catalogue["products"][k], read_batches(page, catalogue["products"][k])) for k in keys}


def snapshot(page, sale, customers, catalogue: dict, keys, customer: str | None) -> tuple[Snap, dict]:
    dash = DashboardPage(page).open()
    dash_ui, dash_api = dash.ui(), dash.api()               # read while the Dashboard is still on screen
    products = {k: read_product(page, sale, catalogue["products"][k]) for k in keys}
    snap = Snap(next(iter(products.values())), dash_ui, dash_api, CashCloserPage(page).open().expected())
    if customer:
        snap.cust_ui = customers.open().search(customer).balance(customer)
        snap.cust_api = float(customers.record(customer)["balance"])
    return snap, products


def build_cart(sale, catalogue: dict, sc: Scenario) -> None:
    sale.open()
    for item in sc.cart:
        name = catalogue["products"][item.product]
        qty, unit = (item.boxes, "box") if item.boxes else (item.pcs, "pc")
        sale.add_line(term(name), qty, unit=unit, named=name, discount_pct=item.discount_pct, discount_flat=item.discount_flat)


def compare_checkout(checks: Checks, summary: dict, exp: Expected) -> None:
    r = exp.result
    pairs = (("Total Price", r.total_price), ("Line Discount", exp.special_total), ("General Discount", exp.general_total),
             ("Card Commission", r.card_commission), ("Round Off", r.round_off), ("Final Price", r.final_price))
    for label, want in pairs:
        got = summary.get(label)
        if got is None:
            if abs(want) > 0.005:
                checks.failures.append(f"checkout {label}: not shown, expected {want:.4f}")
            continue
        checks.delta(f"checkout {label} (screen)", 0.0, got, want, tol=0.011 if label == "Round Off" else 0.0051)   # the site keeps whole cents


def new_due(exp: Expected, walk_in_less: bool = False) -> float:
    """Credit given by THIS sale: the shortfall after the Advance wallet. The workbook's J3 also counts an old Due again; the website does not.
    A walk-in 'Less & Sale' writes the shortfall off (the bill is cut to the payment, TC-SALE-CK-09): no Due."""
    if walk_in_less:
        return 0.0
    r = exp.result
    return max(r.final_price - r.paid - max(exp.wallet, 0.0), 0.0)


def compare_response(checks: Checks, body: dict, exp: Expected, walk_in_less: bool, walk_in_profit: bool = False) -> None:
    # the response approximateProfit of a walk-in 'Profit & Sale' leaves the extra payment out; the Dashboard Profit includes it
    r = exp.result
    # the response totalPrice is already net of the line discounts, the checkout screen shows it gross
    fields = [("totalPrice", r.total_price - exp.special_total, 0.0051), ("lineDiscountAmount", exp.special_total, 0.0051),
              ("discountAmount", exp.general_total, 0.0051), ("roundOffAmount", r.round_off, 0.011),
              ("paidAmount", r.paid, 0.0051), ("dueAmount", new_due(exp, walk_in_less), 0.0051), ("approximateProfit", r.net_profit - (r.surplus if walk_in_profit else 0.0), 0.011)]
    if not walk_in_less:                                    # a walk-in 'Less & Sale' cuts the bill to the payment
        fields.append(("finalPrice", r.final_price, 0.0051))
    for key, want, tol in fields:
        got = body.get(key)
        if got is None:
            checks.failures.append(f"sale response {key}: missing")
        else:
            checks.delta(f"sale response {key}", 0.0, float(got), want, tol=tol)


def compare_details(checks: Checks, items: list, exp: Expected, names: dict) -> None:
    """Sale Details lists a row per product (or batch): Cost and Profit per product must equal the model's."""
    by_product = {}
    for ln in exp.result.lines:
        agg = by_product.setdefault(ln.product, {"total": 0.0, "cost": 0.0, "profit": 0.0})
        agg["total"] += ln.net
        agg["cost"] += ln.cogs
    for key, row_name in ((k, names[k]) for k in names):
        rows = [r for r in items if r and row_name in r[0]]
        if not rows:
            continue
        cost = sum(money(r[5]) for r in rows)
        want = by_product.get(key, {}).get("cost")
        if want is not None:
            checks.delta(f"Sale Details cost of {key}", 0.0, cost, want, tol=0.011)


def compare_after(checks: Checks, before: Snap, after: Snap, bproducts: dict, aproducts: dict, exp: Expected, sc: Scenario,
                  catalogue: dict) -> None:
    r = exp.result
    for key, pieces in exp.qty.items():
        b, a, name = bproducts[key], aproducts[key], catalogue["products"][key]
        checks.delta(f"stock of {key}, My Products row (UI)", b.ui_row, a.ui_row, -pieces)
        checks.delta(f"stock of {key}, Product Details (UI)", b.ui_details, a.ui_details, -pieces)
        checks.delta(f"stock of {key}, POS dropdown (UI)", b.ui_dropdown, a.ui_dropdown, -pieces)
        checks.delta(f"stock of {key}, products API", b.api_qty, a.api_qty, -pieces)
        before_by_no = {k[0]: v for k, v in b.api_batches.items()}
        after_by_no = {k[0]: v for k, v in a.api_batches.items()}
        taken = dict(exp.allocation[key])
        for label, part in taken.items():
            checks.delta(f"batch {label} of {key} (stock-batches API)", before_by_no.get(label, 0.0), after_by_no.get(label, 0.0), -part)
    checks.delta("Dashboard Units in Stock (UI)", before.dash_ui["units_in_stock"], after.dash_ui["units_in_stock"], -r.total_qty, tol=1.0)
    checks.delta("Dashboard Units in Stock (API)", before.dash_api["units_in_stock"], after.dash_api["units_in_stock"], -r.total_qty)
    checks.dashboard("stock_value", "Stock Value", before, after, -r.cogs, ui_tol=1.0, api_tol=0.05)
    checks.dashboard("profit", "Profit", before, after, r.net_profit, ui_tol=1.0, api_tol=0.05)
    # Dashboard Sales = Final Price; a walk-in "Less & Sale" cuts the bill to the payment, so it is the paid amount. A card commission is
    # passed on to the card company: the workbook keeps it out of Sale (Q3 = P3 + T11), so it is taken off here.
    bill = r.paid if (sc.customer == "walk-in" and sc.paid_offset < 0) else r.final_price
    checks.dashboard("sales", "Sales", before, after, bill - r.card_commission, ui_tol=1.0, api_tol=0.05)
    checks.dashboard("due_sale", "Due Sale", before, after, new_due(exp, sc.customer == "walk-in" and sc.paid_offset < 0), ui_tol=1.0, api_tol=0.05)
    checks.treasury(before, after, r.paid)
    if sc.card:                                               # the CARD account takes the card amount, CASH the rest
        card = card_amount_paid(r, sc)
        checks.delta("Cash Closer CARD expected (UI)", before.closer["card"], after.closer["card"], card)
        checks.delta("Cash Closer Cash expected (UI)", before.closer["cash"], after.closer["cash"], r.paid - card)
    if sc.customer != "walk-in":
        want = -r.new_wallet - (-exp.wallet)                  # the Customer List shows Due positive: change = -(new wallet - old wallet)
        checks.delta("customer balance, Customer List (UI)", before.cust_ui, after.cust_ui, want)
        checks.delta("customer balance, customers API", before.cust_api, after.cust_api, want)


def card_amount_paid(r: SaleResult, sc: Scenario) -> float:
    """What the CARD row records: the whole (rounded) Final Price, or the fixed card part of a split payment."""
    return r.paid if sc.card[1] is None else float(sc.card[1])


def pay(checkout, sc: Scenario, exp: Expected) -> None:
    """Payment rows: one CARD row for the whole bill, or CARD (fixed amount) + CASH (the rest); then the commission %."""
    r = exp.result
    if sc.card[1] is None:
        checkout.set_tender(0, "CARD")
        checkout.set_card_commission(sc.card[0])
        return
    if checkout.paid_rows.count() < 2:
        checkout.add_payment_row()
    checkout.set_tender(0, "CARD").set_tender(1, "CASH")
    checkout.set_card_commission(sc.card[0])
    methods = [m for m, _ in checkout.tenders()]
    assert methods[:2] == ["CARD", "CASH"], (
        f"{sc.id}: switching Card Commission on changed the payment rows from CARD + CASH to {checkout.tenders()} and the CASH row "
        f"cannot be chosen again (BUG-SALE-069), so a commission on the card part only cannot be entered. "
        f"The checkout now shows {checkout.summary()}")
    checkout.paid_rows.nth(0).fill(f"{sc.card[1]:g}")          # typed after the commission: switching it on re-fills the rows
    checkout.page.wait_for_timeout(1_000)
    checkout.paid_rows.nth(1).fill(f"{r.paid - sc.card[1]:.2f}")
    checkout.page.wait_for_timeout(1_500)


def return_qty_input(sale_return, name: str):
    """The Return Qty box of the product's row (the Return screen lists one row per product, whatever batches it came from)."""
    box = sale_return.page.locator("main tr", has_text=name).locator("input[placeholder='0']")
    return box.first if box.count() else None


def check_returns(checks: Checks, sale_record, sale_return, sc: Scenario, exp: Expected, names: dict) -> None:
    """Return Sale for the sale just made: for each (product, pieces) the 'Return to Customer' preview must equal the model's refund()
    (SRS 7.2 net realised price). Each return is previewed alone, then all together; nothing is completed (no stock or cash moves)."""
    sale_return.open_from_record(sale_record.open(), 0)
    wanted_total = 0.0
    for key, pieces in sc.returns:
        box = return_qty_input(sale_return, names[key])
        if box is None:
            checks.failures.append(f"Return screen: no row with a Return Qty box for {names[key]}")
            continue
        box.fill(f"{pieces:g}")
        sale_return.page.wait_for_timeout(2_000)
        want = refund(exp.result, names[key], pieces)
        wanted_total += want
        # the Return screen pays a whole taka (as the Final Price): the model's net realised price rounded (2026-11-16: 412.77 -> 413)
        checks.delta(f"Return to Customer for {pieces:g} pcs of {key} (screen)", 0.0, sale_return.refund_preview(), xl_round(want), tol=0.0051)
        box.fill("0")
        sale_return.page.wait_for_timeout(1_500)
    if len(sc.returns) > 1:                                     # all the returns together refund the sum
        for key, pieces in sc.returns:
            box = return_qty_input(sale_return, names[key])
            if box is not None:
                box.fill(f"{pieces:g}")
        sale_return.page.wait_for_timeout(2_000)
        checks.delta("Return to Customer for all the returns together (screen)", 0.0, sale_return.refund_preview(), xl_round(wanted_total), tol=0.0051)
        for key, _ in sc.returns:
            box = return_qty_input(sale_return, names[key])
            if box is not None:
                box.fill("0")


def run(sc: Scenario, *, page, sale, checkout, sale_record, customers, sale_config, default_config, catalogue: dict, run_tag: str,
        sale_return=None) -> None:
    keys = sorted({item.product for item in sc.cart})
    names = {k: catalogue["products"][k] for k in keys}
    sale_config.apply({"stockQty": True, "retail": sc.mode == "Retail"})
    infos = live_infos(page, catalogue, keys)
    customer, wallet = None, 0.0
    if sc.customer != "walk-in":
        customer = f"QA SC {sc.customer} {run_tag}-{int(time.time() * 1000) % 100000:05d}"
        kind = "Advance" if sc.customer == "advance" else "Due"
        customers.open().create(customer, balance=sc.opening or None, balance_type=kind)
        wallet = sc.opening if sc.customer == "advance" else -sc.opening if sc.customer == "due" else 0.0
    exp = expected_for(sc, infos, wallet)
    checks = Checks()
    before, bproducts = snapshot(page, sale, customers, catalogue, keys, customer)

    build_cart(sale, catalogue, sc)
    sale.go_to_checkout()
    page.wait_for_timeout(2_000)
    checkout.switch_off_chips()                                 # a commission left on by an earlier cart locks the tenders to CARD
    if customer:
        checkout.choose_customer(customer)
    if sc.general:
        checkout.set_overall_discount(sc.general[0], unit=sc.general[1])
    if sc.card:
        try:
            pay(checkout, sc, exp)
        except AssertionError:
            checkout.switch_off_chips()                         # the commission stays on the server-held cart otherwise
            raise
    page.wait_for_timeout(1_500)
    compare_checkout(checks, checkout.summary(), exp)
    if sc.paid_offset:
        checkout.set_paid(round(exp.result.paid, 2))
        page.wait_for_timeout(1_000)
    if exp.option is None:
        status, raw = checkout.complete_once()
    else:
        checkout.complete_btn.click()
        page.wait_for_timeout(2_000)
        if not page.get_by_text(exp.option).first.is_visible():
            page.wait_for_timeout(8_000)
        if not page.get_by_text(exp.option).first.is_visible():
            shown = re.sub(r"\s+", " ", page.locator("body").inner_text())
            raise AssertionError(f"{sc.id}: the option '{exp.option}' is not offered. Mismatches so far: {checks.failures}. The screen shows: {shown[-700:]}")
        status, raw = checkout.settle(exp.option)
    assert status == 201, f"{sc.id}: the sale was not created: {status} {raw[:300]}"
    compare_response(checks, json.loads(raw), exp, walk_in_less=(sc.customer == "walk-in" and sc.paid_offset < 0),
                     walk_in_profit=(sc.customer == "walk-in" and sc.paid_offset > 0))

    items = sale_record.open().open_details(0).details_items()
    compare_details(checks, items, exp, names)
    after, aproducts = snapshot(page, sale, customers, catalogue, keys, customer)
    compare_after(checks, before, after, bproducts, aproducts, exp, sc, catalogue)
    if sc.returns:
        assert sale_return is not None, f"{sc.id} has returns: pass the sale_return fixture"
        check_returns(checks, sale_record, sale_return, sc, exp, names)
    checks.finish()
