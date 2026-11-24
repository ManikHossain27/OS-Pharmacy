"""FEFO (first expired, first out) allocation of a sold quantity to batches, and the oracle input of a sale made on the website.

The website sells a product as ONE cart line and takes the pieces from its batches earliest expiry first; a batch without an expiry date is
sold last (the workbook's example does the same). The calculation model works per batch line, so ``to_lines`` splits every product line
over the batches with the same rule and gives each piece the purchase cost of the batch it comes from.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from utils.sale.sale_calc import Line


@dataclass
class Batch:
    label: str                       # batch number
    expiry: date | None              # None = no expiry date
    available: float                 # pieces in stock
    cost_per_pc: float               # purchase price per piece of this batch


@dataclass
class ProductInfo:
    name: str
    qty_in_box: int
    retail_box: float
    wholesale_box: float
    batches: list                    # list[Batch]


@dataclass
class CartLine:
    """What the seller types on the POS for one product."""
    product: str
    pcs: float = 0
    boxes: float = 0
    discount_pct: float | None = None       # line discount in %, e.g. 10
    discount_flat: float | None = None      # line discount in Tk (must be above 1: the model reads 1 or less as a fraction)


def fefo_order(batches: list[Batch]) -> list[Batch]:
    return sorted((b for b in batches if b.available > 0), key=lambda b: (b.expiry is None, b.expiry or date.max, b.label))


def allocate(batches: list[Batch], qty: float) -> list[tuple[Batch, float]]:
    """[(batch, pieces taken)] for ``qty`` pieces, earliest expiry first. Raises when the stock is not enough."""
    left, taken = qty, []
    for batch in fefo_order(batches):
        if left <= 0:
            break
        part = min(left, batch.available)
        taken.append((batch, part))
        left -= part
    if left > 1e-9:
        raise ValueError(f"only {qty - left:g} of {qty:g} pieces are in stock")
    return taken


def special_value(cart: CartLine) -> float:
    """The model's 'special' of the product: a fraction (0.10 = 10 %) or, above 1, a flat Tk amount."""
    if cart.discount_pct is not None:
        return cart.discount_pct / 100
    return cart.discount_flat or 0.0


def to_lines(products: dict[str, ProductInfo], cart: list[CartLine]) -> list[Line]:
    """One model line per (product, batch). The product's special discount is typed once, on its first line (the model sums it per product)."""
    lines: list[Line] = []
    for item in cart:
        info = products[item.product]
        qty = item.pcs + item.boxes * info.qty_in_box
        first = True
        for batch, part in allocate(info.batches, qty):
            by_box = bool(item.boxes)                      # a cart line sold in boxes is priced at the box price (not piece by piece)
            lines.append(Line(product=info.name, cost_per_pc=batch.cost_per_pc, qty_in_box=info.qty_in_box, retail_box=info.retail_box,
                              wholesale_box=info.wholesale_box, pcs=0 if by_box else part, boxes=part / info.qty_in_box if by_box else 0, special=special_value(item) if first else 0.0,
                              stock=batch.available))
            first = False
    return lines
