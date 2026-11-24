"""Loyalty edge cases (TC-SALE-LY-12..17, TC-SALE-LC-08..09).

Rule (``Sale calculation rules.md`` Step 4): points earned = whole part of (Total Price / Tk per point), on the price BEFORE discounts and
without the card commission (the commission is not a sale). New points = points held - points redeemed + points earned.

The Loyalty Program Config the tests save comes from ``settings.loyalty`` (.env LOYALTY_EARNING / LOYALTY_REDEMPTION / LOYALTY_MIN_REDEEM /
LOYALTY_MAX_REDEEM); every amount and expected point count is derived from it, none is written in a test. The ``loyalty_config`` fixture
puts the stored rules back after each test. The member is QA_LOYALTY_MEMBER (default "Manik Hossain").
Redemption needs an SMS OTP: only TC-SALE-LY-16 / LY-17 redeem, and only in a headed run with QA_LOYALTY_OTP_MANUAL=1 where the tester
types the code the member received (they are skipped otherwise).
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/SALE_MANAGEMENT.md).
"""
from __future__ import annotations

import os

import allure
import pytest

from config import settings
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import sell, term
from utils.sale.sale_calc import Line, compute, usable_redeem_points

pytestmark = [pytest.mark.sale, pytest.mark.regression, pytest.mark.boundary]

MEMBER = os.getenv("QA_LOYALTY_MEMBER", "Manik Hossain")
RULES = settings.loyalty
EARN = RULES.earning                    # Tk per 1 point
SMALLEST_EARNING_RULE = 1               # TC-SALE-LY-14: the boundary under test (Tk 1 = 1 point), not a configured value
LARGE_RULE_VALUE = 1_000_000            # TC-SALE-LC-09: the boundary under test
REDEEM_BILL_PIECES, REDEEM_PIECE_PRICE = 3, 250          # TC-SALE-LY-16/17: a Tk 750 bill, as in the tester's reports (A4, 3 box)


def _set(loyalty_config, **values) -> None:
    loyalty_config.open().set(**values)
    status, _, text = loyalty_config.save()
    assert status is not None and status < 300, f"Loyalty Config not saved: {text}"


def _points(customers) -> float:
    return customers.record(MEMBER)["loyaltyPoint"]


def _need_redemption(customers) -> None:
    if not customers.record(MEMBER).get("loyaltyMember"):
        pytest.skip(f"{MEMBER} is not a loyalty member in this pharmacy (turning it on needs an SMS OTP / SMS credit)")
    if not os.getenv("QA_LOYALTY_OTP_MANUAL"):
        pytest.skip("redemption needs the SMS OTP: run headed with QA_LOYALTY_OTP_MANUAL=1 and type the code")


def _top_up_to(customers, sale, checkout, target: float) -> float:
    """Sell to the member until the balance is ``target`` points or more (one sale of EARN Tk per missing point); the new balance."""
    points = _points(customers)
    if points < target:
        sell(sale, checkout, qty=1, price=EARN * (target - points), customer=MEMBER)
        points = _points(customers)
    return points


@allure.epic("Sale")
@allure.feature("Loyalty")
class TestLoyaltyEarningEdges:

    @allure.story("TC-SALE-LY-12: just below, at and just below twice the earning rule a sale earns 0, 1 and 1 point (whole points)")
    @pytest.mark.parametrize("multiple,minus,earned", [(1, 1, 0), (1, 0, 1), (2, 1, 1)], ids=["rule-1", "rule", "2x-rule-1"])
    def test_earning_boundaries(self, customers, sale, checkout, loyalty_config, default_config, multiple, minus, earned):
        _set(loyalty_config, **RULES.as_dict())
        bill = EARN * multiple - minus
        before = _points(customers)
        sell(sale, checkout, qty=1, price=bill, customer=MEMBER)
        after = _points(customers)
        assert after - before == earned, f"a Tk {bill} sale at Tk {EARN} = 1 point earned {after - before:g} points, expected {earned}"

    @allure.story("TC-SALE-LY-13: points are earned on the price before discounts (2 x the rule with 10 % off earns 2, not 1)")
    def test_points_on_the_price_before_discount(self, customers, sale, checkout, loyalty_config, default_config):
        _set(loyalty_config, **RULES.as_dict())
        before = _points(customers)
        sale.open()
        sale.add_line(term(PRODUCT), 2, price=EARN, named=PRODUCT)
        sale.go_to_checkout()
        checkout.choose_customer(MEMBER)
        checkout.set_overall_discount(10)
        final = checkout.summary()["Final Price"]
        checkout.set_paid(final)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"sale failed: {status} {body[:200]}"
        gained = _points(customers) - before
        assert gained == 2, (f"a Tk {2 * EARN} sale with 10 % off (Final {final:g}) earned {gained:g} points at Tk {EARN} = 1 point; "
                             f"the rule earns on the Tk {2 * EARN} before the discount")

    @allure.story("TC-SALE-LY-14: with the smallest earning rule (Tk 1 = 1 point) a sale earns one point per taka")
    def test_smallest_earning_rule(self, customers, sale, checkout, loyalty_config, default_config):
        _set(loyalty_config, **{**RULES.as_dict(), "earning": SMALLEST_EARNING_RULE})
        bill = EARN // 2 or 1
        before = _points(customers)
        sell(sale, checkout, qty=1, price=bill, customer=MEMBER)
        gained = _points(customers) - before
        assert gained == bill, f"earned {gained:g} points on Tk {bill} at Tk 1 = 1 point"

    @allure.story("TC-SALE-LY-15: the card commission does not earn points (a bill Tk 1 below the earning rule, paid by card at 2 %: 0 points)")
    @allure.issue("BUG-SALE-070")
    def test_card_commission_earns_no_points(self, customers, sale, checkout, loyalty_config, default_config):
        _set(loyalty_config, **RULES.as_dict())
        bill = EARN - 1
        before = _points(customers)
        final = None
        try:
            sale.open()
            sale.add_line(term(PRODUCT), 1, price=bill, named=PRODUCT)
            sale.go_to_checkout()
            checkout.page.wait_for_timeout(2_000)
            checkout.switch_off_chips()
            checkout.choose_customer(MEMBER)
            checkout.set_tender(0, "CARD").set_card_commission(2)
            final = checkout.summary().get("Final Price")
            status, body = checkout.complete_once()
            assert status is not None and status < 300, f"sale failed: {status} {body[:200]}"
        finally:
            try:
                sale.open()
                sale.add_line(term(PRODUCT), 1, price=bill, named=PRODUCT)
                sale.go_to_checkout()
                checkout.page.wait_for_timeout(2_000)
                checkout.switch_off_chips()
                sale.open().clear_cart()
            except Exception:
                pass
        gained = _points(customers) - before
        assert gained == 0, f"a Tk {bill} sale paid by card (Final {final}) earned {gained:g} points: the commission was counted as a sale"


@allure.epic("Sale")
@allure.feature("Loyalty")
class TestLoyaltyRedemptionEdges:

    @allure.story("TC-SALE-LY-16: Apply Max Loyalty Points takes whole blocks of the redemption rule (e.g. 10 points = Tk 1, min 20, "
                  "max 50: 21 points -> 20 applied, Tk 2.00, 1 left)")
    @allure.issue("BUG-SALE-071")
    def test_apply_max_takes_whole_blocks(self, customers, sale, checkout, loyalty_config, default_config):
        _need_redemption(customers)
        _set(loyalty_config, **RULES.as_dict())
        points = _top_up_to(customers, sale, checkout, RULES.min_redeem + 1)
        if points % RULES.redemption == 0:                                       # make the balance not a whole number of blocks
            points = _top_up_to(customers, sale, checkout, points + 1)
        bill = REDEEM_BILL_PIECES * REDEEM_PIECE_PRICE
        sale.open()
        sale.add_line(term(PRODUCT), REDEEM_BILL_PIECES, price=REDEEM_PIECE_PRICE, named=PRODUCT)
        sale.go_to_checkout()
        checkout.choose_customer(MEMBER)
        want = usable_redeem_points(points, redeem_rate=RULES.redemption, min_redeem=RULES.min_redeem, max_redeem=RULES.max_redeem, bill=bill)
        try:
            if checkout.apply_max_loyalty():
                checkout.wait_for_otp_done()
            got = checkout.loyalty_state()
        finally:
            sale.open().clear_cart()                                               # nothing is completed: the points stay
        assert (got["applied"], got["discount"]) == (want, want / RULES.redemption) and got["available"] == points - want, \
            (f"{points:g} points at {RULES.redemption} points = Tk 1 (min {RULES.min_redeem}, max {RULES.max_redeem}), bill Tk {bill}: "
             f"expected {want} applied, Loyalty Discount Tk {want / RULES.redemption:.2f}, {points - want:g} left; the checkout shows {got}")

    @allure.story("TC-SALE-LY-17: a sale that redeems points still earns points (balance = before - redeemed + earned)")
    @allure.issue("BUG-SALE-072")
    def test_redeeming_sale_still_earns(self, customers, sale, checkout, loyalty_config, default_config):
        _need_redemption(customers)
        _set(loyalty_config, **RULES.as_dict())
        points = _top_up_to(customers, sale, checkout, RULES.min_redeem + 1)
        sale.open()
        sale.add_line(term(PRODUCT), REDEEM_BILL_PIECES, price=REDEEM_PIECE_PRICE, named=PRODUCT)
        sale.go_to_checkout()
        checkout.choose_customer(MEMBER)
        checkout.set_overall_discount(3)
        if checkout.apply_max_loyalty():
            checkout.wait_for_otp_done()
        redeemed = checkout.loyalty_state()["applied"] or 0
        checkout.set_paid(checkout.summary()["Final Price"])
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"sale failed: {status} {body[:200]}"
        line = Line(product="X", cost_per_pc=0, qty_in_box=1, retail_box=REDEEM_PIECE_PRICE, wholesale_box=REDEEM_PIECE_PRICE,
                    pcs=REDEEM_BILL_PIECES)
        model = compute([line], general_pct=0.03, customer=MEMBER, points=points, redeem_points=redeemed,
                        redeem_rate=RULES.redemption, earn_rate=RULES.earning)
        after = _points(customers)
        assert after == points - redeemed + model.points_earned, \
            (f"{points:g} points, {redeemed:g} redeemed on a Tk {REDEEM_BILL_PIECES * REDEEM_PIECE_PRICE} sale (3 % off): the balance is "
             f"{after:g}, expected {points:g} - {redeemed:g} + {model.points_earned} earned = {points - redeemed + model.points_earned:g}")


@allure.epic("Sale")
@allure.feature("Loyalty Config")
class TestLoyaltyConfigEdges:

    @allure.story("TC-SALE-LC-08: Minimum redeem equal to Maximum redeem is accepted and kept")
    def test_minimum_equal_to_maximum(self, loyalty_config):
        values = {**RULES.as_dict(), "min_redeem": RULES.max_redeem}
        loyalty_config.set(**values)
        status, _, text = loyalty_config.save()
        assert status is not None and status < 300, f"min = max ({RULES.max_redeem}) was refused: {status} {text}"
        saved = loyalty_config.open().values()
        assert (saved["min_redeem"], saved["max_redeem"]) == (str(RULES.max_redeem), str(RULES.max_redeem)), saved

    @allure.story("TC-SALE-LC-09: very large rules (1,000,000) are either kept exactly or refused, never altered")
    def test_large_values(self, loyalty_config):
        before = loyalty_config.values()
        loyalty_config.set(**{key: LARGE_RULE_VALUE for key in RULES.as_dict()})
        status, body, text = loyalty_config.save()
        saved = loyalty_config.open().values()
        if status is not None and status < 300:
            assert set(saved.values()) == {str(LARGE_RULE_VALUE)}, f"saved as {saved} (request {body[:160]!r})"
        else:
            assert saved == before, f"refused ({text!r}) but the stored rules changed to {saved}"
