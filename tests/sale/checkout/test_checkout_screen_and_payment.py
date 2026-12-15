"""Checkout cases not covered by test_checkout_calculations.py (CK-01, 11, 12, 14, 15, 18, 19, 21, 23, 24, 26, 27, 28, 29, 30, 31, 32).
CK-17 (card commission) is in test_checkout_card_commission.py.

Each test puts 1-2 pieces of TEST PRODUCT at Tk 50 in the cart and works on the checkout screen. Sales that are completed are real.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import json
import re

import allure
import pytest

from pages.sale.customer_page import unique_phone
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]


def _to_checkout(sale, qty=2, price=50, discount_pct=None):
    sale.open()
    sale.add_line(term(PRODUCT), qty, price=price, discount_pct=discount_pct, named=PRODUCT)
    sale.go_to_checkout()
    sale.page.wait_for_timeout(2_000)
    _switch_off_chips(sale.page)


def _switch_off_chips(page) -> None:
    """Card Commission, Cash Received and Note are kept with the server-held cart, not with its lines: deleting the lines leaves them on, and
    the next cart then starts with a locked CARD tender. Click every chip whose input is showing, so each test starts clean."""
    for placeholder, label in (("Enter card commission", "Card Commission"), ("Enter cash received amount here", "Cash Received"),
                               ("Type note here..", "Note")):
        if page.get_by_placeholder(placeholder).count():
            page.locator("main button:visible", has_text=label).first.click()
            page.wait_for_timeout(700)


OPTIONS = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"


def _open_method(page) -> list[str]:
    """Open the payment-method select (retrying while the screen re-renders) and return the options it offers."""
    select = page.locator("main .ant-select").filter(has_text=re.compile(r"^\s*(CASH|BANK|CARD|MFS)\s*$")).first
    try:
        select.wait_for(state="visible", timeout=60_000)
    except Exception:
        seen = [t.strip() for t in page.locator("main .ant-select").all_inner_texts()]
        raise AssertionError(f"no payment-method select on {page.url}: selects {seen}; page text {re.sub(chr(10), ' / ', page.locator('main').inner_text())[:200]!r}")
    for _ in range(4):
        try:
            select.click(timeout=10_000)
        except Exception:                                   # something covers it or the layout is still moving: open it as the user's mouse would
            select.locator(".ant-select-selector").dispatch_event("mousedown")
        try:
            page.locator(OPTIONS).first.wait_for(state="visible", timeout=4_000)
            return page.locator(OPTIONS).all_inner_texts()
        except Exception:
            page.keyboard.press("Escape")
            page.wait_for_timeout(800)
    return []


def _pick_method(checkout, method: str) -> None:
    page = checkout.page
    _open_method(page)
    page.locator(OPTIONS).filter(has_text=method).first.click()
    page.wait_for_timeout(500)


def _chip(checkout, label: str) -> None:
    checkout.page.locator("main button:visible", has_text=label).first.click()
    checkout.page.wait_for_timeout(700)


def _text(checkout) -> str:
    return re.sub(r"\s+", " ", checkout.page.locator("main").inner_text())


@allure.epic("Sale")
@allure.feature("Checkout")
class TestCheckoutScreen:

    @allure.story("TC-SALE-CK-01: the checkout summary shows items, total, final price, paid and due; General Discount and Round Off "
                  "are hidden while 0 (product-owner answer 15)")
    def test_summary_labels(self, sale, checkout):
        _to_checkout(sale)
        text = _text(checkout)
        for label in ("Total Items", "Total Price", "Final Price", "Total Paid", "Due"):
            assert label in text, f"{label!r} missing from the summary"
        summary = checkout.summary()
        assert summary["Total Price"] == pytest.approx(100.0) and summary["Final Price"] == pytest.approx(100.0)
        for row in ("General Discount", "Discount Amount", "Round Off"):            # optional rows: hidden, or shown only with a value
            assert summary.get(row, 0) == pytest.approx(0.0), f"{row} is {summary.get(row)} on a Tk 100 bill with no discount"

    @allure.story("TC-SALE-CK-15: the paid amount keeps two decimals and Paid + Due always equals the bill; a negative or 1e9 amount is refused")
    @allure.issue("BUG-SALE-024")
    def test_paid_boundaries(self, sale, checkout):
        _to_checkout(sale)
        problems = []
        for value in ("12.345", "-5", "1000000000"):
            checkout.paid_input.fill(value)
            sale.page.wait_for_timeout(1_000)
            s = checkout.summary()
            paid, due = s.get("Total Paid", float("nan")), s.get("Due", float("nan"))
            if abs(paid + due - 100.0) > 0.001:
                problems.append(f"{value!r}: paid {paid:g} + due {due:g} is not 100")
            if value != "12.345" and paid != 0 and paid == float(value):
                problems.append(f"{value!r} was accepted as the paid amount")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-CK-18: cash received above the bill shows the change to give back")
    def test_cash_received_change(self, sale, checkout):
        _to_checkout(sale)
        _pick_method(checkout, "CASH")
        field = sale.page.get_by_placeholder("Enter cash received amount here")
        _chip(checkout, "Cash Received")
        if not field.count():                        # the chip is a toggle that can start switched on
            _chip(checkout, "Cash Received")
        sale.page.get_by_placeholder("Enter cash received amount here").fill("200")
        sale.page.wait_for_timeout(1_200)
        assert re.search(r"Return Amount Tk 100(\.00)?", _text(checkout)), _text(checkout)[-400:]

    @allure.story("TC-SALE-CK-19: the walk-in customer detail is kept on the saved sale")
    @allure.issue("BUG-SALE-054")
    def test_walk_in_detail_saved(self, sale, checkout, sale_record, run_tag):
        _to_checkout(sale, qty=1)
        detail = f"QA walk-in {run_tag}"
        sale.page.get_by_placeholder("Enter walk in customer detail here").fill(detail)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        sale_record.open().open_details(0)
        assert detail in sale_record.details_text(), "the walk-in detail is not shown on the sale"

    @allure.story("TC-SALE-CK-30: the checkout note (150 characters) is kept on the saved sale")
    @allure.issue("BUG-SALE-054")
    def test_note_saved(self, sale, checkout, sale_record, run_tag):
        _to_checkout(sale, qty=1)
        _chip(checkout, "Note")
        note = f"QA note {run_tag}"
        sale.page.get_by_placeholder("Type note here..").fill(note)
        assert "0/150" not in _text(checkout) and re.search(r"\d+/150", _text(checkout))
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        sale_record.open().open_details(0)
        assert note in sale_record.details_text(), "the note is not shown on the sale"

    @allure.story("TC-SALE-CK-31: the checkout summary shows a line-discount row so that the figures add up")
    @allure.issue("BUG-SALE-044")
    def test_line_discount_row(self, sale, checkout):
        _to_checkout(sale, qty=2, discount_pct=10)
        summary_labels = _text(checkout).split("Total Items")[-1]
        assert re.search(r"line discount|item discount|product discount|discounts?\b", summary_labels.replace("General Discount", ""), re.I), \
            f"no line-discount row in the summary: {summary_labels[:300]}"

    @allure.story("TC-SALE-CK-32: Cash, Bank, Card and MFS are offered and each one completes a sale")
    @pytest.mark.parametrize("method", ["CASH", "BANK", "MFS"])
    def test_each_tender_completes(self, sale, checkout, sale_record, method):
        _to_checkout(sale, qty=1)
        offered = _open_method(sale.page)
        sale.page.keyboard.press("Escape")
        assert set(offered) >= {"CASH", "BANK", "CARD", "MFS"}, offered
        _pick_method(checkout, method)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        assert method in sale_record.open().top_row().raw, sale_record.top_row().raw

    @allure.story("TC-SALE-CK-16: a bill can be paid with two tenders (Tk 60 card + Tk 40 cash) and both are recorded on the sale")
    def test_split_payment(self, sale, checkout, sale_record):
        _to_checkout(sale)
        added = sale.page.evaluate("""() => {
            let a = document.querySelector('main input[placeholder="Enter paid amount"]');
            for (let i = 0; i < 8 && a; i++) { a = a.parentElement;
                const k = [...a.children].find(c => c.tagName === 'DIV' && c.children.length === 1 && c.firstElementChild.tagName.toLowerCase() === 'svg');
                if (k) { k.setAttribute('data-addpay', '1'); return true; } }
            return false; }""")
        assert added, "no control to add a second payment row"
        sale.page.locator("[data-addpay='1']").click()
        sale.page.wait_for_timeout(1_200)
        rows = sale.page.locator("main input[placeholder='Enter paid amount']")
        assert rows.count() == 2, "a second payment row was not added"
        rows.nth(0).fill("60")
        rows.nth(1).fill("40")
        sale.page.wait_for_timeout(1_000)
        methods = sale.page.locator("main .ant-select").filter(has_text=re.compile("^(CASH|BANK|CARD|MFS)$"))
        for index, method in ((0, "CARD"), (1, "CASH")):                    # both rows start on the last used method
            try:
                methods.nth(index).click(timeout=10_000)
            except Exception:
                methods.nth(index).locator(".ant-select-selector").dispatch_event("mousedown")
            sale.page.locator(OPTIONS).filter(has_text=method).last.click()
            sale.page.wait_for_timeout(600)
        assert checkout.summary()["Total Paid"] == pytest.approx(100.0) and checkout.summary()["Due"] == pytest.approx(0.0)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"{status} {body[:200]}"
        raw = sale_record.open().top_row().raw
        assert "CARD" in raw and "CASH" in raw, raw

    @allure.story("TC-SALE-CK-24: Quick Print ON creates the print frame, OFF does not")
    def test_quick_print_switch(self, sale, checkout):
        box = sale.page.locator("main input[type=checkbox]").first
        for wanted in (True, False):
            _to_checkout(sale, qty=1)
            box.set_checked(wanted, force=True)
            status, body = checkout.complete_once()
            assert status is not None and status < 300, f"{status} {body[:200]}"
            sale.page.wait_for_timeout(6_000)
            frames = sale.page.locator("iframe").count()
            assert (frames > 0) == wanted, f"Quick Print {'ON' if wanted else 'OFF'}: {frames} print frames"

    @allure.story("TC-SALE-CK-26: when the network drops during Complete Sale the cart is kept and the button works again")
    def test_network_failure_keeps_cart(self, sale, checkout):
        _to_checkout(sale, qty=1)
        sale.page.route("**/sales/create/**", lambda route: route.abort())
        try:
            checkout.complete_btn.click()
            sale.page.wait_for_timeout(5_000)
        finally:
            sale.page.unroute("**/sales/create/**")
        assert "sale-checkout" in sale.page.url and checkout.complete_btn.is_enabled(), "the checkout was lost or the button stayed disabled"
        assert checkout.summary()["Total Price"] == pytest.approx(50.0)

    @allure.story("TC-SALE-CK-27: reloading the checkout keeps the cart and Back returns to the POS")
    def test_reload_and_back(self, sale, checkout):
        _to_checkout(sale, qty=1)
        sale.page.reload()
        checkout.complete_btn.wait_for(state="visible", timeout=90_000)
        sale.page.wait_for_timeout(2_000)
        assert checkout.summary()["Total Price"] == pytest.approx(50.0)
        sale.page.go_back()
        sale.page.wait_for_url("**/sale", timeout=60_000)

    @allure.story("TC-SALE-CK-28: opening the checkout with an empty cart cannot complete a sale")
    def test_empty_cart_direct_url(self, sale, checkout):
        sale.page.goto("/sale-checkout")
        sale.page.wait_for_timeout(5_000)
        on_checkout = "sale-checkout" in sale.page.url
        assert not on_checkout or not checkout.complete_btn.is_enabled() or "empty" in _text(checkout).lower(), \
            f"the empty checkout offers Complete Sale ({sale.page.url})"

    @allure.story("TC-SALE-CK-29: paying more than the bill asks how to treat the excess (Excess Payment dialog)")
    def test_excess_payment_dialog(self, sale, checkout):
        _to_checkout(sale, qty=1)
        checkout.set_paid(80)
        checkout.complete_btn.click()
        sale.page.wait_for_timeout(2_500)
        assert sale.page.get_by_text("Profit & Sale").first.is_visible(), "no Excess Payment dialog for a payment above the bill"
        sale.page.keyboard.press("Escape")


@allure.epic("Sale")
@allure.feature("Checkout customers")
class TestCheckoutCustomers:

    @allure.story("TC-SALE-CK-11: a registered customer who pays part of the bill can settle the rest as 'Due & Sale'")
    def test_registered_underpay_due(self, sale, checkout, customers, run_tag):
        name = f"QA CK Due {run_tag}"
        customers.open().create(name)
        _to_checkout(sale)
        checkout.choose_customer(name)
        checkout.set_paid(40)
        checkout.complete_btn.click()
        status, body = checkout.settle("Due & Sale")
        assert status is not None and status < 300, f"{status} {body[:200]}"
        sale_body = json.loads(body)
        assert (sale_body["paidAmount"], sale_body["dueAmount"]) == (40, 60), sale_body
        assert customers.record(name)["balance"] == 60

    @allure.story("TC-SALE-CK-12: a registered customer who pays more than the bill can keep the excess as 'Advance & Sale'")
    def test_registered_overpay_advance(self, sale, checkout, customers, run_tag):
        name = f"QA CK Adv {run_tag}"
        customers.open().create(name)
        _to_checkout(sale)
        checkout.choose_customer(name)
        checkout.set_paid(150)
        checkout.complete_btn.click()
        status, body = checkout.settle("Advance & Sale")
        assert status is not None and status < 300, f"{status} {body[:200]}"
        assert customers.record(name)["balance"] == -50, "Tk 50 excess must become an Advance of 50"

    @allure.story("TC-SALE-CK-14: a walk-in who pays nothing can settle with 'Less & Sale' and the bill becomes 0")
    def test_paid_zero_walk_in(self, sale, checkout):
        _to_checkout(sale, qty=1)
        checkout.set_paid(0)
        checkout.complete_btn.click()
        status, body = checkout.settle("Less & Sale / Discount")
        assert status is not None and status < 300, f"{status} {body[:200]}"
        sale_body = json.loads(body)
        assert (sale_body["paidAmount"], sale_body["finalPrice"]) == (0, 0), sale_body

    @allure.story("TC-SALE-CK-21: the customer picker finds a customer by name and by phone and shows the balance and points")
    def test_customer_picker(self, sale, checkout):
        _to_checkout(sale, qty=1)
        by_name = checkout.choose_customer("Manik Hossain")
        assert "Manik Hossain" in by_name and re.search(r"Balance|Advance|Due", by_name), by_name
        sale.page.get_by_text("Walk in Customer", exact=True).first.click()
        sale.page.wait_for_timeout(1_000)
        by_phone = checkout.choose_customer("1521503629")
        assert "Manik Hossain" in _text(checkout) and "Previous Balance" in by_phone, by_phone

    @allure.story("TC-SALE-CK-23: a customer added from the checkout screen is saved and can be picked")
    def test_add_new_customer_from_checkout(self, sale, checkout, customers, run_tag):
        _to_checkout(sale, qty=1)
        sale.page.get_by_text("Add New Customer").first.click()
        customers.phone_input.wait_for(state="visible", timeout=15_000)
        sale.page.wait_for_timeout(900)
        name = f"QA CK New {run_tag}"
        customers.fill_add_form(name, unique_phone())
        status, _, text = customers.submit_add_form()
        assert status is not None and status < 300, text
        assert customers.record(name)["customerName"] == name
