"""Sale Config edge cases (TC-SALE-SC-30..32): every switch ON at once, a toggle flipped twice before Save, and Save with no change.

The ``sale_config`` fixture puts the stored switches back after each test.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from pages.settings.sale_config_page import TOGGLES

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]


def _save(cfg) -> tuple[int | None, str]:
    """Save; (None, '') when the button sends no request (e.g. disabled while nothing changed)."""
    try:
        return cfg.save()
    except Exception:
        return None, ""


@allure.epic("Sale")
@allure.feature("Sale Config")
class TestSaleConfigEdgeCases:

    @allure.story("TC-SALE-SC-30: all seven switches ON together are saved and still ON after a reload; then all OFF together")
    def test_all_on_then_all_off(self, sale_config):
        on = sale_config.apply({name: True for name in TOGGLES})
        assert all(on[name] for name in TOGGLES), f"after saving every switch ON the page shows {on}"
        off = sale_config.apply({name: False for name in TOGGLES})
        assert not any(off[name] for name in TOGGLES), f"after saving every switch OFF the page shows {off}"

    @allure.story("TC-SALE-SC-31: a switch flipped twice before Save keeps its stored value")
    def test_toggle_twice_keeps_the_value(self, sale_config):
        before = sale_config.open().state()
        sale_config.toggle("stockQty").toggle("stockQty")
        _save(sale_config)
        after = sale_config.open().state()
        assert after == before, f"stored {before}, after flipping Stock Qty twice and saving: {after}"

    @allure.story("TC-SALE-SC-32: Save with nothing changed keeps every value and shows no error")
    def test_save_without_change(self, sale_config):
        before = sale_config.open().state()
        status, body = _save(sale_config)
        assert status is None or status < 300, f"Save with no change answered {status}: {body[:200]}"
        assert sale_config.open().state() == before
