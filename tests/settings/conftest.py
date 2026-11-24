"""Fixtures for the Settings suites (Sale Config, Loyalty Config).

Both configurations are per pharmacy and shared by every user of it, so each fixture snapshots the stored values first and puts
them back after the test, whatever the test changed. Runs in Manik Pharma on the Inventory suites' shared browser session.
The Sale suite imports ``sale_config`` / ``default_config`` from here (tests/sale/conftest.py).
"""
from __future__ import annotations

import pytest

from pages.settings.loyalty_config_page import LoyaltyConfigPage
from pages.settings.sale_config_page import SaleConfigPage
from tests.inventory.default_mode.conftest import (  # noqa: F401
    context, page, pharmacy, run_tag)


@pytest.fixture()
def sale_config(page, pharmacy):
    """The Sale Config page. The persisted switches are put back after the test, whatever it changed.

    Every Sale test uses it, and each Sale Config load takes 10-30 s on staging, so the teardown re-opens the page only when a
    PUT sales-configs request was sent during the test (by this page object or any other on the page)."""
    saves: list[str] = []

    def _on_request(req) -> None:
        if req.method == "PUT" and "sales-configs" in req.url:
            saves.append(req.url)

    cfg = SaleConfigPage(page).open()
    original = cfg.state()
    page.on("request", _on_request)
    yield cfg
    try:
        page.remove_listener("request", _on_request)
    except Exception:
        pass
    if not saves:
        return
    try:
        now = SaleConfigPage(page).open()
        if now.state() != original:
            now.set_state(original)
            now.save()
    except Exception:
        pass


DEFAULTS = {"outOfStockSale": False, "allowLossSale": False, "stockQty": False, "companyName": False,
            "profitMargin": False, "rackNo": False, "separateCashier": False, "retail": True}


@pytest.fixture()
def default_config(sale_config):
    """Sale Config with every toggle OFF and Retail (the pharmacy's defaults), restored by ``sale_config``.
    Saves only when the stored config differs from the defaults (``sale_config`` has just read it)."""
    if sale_config.state() != DEFAULTS:
        sale_config.apply(DEFAULTS)
    return sale_config


@pytest.fixture()
def loyalty_config(page, pharmacy):
    """The Loyalty Config page. The four stored numbers are put back after the test, whatever it saved."""
    cfg = LoyaltyConfigPage(page).open()
    original = cfg.values()
    yield cfg
    try:
        now = LoyaltyConfigPage(page).open()
        if now.values() != original:
            now.set(**original)
            now.save()
    except Exception:
        pass
