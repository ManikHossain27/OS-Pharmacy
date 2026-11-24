"""Sale Checkout (route /sale-checkout): summary figures, overall discount, paid amount and Complete Sale.

Reuses SalePage for the cart; this page object only adds what the checkout screen offers. The summary block at the bottom of
the screen reads: Total Items, Total Price, Line Discount, General Discount, [Card Commission], Round Off, Final Price, Total Paid, Due
(older builds showed one 'Discount Amount' row: ``summary()`` keeps that key as an alias of the General Discount row).
"""
from __future__ import annotations

import re

import allure

from pages.common.base_page import BasePage

LABELS = ("Total Price", "Line Discount", "General Discount", "Discount Amount", "Card Commission", "Round Off", "Final Price", "Total Paid", "Due")
OPTIONS = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"
TENDERS = re.compile(r"^\s*(CASH|BANK|CARD|MFS)\s*$")
# the toggle chips above the payment rows whose input stays on the server-held cart until switched off: (placeholder, chip label)
CHIPS = (("Enter card commission", "Card Commission"), ("Enter cash received amount here", "Cash Received"), ("Type note here..", "Note"))


def _money(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", (text or "").replace("Tk", "").replace(" ", ""))
    return float(m.group().replace(",", "")) if m else float("nan")


class SaleCheckoutPage(BasePage):
    ROUTE = "/sale-checkout"

    def __init__(self, page):
        super().__init__(page)
        self.discount_input = page.get_by_placeholder("Enter discount")
        self.paid_input = page.get_by_placeholder("Enter paid amount").first
        self.complete_btn = page.get_by_role("button", name="Complete Sale")

    def summary(self) -> dict[str, float]:
        """The summary block as numbers, e.g. {'Total Price': 170.0, 'Discount Amount': 16.0, 'Final Price': 144.0, ...}."""
        lines = [ln.strip() for ln in self.page.locator("main").inner_text().splitlines() if ln.strip()]
        start = max(i for i, ln in enumerate(lines) if ln == "Total Items")
        out: dict[str, float] = {}
        for i in range(start, len(lines) - 1):
            if lines[i] in LABELS and lines[i] not in out:
                out[lines[i]] = _money(lines[i + 1])
        if "General Discount" in out and "Discount Amount" not in out:
            out["Discount Amount"] = out["General Discount"]       # the overall (general) discount, called Discount Amount in older builds
        return out

    def balances(self) -> dict:
        """The customer panel's balances as signed numbers (Due positive, Advance negative): {'previous': x, 'new': y, 'labels': (..)}.
        The panel reads 'Previous Balance (Due|Adv.) Tk n  New Balance (Due|Adv.) Tk m'; an empty dict when no customer is chosen."""
        text = re.sub(r"\s+", " ", self.page.locator("main").inner_text())
        m = re.search(r"Previous Balance \((\w+)\.?\) Tk ([\d,]+(?:\.\d+)?) New Balance \((\w+)\.?\) Tk ([\d,]+(?:\.\d+)?)", text)
        if not m:
            return {}

        def signed(label: str, amount: str) -> float:
            value = float(amount.replace(",", ""))
            return value if label.lower().startswith("due") else -value

        return {"previous": signed(m.group(1), m.group(2)), "new": signed(m.group(3), m.group(4)), "labels": (m.group(1), m.group(3))}

    def set_overall_discount(self, value, unit: str = "%") -> "SaleCheckoutPage":
        """Overall discount; ``unit`` is '%' (default) or 'Tk'."""
        if unit != "%":
            select = self.page.locator("main .ant-select").filter(has_text="%").first
            select.click()
            self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text=unit).first.click()
        self.discount_input.fill(str(value))
        self.page.wait_for_timeout(1_200)
        return self

    def choose_customer(self, name: str) -> str:
        """Choose Customer > search > pick; returns the customer panel text (Previous / New Balance, Loyalty Points)."""
        self.page.get_by_text("Choose Customer", exact=True).first.click()
        box = self.page.locator("main .ant-select-input[role=combobox]").first
        box.wait_for(state="visible", timeout=15_000)
        box.click()
        self.page.keyboard.type(name, delay=40)
        option = self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text=name).first
        option.wait_for(state="visible", timeout=30_000)
        option.click()
        self.page.wait_for_timeout(3_000)
        text = self.page.locator("main").inner_text().replace("\n", " | ")
        return text[text.index(name):text.index(name) + 330]

    # ------------------------------------------------------------------ loyalty redemption
    def apply_max_loyalty(self) -> bool:
        """Click "Apply Max Loyalty Points"; True when an OTP dialog opened (redemption needs the code SMSed to the customer)."""
        self.page.get_by_text("Apply Max Loyalty Points").first.click()
        self.page.wait_for_timeout(3_000)
        dialog = self.page.locator("[role=dialog]:visible").filter(has_text=re.compile("OTP|verif", re.I))
        return dialog.count() > 0

    def wait_for_otp_done(self, timeout: int = 180_000) -> None:
        """Wait until the OTP dialog is closed (in a headed run the tester types the code the customer received)."""
        self.page.locator("[role=dialog]:visible").filter(has_text=re.compile("OTP|verif", re.I)).first.wait_for(
            state="hidden", timeout=timeout)
        self.page.wait_for_timeout(2_000)

    def loyalty_state(self) -> dict:
        """{'applied': points shown as "N points applied" (None if no line), 'available': N of "Loyalty Points (N available)",
        'discount': the summary's Loyalty Discount (0 when there is no row)}."""
        text = self.page.locator("main").inner_text()
        applied = re.search(r"([\d,.]+)\s*points?\s*applied", text, re.I)
        available = re.search(r"Loyalty Points\s*\(\s*([\d,.]+)\s*available\s*\)", text, re.I)
        discount = self.summary().get("Loyalty Discount", 0.0)
        return {"applied": float(applied.group(1).replace(",", "")) if applied else None,
                "available": float(available.group(1).replace(",", "")) if available else None,
                "discount": 0.0 if discount != discount else discount}

    def set_paid(self, amount) -> "SaleCheckoutPage":
        self.paid_input.fill(str(amount))
        self.page.wait_for_timeout(800)
        return self

    # ------------------------------------------------------------------ tenders, card commission
    @property
    def paid_rows(self):
        return self.page.locator("main input[placeholder='Enter paid amount']")

    @property
    def tender_selects(self):
        return self.page.locator("main .ant-select").filter(has_text=TENDERS)

    def tenders(self) -> list[tuple[str, str]]:
        """[(method, amount typed)] of every payment row."""
        methods = [t.strip() for t in self.tender_selects.all_inner_texts()]
        return [(m, self.paid_rows.nth(i).input_value()) for i, m in enumerate(methods)]

    @allure.step("Add a payment row")
    def add_payment_row(self) -> "SaleCheckoutPage":
        """The '+' next to the paid amount is an unnamed svg in a div: tag it from the input and click it."""
        before = self.paid_rows.count()
        found = self.page.evaluate("""() => {
            let a = document.querySelector('main input[placeholder="Enter paid amount"]');
            for (let i = 0; i < 8 && a; i++) { a = a.parentElement;
                const k = [...a.children].find(c => c.tagName === 'DIV' && c.children.length === 1 && c.firstElementChild.tagName.toLowerCase() === 'svg');
                if (k) { k.setAttribute('data-addpay', '1'); return true; } }
            return false; }""")
        assert found, "no control to add a payment row"
        self.page.locator("[data-addpay='1']").first.click()
        self.page.wait_for_function("n => document.querySelectorAll('main input[placeholder=\"Enter paid amount\"]').length > n", arg=before,
                                    timeout=15_000)
        return self

    @allure.step("Payment row {index}: {method}")
    def set_tender(self, index: int, method: str) -> "SaleCheckoutPage":
        select = self.tender_selects.nth(index)
        if select.count() and select.inner_text().strip() == method:
            return self
        def chosen() -> bool:
            return select.inner_text().strip() == method

        for attempt in range(4):
            try:
                if attempt % 2 == 0:                       # the mouse, as a user would
                    try:
                        select.click(timeout=10_000)
                    except Exception:                      # covered or still moving: open it as the user's mouse would
                        select.locator(".ant-select-selector").dispatch_event("mousedown", timeout=5_000)
                    self.page.locator(OPTIONS).filter(has_text=method).last.click(timeout=4_000)
                else:                                      # the keyboard: the dropdown closes when the window loses focus (two
                    box = select.locator("input")          # headed browsers side by side), typing + Enter does not need it open long
                    box.focus(timeout=5_000)
                    box.press("Control+a")
                    box.type(method, delay=30)
                    self.page.locator(OPTIONS).filter(has_text=method).first.wait_for(state="visible", timeout=4_000)
                    box.press("Enter")
                self.page.wait_for_timeout(600)
                if chosen():
                    return self
            except Exception:                              # disabled, gone or did not open
                pass
            self.page.keyboard.press("Escape")
            self.page.wait_for_timeout(800)
        disabled = select.count() and "ant-select-disabled" in (select.get_attribute("class") or "")
        raise AssertionError(f"payment row {index}: could not choose {method} ({'the select is disabled; ' if disabled else ''}rows {self.tenders()})")

    @allure.step("Card Commission {pct} %")
    def set_card_commission(self, pct) -> "SaleCheckoutPage":
        box = self.page.get_by_placeholder("Enter card commission")
        if not box.count():
            self.page.locator("main button:visible", has_text="Card Commission").first.click()
            box.wait_for(state="visible", timeout=10_000)
        box.fill(str(pct))
        self.page.wait_for_timeout(1_500)
        return self

    def switch_off_chips(self) -> None:
        """Card Commission, Cash Received and Note stay on the server-held cart (and lock the next cart to CARD): switch each off."""
        for placeholder, label in CHIPS:
            if self.page.get_by_placeholder(placeholder).count():
                self.page.locator("main button:visible", has_text=label).first.click()
                self.page.wait_for_timeout(700)

    @allure.step("Settle the payment difference: {choice}")
    def settle(self, choice: str) -> tuple[int | None, str]:
        """Click an option of the Excess Payment / Payment Shortfall dialog ('Profit & Sale', 'Advance & Sale',
        'Less & Sale / Discount', 'Due & Sale'); (status, body) of the sale POST."""
        with self.page.expect_response(lambda r: r.request.method == "POST" and "/sales/create/" in r.url,
                                       timeout=30_000) as info:
            self.page.get_by_text(choice).first.click()
        return info.value.status, info.value.text()

    def toast(self) -> str:
        return " | ".join(self.toast_messages())

    @allure.step("Complete Sale (single click)")
    def complete_once(self) -> tuple[int | None, str]:
        """(status, body) of the sale POST; None when no request was sent (e.g. a settlement dialog opened)."""
        try:
            with self.page.expect_response(lambda r: r.request.method == "POST" and "/sales/create/" in r.url,
                                           timeout=90_000) as info:
                self.complete_btn.click()
            return info.value.status, info.value.text()
        except Exception:
            return None, ""

    @allure.step("Complete Sale (double click)")
    def complete_double_click(self) -> list[int]:
        """Statuses of every POST sales/create seen within 10 s of a rapid double click."""
        seen: list[int] = []

        def _on(resp) -> None:
            if resp.request.method == "POST" and "/sales/create/" in resp.url:
                seen.append(resp.status)

        self.page.on("response", _on)
        try:
            self.complete_btn.dblclick()
            self.page.wait_for_timeout(10_000)
        finally:
            self.page.remove_listener("response", _on)
        return seen
