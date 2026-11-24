"""Sale (route /sale) and Sale Checkout (route /sale-checkout) - only what the Inventory Return suite needs: sell pieces / boxes
of a product so the stock a return can draw on goes down.

The Sale form has no batch picker: the product is chosen by name (its option shows the product's total stock) and the
system takes the pieces from its batches. Checkout: optional walk-in customer detail, paid amount + payment method,
Complete Sale.
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

OPTION = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"


def _num(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", text or "")
    return float(m.group().replace(",", "")) if m else float("nan")


class SalePage(BasePage):
    ROUTE = "/sale"

    def __init__(self, page):
        super().__init__(page)
        self.product_input = page.locator("#productId")
        self.qty_input = page.locator("#qty")
        self.add_btn = page.get_by_role("button", name="Add to Cart")
        self.checkout_btn = page.get_by_role("button", name="Go to Sale Checkout")
        self.complete_btn = page.get_by_role("button", name="Complete Sale")

    @allure.step("Open Sale")
    def open(self, route: str | None = None) -> "SalePage":
        self.goto_ready(self.ROUTE, self.product_input, state="attached", timeout=120_000)
        self.page.wait_for_timeout(1500)
        self.clear_cart()
        return self

    def cart_total(self) -> float:
        """The cart's 'Total Price' under the table (Tk 0.00 when empty)."""
        text = self.page.locator("main").inner_text().replace("\n", " ")
        m = re.search(r"Total Price\s*Tk\s*(-?[\d,]+(?:\.\d+)?)", text)
        return float(m.group(1).replace(",", "")) if m else float("nan")

    def cart_count(self) -> int:
        return self.page.locator("main tbody tr.ant-table-row").count()

    def clear_cart(self) -> None:
        """Delete any lines a previous (failed) test left in the Sale cart."""
        for _ in range(20):
            if not self.cart_count():
                return
            row = self.page.locator("main tbody tr.ant-table-row").first
            buttons = row.locator("button, svg").all()
            if not buttons:
                return
            buttons[-1].click(force=True)
            self.page.wait_for_timeout(600)

    # ------------------------------------------------------------------ product
    def product_options(self, term: str) -> list[str]:
        self.product_input.click(force=True)
        self.page.keyboard.press("Control+A")
        self.page.keyboard.type(term, delay=40)
        self.page.wait_for_timeout(3000)
        return [o.inner_text().replace("\n", " | ").strip() for o in self.page.locator(OPTION).all()]

    def stock_in_dropdown(self, term: str) -> tuple[float, float]:
        """(pieces, boxes) the product's option shows in the search dropdown ('28,985 | pcs | 483.08 box')."""
        options = self.product_options(term)
        if not options:                           # Out of Stock Sale OFF hides a product that has no stock: 0 pieces
            return 0.0, 0.0
        pattern = r"(-?[\d,]+(?:\.\d+)?)\s*\|\s*pcs?\s*\|\s*(-?[\d,]+(?:\.\d+)?)\s*box"
        m = next((hit for hit in (re.search(pattern, o) for o in options) if hit), None)      # another product may match the term first
        assert m, f"no stock in the option text: {options[0]!r}"
        self.page.keyboard.press("Escape")
        return float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))

    def select_product(self, term: str, named: str | None = None) -> None:
        """Pick the first option; with ``named`` wait for (and pick) the first option containing that text - the dropdown can
        briefly show the previous search's results."""
        option = self.page.locator(OPTION).filter(has_text=named).first if named else self.page.locator(OPTION).first
        for attempt in range(3):                      # a slow search can come back empty: retype it
            self.product_options(term)
            try:
                option.wait_for(state="visible", timeout=30_000)
                break
            except Exception:
                if attempt == 2:
                    raise
        option.click()
        self.page.wait_for_timeout(1500)

    def last_purchase_per_piece(self, term: str, named: str | None = None) -> float:
        """Select the product and read 'Last Purchase/pc Tk n' under the product box (the price the POS refuses to sell below)."""
        self.select_product(term, named=named)
        text = re.sub(r"\s+", " ", self.page.locator("main").inner_text())
        m = re.search(r"Last Purchase/pc\s*Tk\s*([\d,]+(?:\.\d+)?)", text)
        assert m, f"no 'Last Purchase/pc' under the product box: {text[:300]!r}"
        return float(m.group(1).replace(",", ""))

    # ------------------------------------------------------------------ cart
    def set_unit(self, unit: str) -> None:
        """Choose Pc or Box and check it took: the form can keep the unit of the previous line."""
        select = self.page.locator("#qtyUnitType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
        want_box = unit.lower().startswith("box")
        for _ in range(3):
            if want_box == ("box" in select.inner_text().lower()):
                return
            select.click()
            self.page.locator(OPTION).filter(has_text=re.compile("box" if want_box else "pc", re.I)).first.dispatch_event("click")
            self.page.wait_for_timeout(700)
        raise AssertionError(f"the unit select would not switch to '{unit}': it shows '{select.inner_text()}'")

    def unit_is(self, unit: str) -> bool:
        select = self.page.locator("#qtyUnitType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
        return unit.lower().startswith("box") == ("box" in select.inner_text().lower())

    def add_line(self, product: str, qty, unit: str = "pc", price=None, discount_pct=None, named: str | None = None,
                 discount_flat=None) -> None:
        """Add a cart line. ``price`` overrides the per-piece/per-box sale price; ``discount_pct`` is a line discount in %,
        ``discount_flat`` a line discount in Tk."""
        self.select_product(product, named=named)
        if discount_flat is not None:            # choose the Tk type FIRST: changing it resets the unit and quantity of the form
            select = self.page.locator("#discountType").locator("xpath=ancestor::div[contains(@class,'ant-select')][1]")
            if "Tk" not in select.inner_text():
                select.click()
                self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text="Tk").first.click()
        self.set_unit(unit)
        self.qty_input.fill(str(qty))
        if not self.unit_is(unit):               # the unit flipped back while typing: set it again and retype the quantity
            self.set_unit(unit)
            self.qty_input.fill(str(qty))
        if price is not None:
            self.page.locator("#retailPrice, #retailPricePerBox, main input[id*='rice' i]:visible").first.fill(str(price))
        if discount_pct is not None:
            self.page.locator("#discountValue").fill(str(discount_pct))
        if discount_flat is not None:
            self.page.locator("#discountValue").fill(str(discount_flat))
        self.add_btn.click()
        self.page.wait_for_timeout(1500)

    def checkout_blocked(self, wait_ms: int = 3_000) -> bool:
        """True when Go to Sale Checkout stays disabled for the cart (e.g. a price below cost with Allow Loss Sale OFF: since the
        2026-11 build the POS blocks it in the cart, earlier builds let it through to a 400 on Complete Sale)."""
        self.page.wait_for_timeout(wait_ms)
        return self.checkout_btn.is_disabled()

    def go_to_checkout(self) -> "SalePage":
        self.checkout_btn.click()
        self.page.wait_for_url("**/sale-checkout", timeout=60_000)
        self.complete_btn.wait_for(state="visible", timeout=60_000)
        return self

    def complete(self) -> tuple[int | None, str]:
        """Click Complete Sale once; (status, body) of the sale POST (None when no request is sent)."""
        def _is_sale(resp) -> bool:
            return resp.request.method == "POST" and "sale" in resp.url.lower() and "/secured/" in resp.url

        try:
            with self.page.expect_response(_is_sale, timeout=30_000) as info:
                self.complete_btn.click()
            resp = info.value
            return resp.status, resp.text()
        except Exception:
            return None, ""

    # ------------------------------------------------------------------ hold
    def hold_count(self) -> int:
        """The Hold List badge (0 when none)."""
        m = re.search(r"(\d+)\s*Hold List", self.page.locator("main").inner_text())
        return int(m.group(1)) if m else 0

    def hold_double_click(self) -> int:
        """Double-click Hold Current Sale; the Hold List badge afterwards."""
        self.page.get_by_role("button", name="Hold Current Sale").dblclick()
        self.page.wait_for_timeout(6_000)
        return self.hold_count()

    def _hold_row(self, row: int, containing: str | None):
        dlg = self.page.get_by_role("dialog", name="Hold List")
        if not dlg.is_visible():                 # after 'Keep it' the list may still be open (its close icon covers the button)
            self.page.get_by_text("Hold List").first.click()
        dlg.wait_for(state="visible", timeout=15_000)
        self.page.wait_for_timeout(1_000)
        rows = dlg.locator("tr.ant-table-row")
        target = rows.filter(has_text=containing).first if containing else rows.nth(row)
        return dlg, target.locator("td").last.locator("div[style*='cursor']")

    def resume_hold(self, row: int = 0, containing: str | None = None) -> None:
        """Open the Hold List and click the blue play icon of a held sale (the row at ``row``, or the one whose text contains
        ``containing``, e.g. 'Tk 100'); its lines come back into the cart."""
        dlg, icons = self._hold_row(row, containing)
        icons.first.click()
        self.page.wait_for_timeout(2_000)
        if dlg.is_visible():
            self.page.keyboard.press("Escape")
            dlg.wait_for(state="hidden", timeout=10_000)       # fully closed, so the next call re-opens a fresh list

    def delete_hold(self, row: int = 0, confirm: bool = True) -> None:
        """Click the red bin of a held sale, then 'Yes, delete' (or 'Keep it' when ``confirm`` is False)."""
        dlg, icons = self._hold_row(row, None)
        icons.nth(1).click()
        label = "Yes, delete" if confirm else "Keep it"
        pop = self.page.locator(".ant-popover:not(.ant-popover-hidden) button:visible", has_text=label)
        if pop.count() == 0:                     # not a popover (modal confirm): fall back to any visible button
            pop = self.page.locator("button:visible", has_text=label)
        pop.last.wait_for(state="visible", timeout=15_000)
        self.page.wait_for_timeout(600)          # let the popover finish moving into place
        try:
            pop.last.click(timeout=15_000)
        except Exception:                        # the popover can sit outside the viewport: click it through the DOM
            self.page.evaluate("""(label) => { const b = [...document.querySelectorAll('.ant-popover:not(.ant-popover-hidden) button, button')]
                .filter(x => x.innerText.trim() === label).pop(); if (b) b.click(); }""", label)
        self.page.wait_for_timeout(2_000)
        if dlg.is_visible():
            self.page.keyboard.press("Escape")
            dlg.wait_for(state="hidden", timeout=10_000)       # fully closed, so the next call re-opens a fresh list

    def hold_current(self) -> int:
        """Click Hold Current Sale once; the Hold List badge afterwards."""
        self.page.get_by_role("button", name="Hold Current Sale").click()
        for _ in range(45):                      # a slow staging can take many seconds to clear the cart
            self.page.wait_for_timeout(1_000)
            if self.page.url.rstrip("/").endswith("/sale") and self.cart_count() == 0 and self.hold_count():
                break
        return self.hold_count()

    def clear_holds(self) -> None:
        """Delete every held sale (Hold List > Clear all > confirm)."""
        if not self.hold_count():
            return
        self.page.get_by_text("Hold List").first.click()
        self.page.get_by_role("button", name="Clear all").click(timeout=15_000)
        confirm = self.page.get_by_role("button", name=re.compile("Yes"))
        confirm.last.wait_for(state="visible", timeout=10_000)
        confirm.last.focus()
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(3_000)

    @allure.step("Sell {qty} {unit} of {product}")
    def sell(self, product: str, qty, unit: str = "pc") -> tuple[int | None, str]:
        self.open()
        self.add_line(product, qty, unit)
        self.go_to_checkout()
        return self.complete()
