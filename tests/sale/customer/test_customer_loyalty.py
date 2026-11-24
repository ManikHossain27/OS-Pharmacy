"""Customers (CU) and loyalty (LY) cases not covered by test_customer_flows.py / test_double_submit.py.

Customer values are read from the list API response (``CustomerPage.record``): balance (Due +, Advance -), loyaltyPoint,
totalOrders, totalSpent, discountPercentage. Loyalty tests use the loyalty member QA_LOYALTY_MEMBER (default "Manik Hossain") and save
the Loyalty Config from ``settings.loyalty`` (.env LOYALTY_*; amounts and expected points are derived from it), the ``loyalty_config``
fixture puts the old numbers back. Redeeming points sends an SMS OTP, so no test
redeems (LY-04/05/07 were done by hand with the owner's own phone). Sales are real 1-2 piece sales of TEST PRODUCT.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import math
import os

import allure
import pytest

from config import settings
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

MEMBER = os.getenv("QA_LOYALTY_MEMBER", "Manik Hossain")       # loyalty member added by the tester
EARN = settings.loyalty.as_dict()                                # the Loyalty Program Config the tests save
EARN_TK = settings.loyalty.earning                               # Tk per 1 point
LY_PIECE_PRICE = EARN_TK * 5.25                                  # 2 pieces = 10.5 x the rule (Tk 1,050 at Tk 100 = 1 point)
LY_EARNED = math.floor(2 * LY_PIECE_PRICE / EARN_TK)              # whole points: 10


def _return_top_sale(sale_record, sale_return, qty: int) -> None:
    sale_return.open_from_record(sale_record.open(), 0)
    sale_return.set_return_qty(0, qty).go_to_return_checkout()
    status, body = sale_return.complete_once()
    assert status is not None and status < 300, f"set-up return failed: {status} {body[:200]}"


def _set_loyalty(loyalty_config, **values) -> None:
    loyalty_config.open().set(**values)
    status, _, text = loyalty_config.save()
    assert status is not None and status < 300, f"Loyalty Config not saved: {text}"


@allure.epic("Sale")
@allure.feature("Customer")
class TestCustomerMore:

    @allure.story("TC-SALE-CU-02: the Add New Customer drawer has name, phone, discount and balance fields and loyalty Inactive")
    def test_add_form_layout(self, customers):
        customers.open().open_add_form()
        assert customers.name_input.is_visible() and customers.phone_input.is_visible()
        assert customers.balance_input.is_visible()
        assert customers.page.get_by_placeholder("Discount percentage (%)").is_visible()
        text = customers.page.locator("[role=dialog]:visible").last.inner_text()
        assert "Loyalty" in text and "Active" in text, text[:300]

    @allure.story("TC-SALE-CU-04: a customer with a Due opening balance and a discount is saved with those values")
    def test_full_customer_saved(self, customers, run_tag):
        name = f"QA CU Full {run_tag}"
        customers.open().create(name, balance=500, balance_type="Due", discount=5)
        rec = customers.record(name)
        assert rec["balance"] == 500 and rec["discountPercentage"] == 5 and rec["loyaltyMember"] is False, rec

    @allure.story("TC-SALE-CU-10: an Advance opening balance is stored as Advance (negative balance)")
    def test_advance_opening_balance(self, customers, run_tag):
        name = f"QA CU Adv {run_tag}"
        customers.open().create(name, balance=300, balance_type="Advance")
        assert customers.record(name)["balance"] == -300

    @allure.story("TC-SALE-CU-09: discount 0.01 and 100 are kept; 100.01 is not saved above 100")
    def test_discount_boundaries(self, customers, run_tag):
        saved = {}
        for label, value in (("lo", 0.01), ("hi", 100), ("over", 100.01)):
            name = f"QA CU Dsc{label} {run_tag}"
            customers.open().create(name, discount=value)
            saved[label] = customers.record(name)["discountPercentage"]
        assert saved["lo"] == pytest.approx(0.01) and saved["hi"] == 100 and saved["over"] <= 100, saved

    @allure.story("TC-SALE-CU-12: a cancelled Add New Customer drawer is empty when opened again")
    @allure.issue("BUG-SALE-027")
    def test_cancelled_form_does_not_keep_values(self, customers, run_tag):
        customers.open().open_add_form().fill_add_form(f"QA CU Keep {run_tag}", "1700000000")
        customers.close_form()
        customers.open_add_form()
        assert customers.name_input.input_value() == "", "the previous name is still in the reopened drawer"

    @allure.story("TC-SALE-CU-19: a payment on a customer with no balance becomes an Advance")
    def test_deposit_becomes_advance(self, customers, run_tag):
        name = f"QA CU Dep {run_tag}"
        customers.open().create(name)
        customers.open().search(name)
        customers.open_payment_form(name).fill_payment(200)
        status, _, text = customers.confirm_payment()
        assert status is not None and status < 300, text
        assert customers.record(name)["balance"] == -200

    @allure.story("TC-SALE-CU-27/25: the row menu offers View Details, Customer Ledger, Payment History, Edit and no Delete")
    def test_row_menu_items(self, customers, run_tag):
        name = f"QA CU Menu {run_tag}"
        customers.open().create(name)
        customers.open().search(name)
        customers.row(name).locator(".ant-dropdown-trigger, button").last.click()
        items = customers.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").all_inner_texts()
        joined = " | ".join(items)
        for wanted in ("View Details", "Customer Ledger", "Payment History", "Edit"):
            assert wanted in joined, f"{wanted!r} missing from the row menu: {joined}"
        assert "delete" not in joined.lower(), f"a Delete action is offered: {joined}"

    @allure.story("TC-SALE-CU-26: View Details shows the selected customer's own data")
    @allure.issue("BUG-SALE-006")
    def test_view_details_shows_own_data(self, customers):
        customers.open().search(MEMBER)
        customers.row(MEMBER).locator(".ant-dropdown-trigger, button").last.click()
        customers.page.locator(".ant-dropdown:not(.ant-dropdown-hidden) li").filter(has_text="View Details").first.click()
        customers.page.wait_for_timeout(4_000)
        text = customers.page.locator("[role=dialog]:visible").last.inner_text()
        assert MEMBER in text and "Nusrat" not in text, f"View Details shows another customer: {text[:300]!r}"

    @allure.story("TC-SALE-CU-28: the list row agrees with the API record (name, phone, orders)")
    def test_list_row_matches_api(self, customers):
        rec = customers.record(MEMBER)
        row_text = customers.row(MEMBER).inner_text().replace("\n", " ")
        assert rec["phoneNumber"].replace("+880", "") in row_text.replace(" ", "").replace("-", "") or rec["phoneNumber"] in row_text, row_text
        assert str(rec["totalOrders"]) in row_text, f"orders {rec['totalOrders']} not in the row: {row_text}"

    @allure.story("TC-SALE-CU-24: Total Orders and Total Spent follow a sale and a return")
    @allure.issue("BUG-SALE-026")
    def test_orders_and_spent_follow_sale_and_return(self, customers, sale, checkout, sale_record, sale_return, run_tag, default_config):
        name = f"QA CU Spent {run_tag}"
        customers.open().create(name)
        sell(sale, checkout, qty=2, customer=name)                     # Tk 100
        rec = customers.record(name)
        assert (rec["totalOrders"], rec["totalSpent"]) == (1, 100), rec
        _return_top_sale(sale_record, sale_return, qty=1)              # Tk 50 back
        rec = customers.record(name)
        assert rec["totalSpent"] == 50, f"Total Spent after returning Tk 50 of Tk 100 is {rec['totalSpent']}"


@allure.epic("Sale")
@allure.feature("Loyalty")
class TestLoyalty:

    @allure.story("TC-SALE-LY-01: a loyalty member earns floor(amount / earning rule) points (10.5 x the rule earns 10)")
    def test_member_earns_points(self, customers, sale, checkout, loyalty_config, default_config):
        _set_loyalty(loyalty_config, **EARN)
        before = customers.record(MEMBER)["loyaltyPoint"]
        sell(sale, checkout, qty=2, price=LY_PIECE_PRICE, customer=MEMBER)
        assert customers.record(MEMBER)["loyaltyPoint"] == before + LY_EARNED

    @allure.story("TC-SALE-LY-02: a walk-in checkout has no loyalty section")
    def test_walk_in_has_no_loyalty(self, sale, checkout, default_config):
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.page.wait_for_timeout(2_000)
        assert "loyalty" not in checkout.page.locator("main").inner_text().lower()

    @allure.story("TC-SALE-LY-03: a customer who is not a loyalty member earns no points")
    def test_non_member_earns_nothing(self, customers, sale, checkout, loyalty_config, run_tag, default_config):
        _set_loyalty(loyalty_config, **EARN)
        name = f"QA LY Non {run_tag}"
        customers.open().create(name)
        sell(sale, checkout, qty=2, price=LY_PIECE_PRICE, customer=name)
        assert customers.record(name)["loyaltyPoint"] == 0

    @allure.story("TC-SALE-LY-06: below the minimum redemption the Apply Loyalty Points button is not offered")
    def test_below_minimum_hides_apply(self, customers, sale, checkout, loyalty_config, default_config):
        balance = customers.record(MEMBER)["loyaltyPoint"]
        minimum = int(balance) + 1                                     # a minimum just above what the member has
        _set_loyalty(loyalty_config, **{**EARN, "min_redeem": minimum, "max_redeem": minimum + settings.loyalty.max_redeem})
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.choose_customer(MEMBER)
        assert checkout.page.get_by_text("Apply Max Loyalty Points").count() == 0, "Apply is offered below the minimum redemption"

    @allure.story("TC-SALE-LY-10: returning a whole loyalty sale takes the earned points back")
    @allure.issue("BUG-SALE-026")
    def test_full_return_reverses_points(self, customers, sale, checkout, sale_record, sale_return, loyalty_config, default_config):
        _set_loyalty(loyalty_config, **EARN)
        before = customers.record(MEMBER)["loyaltyPoint"]
        sell(sale, checkout, qty=2, price=LY_PIECE_PRICE, customer=MEMBER)
        assert customers.record(MEMBER)["loyaltyPoint"] == before + LY_EARNED, f"set-up: the sale did not earn {LY_EARNED} points"
        _return_top_sale(sale_record, sale_return, qty=2)
        assert customers.record(MEMBER)["loyaltyPoint"] == before, "the points of a fully returned sale were kept"
