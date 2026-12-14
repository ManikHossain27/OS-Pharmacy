"""Fixtures for the Expired Products suite.

One browser page for the whole run. ``stock`` buys the session's own batches (a ladder of expiry dates around every limit of the screen) on
products named 'QA EXP ...' and cancels the purchases at the end, so every run starts and ends clean. ``fresh`` buys one batch for a test that
uses it up. Default pharmacy: PHARMACY_NAME / PHARMACY_ID (run on 2026-12-14 in 'QA Ret Pharma A', 600).

QA_NO_SIGN_IN=1: never sign in (a sign-in ends the other sessions of the same user); the run stops when the saved session is dead.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

import pytest

from config import settings
from conftest import ensure_pharmacy
from pages.expired.expired_products_page import ExpiredProductsPage
from pages.inventory.inventory_return_page import InventoryReturnPage
from tests.expired_products.ep import EP, PID, day
from utils import auth

ALPHA, BETA, GAMMA = "QA EXP ALPHA", "QA EXP BETA", "QA EXP GAMMA"       # no generic | with a generic | with a generic, another company
LADDER = (-400, -30, -1, 0, 1, 6, 7, 8, 13, 14, 15, 29, 30, 31, 90, 91, 364, 365, 366, None)


@pytest.fixture(scope="session", autouse=True)
def _sign_in_guard():
    if os.getenv("QA_NO_SIGN_IN"):
        def refuse(*_a, **_k):
            pytest.exit("the saved session is dead and QA_NO_SIGN_IN is set", returncode=3)
        auth.login = refuse
    yield


@pytest.fixture(scope="session")
def context(browser, storage_state_path):
    ctx = browser.new_context(base_url=settings.base_url, storage_state=str(storage_state_path), viewport={"width": 1920, "height": 1000})
    ctx.set_default_timeout(settings.default_timeout)
    ctx.set_default_navigation_timeout(120_000)
    yield ctx
    auth.save_state(ctx, settings.auth_state_path)
    ctx.close()


@pytest.fixture(scope="session")
def page(context, storage_state_path):
    pg = auth.install_relogin(context.new_page())
    pg._qa_console_errors = []
    pg.on("pageerror", lambda e: pg._qa_console_errors.append(f"PAGEERROR: {e}"))
    ensure_pharmacy(pg, storage_state_path)
    yield pg


@pytest.fixture(scope="session")
def ep(page) -> EP:
    return EP(page)


@pytest.fixture(scope="session")
def _xp(page) -> ExpiredProductsPage:
    return ExpiredProductsPage(page)


@pytest.fixture()
def xp(page, _xp) -> ExpiredProductsPage:
    page._qa_console_errors.clear()
    return _xp


@pytest.fixture()
def ret(page) -> InventoryReturnPage:
    return InventoryReturnPage(page)


@dataclass
class Stock:
    ep: EP
    tag: str
    suppliers: list[dict]
    ladder: dict = field(default_factory=dict)          # offset -> batch no (ALPHA)
    beta: list[str] = field(default_factory=list)       # 12 expired batches, the first two from the second supplier
    gamma: str = ""
    purchases: list[tuple] = field(default_factory=list)   # (inventory id, product, batch no)
    n: int = 0

    def buy(self, product: str, offset: int | None, supplier: int = 0, batch: str | None = None, **kw) -> str:
        self.n += 1
        no = batch or f"QX{self.tag}_{self.n}"
        expiry = kw.pop("expiry", None if offset is None else day(offset))
        st, data = self.ep.buy([dict(product=product, batch=no, expiry=expiry, **kw)], self.suppliers[supplier]["id"])
        assert st < 300, f"purchase of {no} failed: {st} {str(data)[:200]}"
        self.purchases.append((data["id"], product, no))
        return no

    def own(self, rows: list[dict]) -> list[dict]:
        mine = {p[2] for p in self.purchases}
        return [r for r in rows if r["batchNo"] in mine]

    def clean(self) -> list[str]:
        left = []
        for inv, product, no in self.purchases:
            st, _ = self.ep.call("PUT", f"inventories/cancel/{inv}/{PID}", {})
            if st >= 300:                               # partly returned / sold: write the rest off
                b = self.ep.batch(product, no)
                if b and b["availableQuantity"] > 0 and self.ep.destroy(product, no, b["availableQuantity"])[0] >= 300:
                    left.append(no)
        return left


@pytest.fixture(scope="session")
def stock(ep) -> Stock:
    sup = ep.suppliers()
    assert len(sup) >= 2, "two suppliers are needed (tools/setup_return_pharmacy.py adds them)"
    generics = ep.api.get(f"generics/for-pharmacy/{PID}?page=0&size=1")["content"]
    companies = ep.api.get(f"companies/for-pharmacy/{PID}?page=0&size=2")["content"]
    ptype = next(t for t in ep.api.get(f"product-types/for-pharmacy/{PID}?page=0&size=1000")["content"] if t["name"].upper() == "TABLET")
    like = lambda company, generic: {"product": {"company": {"id": company["id"]}, "generic": generic}, "productType": {"id": ptype["id"]}}
    ep.ensure_product(ALPHA, like(companies[0], None), per_box=10)
    ep.ensure_product(BETA, like(companies[0], generics[0]), per_box=6)
    ep.ensure_product(GAMMA, like(companies[1], generics[0]), per_box=1)
    s = Stock(ep, time.strftime("%m%d%H%M%S"), sup)
    for o in LADDER:
        s.ladder[o] = s.buy(ALPHA, o, batch=f"QL{s.tag}_{'NONE' if o is None else ('M' if o < 0 else 'P') + str(abs(o))}", cost=33.33)
    for i in range(12):
        s.beta.append(s.buy(BETA, -41 - i, supplier=1 if i < 2 else 0, boxes=2, cost=100, free=1 if i == 2 else 0))
    s.gamma = s.buy(GAMMA, -60, cost=75.5)
    s.ep.seed_day = time.strftime("%d")
    yield s
    left = s.clean()
    if left:
        import warnings
        warnings.warn(f"batches left in {settings.pharmacy_name}: {left}")


@pytest.fixture()
def fresh(stock):
    """fresh(offset, product=BETA, **line) -> batch no of a new purchase."""
    return lambda offset, product=BETA, **kw: stock.buy(product, offset, **kw)


@pytest.fixture()
def product_config(ep):
    """set(days) changes Product Config > Expired Notification Days; the old value is put back."""
    st, old = ep.call("GET", f"product-configs/{PID}")
    assert st == 200, f"product-configs answered {st}"

    def put(days):
        return ep.call("PUT", f"product-configs/update/{PID}", {"expiredNotificationDays": days})
    yield put
    assert put(old["expiredNotificationDays"])[0] < 300, "Product Config was not restored"
