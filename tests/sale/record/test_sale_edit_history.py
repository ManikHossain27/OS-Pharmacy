"""Sale Edit History (Sale Record > row Actions > Sale Edit History): SR-66..SR-96, plus SR-17 (API side).

What an entry must hold (SRS 7.1, SR-07): who changed the sale, when, and every changed field with its From and To value; nothing that did not
change; entries can never be edited or deleted; a sale shows only its own entries. Every test makes its own sale (TEST PRODUCT at Tk 50
unless stated), edits it through the UI and reads the history twice: the API the drawer uses (GET sales/history/{id}/{pharmacy}) and,
where the screen is the point, the drawer itself. Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail.
Cases marked 'rule to confirm' assert the behaviour an audit trail needs where the product owner has not written the rule yet.
SR-97 / SR-98 (role checks) are in tests/user_management/permissions/test_sale_screens_by_role.py.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import time

import allure
import pytest

from config.settings import settings
from pages.sale.sale_edit_history_page import SaleEditHistoryDrawer, changes, history, history_page, money, raw_call
from pages.sale.sale_edit_page import SaleApi, SaleEditPage, body_json
from tests.sale.conftest import PRODUCT, PRODUCT_2, PRODUCT_2_PRICE
from tests.sale.helpers import term
from tests.sale.record.test_sale_edit_flows import EARN, EARN_TK, LY_PRICE, _stock
from tests.sale.record.test_sale_edit_more import cashier_on  # noqa: F401  (fixture)
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]

PID = settings.pharmacy_id
OTHER_PHARMACY = "598" if PID != "598" else "602"           # another pharmacy of the same owner (Manik Pharma / B-1)


# ------------------------------------------------------------------------------------------------------------------------- helpers
def _ok(status, body) -> dict:
    assert status is not None and status < 300, f"Update Sale failed: {status} {str(body)[:300]}"
    return body_json(body)


def _canon(value) -> str:
    """A history value in a form the API ('100.00', 'A | Qty: 2 | Total: 100.00') and the drawer ('Tk 100', 'A Qty: 2 Total: Tk 100') share."""
    if value is None or str(value).strip() in ("", "-"):
        return "-"
    s = str(value).replace("|", " ").replace("Tk", "").replace(",", "")
    s = re.sub(r"-?\d*\.?\d+", lambda m: f"{float(m.group()):g}", s)
    return re.sub(r"\s+", "", s).lower()


def _noops(entries: list[dict]) -> list[str]:
    """Changes listed although From equals To."""
    return [f"#{e['id']} {f}: {o!r} -> {n!r}" for e in entries for f, (o, n) in changes(e).items() if _canon(o) == _canon(n)]


def _attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str)[:20_000], name, allure.attachment_type.JSON)


def _local_header(page, ms: int) -> str:
    """changedAt as the drawer should print it in the browser's time zone: '01 Dec 2026, 01:20 pm'."""
    y, mo, d, h, mi = page.evaluate("ms => { const t = new Date(ms); return [t.getFullYear(), t.getMonth(), t.getDate(), t.getHours(), t.getMinutes()]; }", ms)
    return dt.datetime(y, mo + 1, d, h, mi).strftime("%d %b %Y, %I:%M ") + ("am" if h < 12 else "pm")


def _edit_qty(edit, sale_record, qty: int, price=50, index: int = 0, settle=None) -> None:
    edit.open_from_record(sale_record.open(), index)
    edit.edit_line(0, qty=qty)
    edit.to_checkout().set_paid(qty * price)
    _ok(*edit.update(settle))


def _sale_two_lines(sale, checkout) -> int:
    sale.open()
    sale.clear_cart()
    sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
    sale.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
    sale.go_to_checkout()
    checkout.set_paid(100 + PRODUCT_2_PRICE)
    status, body = checkout.complete_once()
    assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
    return body_json(body)["id"]


@pytest.fixture()
def edit(page) -> SaleEditPage:
    return SaleEditPage(page)


@pytest.fixture()
def api(page) -> SaleApi:
    return SaleApi(page)


@pytest.fixture()
def drawer(page) -> SaleEditHistoryDrawer:
    return SaleEditHistoryDrawer(page)


# ================================================================================================================= entry contents
@allure.epic("Sale")
@allure.feature("Sale Edit History")
class TestHistoryEntry:

    @allure.story("TC-SALE-SR-66: a sale that was never edited has no history: API totalElements 0, drawer 'Total Changes 0' and "
                  "'No change history found'")
    def test_never_edited_sale_has_no_history(self, sale, checkout, sale_record, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        assert history_page(api, pk)["totalElements"] == 0, history(api, pk)
        drawer.open(sale_record)
        assert drawer.total() == 0 and drawer.is_empty() and drawer.entry_count() == 0, drawer.text()[:300]

    @allure.story("TC-SALE-SR-67: an entry names the user who edited (the signed-in Owner, as 'Sold By' shows) and the time of the edit; "
                  "the drawer prints the same time in local time, 'Edit' and 'by <user>'")
    def test_entry_who_and_when(self, page, sale, checkout, sale_record, edit, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        t0 = time.time() * 1000
        _edit_qty(edit, sale_record, 3)
        t1 = time.time() * 1000
        [entry] = history(api, pk)
        _attach("entry", entry)
        assert entry["eventType"] == "EDIT", entry["eventType"]
        assert (entry["changedBy"].get("email") or "").lower() == settings.login_phone.lower(), f"changedBy {entry['changedBy']}"
        sold_by = sale_record.open().top_row().raw
        assert entry["changedBy"]["name"] and entry["changedBy"]["name"] in sold_by, f"changedBy {entry['changedBy']['name']!r}, row {sold_by!r}"
        assert t0 - 300_000 <= entry["changedAt"] <= t1 + 300_000, f"changedAt {entry['changedAt']} outside the edit window {t0:.0f}..{t1:.0f}"
        [shown] = drawer.open(sale_record).entries(expand=False)
        want = _local_header(page, entry["changedAt"])
        assert (shown.when.lower(), shown.event, shown.by) == (want.lower(), "Edit", entry["changedBy"]["name"]), \
            f"drawer header {shown}, expected {want!r} / Edit / {entry['changedBy']['name']!r}"

    @allure.story("TC-SALE-SR-68: the drawer shows exactly what the API holds: same number of entries as 'Total Changes' and totalElements, "
                  "and every Field / From / To of a multi-field edit (product added, quantity, Tk discount, CASH -> CARD)")
    def test_drawer_matches_api(self, sale, checkout, sale_record, edit, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        edit.edit_line(0, qty=3)
        co = edit.to_checkout()
        co.set_overall_discount(5, "Tk")
        co.set_tender(0, "CARD")
        co.set_paid(145 + PRODUCT_2_PRICE)
        _ok(*edit.update())
        api_entries = history(api, pk)
        drawer.open(sale_record)
        shown = drawer.entries()
        _attach("api", api_entries)
        _attach("drawer", [e.__dict__ for e in shown])
        assert drawer.total() == len(shown) == len(api_entries) == history_page(api, pk)["totalElements"] == 1, \
            f"badge {drawer.total()}, drawer {len(shown)}, API {len(api_entries)}"
        want = {f: (_canon(o), _canon(n)) for f, (o, n) in changes(api_entries[0]).items()}
        got = {f: (_canon(o), _canon(n)) for f, (o, n) in shown[0].fields.items()}
        assert got == want, f"drawer and API differ: only in API {set(want) - set(got)}, only on screen {set(got) - set(want)}, " \
                            f"values {[(f, got[f], want[f]) for f in set(got) & set(want) if got[f] != want[f]]}"

    @allure.story("TC-SALE-SR-69: only fields that changed are listed: no From = To rows, and a second edit (quantity only) does not "
                  "repeat Status, Discount or the payment method")
    def test_only_changed_fields_listed(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        _edit_qty(edit, sale_record, 4)
        entries = history(api, pk)
        _attach("entries", entries)
        assert len(entries) == 2, f"{len(entries)} entries after two edits"
        assert not _noops(entries), f"unchanged values listed as changes: {_noops(entries)}"
        newest = max(entries, key=lambda e: e["changedAt"])
        extra = set(changes(newest)) - {"Total Price", "Final Price", "Paid Amount", "Approximate Profit", "Product 1", "Payment 1"}
        assert not extra, f"the quantity-only edit also lists {extra}: {changes(newest)}"

    @allure.story("TC-SALE-SR-70: a quantity edit (2 -> 3 pcs, paid 150) records Product 1 'Qty: 2' -> 'Qty: 3', Total / Final Price and "
                  "Paid Amount 100 -> 150 and the new profit; Total Items (1) is not listed")
    def test_quantity_change_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        [entry] = history(api, pk)
        c = changes(entry)
        problems = []
        o, n = c.get("Product 1", (None, None))
        if not (o and n and re.search(r"Qty:\s*2\b", o) and re.search(r"Qty:\s*3\b", n) and PRODUCT in o):
            problems.append(f"Product 1 {o!r} -> {n!r}")
        for f in ("Total Price", "Final Price", "Paid Amount"):
            if tuple(money(v) for v in c.get(f, (None, None))) != (100, 150):
                problems.append(f"{f} {c.get(f)}")
        if "Approximate Profit" not in c:
            problems.append("Approximate Profit not listed")
        if "Total Items" in c:
            problems.append(f"Total Items listed although still 1: {c['Total Items']}")
        assert not problems, f"{problems} ({c})"

    @allure.story("TC-SALE-SR-71: adding a product records 'Product 2' as '-' -> '3-C | Qty: 1 | Total: 400' and Total Items 1 -> 2")
    def test_added_product_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.add_line(term(PRODUCT_2), 1, price=PRODUCT_2_PRICE, named=PRODUCT_2)
        edit.to_checkout().set_paid(100 + PRODUCT_2_PRICE)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        added = [(f, o, n) for f, (o, n) in c.items() if f.startswith("Product") and o is None and n and PRODUCT_2 in n]
        assert added and re.search(r"Qty:\s*1\b", added[0][2]) and money(added[0][2].split("Total:")[-1]) == PRODUCT_2_PRICE, f"added line: {c}"
        assert c.get("Total Items") == ("1", "2"), f"Total Items {c.get('Total Items')}"

    @allure.story("TC-SALE-SR-72: removing a line records that product's From value and To '-' and Total Items 2 -> 1")
    def test_removed_product_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = _sale_two_lines(sale, checkout)
        edit.open_from_record(sale_record.open())
        idx = next(i for i in range(edit.line_count()) if PRODUCT_2.lower() in edit.rows().nth(i).inner_text().lower())
        edit.remove_line(idx)
        edit.to_checkout().set_paid(100)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        removed = [f for f, (o, n) in c.items() if f.startswith("Product") and n is None and o and PRODUCT_2 in o]
        assert removed, f"the removed line {PRODUCT_2} is not recorded: {c}"
        assert c.get("Total Items") == ("2", "1"), f"Total Items {c.get('Total Items')}"

    @allure.story("TC-SALE-SR-73: a unit-price edit alone (2 pcs, Tk 50 -> 60) records the old and new unit price, not only the line total")
    @allure.issue("BUG-SALE-088")
    def test_unit_price_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, price=60)
        edit.to_checkout().set_paid(120)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        text = " ".join(f"{f}: {o} -> {n}" for f, (o, n) in c.items())
        assert re.search(r"(price|rate|mrp)[^|>]*\b50(\.0+)?\b.*(price|rate|mrp)[^|]*\b60(\.0+)?\b", text, re.I | re.S), \
            f"the unit price 50 -> 60 is not in the history: {text}"

    @allure.story("TC-SALE-SR-74: a line-discount edit alone (10 % on 2 x Tk 50) records the line discount 0 -> 10 %")
    @allure.issue("BUG-SALE-088")
    def test_line_discount_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, discount_pct=10)
        edit.to_checkout().set_paid(90)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        line = {f: v for f, v in c.items() if f.startswith("Product") or "line" in f.lower()}
        assert any(re.search(r"disc[^|]*\b10(\.0+)?\s*%?", str(n), re.I) for _, n in line.values()), \
            f"the 10 % line discount is not recorded on the line: {line or c}"

    @allure.story("TC-SALE-SR-75: a general discount edit records Discount From / To in one unit: 10 % -> '0%' -> '10%', Tk 5 -> "
                  "'Tk 0' -> 'Tk 5' (a bare '5.00' after '0%' reads as 5 %)")
    @pytest.mark.parametrize("value, unit", [(10, "%"), (5, "Tk")], ids=["percent", "taka"])
    def test_general_discount_recorded(self, sale, checkout, sale_record, edit, api, default_config, value, unit):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.set_overall_discount(value, unit)
        final = 90 if unit == "%" else 95
        co.set_paid(final)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        old, new = c.get("Discount", (None, None))
        assert new is not None and money(new) == value, f"Discount {old!r} -> {new!r}"
        if unit == "%":
            assert "%" in str(new), f"a 10 % discount is recorded as {new!r}"
        else:
            assert "%" not in str(new) and ("%" not in str(old)) and re.search(r"tk", str(new), re.I), \
                f"a Tk 5 discount is recorded as {old!r} -> {new!r}: the unit is missing or differs between From and To"
        assert tuple(money(v) for v in c.get("Final Price", (None, None))) == (100, final), f"Final Price {c.get('Final Price')}"

    @allure.story("TC-SALE-SR-76: a payment-method edit (CASH -> CARD, same amount) records Payment 1 'Method: CASH' -> 'Method: CARD' "
                  "under the same payment number, and no money field")
    def test_payment_method_change_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.set_tender(0, "CARD")
        co.set_paid(100)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        o, n = c.get("Payment 1", ("", ""))
        assert re.search(r"Method:\s*CASH", o or "") and re.search(r"Method:\s*CARD", n or ""), f"Payment 1 {o!r} -> {n!r}"
        assert (o or "").split("|")[0].strip() == (n or "").split("|")[0].strip(), f"payment number changed: {o!r} -> {n!r}"
        assert not {"Total Price", "Final Price", "Paid Amount"} & set(c), f"money fields listed for a method-only change: {c}"

    @allure.story("TC-SALE-SR-77: splitting the payment (CASH 100 -> CASH 60 + CARD 40) records Payment 1 amount 100 -> 60 and a new "
                  "Payment 2 '-' -> CARD 40; Paid Amount (100) is not listed")
    def test_split_payment_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        co.paid_rows.nth(0).fill("60")
        co.add_payment_row()
        co.paid_rows.nth(1).fill("40")
        co.set_tender(1, "CARD")
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        p1 = c.get("Payment 1", (None, None))
        new_pay = [(f, n) for f, (o, n) in c.items() if f.startswith("Payment") and o is None and n]
        assert p1[1] and money(p1[1].split("Amount:")[-1]) == 60 and money((p1[0] or "").split("Amount:")[-1]) == 100, f"Payment 1 {p1}"
        assert new_pay and "CARD" in new_pay[0][1] and money(new_pay[0][1].split("Amount:")[-1]) == 40, f"new payment {new_pay} ({c})"
        assert "Paid Amount" not in c, f"Paid Amount listed although still 100: {c['Paid Amount']}"

    @allure.story("TC-SALE-SR-78: a unit edit (1 pc -> 1 box of 10, Tk 500) records the unit, so the From / To are not both 'Qty: 1'")
    def test_unit_change_recorded(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=1, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, unit="box", qty=1, price=500)
        edit.to_checkout().set_paid(500)
        _ok(*edit.update())
        c = changes(history(api, pk)[0])
        o, n = c.get("Product 1", ("", ""))
        assert re.search(r"box", n or "", re.I) or re.search(r"Qty:\s*10\b", n or ""), \
            f"the line reads {o!r} -> {n!r}: the change of unit (pc -> box) cannot be seen"

    @allure.story("TC-SALE-SR-79: a customer change is recorded in both directions: walk-in -> registered (paid 60, Due & Sale: Customer "
                  "Info, Paid 100 -> 60, Due 0 -> 40) and registered -> walk-in")
    @pytest.mark.parametrize("direction", ["walkin_to_registered", "registered_to_walkin"])
    def test_customer_change_recorded(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config, direction):
        to_registered = direction == "walkin_to_registered"
        name = f"QA SEH {'W2R' if to_registered else 'R2W'} {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=None if to_registered else name)["id"]
        edit.open_from_record(sale_record.open())
        co = edit.to_checkout()
        if to_registered:
            co.choose_customer(name)
        else:
            edit.page.get_by_text("Walk in Customer", exact=True).first.click()
            edit.page.wait_for_timeout(1_500)
        if to_registered:
            co.set_paid(60)
            _ok(*edit.update("Due & Sale"))
        else:
            co.set_paid(100)
            _ok(*edit.update())
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        o, n = c.get("Customer Info", (None, None))
        walk = re.compile(r"walk", re.I)
        named, walkin = (n, o) if to_registered else (o, n)
        assert named and name.lower() in named.lower() and (walkin is None or walk.search(walkin) or name.lower() not in walkin.lower()), \
            f"Customer Info {o!r} -> {n!r}"
        if to_registered:
            assert tuple(money(v) for v in c.get("Paid Amount", (None, None))) == (100, 60), f"Paid Amount {c.get('Paid Amount')}"
            assert tuple(money(v) or 0 for v in c.get("Due Amount", (None, None))) == (0, 40), f"Due Amount {c.get('Due Amount')}"

    @allure.story("TC-SALE-SR-80: a registered customer's paid amount lowered (100 -> 60, Due & Sale) records Paid Amount 100 -> 60, "
                  "Due Amount 0 -> 40 and the settlement")
    def test_paid_change_recorded(self, sale, checkout, sale_record, customers, edit, api, run_tag, default_config):
        name = f"QA SEH Due {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name)["id"]
        edit.open_from_record(sale_record.open())
        edit.to_checkout().set_paid(60)
        _ok(*edit.update("Due & Sale"))
        c = changes(history(api, pk)[0])
        _attach("changes", c)
        assert tuple(money(v) for v in c.get("Paid Amount", (None, None))) == (100, 60), f"Paid Amount {c.get('Paid Amount')}"
        assert tuple(money(v) or 0 for v in c.get("Due Amount", (None, None))) == (0, 40), f"Due Amount {c.get('Due Amount')}"
        assert "Settlement Type" in c, f"the Due settlement is not recorded: {c}"

    @allure.story("TC-SALE-SR-81: a loyalty member's sale edited 2 -> 1 pc records the earned points 10 -> 5 (rule to confirm)")
    def test_loyalty_points_recorded(self, sale, checkout, sale_record, customers, loyalty_config, edit, api, run_tag, default_config):
        loyalty_config.open().set(**EARN)
        status, _, text = loyalty_config.save()
        assert status is not None and status < 300, text
        name = f"QA SEH Ly {run_tag}"
        try:
            customers.open().create(name, loyalty=True)
        except AssertionError as e:                                     # the member sign-up waits for an SMS OTP
            pytest.skip(f"Blocked: a loyalty member cannot be created in this pharmacy (SMS OTP), as for LY-01: {e}")
        if not customers.record(name).get("loyaltyMember"):
            pytest.skip("Blocked: a loyalty member cannot be created in this pharmacy (no SMS credit for the OTP), as for LY-01")
        pk = make_sale(sale, checkout, qty=2, price=LY_PRICE, customer=name)["id"]
        _edit_qty(edit, sale_record, 1, price=LY_PRICE)
        c = changes(history(api, pk)[0])
        points = {f: v for f, v in c.items() if "point" in f.lower() or "loyal" in f.lower()}
        want = (math.floor(2 * LY_PRICE / EARN_TK), math.floor(LY_PRICE / EARN_TK))
        assert any(tuple(money(x) for x in v) == want for v in points.values()), f"earned points {want} not recorded: {points or c}"


# ================================================================================================================= when no entry is made
@allure.epic("Sale")
@allure.feature("Sale Edit History")
class TestNoEntry:

    @allure.story("TC-SALE-SR-82: an update refused for stock (more pieces than in stock, Out of Stock Sale OFF) adds no history entry")
    def test_refused_update_adds_no_entry(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=1, price=50)["id"]
        too_many = int(_stock(api.sale(pk), PRODUCT)) + 50
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=too_many)
        status = None
        if not edit.save_blocked():
            edit.to_checkout().set_paid(too_many * 50)
            status, _ = edit.update()
        if status is not None and status < 300:
            pytest.fail(f"{too_many} pcs was saved (SR-30); history {len(history(api, pk))} entries")
        assert history_page(api, pk)["totalElements"] == 0, f"a refused update left history: {history(api, pk)}"

    @allure.story("TC-SALE-SR-83: removing every line (refused, SR-53) adds no history entry")
    def test_remove_every_line_adds_no_entry(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.remove_line(0)
        if not edit.save_blocked():
            edit.to_checkout().set_paid(0)
            status, body = edit.update()
            if status is not None and status < 300:
                pytest.fail(f"an empty sale was saved (BUG SR-53); history: {history(api, pk)}")
        assert history_page(api, pk)["totalElements"] == 0, f"a refused update left history: {history(api, pk)}"

    @allure.story("TC-SALE-SR-84: changing a line and leaving Edit Sale without Update Sale adds no history entry")
    def test_leave_without_update_adds_no_entry(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        sale_record.open()                                              # leave from the checkout without clicking Update Sale
        assert history_page(api, pk)["totalElements"] == 0, f"history without an update: {history(api, pk)}"

    @allure.story("TC-SALE-SR-85: Update Sale with nothing changed adds no history entry (or, if the app logs it, an entry with no "
                  "From = To rows) - rule to confirm")
    def test_update_without_changes(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        edit.open_from_record(sale_record.open())
        edit.to_checkout().set_paid(100)
        status, body = edit.update()
        entries = history(api, pk)
        _attach("after an unchanged update", {"status": status, "entries": entries})
        assert not _noops(entries), f"an unchanged update logged From = To rows: {_noops(entries)}"
        assert not entries, f"an update that changed nothing created {len(entries)} entry(ies): {[changes(e) for e in entries]}"


# ================================================================================================================= life of the sale
@allure.epic("Sale")
@allure.feature("Sale Edit History")
class TestHistoryLifecycle:

    @allure.story("TC-SALE-SR-86: cancelling an edited sale keeps the edit entry unchanged and records the cancellation (rule to confirm)")
    def test_history_after_cancel(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        [before] = history(api, pk)
        sale_record.open().cancel_row(0)
        sale_record.page.wait_for_timeout(3_000)
        after = history(api, pk)
        _attach("after cancel", after)
        kept = [e for e in after if e["id"] == before["id"]]
        assert kept and kept[0]["changes"] == before["changes"] and kept[0]["changedAt"] == before["changedAt"], \
            f"the edit entry changed or vanished after the cancel: {kept}"
        cancel = [e for e in after if e["id"] != before["id"] and (e["eventType"] != "EDIT" or
                                                                    any("CANCEL" in str(n).upper() for _, n in changes(e).values()))]
        assert cancel, f"the cancellation is not in the history (entries: {[(e['eventType'], changes(e)) for e in after]})"

    @allure.story("TC-SALE-SR-87: a return after an edit leaves the edit entry unchanged (the return itself is listed in Sale Return Record)")
    def test_history_after_return(self, sale, checkout, sale_record, sale_return, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        [before] = history(api, pk)
        ret = sale_return.open_from_record(sale_record.open(), 0)
        ret.set_return_qty(0, 1)
        ret.go_to_return_checkout()
        status, body = ret.complete_once()
        assert status is not None and status < 300, f"the return failed: {status} {body[:200]}"
        after = history(api, pk)
        _attach("after return", after)
        kept = [e for e in after if e["id"] == before["id"]]
        assert kept and kept[0]["changes"] == before["changes"], f"the edit entry changed or vanished after the return: {after}"
        assert not _noops(after), _noops(after)

    @allure.story("TC-SALE-SR-88: Pay Due on a sale (paid 40 of 100, then 30 more) is recorded: Paid Amount 40 -> 70, Due 60 -> 30 "
                  "(rule to confirm)")
    def test_pay_due_recorded(self, sale, checkout, sale_record, customers, api, run_tag, default_config):
        name = f"QA SEH Pay {run_tag}"
        customers.open().create(name)
        pk = make_sale(sale, checkout, qty=2, price=50, customer=name, paid=40, settle="Due & Sale")["id"]
        sale_record.open().open_row_action(0, "Pay Due")
        customers.fill_payment(30, "CASH")
        code, _, text = customers.confirm_payment()
        assert code is not None and code < 300, text
        entries = history(api, pk)
        _attach("after Pay Due", entries)
        hit = [e for e in entries if tuple(money(v) for v in changes(e).get("Paid Amount", (None, None))) == (40, 70)]
        assert hit, f"the Tk 30 due payment is not in the sale's history: {[(e['eventType'], changes(e)) for e in entries]}"
        assert tuple(money(v) for v in changes(hit[0]).get("Due Amount", (None, None))) == (60, 30), changes(hit[0])

    @allure.story("TC-SALE-SR-89: three edits (2 -> 3 -> 4 -> 5 pcs) give three entries, newest first in API and drawer, each one "
                  "starting where the previous ended (Total Price 100 -> 150 -> 200 -> 250), ids unique, 'Total Changes 3'")
    def test_three_edits_order_and_chain(self, sale, checkout, sale_record, edit, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        for qty in (3, 4, 5):
            _edit_qty(edit, sale_record, qty)
        entries = history(api, pk)
        _attach("entries", entries)
        assert len(entries) == 3 and len({e["id"] for e in entries}) == 3, f"{len(entries)} entries, ids {[e['id'] for e in entries]}"
        times = [e["changedAt"] for e in entries]
        assert times == sorted(times, reverse=True), f"API order is not newest first: {times}"
        totals = [tuple(money(v) for v in changes(e).get("Total Price", (None, None))) for e in reversed(entries)]
        assert totals == [(100, 150), (150, 200), (200, 250)], f"Total Price chain {totals}"
        drawer.open(sale_record)
        shown = drawer.entries()
        assert drawer.total() == len(shown) == 3, f"badge {drawer.total()}, entries {len(shown)}"
        shown_totals = [tuple(money(v) for v in e.fields.get("Total Price", ("", ""))) for e in shown]
        assert shown_totals == [(200, 250), (150, 200), (100, 150)], f"drawer order (top first) {shown_totals}"

    @allure.story("TC-SALE-SR-90: 21 edits (more than the API's default page of 20) are all reachable: 'Total Changes 21', 21 entries in "
                  "the drawer, totalElements 21")
    @pytest.mark.slow
    def test_more_than_twenty_edits(self, sale, checkout, sale_record, edit, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        for i in range(21):
            _edit_qty(edit, sale_record, 3 if i % 2 == 0 else 2)
        assert history_page(api, pk)["totalElements"] == 21, history_page(api, pk)["totalElements"]
        drawer.open(sale_record)
        shown = drawer.entries(expand=False)
        assert drawer.total() == 21 and len(shown) == 21, f"badge {drawer.total()}, entries shown {len(shown)} of 21"

    @allure.story("TC-SALE-SR-91: each sale shows only its own history: editing the older of two sales (row 2) gives it one entry, "
                  "the newer one (row 1) stays at 0, and opening one drawer after the other shows no stale entries")
    def test_history_belongs_to_its_sale(self, sale, checkout, sale_record, edit, api, drawer, default_config):
        older = make_sale(sale, checkout, qty=2, price=50)["id"]
        newer = make_sale(sale, checkout, qty=4, price=50)["id"]
        edit_pk = edit.open_from_record(sale_record.open(), 1)
        assert edit_pk == older, f"row 2 opened sale {edit_pk}, expected the older sale {older}"
        edit.edit_line(0, qty=3)
        edit.to_checkout().set_paid(150)
        _ok(*edit.update())
        assert history_page(api, older)["totalElements"] == 1 and history_page(api, newer)["totalElements"] == 0, \
            f"older {history(api, older)}, newer {history(api, newer)}"
        drawer.open(sale_record, 1)
        [entry] = drawer.entries()
        assert tuple(money(v) for v in entry.fields.get("Total Price", ("", ""))) == (100, 150), entry.fields
        drawer.close()
        drawer.open(sale_record, 0)
        assert drawer.total() == 0 and drawer.is_empty(), f"the newer sale shows: {drawer.text()[:300]}"


# ================================================================================================================= date search
@allure.epic("Sale")
@allure.feature("Sale Edit History")
class TestHistoryDateSearch:

    @allure.story("TC-SALE-SR-92: 'Search by change date' - the day of the edit lists the entry, another day lists none ('No change "
                  "history found', Total 0), clearing the date lists the entry again; the API's changeDate filter agrees")
    def test_date_search_filters(self, sale, checkout, sale_record, edit, api, drawer, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        [entry] = history(api, pk)
        day = dt.date.fromtimestamp(entry["changedAt"] / 1000)
        other = day - dt.timedelta(days=20)
        problems = []
        if history_page(api, pk, changeDate=day.isoformat())["totalElements"] != 1:
            problems.append(f"API changeDate={day} does not return the entry")
        n_other = history_page(api, pk, changeDate=other.isoformat())["totalElements"]
        if n_other != 0:
            problems.append(f"API changeDate={other} returns {n_other} entry(ies) made on {day}")
        drawer.open(sale_record)
        drawer.pick_date(day.isoformat())
        if not (drawer.total() == 1 and drawer.entry_count() == 1):
            problems.append(f"drawer on {day}: total {drawer.total()}, entries {drawer.entry_count()}")
        drawer.pick_date(other.isoformat())
        if not (drawer.total() == 0 and drawer.entry_count() == 0 and drawer.is_empty()):
            problems.append(f"drawer on {other}: total {drawer.total()}, entries {drawer.entry_count()} ({drawer.text()[:150]})")
        drawer.clear_date()
        if not (drawer.date_box.input_value() == "" and drawer.total() == 1 and drawer.entry_count() == 1):
            problems.append(f"after clearing: box {drawer.date_box.input_value()!r}, total {drawer.total()}, entries {drawer.entry_count()}")
        assert not problems, "; ".join(problems)

    @allure.story("TC-SALE-SR-93: 'Search by change date' does not offer future dates (no change can have happened yet)")
    def test_future_dates_not_selectable(self, sale, checkout, sale_record, edit, drawer, default_config):
        make_sale(sale, checkout, qty=2, price=50)
        _edit_qty(edit, sale_record, 3)
        drawer.open(sale_record)
        future = (dt.date.today() + dt.timedelta(days=3)).isoformat()
        assert drawer.date_disabled(future), f"the date search offers {future}"


# ================================================================================================================= API protection
@allure.epic("Sale")
@allure.feature("Sale Edit History")
class TestHistoryApi:

    @allure.story("TC-SALE-SR-17: history entries cannot be changed or deleted through the API either: PUT, POST, PATCH and DELETE on "
                  "sales/history are refused (403 / 405) and the entry is unchanged")
    def test_history_api_is_read_only(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        before = history(api, pk)
        entry_id = before[0]["id"]
        body = json.dumps({"changes": [{"fieldName": "Total Price", "oldValue": "1", "newValue": "2"}]})
        results = {}
        for method in ("PUT", "POST", "PATCH", "DELETE"):
            for path in (f"sales/history/{pk}/{PID}", f"sales/history/{entry_id}/{PID}", f"sales/history/{pk}/{entry_id}/{PID}"):
                results[f"{method} {path}"] = raw_call(api, method, path, body)[0]
        _attach("statuses", results)
        allowed = [k for k, s in results.items() if s < 300]
        assert not allowed, f"history write accepted: {allowed}"
        assert history(api, pk) == before, "the history changed after the write attempts"

    @allure.story("TC-SALE-SR-94: the history API answers bad requests properly: no token 401, unknown sale 404, another pharmacy's id "
                  "for this sale 403/404 (no data), page size -1 a 400 (not a 500)")
    def test_history_api_bad_requests(self, sale, checkout, sale_record, edit, api, default_config):
        pk = make_sale(sale, checkout, qty=2, price=50)["id"]
        _edit_qty(edit, sale_record, 3)
        got = {
            "no token": raw_call(api, "GET", f"sales/history/{pk}/{PID}", auth=False),
            "unknown sale": raw_call(api, "GET", f"sales/history/999999999/{PID}"),
            "other pharmacy": raw_call(api, "GET", f"sales/history/{pk}/{OTHER_PHARMACY}"),
            "size -1": raw_call(api, "GET", f"sales/history/{pk}/{PID}?size=-1"),
            "page -1": raw_call(api, "GET", f"sales/history/{pk}/{PID}?page=-1"),
            "id text": raw_call(api, "GET", f"sales/history/abc/{PID}"),
        }
        _attach("responses", {k: [s, b[:300]] for k, (s, b) in got.items()})
        want = {"no token": {401}, "unknown sale": {404}, "other pharmacy": {403, 404, 423}, "size -1": {400}, "page -1": {200, 400},
                "id text": {400, 404}}
        wrong = {k: got[k][0] for k in want if got[k][0] not in want[k]}
        assert not wrong, f"unexpected statuses {wrong} (expected {({k: sorted(want[k]) for k in wrong})})"
        assert "changedBy" not in got["other pharmacy"][1], "another pharmacy's id returns this sale's history"


# ================================================================================================================= Cashier Mode ON
@allure.epic("Sale")
@allure.feature("Sale Edit History - Cashier Mode")
class TestHistoryCashierMode:

    @allure.story("TC-SALE-SR-95: Cashier Mode ON - approving a sale at the cashier without changing it is not logged as an 'Edit' "
                  "(OBS-SALE-024: a 'Cash Received' row may appear; it must not be an Edit with From = To rows)")
    def test_plain_approval_is_not_an_edit(self, sale, checkout, cashier, sale_record, api, cashier_on):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(100)
        status, body = checkout.complete_once()
        assert status is not None and status < 300, f"set-up sale failed: {status} {body[:200]}"
        pk = body_json(body)["id"]
        cashier.open().complete()
        entries = history(api, pk)
        _attach("after approval", entries)
        assert not _noops(entries), f"the approval logged From = To rows: {_noops(entries)}"
        edits = [changes(e) for e in entries if e["eventType"] == "EDIT"]
        assert not edits, f"an approval without changes is logged as Edit: {edits}"

    @allure.story("TC-SALE-SR-96: Cashier Mode ON - editing a sale while it waits in the cashier queue (2 -> 3 pcs) is recorded in its history")
    def test_edit_in_queue_recorded(self, sale, checkout, cashier, sale_record, edit, api, cashier_on):
        sale.open()
        sale.clear_cart()
        sale.add_line(term(PRODUCT), 2, price=50, named=PRODUCT)
        sale.go_to_checkout()
        checkout.set_paid(100)
        status, body = checkout.complete_once()
        pk = body_json(body)["id"]
        if not sale_record.open().action_enabled(0, "Edit Sale"):
            pytest.skip("Edit Sale is disabled for a sale waiting in the Cashier queue (SR-46): nothing to record")
        edit.open_from_record(sale_record.open())
        edit.edit_line(0, qty=3)
        edit.to_checkout()
        status, body = edit.update(settle="Less & Sale")                 # BUG-SALE-086: the only option offered here
        if status is None or status >= 400:
            pytest.skip(f"the edit of a waiting sale is refused ({status}): nothing to record - {str(body)[:200]}")
        entries = history(api, pk)
        hit = [e for e in entries if any(re.search(r"Qty:\s*3\b", str(n)) for _, n in changes(e).values())]
        assert hit, f"the queue edit 2 -> 3 is not in the history: {[changes(e) for e in entries]}"
