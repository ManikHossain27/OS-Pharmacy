"""Shared fixtures of the new Sale Return tests (imported by each test_rn_*.py)."""
from __future__ import annotations

import pytest

from pages.sale.return_screens import ReturnRecord, ReturnScreen
from tests.sale.returns.rt import RT

TP, C3 = "TEST PRODUCT", "3-C"
KEYS = ("noInvoiceReturn", "saleReturnDays", "outOfStockSale", "allowLossSale", "separateCashier", "stockQty")


@pytest.fixture(autouse=True)
def no_print(page):
    page.add_init_script("window.print = () => {}")          # a receipt must not open the print dialog


@pytest.fixture()
def rt(page, pharmacy):
    """API helper; the Sale Config values a test changed are put back."""
    r = RT(page)
    for attempt in range(3):                                   # staging is slow at times: give a page load three tries
        try:
            page.goto("/sale-return-record", wait_until="domcontentloaded", timeout=90_000)
            break
        except Exception:
            if attempt == 2:
                raise
            page.wait_for_timeout(5_000)
    page.wait_for_timeout(3_000)
    before = {k: r.config().get(k) for k in KEYS}
    yield r
    now = {k: r.config().get(k) for k in KEYS}
    if now != before:
        r.set_config(**before)


@pytest.fixture()
def no_inv(rt):
    rt.set_config(noInvoiceReturn=True)
    return rt


@pytest.fixture()
def scr(page) -> ReturnScreen:
    return ReturnScreen(page)


@pytest.fixture()
def rec(page) -> ReturnRecord:
    return ReturnRecord(page)


@pytest.fixture(scope="session")
def cust_cache() -> dict:
    return {}


@pytest.fixture()
def cust(customers, run_tag, cust_cache):
    """cust() -> id of a registered customer made once per run; cust('x', 100, 'Advance') -> a fresh one with that opening balance."""
    def _get(key: str = "main", balance=None, kind: str = "Due") -> int:
        name = f"QA RN {key} {run_tag}"
        if key not in cust_cache:
            customers.open().create(name, balance=balance, balance_type=kind)
            cust_cache[key] = customers.record(name)
        return cust_cache[key]["id"]
    _get.info = cust_cache
    return _get
