"""Sale Record row actions (SR-08, SR-09, SR-17, SR-18, NF-04): edit to quantity 0, Pay Due, payment voucher, read-only edit history, audit trail.

Sales are 2 pcs of TEST PRODUCT at Tk 50. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today.
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from config.settings import settings
from pages.sale.customer_page import unique_phone
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale
from pages.sale.sale_edit_history_page import history
from pages.sale.sale_edit_page import SaleApi

pytestmark = [pytest.mark.sale, pytest.mark.regression]

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"


def _history_text(sale_record) -> str:
    sale_record.open_row_action(0, "Sale Edit History")
    sale_record.page.get_by_text("Total Changes").first.wait_for(timeout=60_000)
    sale_record.page.wait_for_timeout(2_000)
    return re.sub(r"\s+", " ", sale_record.page.locator("[role=dialog]:visible").last.inner_text())


@allure.epic("Sale")
@allure.feature("Sale Record actions")
class TestSaleRecordActions:

    @allure.story("TC-SALE-SR-08: editing a sale to quantity 0 is refused and the bill is unchanged")
    @allure.issue("BUG-SALE-062")
    def test_edit_to_zero_quantity(self, sale, checkout, sale_record, default_config):
        make_sale(sale, checkout, qty=2, price=50)
        old = sale_record.open().top_row()
        sale_record.edit_first_line_qty(0, 0)                   # an error here is a test failure, not a pass (it used to be swallowed)
        sale_record.open()
        now = sale_record.top_row()
        assert now.sale_id == old.sale_id and now.bill == old.bill, \
            f"{old.sale_id}: bill {old.bill} -> {now.bill} after editing the quantity to 0 ({now.raw})"

    @allure.story("TC-SALE-SR-09: Pay Due reduces the sale's Due and the customer's balance; paying the rest makes the sale Paid")
    def test_pay_due(self, sale, checkout, sale_record, customers, run_tag, default_config):
        name = f"QA SR Due {run_tag}"
        customers.open().create(name)
        make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
        for amount, status, balance in ((30, "Due", 30), (30, "Paid", 0)):
            sale_record.open().open_row_action(0, "Pay Due")
            customers.fill_payment(amount, "CASH")
            code, _, text = customers.confirm_payment()
            assert code is not None and code < 300, text
            top = sale_record.open().top_row()
            assert top.status == status, top.raw
            assert customers.record(name)["balance"] == balance

    @allure.story("TC-SALE-SR-18: collecting a due payment offers a payment voucher to print")
    @allure.issue("BUG-SALE-049")
    def test_pay_due_offers_voucher(self, sale, checkout, sale_record, customers, run_tag, default_config):
        name = f"QA SR Vch {run_tag}"
        customers.open().create(name)
        make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")
        sale_record.open().open_row_action(0, "Pay Due")
        customers.fill_payment(10, "CASH")
        code, _, text = customers.confirm_payment()
        assert code is not None and code < 300, text
        sale_record.page.wait_for_timeout(5_000)
        offered = sale_record.page.locator("iframe").count() or sale_record.page.get_by_role(
            "button", name=re.compile("print|voucher", re.I)).count()
        assert offered, "no payment voucher (print frame or Print / Voucher button) after collecting a due payment"

    @allure.story("TC-SALE-SR-17: Sale Edit History has no control to edit or delete an entry")
    def test_edit_history_is_read_only(self, sale, checkout, sale_record, default_config):
        make_sale(sale, checkout, qty=2, price=50)
        sale_record.open().edit_first_line_qty(0, 1)
        sale_record.open()
        _history_text(sale_record)
        controls = sale_record.page.locator("[role=dialog]:visible").last.locator("button, [role=button]")
        labels = [(controls.nth(i).inner_text() + " " + (controls.nth(i).get_attribute("aria-label") or "")).strip().lower()
                  for i in range(controls.count())]
        assert not [l for l in labels if re.search(r"edit|delete|remove|trash", l)], labels

    @allure.story("TC-SALE-NF-04: an edited sale leaves an audit entry with who (the signed-in user), when (the time of the edit) and what "
                  "changed (Field / From / To)")
    def test_audit_trail_after_edit(self, page, sale, checkout, sale_record, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        t0 = time.time() * 1000
        sale_record.open().edit_first_line_qty(0, 1)
        t1 = time.time() * 1000
        sale_record.open()
        text = _history_text(sale_record)
        assert re.search(r"Total Changes 1\b", text), text[:300]
        entries = history(SaleApi(page), pk)
        assert len(entries) == 1, entries
        who, when, what = entries[0]["changedBy"], entries[0]["changedAt"], entries[0]["changes"]
        assert (who.get("email") or "").lower() == settings.login_phone.lower() and who.get("name") and f"by {who['name']}" in text,             f"who: {who}, drawer {text[:200]!r}"
        assert t0 - 300_000 <= when <= t1 + 300_000, f"when: {when} outside {t0:.0f}..{t1:.0f}"
        assert what and all(c.get("fieldName") for c in what) and any(c["fieldName"] == "Product 1" for c in what), f"what: {what}"


