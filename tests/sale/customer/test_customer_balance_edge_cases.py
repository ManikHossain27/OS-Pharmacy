"""Customer balance edge cases (TC-SALE-CU-29..34): payments at the boundaries, sales that move a balance across zero, and the
balance after a cancel, a return and an edit of a registered customer's sale.

Each test creates a fresh ``QA CE ...`` customer with a known opening balance and reads the signed balance (Due +, Advance -) from the
customers API and the Customer List cell. Sales are TEST PRODUCT at Tk 50 a piece.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import time

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]


def _customer(customers, run_tag: str, label: str, balance=None, kind: str = "Due") -> str:
    name = f"QA CE {label} {run_tag}-{time.time_ns() // 1_000_000 % 100000:05d}"
    customers.open().create(name, balance=balance, balance_type=kind)
    return name


def _balance(customers, name: str, expected: float, wait: int = 30) -> float:
    value = float("nan")
    for _ in range(max(1, wait // 5)):
        value = customers.record(name)["balance"]
        if abs(value - expected) < 0.005:
            break
        customers.page.wait_for_timeout(3_000)
    return value


def _sell(sale, checkout, name: str, qty: int, paid, option: str | None) -> None:
    sale.open()
    sale.add_line(term(PRODUCT), qty, price=50, named=PRODUCT)
    sale.go_to_checkout()
    checkout.choose_customer(name)
    checkout.set_paid(paid)
    if option is None:
        status, body = checkout.complete_once()
    else:
        checkout.complete_btn.click()
        checkout.page.wait_for_timeout(2_000)
        status, body = checkout.settle(option)
    assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"


def _row_of(sale_record, name: str) -> int:
    sale_record.open()
    for i in range(min(sale_record.row_count(), 10)):
        if name in sale_record.row(i).raw:
            return i
    raise AssertionError(f"no Sale Record row for {name}")


@allure.epic("Sale")
@allure.feature("Customer balance")
class TestCustomerBalanceEdgeCases:

    @allure.story("TC-SALE-CU-29: a customer payment of 0 or a negative amount is refused; Tk 0.01 is recorded exactly")
    def test_payment_amount_boundaries(self, customers, run_tag):
        name = _customer(customers, run_tag, "Pay", 100, "Due")
        problems = []
        for amount in (0, -10):
            customers.open().search(name)
            customers.open_payment_form(name).fill_payment(amount)
            status, body, text = customers.confirm_payment()
            if status is not None and status < 300:
                problems.append(f"a payment of {amount} was accepted ({body[:120]!r})")
            customers.page.keyboard.press("Escape")
        after_invalid = customers.record(name)["balance"]
        if after_invalid != pytest.approx(100.0):
            problems.append(f"after the refused payments the Due is {after_invalid:g}, not 100")
        customers.open().search(name)
        customers.open_payment_form(name).fill_payment(0.01)
        status, body, text = customers.confirm_payment()
        if status is None or status >= 300:
            problems.append(f"a payment of Tk 0.01 was refused: {status} {text}")
        else:
            got = _balance(customers, name, 99.99)
            if got != pytest.approx(99.99, abs=0.001):
                problems.append(f"after paying Tk 0.01 on a Due of 100 the balance is {got}, expected 99.99")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-CU-30: an Advance of Tk 100 and a Tk 150 sale paid 0 (Due & Sale) leaves a Due of Tk 50")
    def test_sale_larger_than_the_advance_crosses_into_due(self, sale, checkout, customers, run_tag, default_config):
        name = _customer(customers, run_tag, "AdvX", 100, "Advance")
        _sell(sale, checkout, name, qty=3, paid=0, option="Due & Sale")
        got = _balance(customers, name, 50.0)
        assert got == pytest.approx(50.0), f"Advance 100 - bill 150 should leave Due 50 (+50); the API says {got:g}"
        assert customers.balance(name) == pytest.approx(50.0), f"the Customer List cell shows {customers.balance(name):g}"

    @allure.story("TC-SALE-CU-31: a Due of Tk 100 and a Tk 50 sale paid Tk 200 (Advance & Sale) leaves an Advance of Tk 50")
    def test_overpayment_crosses_into_advance(self, sale, checkout, customers, run_tag, default_config):
        name = _customer(customers, run_tag, "DueX", 100, "Due")
        _sell(sale, checkout, name, qty=1, paid=200, option="Advance & Sale")
        got = _balance(customers, name, -50.0)
        assert got == pytest.approx(-50.0), f"Due 100 + bill 50 - paid 200 should leave Advance 50 (-50); the API says {got:g}"
        assert customers.balance(name) == pytest.approx(-50.0), f"the Customer List cell shows {customers.balance(name):g}"

    @allure.story("TC-SALE-CU-32: cancelling a Due & Sale (Tk 50 bill, paid 20) takes the Tk 30 Due off the customer again")
    def test_cancel_restores_the_balance(self, sale, checkout, customers, sale_record, run_tag, default_config):
        name = _customer(customers, run_tag, "Cxl")
        _sell(sale, checkout, name, qty=1, paid=20, option="Due & Sale")
        assert _balance(customers, name, 30.0) == pytest.approx(30.0), "set-up: the sale did not leave a Due of 30"
        toast = sale_record.cancel_row(_row_of(sale_record, name))
        got = _balance(customers, name, 0.0)
        assert got == pytest.approx(0.0), f"after cancelling the sale the customer still has {got:g} (toast {toast!r})"

    @allure.story("TC-SALE-CU-33: returning 1 of 2 pcs of an unpaid Tk 100 sale reduces the customer's Due from 100 to 50")
    @allure.issue("BUG-SALE-059")
    def test_return_reduces_the_due(self, sale, checkout, customers, sale_record, sale_return, run_tag, default_config):
        name = _customer(customers, run_tag, "Ret")
        _sell(sale, checkout, name, qty=2, paid=0, option="Due & Sale")
        assert _balance(customers, name, 100.0) == pytest.approx(100.0), "set-up: the sale did not leave a Due of 100"
        sale_return.open_from_record(sale_record, _row_of(sale_record, name))
        sale_return.set_return_qty(0, 1).go_to_return_checkout()
        status, body = sale_return.complete_once()
        assert status is not None and status < 300, f"return failed: {status} {body[:200]}"
        got = _balance(customers, name, 50.0)
        assert got == pytest.approx(50.0), f"the Tk 50 refund on an unpaid sale should cut the Due to 50; the API says {got:g}"

    @allure.story("TC-SALE-CU-34: editing an unpaid 2 pc sale (Due 100) down to 1 pc cuts the customer's Due to 50")
    def test_edit_moves_the_due(self, sale, checkout, customers, sale_record, run_tag, default_config):
        name = _customer(customers, run_tag, "Edt")
        _sell(sale, checkout, name, qty=2, paid=0, option="Due & Sale")
        assert _balance(customers, name, 100.0) == pytest.approx(100.0), "set-up: the sale did not leave a Due of 100"
        toast = sale_record.edit_first_line_qty(_row_of(sale_record, name), 1, settle=("Due & Sale", "Advance & Sale"))
        got = _balance(customers, name, 50.0)
        assert got == pytest.approx(50.0), f"after editing the sale to Tk 50 the customer owes {got:g}, expected 50 (toast {toast!r})"
