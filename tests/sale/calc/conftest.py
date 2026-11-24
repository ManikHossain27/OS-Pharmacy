"""Fixtures of the sale calculation checks: the catalogue of QA products with their batches.

The catalogue (four products, seven batches, see ``scenarios.py``) is created once through the website (My Products > Add New Product and
Inventory purchases) and its name tag is kept in ``playwright/.auth/sale_calc_catalogue.json`` (git-ignored), so later runs reuse the
products as long as the batches still hold enough pieces for every scenario. The set-up takes about 30 minutes on the staging dev build:
run ``pytest tests/sale/calc/test_sale_calc_00_setup.py`` first, then the scenarios.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from config.settings import settings
from tests.sale.calc.scenarios import BATCHES, PRODUCTS, SCENARIOS
from tests.sale.calc.stock_setup import buy_stock, create_product, product_name, read_batches
from utils.helpers import read_json

# one catalogue per pharmacy (the QA SC products of one pharmacy do not exist in another)
STATE = Path(__file__).resolve().parents[3] / "playwright" / ".auth" / f"sale_calc_catalogue_{settings.pharmacy_id}.json"


def pieces_needed() -> dict:
    """Pieces of every product the scenarios sell, in total."""
    need = {key: 0.0 for key in PRODUCTS}
    for sc in SCENARIOS:
        for item in sc.cart:
            need[item.product] += item.pcs + item.boxes * PRODUCTS[item.product].qty_in_box
    return need


def _enough_stock(page, data: dict) -> bool:
    need = pieces_needed()
    for key, name in data["products"].items():
        try:
            have = sum(float(r.get("availableQuantity", 0)) for r in read_batches(page, name))
        except Exception:
            return False
        if have < need[key] + 1:
            return False
    return True


@pytest.fixture(scope="session")
def catalogue(page, pharmacy) -> dict:
    """``{"tag": ..., "products": {"AL": "QA SC AL <tag>", ...}}`` - reused while it has stock, otherwise created."""
    if STATE.exists():
        data = json.loads(STATE.read_text(encoding="utf-8"))
        if _enough_stock(page, data):
            return data
    tag = time.strftime("%m%d%H%M%S")
    seed = read_json(settings.test_data_dir / "products.json").get("existing", {})
    ptype = (seed.get("product_types_sample") or ["CAPSULE UPDATED"])[0]
    company = (seed.get("companies_sample") or ["ABBOTT LABORATORIES"])[0]
    for spec in PRODUCTS.values():
        create_product(page, spec, tag, ptype, company)
    buy_stock(page, tag, PRODUCTS, BATCHES)
    data = {"tag": tag, "products": {key: product_name(key, tag) for key in PRODUCTS}}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data
