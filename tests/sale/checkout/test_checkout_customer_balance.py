"""The registered customer's balance at checkout against the Customer List (TC-SALE-CK-38..40).

A customer is created with an opening balance of Advance Tk 100, Due Tk 100 or none. Checkout must show that same balance, with the right
label (Due or Adv.), as "Previous Balance"; its "New Balance" preview must follow  previous + bill - paid  (Due positive, Advance negative);
and after the sale the Customer List and the customers API must show the balance the preview promised. The sales are 1 pc of TEST PRODUCT
at Tk 50 to a fresh ``QA CB ...`` customer. Settlements: exact payment, 'Due & Sale' (part payment), 'Advance & Sale' (overpayment) and
'Less & Sale / Discount' (the bill is cut to the payment, so the balance does not move).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import json
import time

import allure
import pytest

from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term

pytestmark = [pytest.mark.sale, pytest.mark.regression]

BILL = 50
# state -> (opening balance, balance type, signed balance as the Customer List shows it: Due positive, Advance negative)
STATES = {"advance-100": (100, "Advance", -100.0), "due-100": (100, "Due", 100.0), "zero": (None, "Due", 0.0)}


def _customer(customers, run_tag: str, state: str) -> tuple[str, float]:
    amount, kind, signed = STATES[state]
    name = f"QA CB {state} {run_tag}-{time.time_ns() // 1_000_000 % 100000:05d}"        # unique: lookups and the picker take the first match
    customers.open().create(name, balance=amount, balance_type=kind)
    return name, signed


def _to_checkout(sale, checkout, name: str):
    sale.open()
    sale.add_line(term(PRODUCT), 1, price=BILL, named=PRODUCT)
    sale.go_to_checkout()
    checkout.choose_customer(name)
    checkout.page.wait_for_timeout(1_500)


def _list_balance(customers, name: str, expected: float, wait: int = 40) -> float:
    """The customer's signed balance from the Customer List (the lists can lag a few seconds behind a sale)."""
    value = float("nan")
    for _ in range(wait // 5):
        value = customers.open().record(name)["balance"]
        if abs(value - expected) < 0.5:
            break
        customers.page.wait_for_timeout(3_000)
    return value


@allure.epic("Sale")
@allure.feature("Checkout customer balance")
class TestCheckoutShowsTheCustomerBalance:

    @allure.story("TC-SALE-CK-38: checkout shows the customer's balance as the Customer List does - Advance as Adv., Due as Due, none as zero")
    @allure.issue("BUG-SALE-017")
    @pytest.mark.parametrize("state", list(STATES), ids=list(STATES))
    def test_previous_balance_equals_the_customer_list(self, sale, checkout, customers, run_tag, state):
        name, signed = _customer(customers, run_tag, state)
        assert customers.record(name)["balance"] == signed, "set-up: the customer was not created with the intended balance"
        assert customers.balance(name) == signed, f"the Customer List cell shows {customers.balance(name):g}, the API {signed:g}"
        _to_checkout(sale, checkout, name)
        panel = checkout.balances()
        assert panel, "the checkout customer panel shows no Previous / New Balance"
        assert panel["previous"] == pytest.approx(signed), \
            f"{state}: the Customer List says {signed:g} (Due +, Advance -), checkout shows Previous Balance {panel['previous']:g} as {panel['labels'][0]}"

    @allure.story("TC-SALE-CK-39: the New Balance preview follows previous + bill - paid for every payment the customer could make")
    @pytest.mark.parametrize("state", list(STATES), ids=list(STATES))
    def test_new_balance_preview(self, sale, checkout, customers, run_tag, state):
        name, signed = _customer(customers, run_tag, state)
        _to_checkout(sale, checkout, name)
        problems = []
        for paid in (0, 20, 50, 80, 150):
            checkout.set_paid(paid)
            checkout.page.wait_for_timeout(1_200)
            panel = checkout.balances()
            expected = signed + BILL - paid
            if not panel or abs(panel["new"] - expected) > 0.01:
                problems.append(f"paid {paid}: preview {panel.get('new') if panel else None}, expected {expected:g} ({panel.get('labels') if panel else ''})")
        assert not problems, f"{state} (previous {signed:g}): " + "; ".join(problems)


# state, paid, settlement option (None = exact payment, no dialog), expected signed balance after the sale
SALES = [
    ("advance-100", 50, None, -100.0),
    ("advance-100", 0, "Due & Sale", -50.0),
    ("advance-100", 20, "Due & Sale", -70.0),
    ("advance-100", 20, "Less & Sale / Discount", -100.0),
    ("advance-100", 100, "Advance & Sale", -150.0),
    ("due-100", 50, None, 100.0),
    ("due-100", 20, "Due & Sale", 130.0),
    ("due-100", 80, "Advance & Sale", 70.0),
    ("due-100", 20, "Less & Sale / Discount", 100.0),
    ("zero", 50, None, 0.0),
    ("zero", 20, "Due & Sale", 30.0),
    ("zero", 80, "Advance & Sale", -30.0),
    ("zero", 20, "Less & Sale / Discount", 0.0),
]


@allure.epic("Sale")
@allure.feature("Checkout customer balance")
class TestBalanceAfterTheSale:

    @allure.story("TC-SALE-CK-40: after a sale the Customer List and the API show the balance the settlement should leave")
    @pytest.mark.parametrize("state,paid,option,expected", SALES,
                             ids=[f"{s}-paid{p}-{(o or 'exact').split(' ')[0].lower()}" for s, p, o, _ in SALES])
    def test_balance_after_the_sale(self, sale, checkout, customers, run_tag, state, paid, option, expected):
        name, signed = _customer(customers, run_tag, state)
        _to_checkout(sale, checkout, name)
        checkout.set_paid(paid)
        checkout.page.wait_for_timeout(1_000)
        preview = checkout.balances()
        if option is None:
            status, raw = checkout.complete_once()
        else:
            checkout.complete_btn.click()
            checkout.page.wait_for_timeout(2_000)
            status, raw = checkout.settle(option)
        assert status == 201, f"{status} {raw[:200]}"
        body = json.loads(raw)
        actual = _list_balance(customers, name, expected)
        shown = customers.balance(name)
        detail = (f"{state}, paid {paid}, {option or 'exact'}: expected {expected:g} (Due +, Advance -); API {actual:g}, list cell {shown:g}; "
                  f"checkout had promised {preview.get('new')}; sale response due {body.get('dueAmount')}, advance {body.get('advanceAmount')}, "
                  f"status {body.get('paymentStatus')}")
        assert actual == pytest.approx(expected), detail
        assert shown == pytest.approx(expected), detail
        if option != "Less & Sale / Discount":                  # the preview of a bill that is about to be cut is not what is saved
            assert preview, f"the checkout showed no New Balance preview ({state}, paid {paid}); the sale left {expected:g}"
            assert preview["new"] == pytest.approx(expected), f"checkout previewed {preview['new']:g}, the sale left {expected:g}"
