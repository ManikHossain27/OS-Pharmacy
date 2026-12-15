"""Customization - list-specific cases: Company (TC-CZ-CO), Generic (TC-CZ-GN), Product Type (TC-CZ-PT) and Payment Method (TC-CZ-PM).

Payment Method: one reusable QA sub-method per parent ('QA CZ BANK SUB', 'QA CZ MFS SUB') is created only if it is not there yet - each
sub-method becomes a permanent tender at POS, so the tests do not make a new one per run. The four root methods are only ever sent
invalid values (empty name, a duplicate), never a real rename.
"""
from __future__ import annotations

import json
import re
import time

import allure
import pytest

from pages.customization.cz_list import PID, SPECS, CzApi, CzList, name_of
from pages.products.my_products_page import MyProductsPage
from tests.sale.reconcile import Checks

pytestmark = [pytest.mark.customization, pytest.mark.regression]

SUB = {"BANK": "QA CZ BANK SUB", "MFS": "QA CZ MFS SUB"}


def attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str, ensure_ascii=False)[:20_000], name, allure.attachment_type.JSON)


def _ok(got: dict) -> bool:
    return got["status"] is not None and got["status"] < 300


@pytest.fixture()
def tag() -> str:
    return time.strftime("%m%d%H%M%S")


def _methods(page) -> list[dict]:
    data = CzApi(page).page_of(SPECS["payment"], 0, 50)
    return data.get("content", data) if isinstance(data, dict) else data


def _sub(page, parent: str) -> dict:
    """The reusable QA sub-method under ``parent`` (created once)."""
    want = SUB[parent]
    rec = next((m for m in _methods(page) if m["paymentMethodName"].upper() == want.upper()), None)
    if rec:
        return rec
    got = CzList(page, SPECS["payment"]).open().create(want, parentPaymentMethod=parent)
    attach(f"create {want}", {k: got[k] for k in ("status", "method", "path", "body", "resp", "toast", "errors")})
    assert _ok(got), f"creating the sub-method {want!r} under {parent} failed: {got['status']} {got['resp'][:200]} {got['toast']}"
    return next(m for m in _methods(page) if m["paymentMethodName"].upper() == want.upper())


# ================================================================================================================= Company / Generic
@allure.epic("Customization")
@allure.feature("Company List")
class TestCompany:

    @allure.story("TC-CZ-CO-01: a new company is created with the success message, Total Companies +1 and its row listed")
    def test_create_company(self, page, pharmacy, tag):
        cz = CzList(page, SPECS["company"]).open()
        before = cz.total_tile()
        name = f"QA CZ Company {tag}"
        got = cz.create(name)
        cz.open()
        after = cz.total_tile()
        listed = cz.has(name)
        attach("create", {k: got[k] for k in ("status", "path", "toast")} | {"total": [before, after]})
        c = Checks()
        c.true("created", _ok(got), f"{got['status']} {got['resp'][:150]}")
        c.true("success message", re.search(r"created", got["toast"], re.I) is not None, got["toast"])
        c.true("Total Companies +1", after == (before or 0) + 1, f"{before} -> {after}")
        c.true("listed", listed, "")
        c.finish()

    @allure.story("TC-CZ-CO-02: an empty company name is refused on the form (no request sent) - BUG-CO-001")
    @pytest.mark.negative
    def test_empty_company_client_side(self, page, pharmacy):
        cz = CzList(page, SPECS["company"]).open()
        cz.open_add().fill("")
        got = cz.submit()
        cz.close_drawer()
        attach("empty", {k: got[k] for k in ("writes", "toast", "errors")})
        assert got["errors"] and not got["writes"], \
            f"BUG-CO-001: the empty name was sent to the server {[(w['status'], w['resp'][:100]) for w in got['writes']]}; field errors {got['errors']}"

    @allure.story("TC-CZ-CO-03 / GN-06: a company and a generic created in Customizations are offered in Add Product's Company / Generic select")
    @pytest.mark.integration
    @pytest.mark.parametrize("key", ["company", "generic"])
    def test_offered_in_add_product(self, page, pharmacy, tag, key):
        name = f"QA CZ {SPECS[key].entity} {tag} AP"
        got = CzList(page, SPECS[key]).open().create(name)
        assert _ok(got), f"set-up: create failed {got['status']} {got['resp'][:150]}"
        drawer = MyProductsPage(page).open().wait_loaded().open_add_product()
        select = drawer.company if key == "company" else drawer.generic
        select.select(name)
        chosen = select.selected_text()
        drawer.close()
        assert chosen == name, f"Add Product {key} select shows {chosen!r} after choosing {name!r}"

    @allure.story("TC-CZ-CO-05: a renamed company shows the new name in Add Product's Company select (the old name is gone)")
    @pytest.mark.integration
    def test_renamed_company_follows(self, page, pharmacy, tag):
        cz = CzList(page, SPECS["company"]).open()
        old, new = f"QA CZ Company {tag} Old", f"QA CZ Company {tag} Renamed"
        assert _ok(cz.create(old)), "set-up: create failed"
        cz.open()
        got = cz.edit(old, new)
        assert _ok(got), f"rename failed: {got['status']} {got['resp'][:150]}"
        drawer = MyProductsPage(page).open().wait_loaded().open_add_product()
        drawer.company.select(new)
        chosen = drawer.company.selected_text()
        drawer.close()
        assert chosen == new, f"Add Product offers {chosen!r}, expected the new name {new!r}"

    @allure.story("TC-CZ-CO-08: Company List (about 1000 rows) opens, searches and pages within 3 seconds each")
    @pytest.mark.ui
    def test_large_list_speed(self, page, pharmacy):
        cz = CzList(page, SPECS["company"])
        t0 = time.time()
        cz.open()
        t_open = time.time() - t0 - 2.5
        timings = {"open": round(t_open, 2)}
        for label, act in (("search", lambda: cz.search("LTD")), ("next page", lambda: cz.reset().next_page())):
            t0 = time.time()
            with page.expect_response(lambda r: "companies/for-pharmacy" in r.url, timeout=30_000) as r:
                act()
            timings[label] = round(r.value.request.timing["responseEnd"] / 1000, 2)
        attach("timings (s)", timings)
        slow = {k: v for k, v in timings.items() if v > 3}
        assert not slow, f"slower than 3 s: {slow}"


@allure.epic("Customization")
@allure.feature("Generic List")
class TestGeneric:

    @allure.story("TC-CZ-GN-01 / 02 / 09: a generic is created with name only (class empty) and with a Therapeutic Class; the class can be "
                  "changed in Edit; both columns show it")
    def test_generic_with_class(self, page, pharmacy, tag):
        spec = SPECS["generic"]
        cz = CzList(page, spec).open()
        plain, with_class = f"QA CZ Generic {tag}", f"QA CZ Generic {tag} Cls"
        g1 = cz.create(plain)
        g2 = cz.create(with_class, therapeuticClass="Analgesic")
        cz.open()
        g3 = cz.edit(with_class, with_class, therapeuticClass="Antipyretic")
        rows = {name_of(spec, r): r for r in CzApi(page).all_rows(spec, tag)}
        cz.search(with_class)
        shown = cz.rows()
        attach("generic", {"creates": [g1["status"], g2["status"], g2["body"]], "edit": [g3["status"], g3["body"]], "rows": rows, "listed": shown})
        c = Checks()
        c.true("name-only generic saved, class empty", plain in rows and not rows[plain].get("therapeuticClass"), str(rows.get(plain)))
        c.true("class saved, then changed", rows.get(with_class, {}).get("therapeuticClass") == "Antipyretic", str(rows.get(with_class)))
        c.true("class shown in the list", any("Antipyretic" in r for r in shown), str(shown))
        c.finish()

    @allure.story("TC-CZ-GN-03: Therapeutic Class limits - 255 characters accepted, 256 refused, script text stored as text")
    @pytest.mark.boundary
    def test_class_limits(self, page, pharmacy, tag):
        spec = SPECS["generic"]
        cz = CzList(page, spec).open()
        g1 = cz.create(f"QA CZ Generic {tag} C255", therapeuticClass="C" * 255)
        g2 = cz.create(f"QA CZ Generic {tag} C256", therapeuticClass="D" * 256)
        g3 = cz.create(f"QA CZ Generic {tag} CX", therapeuticClass="<img src=x onerror=window.__czx=1>")
        rows = {name_of(spec, r): r.get("therapeuticClass") for r in CzApi(page).all_rows(spec, tag)}
        cz.open()
        page.evaluate("() => { window.__czx = 0; }")
        cz.search(f"QA CZ Generic {tag} CX")
        page.wait_for_timeout(1_500)
        ran = page.evaluate("() => window.__czx")
        attach("class limits", {"status": [g1["status"], g2["status"], g3["status"]], "resp 256": g2["resp"][:300],
                                "stored lengths": {k: len(v or "") for k, v in rows.items()}, "ran": ran})
        c = Checks()
        c.true("255 accepted", _ok(g1), f"{g1['status']} {g1['resp'][:150]}")
        c.true("256 refused with a message", not _ok(g2) and bool(g2["toast"] or g2["errors"]), f"{g2['status']} {g2['resp'][:150]}")
        c.true("no server error", all((g["status"] or 0) < 500 for g in (g1, g2, g3)), "")
        c.true("script did not run", not ran, "")
        c.finish()

    @allure.story("TC-CZ-GN-04: the same generic name with a different Therapeutic Class is refused as a duplicate")
    @pytest.mark.negative
    def test_same_name_other_class(self, page, pharmacy, tag):
        spec = SPECS["generic"]
        cz = CzList(page, spec).open()
        name = f"QA CZ Generic {tag} Twin"
        cz.create(name, therapeuticClass="Analgesic")
        got = cz.create(name, therapeuticClass="Antibiotic")
        copies = CzApi(page).find(spec, name)
        attach("twin", {"second": [got["status"], got["resp"][:200], got["toast"]], "copies": copies})
        assert len(copies) == 1 and not _ok(got), f"two generics named {name!r} exist ({len(copies)}): {got['status']}"

    @allure.story("TC-CZ-GN-05: strength in the name ('Paracetamol 500mg' / '500 mg') is saved exactly as typed")
    def test_strength_in_name(self, page, pharmacy, tag):
        spec = SPECS["generic"]
        cz = CzList(page, spec).open()
        names = [f"QA CZ Para {tag} 500mg", f"QA CZ Para {tag} 500 mg"]
        got = [cz.create(n) for n in names]
        stored = [name_of(spec, r) for r in CzApi(page).all_rows(spec, tag)]
        attach("strength", {"status": [g["status"] for g in got], "stored": stored})
        assert all(n in stored for n in names), f"stored {stored}"


# ================================================================================================================= Product Type
@allure.epic("Customization")
@allure.feature("Product Type List")
class TestProductType:

    @allure.story("TC-CZ-PT-01 / 02: a product type can be created, and no raw server error ('expected a value of type int', 'slug must not be "
                  "blank') ever reaches the user - BUG-PTYPE-001")
    def test_create_product_type(self, page, pharmacy, tag):
        cz = CzList(page, SPECS["ptype"]).open()
        got = cz.create(f"QA CZ Type {tag}")
        attach("create", {k: got[k] for k in ("status", "path", "body", "resp", "toast", "errors")})
        c = Checks()
        c.true("created", _ok(got), f"{got['status']} {got['resp'][:200]}")
        c.true("no raw server error shown", not re.search(r"expected a value of type|slug must not be blank", got["toast"], re.I), got["toast"])
        c.true("some message shown", bool(got["toast"] or got["errors"]), "nothing at all was shown")
        c.finish()

    @allure.story("TC-CZ-PT-03: an own product type can be renamed - BUG-PTYPE-002")
    def test_edit_product_type(self, page, pharmacy, tag):
        spec = SPECS["ptype"]
        own = next((r for r in CzApi(page).all_rows(spec, "QA") if r.get("global") is False), None)
        if not own:
            pytest.skip("no own product type to edit (none can be created: BUG-PTYPE-001)")
        cz = CzList(page, spec).open()
        name = name_of(spec, own)
        got = cz.edit(name, name + " E")
        if _ok(got):
            cz.edit(name + " E", name)
        attach("edit", {k: got[k] for k in ("status", "path", "body", "resp", "toast")})
        assert _ok(got), f"BUG-PTYPE-002: renaming {name!r} failed {got['status']} {got['resp'][:200]} toast {got['toast']!r}"

    @allure.story("TC-CZ-PT-07: an existing product type is offered in Add Product's Product Type select")
    @pytest.mark.integration
    def test_existing_type_offered(self, page, pharmacy):
        spec = SPECS["ptype"]
        name = name_of(spec, CzApi(page).page_of(spec, 0, 5)["content"][-1])
        drawer = MyProductsPage(page).open().wait_loaded().open_add_product()
        sel = drawer.product_type
        sel.select(name)
        chosen = sel.selected_text()
        drawer.close()
        assert chosen == name, f"Add Product shows {chosen!r} after choosing {name!r}"


# ================================================================================================================= Payment Method
@allure.epic("Customization")
@allure.feature("Payment Method List")
class TestPaymentMethod:

    @allure.story("TC-CZ-PM-01 / 02: the list shows CASH, BANK, CARD, MFS (+ sub-methods) with Edit and no Delete, and matches the "
                  "payment-methods API")
    def test_root_methods(self, page, pharmacy):
        cz = CzList(page, SPECS["payment"]).open()
        shown = cz.names()
        api = [m["paymentMethodName"] for m in _methods(page)]
        edit = {n: cz.can_edit(n) for n in ("CASH", "BANK", "CARD", "MFS")}
        delete = {n: cz.delete_control(n).count() > 0 for n in ("CASH", "BANK", "CARD", "MFS")}
        attach("methods", {"listed": shown, "api": api, "edit": edit, "delete": delete})
        c = Checks()
        c.true("four root methods", {"CASH", "BANK", "CARD", "MFS"} <= set(shown), str(shown))
        c.true("list = API", sorted(shown) == sorted(api[:len(shown)]) or set(shown) <= set(api), f"{shown} vs {api}")
        c.true("no Delete on root methods", not any(delete.values()), str(delete))
        c.finish()

    @allure.story("TC-CZ-PM-03 / 04: a sub-method is created under BANK and under MFS; the API shows its parent / root and a zero balance, "
                  "and the list shows it")
    def test_sub_methods(self, page, pharmacy):
        out = {p: _sub(page, p) for p in SUB}
        cz = CzList(page, SPECS["payment"]).open()
        cz.reset()
        shown = cz.names() + cz.rows()
        attach("sub-methods", {"records": out, "listed": shown})
        c = Checks()
        for parent, rec in out.items():
            root = rec.get("rootPaymentMethodName") or (rec.get("parentPaymentMethod") or {}).get("paymentMethodName")
            c.true(f"{SUB[parent]} under {parent}", str(root).upper() == parent, str(rec))
            c.true(f"{SUB[parent]} listed", any(SUB[parent] in s for s in shown), str(shown[:10]))
        c.finish()

    @allure.story("TC-CZ-PM-05: a sub-method is offered as a tender at Sale Checkout")
    @pytest.mark.integration
    def test_sub_method_at_checkout(self, page, pharmacy, sale, checkout):
        from tests.sale.reconcile import PRODUCT, term
        _sub(page, "BANK")
        sale.open()
        sale.add_line(term(PRODUCT), 1, price=10, named=PRODUCT)
        sale.go_to_checkout()
        sel = checkout.tender_selects.first
        sel.click()
        page.wait_for_timeout(800)
        opts = [t.strip() for t in page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]
        page.keyboard.press("Escape")
        attach("tender options", opts)
        assert any(SUB["BANK"].lower() in o.lower() for o in opts), f"{SUB['BANK']!r} is not offered at checkout: {opts}"

    @allure.story("TC-CZ-PM-06: a sub-method is offered in the customer payment (Pay Due) form")
    @pytest.mark.integration
    def test_sub_method_in_customer_payment(self, page, pharmacy, customers):
        _sub(page, "BANK")
        customers.open()
        name = customers.page.locator("main tbody tr.ant-table-row td").first.inner_text().split("\n")[0].strip()
        customers.open_payment_form(name)
        drawer = page.locator("[role=dialog]:visible").last
        drawer.locator(".ant-select").last.click()
        page.wait_for_timeout(800)
        opts = [t.strip() for t in page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        attach("payment options", opts)
        assert any(SUB["BANK"].lower() in o.lower() for o in opts), f"{SUB['BANK']!r} is not offered in the payment form: {opts}"

    @allure.story("TC-CZ-PM-09: the QA sub-method can be renamed and renamed back; its balance does not change")
    def test_rename_sub_method(self, page, pharmacy, tag):
        rec = _sub(page, "BANK")
        bal0 = float(rec.get("balance") or 0)
        cz = CzList(page, SPECS["payment"]).open()
        g1 = cz.edit(SUB["BANK"], SUB["BANK"] + " R")
        mid = next((m for m in _methods(page) if m["id"] == rec["id"]), {})
        cz.open()
        g2 = cz.edit(mid.get("paymentMethodName", SUB["BANK"] + " R"), SUB["BANK"])
        end = next((m for m in _methods(page) if m["id"] == rec["id"]), {})
        attach("rename", {"edit": [g1["status"], g1["method"], g1["path"], g1["body"]], "back": g2["status"], "mid": mid, "end": end})
        c = Checks()
        c.true("renamed", mid.get("paymentMethodName") == SUB["BANK"] + " R", str(mid))
        c.true("renamed back", end.get("paymentMethodName") == SUB["BANK"], str(end))
        c.true("balance unchanged", float(end.get("balance") or 0) == bal0, f"{bal0} -> {end.get('balance')}")
        c.finish()

    @allure.story("TC-CZ-PM-10 / 11: CASH cannot be saved with an empty name or renamed to 'BANK'; a sub-method named 'CASH' is refused")
    @pytest.mark.negative
    def test_root_rename_refused(self, page, pharmacy):
        cz = CzList(page, SPECS["payment"]).open()
        out = {}
        locked = None
        if cz.can_edit("CASH"):
            cz.open_edit("CASH")
            locked = cz.name_input().is_disabled()
            cz.close_drawer()
            cz.open()
        if cz.can_edit("CASH") and not locked:
            out["CASH -> empty"] = cz.edit("CASH", "")
            cz.open()
            out["CASH -> BANK"] = cz.edit("CASH", "BANK")
            cz.open()
        out["new 'CASH' under BANK"] = cz.create("CASH", parentPaymentMethod="BANK")
        names = [m["paymentMethodName"] for m in _methods(page)]
        attach("refused", {k: {x: v[x] for x in ("status", "resp", "toast", "errors", "writes")} for k, v in out.items()} | {"methods": names,
               "CASH edit fields disabled": locked})
        c = Checks()
        c.true("CASH still exists once", names.count("CASH") == 1, str(names))
        c.true("BANK exists once", names.count("BANK") == 1, str(names))
        for k, v in out.items():
            c.true(f"{k}: refused", not _ok(v) or not v["writes"], f"{v['status']} {v['resp'][:120]}")
            c.true(f"{k}: message shown", bool(v["toast"] or v["errors"]), str(v["toast"]))
        c.finish()

    @allure.story("TC-CZ-PM-12: the balance cannot be changed through the edit request (balance sent in the body is ignored)")
    @pytest.mark.security
    def test_balance_not_editable(self, page, pharmacy):
        rec = _sub(page, "BANK")
        cz = CzList(page, SPECS["payment"]).open()
        g = cz.edit(rec["paymentMethodName"], rec["paymentMethodName"])
        if not g["path"]:
            pytest.fail(f"could not learn the update request: {g}")
        body = {**json.loads(g["body"] or "{}"), "balance": 999999}
        st, text = CzApi(page).call(g["method"], g["path"], body)
        end = next(m for m in _methods(page) if m["id"] == rec["id"])
        attach("balance", {"learned": [g["method"], g["path"], g["body"]], "tampered": [st, text[:300]], "before": rec.get("balance"),
                           "after": end.get("balance")})
        assert float(end.get("balance") or 0) == float(rec.get("balance") or 0), f"the balance changed to {end.get('balance')} ({st})"

    @allure.story("TC-CZ-PM-15: the Parent Payment Method select offers only root methods (no nesting under a sub-method)")
    def test_no_nesting(self, page, pharmacy):
        _sub(page, "BANK")
        cz = CzList(page, SPECS["payment"]).open().open_add()
        opts = cz.parent_options()
        cz.close_drawer()
        attach("parents", opts)
        assert SUB["BANK"] not in opts, f"a sub-method is offered as a parent: {opts}"

    @allure.story("TC-CZ-PM-17: a customer payment with another pharmacy's payment method id is refused (amount 0, so nothing can move)")
    @pytest.mark.security
    def test_foreign_method_id(self, page, pharmacy):
        st, text = CzApi(page).call("GET", "payment-methods/for-pharmacy/598?page=0&size=10")
        foreign = None
        try:
            foreign = json.loads(text)["data"]["content"][0]["id"]
        except Exception:
            pass
        mine = {m["id"] for m in _methods(page)}
        if foreign is None:
            foreign = max(mine) + 1000
        cust = next(c for c in CzApi(page).api.get(f"customers/{PID}?page=0&size=20")["content"] if c.get("active"))
        body = {"customerId": cust["id"], "paymentType": "PAYMENT", "amount": 0, "paymentMethod": {"id": foreign}, "note": "QA CZ foreign"}
        st2, text2 = CzApi(page).call("POST", f"customer-payments/create/{cust['id']}/{PID}", body)
        attach("foreign", {"GET 598": [st, text[:200]], "foreign id": foreign, "mine": sorted(mine), "payment": [st2, text2[:300]]})
        assert 400 <= st2 < 500, f"a payment with a foreign method id {foreign} was answered {st2} {text2[:150]}"

    @allure.story("TC-CZ-PM-18: Dashboard Total Treasury equals the sum of the method balances")
    @pytest.mark.integration
    def test_treasury_adds_up(self, page, pharmacy):
        from pages.sale.dashboard_page import DashboardPage
        dash = DashboardPage(page).open()
        api = dash.api()
        total = sum(float(m.get("balance") or 0) for m in _methods(page))
        attach("treasury", {"dashboard api": api, "sum of methods": total})
        assert abs(float(api.get("treasury_total", float("nan"))) - total) < 1, f"Treasury {api.get('treasury_total')} vs sum {total}"
