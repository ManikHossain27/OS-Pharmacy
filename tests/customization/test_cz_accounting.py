"""Income / Expense categories used in Accounting > Income and Expenses (TC-CZ-IC-04..10, TC-CZ-EC-04..10).

Each test makes its own 'QA CZ Income|Expense <tag> ...' category; entries are Tk 10-100 CASH in pharmacy 602 and are cancelled at the end
(row menu > Delete, which is itself checked to reverse the money). Pharmacy 598 is only READ (category list), never changed.
Money checks: 'Total Cash Balance' (reconciliations/balance-summary, Money Transfer tiles) and today's Cash Closer expected CASH.
"""
from __future__ import annotations

import json
import re

import allure
import pytest

from pages.accounting.income_expense_page import EXPENSE, INCOME, EntryList, cash_balance
from pages.customization.cz_list import PID, SPECS, CzApi, CzList
from pages.sale.cash_closer_page import CashCloserPage
from pages.sale.sale_edit_page import SaleApi
from tests.customization.test_cz_common import OTHER_PID, _made, _ok, _qa, attach, tag  # noqa: F401
from tests.sale.reconcile import Checks

pytestmark = [pytest.mark.customization, pytest.mark.regression, pytest.mark.integration]

KINDS = {"income": (SPECS["income"], INCOME, +1, "IC"), "expense": (SPECS["expense"], EXPENSE, -1, "EC")}


def _money(page) -> dict:
    return {"closer": CashCloserPage(page).open().expected()["cash"], "cash": cash_balance(SaleApi(page))}


def _entries(page, spec_entry, name: str) -> list[dict]:
    data = SaleApi(page).get(spec_entry.api.format(pid=PID) + "?page=0&size=50")
    rows = data.get("content", []) if isinstance(data, dict) else data
    return [r for r in rows if name in json.dumps(r, ensure_ascii=False)]


def _cancel_entry(page, spec_entry, name: str) -> dict:
    """Row three-dot menu > Delete > 'Yes, cancel it' on the newest Active entry of ``name`` (PUT incomes|expenses/cancel/{id}/{pid})."""
    lst = EntryList(page, spec_entry).open()
    row = page.locator("main tbody tr.ant-table-row").filter(has_text=name).filter(has_text="Active").first
    row.wait_for(state="visible", timeout=20_000)
    row.locator(".ant-dropdown-trigger").click()
    page.locator(".ant-dropdown:visible").get_by_text("Delete", exact=True).click()
    with page.expect_response(lambda r: r.request.method == "PUT" and "/cancel/" in r.url, timeout=30_000) as info:
        page.locator(".ant-modal:visible, .ant-popover:visible").get_by_role("button", name="Yes, cancel it").last.click()
    lst.settle()
    return {"status": info.value.status, "path": info.value.url.split("/secured/")[-1], "resp": info.value.text()[:200]}


def _category(page, key, tag, suffix) -> str:
    name = _qa(key, tag, suffix)
    _made(CzList(page, SPECS[key]).open(), key, name)
    return name


@allure.epic("Customization")
@pytest.mark.parametrize("key", list(KINDS))
class TestCategoriesInAccounting:

    @allure.story("TC-CZ-IC-04 / EC-04: a new category is offered in Add Income / Add Expense")
    def test_category_offered(self, page, pharmacy, key, tag):
        spec, entry, _, _ = KINDS[key]
        name = _category(page, key, tag, "Offer")
        lst = EntryList(page, entry).open()
        lst.open_add()
        typed = lst.options("category", name)
        everything = lst.options("category")
        lst.close_drawer()
        attach("offered", {"typed": typed, "all": everything[:50]})
        assert name in typed or name in everything, f"{name!r} is not offered in Add {entry.entity}: {typed or everything[:20]}"

    @allure.story("TC-CZ-IC-05/06 / EC-05/07: an entry in the category moves CASH and the Cash Closer; renaming the used category follows "
                  "on the entry; cancelling the entry puts the money back")
    def test_entry_moves_money_and_rename(self, page, pharmacy, key, tag):
        spec, entry, sign, _ = KINDS[key]
        name = _category(page, key, tag, "Use")
        before = _money(page)
        lst = EntryList(page, entry).open()
        tile_before = lst.total_tile()
        got = lst.add(name, 100, "CASH", note=f"QA CZ {tag}")
        attach("add", {k: got.get(k) for k in ("status", "method", "path", "body", "resp", "toast", "errors", "chosen")})
        assert _ok(got), f"the Tk 100 {entry.entity} was not saved: {got['status']} {got['resp'][:200]} {got['toast']} {got['errors']}"
        after = _money(page)
        lst.open()
        rows = _entries(page, entry, name)
        c = Checks()
        c.true("entry listed under the category", bool(rows), str(rows[:1]))
        c.true("total tile +1", lst.total_tile() == (tile_before or 0) + 1, f"{tile_before} -> {lst.total_tile()}")
        c.true(f"CASH {'+' if sign > 0 else '-'}100", round(after["cash"] - before["cash"], 2) == 100 * sign, f"{before} -> {after}")
        c.true(f"Cash Closer expected CASH {'+' if sign > 0 else '-'}100", round(after["closer"] - before["closer"], 2) == 100 * sign,
               f"{before} -> {after}")
        new = name + " Ren"
        ren = CzList(page, spec).open().edit(name, new)
        attach("rename", {k: ren.get(k) for k in ("status", "path", "resp", "toast", "errors")})
        c.true("used category can be renamed", _ok(ren), f"{ren['status']} {ren['resp'][:150]}")
        if _ok(ren):
            shown = EntryList(page, entry).open().rows()
            c.true("entry shows the new name", any(new in r for r in shown), str(shown[:3]))
            c.true("cash unchanged by the rename", round(_money(page)["cash"] - after["cash"], 2) == 0, "")
        cancel = _cancel_entry(page, entry, new if _ok(ren) else name)
        attach("cancel", cancel)
        back = _money(page)
        c.true("cancel accepted", _ok(cancel), str(cancel))
        c.true("cancel puts CASH back", round(back["cash"] - before["cash"], 2) == 0, f"{before} -> {after} -> {back}")
        c.true("cancel puts the Cash Closer back", round(back["closer"] - before["closer"], 2) == 0, f"{before} -> {after} -> {back}")
        c.finish()

    @allure.story("TC-CZ-IC-07 / EC-08: a used category can only be edited, never deleted (product owner, 2026-12-07)")
    def test_delete_used_category(self, page, pharmacy, key, tag):
        spec, entry, _, _ = KINDS[key]
        name = _category(page, key, tag, "Del")
        got = EntryList(page, entry).open().add(name, 10, "CASH")
        assert _ok(got), f"set-up entry failed: {got['status']} {got['resp'][:150]}"
        cz = CzList(page, spec).open()
        cz.search(name)
        acts = cz.row_actions(name)
        attach("row actions", acts)
        _cancel_entry(page, entry, name)
        assert acts["edit"] and not acts["delete"], f"expected Edit only on the used category {name!r}: {acts}"

    @allure.story("TC-CZ-IC-08: the same name as an Income and as an Expense category is allowed and kept apart")
    def test_same_name_both_lists(self, page, pharmacy, key, tag):
        if key == "expense":
            pytest.skip("covered once, from the income side")
        name = f"QA CZ Both {tag}"
        inc = CzList(page, SPECS["income"]).open().create(name)
        exp = CzList(page, SPECS["expense"]).open().create(name)
        api = CzApi(page)
        attach("both", {"income": [inc["status"], inc["resp"][:200]], "expense": [exp["status"], exp["resp"][:200]]})
        c = Checks()
        c.true("income created", _ok(inc), f"{inc['status']} {inc['resp'][:150]}")
        c.true("expense with the same name created (separate lists)", _ok(exp), f"{exp['status']} {exp['resp'][:150]}")
        c.true("income list has it once", len(api.find(SPECS["income"], name)) == 1, "")
        c.true("expense list has it once", len(api.find(SPECS["expense"], name)) == (1 if _ok(exp) else 0), "")
        c.finish()

    @allure.story("TC-CZ-IC-09 / EC-09: a category made in B-1 is not listed for the other pharmacy (read-only check)")
    @pytest.mark.security
    def test_per_pharmacy_scope(self, page, pharmacy, key, tag):
        spec, _, _, _ = KINDS[key]
        name = _category(page, key, tag, "Scope")
        status, text = CzApi(page).call("GET", spec.api.format(pid=OTHER_PID) + "?page=0&size=200")
        attach("other pharmacy", {"status": status, "body": text[:2000]})
        assert status in (200, 403, 404), f"unexpected answer for pharmacy {OTHER_PID}: {status} {text[:200]}"
        assert name not in text, f"{name!r} (made in 602) is listed for pharmacy {OTHER_PID}"

    @allure.story("TC-CZ-IC-10 / EC-10: the list filtered by the category shows only its entries; the total equals their sum")
    def test_filter_by_category(self, page, pharmacy, key, tag):
        spec, entry, _, _ = KINDS[key]
        name = _category(page, key, tag, "Filt")
        lst = EntryList(page, entry).open()
        for amt in (10, 15):
            got = lst.add(name, amt, "CASH")
            assert _ok(got), f"set-up entry Tk {amt} failed: {got['status']} {got['resp'][:150]}"
            lst.open()
        flt = page.locator("main .ant-select").filter(has_text=re.compile("category", re.I)).first
        flt.click()
        flt.locator("input").first.fill(name)
        page.wait_for_timeout(900)
        page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(has_text=name).first.click()
        lst.settle(3_000)
        rows = lst.rows()
        amounts = [float(m.group(1).replace(",", "")) for r in rows for m in [re.search(r"Tk\s*([\d,.]+)", r)] if m]
        attach("filtered", {"rows": rows, "amounts": amounts, "tile": lst.total_tile()})
        for _ in range(2):
            _cancel_entry(page, entry, name)
        c = Checks()
        c.true("only the category's entries", rows and all(name in r for r in rows), str(rows[:4]))
        c.true("two entries", len(rows) == 2, str(len(rows)))
        c.true("amounts add up to 25", round(sum(amounts), 2) == 25, str(amounts))
        c.finish()


@allure.epic("Customization")
class TestExpenseLimits:

    @allure.story("TC-CZ-EC-06: an expense larger than the CASH balance is refused, or the balance follows it exactly (rule to confirm)")
    @pytest.mark.boundary
    def test_expense_above_cash_balance(self, page, pharmacy, tag):
        name = _category(page, "expense", tag, "Big")
        # an accepted oversized expense must be reversible: prove it on Tk 1 first
        start = _money(page)
        probe = EntryList(page, EXPENSE).open().add(name, 1, "CASH")
        assert _ok(probe), f"set-up: the Tk 1 expense failed: {probe['status']} {probe['resp'][:150]}"
        undo = _cancel_entry(page, EXPENSE, name)
        if _money(page)["cash"] != start["cash"]:
            pytest.skip(f"an expense cannot be reversed here ({undo['status']}), so the oversized one is not sent")
        before = _money(page)
        amount = int(max(before["cash"], 0)) + 1_000
        got = EntryList(page, EXPENSE).open().add(name, amount, "CASH")
        attach("big expense", {"cash": before, "amount": amount, "status": got["status"], "resp": got["resp"][:300], "toast": got["toast"]})
        if not _ok(got):
            return
        after = _money(page)
        cancel = _cancel_entry(page, EXPENSE, name)
        restored = _money(page)
        attach("cancelled", {"cancel": cancel, "restored": restored})
        assert restored["cash"] == before["cash"], f"CLEAN-UP FAILED: Tk {amount} expense in {name!r} is still booked: {before} -> {restored}"
        assert round(after["cash"] - before["cash"], 2) == -amount, (
            f"an expense of Tk {amount} above the CASH balance Tk {before['cash']} was accepted and CASH moved {before} -> {after}")
        pytest.fail(f"accepted: an expense of Tk {amount} with only Tk {before['cash']} in CASH (CASH now {after['cash']}; cancel: "
                    f"{cancel.get('status')}). Rule to confirm (EC-06)")
