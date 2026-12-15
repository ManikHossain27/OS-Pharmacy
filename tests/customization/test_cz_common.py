"""Customization - behaviour common to all six lists (TC-CZ-ALL-*), parametrized over Company, Generic, Product Type, Payment Method,
Income Category and Expense Category lists. Every created record is named 'QA CZ <list> <run tag> ...'. No shared (tenant-global) record is
changed: the shared-row and other-pharmacy API checks send an invalid body (empty name), so nothing can be saved even if the server were to
accept the call. Payment Method records are not created here (each one becomes a permanent tender in POS): its create rules run in
test_cz_payment_methods.py on one reusable QA sub-method.
"""
from __future__ import annotations

import json
import re
import time

import allure
import pytest

from pages.customization.cz_list import MENU, PID, SPECS, CzApi, CzList, name_of
from tests.sale.reconcile import Checks

pytestmark = [pytest.mark.customization, pytest.mark.regression]

ALL = list(SPECS)
CREATABLE = ["company", "generic", "ptype", "income", "expense"]
OTHER_PID = "598"


def attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str, ensure_ascii=False)[:20_000], name, allure.attachment_type.JSON)


@pytest.fixture()
def tag() -> str:
    return time.strftime("%m%d%H%M%S")


def _cz(page, key) -> CzList:
    return CzList(page, SPECS[key]).open()


def _qa(key: str, tag: str, suffix: str = "") -> str:
    return f"QA CZ {SPECS[key].entity.split()[0]} {tag}{(' ' + suffix) if suffix else ''}"


def _ok(got: dict) -> bool:
    return got["status"] is not None and got["status"] < 300


def _made(cz: CzList, key: str, name: str, **extras) -> dict:
    """Create ``name``; a Product Type create that fails (BUG-PTYPE-001) blocks the test instead of failing it as something else."""
    got = cz.create(name, **extras)
    attach(f"create {name}", {k: got[k] for k in ("status", "method", "path", "body", "resp", "toast", "errors")})
    if not _ok(got):
        if key == "ptype":
            pytest.skip(f"Blocked by BUG-PTYPE-001: a Product Type cannot be created ({got['status']} {got['resp'][:150]})")
        pytest.fail(f"set-up: creating {name!r} failed: {got['status']} {got['resp'][:200]} {got['toast']} {got['errors']}")
    return got


# ================================================================================================================= list screen
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestListScreen:

    @allure.story("TC-CZ-ALL-01: each list opens from the Customizations menu with its title, total tile and table, at its own URL")
    @pytest.mark.parametrize("key", ALL)
    def test_opens_from_menu(self, page, pharmacy, key):
        spec = SPECS[key]
        errors: list = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(CzList(page, spec).base_url + "dashboard")
        page.locator("aside").get_by_text("Customizations", exact=True).first.click()
        page.wait_for_timeout(1_000)
        page.locator("aside").get_by_text(MENU[key], exact=True).first.click()
        cz = CzList(page, spec)
        page.get_by_text(spec.tile).first.wait_for(timeout=60_000)
        cz.settle()
        attach("screen", {"url": page.url, "text": cz.text()[:800], "console errors": errors[:10]})
        c = Checks()
        c.true("URL", page.url.rstrip("/").endswith("/" + spec.route), page.url)
        c.true("title shown", spec.title in cz.text(), cz.text()[:200])
        c.true("total tile shown", cz.total_tile() is not None, cz.text()[:300])
        c.true("table shown", page.locator("main table").count() > 0, "")
        c.true("Add button shown", page.get_by_role("button", name=re.compile(re.escape(spec.add_label))).count() > 0, "")
        c.finish()

    @allure.story("TC-CZ-ALL-02: the 'Total ...' tile equals the pager total and the list API totalElements")
    @pytest.mark.parametrize("key", ALL)
    def test_total_tile_matches(self, page, pharmacy, key):
        cz = _cz(page, key)
        api_total = CzApi(page).total(SPECS[key])
        tile, pager = cz.total_tile(), cz.pager_total()
        attach("totals", {"tile": tile, "pager": pager, "api": api_total})
        c = Checks()
        c.true("tile = API totalElements", tile == api_total, f"tile {tile}, API {api_total}")
        c.true("pager = API totalElements", pager == api_total or (api_total == 0 and pager in (0, None)), f"pager {pager}, API {api_total}")
        c.finish()

    @allure.story("TC-CZ-ALL-03: search finds a record by its full name, part of it, another case and with spaces around; other rows are "
                  "filtered out")
    @pytest.mark.parametrize("key", ALL)
    def test_search_forms(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        rows = CzApi(page).page_of(spec, 0, 20).get("content", [])
        if not rows:
            if key not in CREATABLE:
                pytest.skip("the list is empty")
            _made(cz, key, _qa(key, tag, "Search"))
            rows = CzApi(page).page_of(spec, 0, 20).get("content", [])
        name = max((name_of(spec, r) for r in rows), key=len)
        part = name[1:min(len(name), 8)].strip()
        results = {}
        for label, term in (("full", name), ("part", part), ("lower", name.lower()), ("spaces", f"  {name}  ")):
            cz.search(term)
            results[label] = cz.names()
        cz.reset()
        attach("search", {"name": name, "part": part, "results": results})
        c = Checks()
        for label, got in results.items():
            c.true(f"search '{label}' finds it", any(n.strip().lower() == name.lower() for n in got), str(got[:5]))
            if label != "part":
                c.true(f"search '{label}' filters others out", all(name.lower() in n.lower() for n in got), str(got[:5]))
        c.true("partial search rows all contain the part", all(part.lower() in n.lower() for n in results["part"]), str(results["part"][:8]))
        c.finish()

    @allure.story("TC-CZ-ALL-04: search with no match shows an empty state; '%', '_', a quote and '<b>' are taken literally (no wildcard, "
                  "no error)")
    @pytest.mark.parametrize("key", ALL)
    def test_search_no_match_and_wildcards(self, page, pharmacy, key):
        cz = _cz(page, key)
        total = cz.total_tile()
        out = {}
        crashes: list = []
        page.on("pageerror", lambda e: crashes.append(str(e)[:150]))
        for term in ("QA-NO-SUCH-XYZ-987", "%", "_", "'", "<b>x</b>"):
            before = len(crashes)
            try:
                cz.search(term)
                page.locator("main").wait_for(state="visible", timeout=8_000)
                out[term] = {"rows": cz.names()[:5], "count": len(cz.names()), "text": cz.text()[-200:], "crash": crashes[before:]}
            except Exception as e:  # the whole page went blank (e.g. 'URI malformed' on '%', 2026-12-06): note it, reload, go on
                out[term] = {"rows": [], "count": -1, "text": "PAGE CRASHED " + str(e)[:80], "crash": crashes[before:]}
                cz = _cz(page, key)
        cz.reset()
        attach("search", {"total": total, "results": out})
        c = Checks()
        c.true("no match: empty state", out["QA-NO-SUCH-XYZ-987"]["count"] == 0 and re.search(r"No .* found|No data", out["QA-NO-SUCH-XYZ-987"]["text"], re.I)
               is not None, str(out["QA-NO-SUCH-XYZ-987"]))
        for term in ("%", "_"):
            rows = out[term]["rows"]
            c.true(f"'{term}' is not a wildcard", all(term in r for r in rows), str(rows))
        for term, v in out.items():
            c.true(f"'{term}': page did not crash", v["count"] >= 0 and not v["crash"], f"{v['text'][:90]} {v['crash']}")
        c.true("no error shown", not any(re.search(r"error|exception|500", v["text"], re.I) for v in out.values()), "")
        c.finish()

    @allure.story("TC-CZ-ALL-05: the lists are not sortable (product owner, 2026-12-07): the headers offer no sort control")
    @pytest.mark.parametrize("key", ALL)
    def test_no_sort_control(self, page, pharmacy, key):
        _cz(page, key)
        n = page.locator("main thead .ant-table-column-sorters, main thead .ant-table-column-sorter").count()
        assert n == 0, f"the list offers {n} sort control(s), but it should not be sortable"

    @allure.story("TC-CZ-ALL-06: paging - pages do not overlap, page size 10 / 20 / 50 shows that many rows, the last page holds the rest")
    @pytest.mark.parametrize("key", ["company", "generic", "ptype"])
    def test_paging(self, page, pharmacy, key):
        cz = _cz(page, key)
        total = cz.pager_total()
        sizes = {}
        for size in (10, 50, 20):
            cz.set_page_size(size)
            sizes[size] = len(cz.names())
        p1 = cz.names()
        cz.go_page(2)
        p2 = cz.names()
        attach("paging", {"total": total, "rows by size": sizes, "page1": p1, "page2": p2, "pages": cz.page_numbers()})
        c = Checks()
        for size, n in sizes.items():
            c.true(f"size {size} shows {size} rows", n == min(size, total or 0), f"{n} rows")
        c.true("page 1 and 2 do not overlap", not set(p1) & set(p2), str(set(p1) & set(p2)))
        c.true("page 2 is full", len(p2) == min(20, (total or 0) - 20), f"{len(p2)} rows")
        c.finish()

    @allure.story("TC-CZ-ALL-07: search with more than one page of results, page 2 of the results, then clearing the search returns to page 1 "
                  "of the full list")
    @pytest.mark.parametrize("key", ["company", "generic", "ptype"])
    def test_search_and_paging(self, page, pharmacy, key):
        cz = _cz(page, key)
        full_total = cz.pager_total()
        cz.search("A")
        res_total = cz.pager_total()
        if not res_total or res_total <= 20:
            pytest.skip(f"search 'A' has {res_total} results (one page)")
        cz.go_page(2)
        p2 = cz.names()
        cz.search("")
        after_total, active = cz.pager_total(), page.locator("main .ant-pagination-item-active").inner_text().strip()
        attach("search+paging", {"full": full_total, "results": res_total, "page2": p2, "after clear": after_total, "active page": active})
        c = Checks()
        c.true("page 2 rows match the search", all("a" in n.lower() for n in p2), str(p2[:8]))
        c.true("clearing shows the full list", after_total == full_total, f"{after_total} vs {full_total}")
        c.true("clearing returns to page 1", active == "1", active)
        c.finish()


# ================================================================================================================= add drawer
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestAddDrawer:

    @allure.story("TC-CZ-ALL-08: the Add drawer opens empty with focus on the name; Cancel, X and Escape close it without creating anything; "
                  "reopening shows empty fields")
    @pytest.mark.parametrize("key", ALL)
    def test_open_and_close(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        before = CzApi(page).total(spec)
        out, writes = {}, []
        page.on("request", lambda r: writes.append(r.url) if r.method in ("POST", "PUT") and "/secured/" in r.url else None)
        for how in ("cancel", "x", "escape"):
            cz.open_add()
            focused = page.evaluate("() => document.activeElement && document.activeElement.id")
            empty = cz.name_input().input_value() == ""
            cz.name_input().fill(_qa(key, tag, how))
            has_way = cz.close_drawer(how)
            out[how] = {"focused": focused, "empty on open": empty, "closed": not cz.drawer().is_visible(), "offered": has_way}
        cz.open_add()
        left = cz.name_input().input_value()
        cz.close_drawer()
        after = CzApi(page).total(spec)
        attach("drawer", {"by way": out, "left-over text": left, "writes": writes, "total": [before, after]})
        c = Checks()
        for how, v in out.items():
            c.true(f"{how}: drawer opened empty", v["empty on open"], str(v))
            c.true(f"{how}: drawer closed", v["closed"], str(v))
        c.true("focus on the name field", out["cancel"]["focused"] == spec.name_id, str(out["cancel"]["focused"]))
        c.true("no left-over text on reopening", left == "", repr(left))
        c.true("nothing created", not writes and after == before, f"{writes} {before} -> {after}")
        c.finish()

    @allure.story("TC-CZ-ALL-09: an empty name and a name of spaces only are refused with a field message before any request is sent")
    @pytest.mark.negative
    @pytest.mark.parametrize("key", ALL)
    @pytest.mark.parametrize("value", ["", "     "], ids=["empty", "spaces"])
    def test_required_name(self, page, pharmacy, key, value):
        spec = SPECS[key]
        cz = _cz(page, key)
        before = CzApi(page).total(spec)
        extras = {"parentPaymentMethod": "BANK"} if key == "payment" else {}
        cz.open_add().fill(value, **extras)
        got = cz.submit()
        cz.close_drawer()
        after = CzApi(page).total(spec)
        attach("required", {k: got[k] for k in ("writes", "toast", "errors")} | {"total": [before, after]})
        c = Checks()
        c.true("nothing created", after == before, f"{before} -> {after}")
        c.true("field message shown", bool(got["errors"]), f"errors {got['errors']}, toast {got['toast']!r}")
        c.true("no request sent", not got["writes"], str([(w["method"], w["path"], w["status"]) for w in got["writes"]]))
        c.finish()


# ================================================================================================================= create rules
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestCreateRules:

    @allure.story("TC-CZ-ALL-10 / 28: a new record is saved trimmed ('  name  ' -> 'name'), the total grows by one, search finds it and it is "
                  "still there after a reload")
    @pytest.mark.parametrize("key", CREATABLE)
    def test_create_trimmed_and_persists(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        before = CzApi(page).total(spec)
        name = _qa(key, tag, "Trim")
        _made(cz, key, f"  {name}  ")
        stored = [name_of(spec, r) for r in CzApi(page).all_rows(spec, name.split()[-2])]
        after = CzApi(page).total(spec)
        cz.open()
        found = cz.has(name)
        attach("trim", {"stored": stored, "total": [before, after]})
        c = Checks()
        c.true("total +1", after == before + 1, f"{before} -> {after}")
        c.true("stored without spaces", name in stored and f"  {name}  " not in stored, str(stored))
        c.true("found after reload", found, "")
        c.finish()

    @allure.story("TC-CZ-ALL-11 / 12: an exact duplicate, a different-case duplicate and a double-space duplicate are refused with a clear "
                  "message; one record remains")
    @pytest.mark.negative
    @pytest.mark.parametrize("key", CREATABLE)
    def test_duplicates_refused(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        name = _qa(key, tag, "Dup")
        _made(cz, key, name)
        out = {}
        for label, value in (("exact", name), ("case", name.lower()), ("double space", name.replace(" ", "  ", 1))):
            got = cz.create(value)
            out[label] = {k: got[k] for k in ("status", "resp", "toast", "errors")}
        copies = CzApi(page).find(spec, name)
        loose = [name_of(spec, r) for r in CzApi(page).all_rows(spec, tag) if "dup" in name_of(spec, r).lower()]
        attach("duplicates", {"attempts": out, "records": loose})
        c = Checks()
        for label in ("exact", "case"):
            c.true(f"{label} duplicate refused", not _ok(out[label]) if out[label]["status"] else True, str(out[label]))
            c.true(f"{label}: message shown", bool(out[label]["toast"] or out[label]["errors"]), str(out[label]))
        c.true("double-space duplicate refused (product owner, 2026-12-07)", not (out["double space"]["status"] and _ok(out["double space"])),
               str(out["double space"]))
        c.true("one record only", len(loose) == 1 and len(copies) == 1, str(loose))
        c.finish()

    @allure.story("TC-CZ-ALL-13: a name equal to an existing SHARED row is refused (no two identical names in one dropdown)")
    @pytest.mark.negative
    @pytest.mark.parametrize("key", ["company", "generic"])
    def test_duplicate_of_shared_row(self, page, pharmacy, key):
        spec = SPECS[key]
        cz = _cz(page, key)
        shared = next((name_of(spec, r) for r in CzApi(page).page_of(spec, 0, 20)["content"] if r.get("global") is not False), None)
        if not shared:
            pytest.skip("no shared row on the first page")
        got = cz.create(shared)
        copies = CzApi(page).find(spec, shared)
        attach("shared dup", {"name": shared, "got": {k: got[k] for k in ("status", "resp", "toast")}, "copies": copies})
        assert not _ok(got) and len(copies) == 1, f"a copy of the shared row {shared!r} was created ({got['status']}): {len(copies)} rows now"

    @allure.story("TC-CZ-ALL-14: name length - 255 characters accepted (or the documented limit), 256 refused with a message; never a server "
                  "error or a silent cut")
    @pytest.mark.boundary
    @pytest.mark.parametrize("key", CREATABLE)
    def test_name_length(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        head = _qa(key, tag, "Len ")
        n255, n256 = (head + "X" * 255)[:255], (head + "Y" * 256)[:256]
        g255 = cz.create(n255)
        g256 = cz.create(n256)
        maxlen = cz.open_add().name_input().get_attribute("maxlength")
        cz.close_drawer()
        stored = [name_of(spec, r) for r in CzApi(page).all_rows(spec, tag)]
        attach("length", {"255": {k: g255[k] for k in ("status", "resp", "toast", "errors")},
                          "256": {k: g256[k] for k in ("status", "resp", "toast", "errors")}, "maxlength": maxlen,
                          "stored lengths": [len(s) for s in stored if "Len" in s]})
        if key == "ptype" and not _ok(g255):
            pytest.skip("Blocked by BUG-PTYPE-001")
        c = Checks()
        c.true("255 chars accepted", _ok(g255) or bool(maxlen), str({k: g255[k] for k in ("status", "resp", "toast")}))
        c.true("256 not saved as typed", n256 not in stored, "a 256-character name was stored")
        c.true("256 refused with a message (or blocked by maxlength)", bool(maxlen) or bool(g256["toast"] or g256["errors"]), str(g256["resp"]))
        c.true("no server error", all((g["status"] or 0) < 500 for g in (g255, g256)), f"{g255['status']} / {g256['status']}")
        c.true("no silent cut", not any(s.startswith(head) and len(s) < 255 and "Len" in s and s not in (n255,) for s in stored),
               str([len(s) for s in stored]))
        c.finish()

    @allure.story("TC-CZ-ALL-15 / 16: special characters, Bangla, emoji, numbers only and symbols only are saved and shown exactly (or refused "
                  "with a message) - never a server error or garbled text")
    @pytest.mark.parametrize("key", CREATABLE)
    def test_special_and_unicode(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        names = [_qa(key, tag, "A&B-C/D.(E)"), _qa(key, tag, "নাপা 💊"), f"{tag}{tag[-4:]}", f"### {tag}"]
        got = {n: cz.create(n) for n in names}
        if key == "ptype" and not any(_ok(g) for g in got.values()):
            pytest.skip("Blocked by BUG-PTYPE-001")
        stored = {}
        for n in names:
            cz.search(n)
            stored[n] = cz.names()
        attach("special", {n: {"status": g["status"], "resp": g["resp"][:200], "toast": g["toast"], "listed": stored[n]} for n, g in got.items()})
        c = Checks()
        for n, g in got.items():
            c.true(f"{n!r}: no server error", (g["status"] or 0) < 500, f"{g['status']} {g['resp'][:150]}")
            if _ok(g):
                c.true(f"{n!r}: shown exactly", n in stored[n], str(stored[n]))
            else:
                c.true(f"{n!r}: refused with a message", bool(g["toast"] or g["errors"]), str(g))
        c.finish()

    @allure.story("TC-CZ-ALL-17: a name with script (<img onerror>) is stored as text and never runs in the list or the edit drawer")
    @pytest.mark.security
    @pytest.mark.parametrize("key", CREATABLE)
    def test_stored_script_never_runs(self, page, pharmacy, key, tag):
        cz = _cz(page, key)
        page.evaluate("() => { window.__czx = 0; }")
        name = f"QA CZ X {tag} <img src=x onerror=window.__czx=1>"
        got = cz.create(name)
        if key == "ptype" and not _ok(got):
            pytest.skip("Blocked by BUG-PTYPE-001")
        cz.open()
        page.evaluate("() => { window.__czx = 0; }")
        cz.search(f"QA CZ X {tag}")
        page.wait_for_timeout(1_500)
        ran = page.evaluate("() => window.__czx")
        listed = cz.names()
        if _ok(got) and cz.can_edit(listed[0] if listed else name):
            cz.edit_control(listed[0]).click()
            page.wait_for_timeout(1_500)
            ran = ran or page.evaluate("() => window.__czx")
            cz.close_drawer()
        attach("xss", {"create": got["status"], "listed": listed, "ran": ran})
        c = Checks()
        c.true("script did not run", not ran, "the onerror handler ran")
        c.true("shown as text when saved", not _ok(got) or any("<img" in n for n in listed), str(listed))
        c.finish()

    @allure.story("TC-CZ-ALL-25: double-clicking Confirm sends one create request and makes one record")
    @pytest.mark.parametrize("key", CREATABLE)
    def test_double_click_creates_one(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        name = _qa(key, tag, "Dbl")
        got = cz.create(name, double=True)
        creates = [w for w in got["writes"] if w["method"] == "POST"]
        if key == "ptype" and not any(_ok(w) for w in creates):
            pytest.skip("Blocked by BUG-PTYPE-001")
        copies = CzApi(page).find(spec, name)
        attach("double click", {"requests": [(w["status"], w["path"]) for w in creates], "records": len(copies)})
        c = Checks()
        c.true("one record", len(copies) == 1, f"{len(copies)} records")
        c.true("one successful create request", sum(_ok(w) for w in creates) == 1, str([(w["status"], w["path"]) for w in creates]))
        c.finish()


# ================================================================================================================= edit
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestEdit:

    @allure.story("TC-CZ-ALL-18 / 19 / 20 / 21: an own record can be renamed (search finds the new name); renaming to another record's name or "
                  "to empty is refused and changes nothing; a cancelled edit changes nothing")
    @pytest.mark.parametrize("key", CREATABLE)
    def test_edit_rules(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        a, b = _qa(key, tag, "EdA"), _qa(key, tag, "EdB")
        _made(cz, key, a)
        _made(cz, key, b)
        cz.open()
        if not cz.search(a).can_edit(a):
            pytest.fail(f"no Edit control on the own record {a!r}")
        renamed = a + " New"
        g1 = cz.edit(a, renamed)
        g2 = cz.edit(renamed, b)                         # duplicate
        g3 = cz.edit(renamed, "")                        # empty
        cz.open_edit(renamed).fill(renamed + " Cancelled")
        cz.close_drawer("cancel")
        cz.open_edit(renamed)
        shown = cz.name_input().input_value()
        cz.close_drawer()
        names = sorted(name_of(spec, r) for r in CzApi(page).all_rows(spec, tag) if "Ed" in name_of(spec, r))
        attach("edit", {"rename": {k: g1[k] for k in ("status", "method", "path", "body", "toast")},
                        "to duplicate": {k: g2[k] for k in ("status", "resp", "toast", "errors")},
                        "to empty": {k: g3[k] for k in ("status", "resp", "toast", "errors", "writes")}, "after cancel the form shows": shown,
                        "records": names})
        c = Checks()
        c.true("rename saved", _ok(g1) and renamed in names and a not in names, f"{g1['status']} {g1['resp'][:150]} {names}")
        c.true("rename to a duplicate refused", not _ok(g2) and b in names and renamed in names, f"{g2['status']} {names}")
        c.true("duplicate: message shown", bool(g2["toast"] or g2["errors"]), str(g2))
        c.true("rename to empty refused", renamed in names and bool(g3["errors"] or g3["toast"]), f"{g3['status']} {g3['errors']}")
        c.true("cancelled edit kept the saved name", shown == renamed, shown)
        c.finish()


# ================================================================================================================= server side
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestServerSide:

    @allure.story("TC-CZ-ALL-26: the create API refuses an empty name, spaces only, a 300-character name, a missing name and a number as the "
                  "name with 400 and a message; nothing is created; no 500 or raw type error")
    @pytest.mark.security
    @pytest.mark.negative
    @pytest.mark.parametrize("key", ["company", "generic", "income", "expense"])
    def test_create_api_checks(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        learn = _made(cz, key, _qa(key, tag, "Api"))
        method, path = learn["method"], learn["path"]
        base = json.loads(learn["body"] or "{}")
        field = spec.name_attr if spec.name_attr in base else next((k for k, v in base.items() if isinstance(v, str) and "QA CZ" in v), spec.name_attr)
        cases = {"empty": "", "spaces": "    ", "300 chars": "Q" * 300, "number": 12345, "missing": None}
        before = CzApi(page).total(spec)
        out = {}
        for label, value in cases.items():
            body = dict(base)
            if value is None:
                body.pop(field, None)
            else:
                body[field] = value
            out[label] = CzApi(page).call(method, path, body)
        after = CzApi(page).total(spec)
        attach("api", {"learned": [method, path, base], "results": {k: [v[0], v[1][:300]] for k, v in out.items()}, "total": [before, after]})
        c = Checks()
        for label, (st, text) in out.items():
            c.true(f"{label}: refused 4xx", 400 <= st < 500 or (label == "number" and st < 300), f"{st} {text[:150]}")
            c.true(f"{label}: no raw type error", "expected a value of type" not in text and "Exception" not in text, text[:150])
        c.true("nothing created (a number name may be stored as text)", after - before <= (1 if out["number"][0] < 300 else 0),
               f"{before} -> {after}")
        c.finish()

    @allure.story("TC-CZ-ALL-22: shared rows are read-only - no Edit / Delete on them, and an update of a shared row id through the API is "
                  "refused (sent with an empty name, so nothing can change)")
    @pytest.mark.security
    @pytest.mark.parametrize("key", ["company", "generic", "ptype"])
    def test_shared_rows_read_only(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        rows = CzApi(page).page_of(spec, 0, 20)["content"]
        shared = next((r for r in rows if r.get("global") is not False), None)
        if not shared:
            pytest.skip("no shared row on the first page")
        sname = name_of(spec, shared)
        cz.search(sname)
        ui_edit, ui_del = cz.can_edit(sname), cz.delete_control(sname).count() > 0
        own = next((r for r in CzApi(page).all_rows(spec, "QA CZ") if r.get("global") is False), None)
        api_result = None
        if own:
            cz.open()
            g = cz.edit(name_of(spec, own), name_of(spec, own))          # same name: learn the update request
            if g["path"]:
                path = g["path"].replace(str(own["id"]), str(shared["id"]))
                body = json.loads(g["body"] or "{}")
                body = {**body, spec.name_attr: "", "id": shared["id"]}
                api_result = CzApi(page).call(g["method"], path, body)
        still = next((r for r in CzApi(page).page_of(spec, 0, 20)["content"] if r["id"] == shared["id"]), shared)
        attach("shared", {"row": shared, "edit shown": ui_edit, "delete shown": ui_del, "api": api_result, "after": still})
        c = Checks()
        c.true("no Edit on a shared row", not ui_edit, sname)
        c.true("no Delete on a shared row", not ui_del, sname)
        if api_result:
            c.true("API update of a shared row refused", api_result[0] in (400, 403, 404), f"{api_result[0]} {api_result[1][:150]}")
        c.true("shared row unchanged", name_of(spec, still) == sname, name_of(spec, still))
        c.finish()

    @allure.story("TC-CZ-ALL-27: another pharmacy's lists are not readable, and an update sent with another pharmacy id in the path is "
                  "refused (empty name, so nothing can change)")
    @pytest.mark.security
    @pytest.mark.parametrize("key", ["payment", "income", "expense"])
    def test_other_pharmacy(self, page, pharmacy, key):
        spec = SPECS[key]
        _cz(page, key)
        st, text = CzApi(page).call("GET", spec.api.format(pid=OTHER_PID) + "?page=0&size=5")
        attach("other pharmacy", {"GET": [st, text[:500]]})
        mine = CzApi(page).page_of(spec, 0, 5).get("content", [])
        c = Checks()
        if st == 200:
            try:
                theirs = json.loads(text).get("data", {}).get("content", [])
            except Exception:
                theirs = []
            c.true("no rows of another pharmacy returned", not theirs or {r.get("id") for r in theirs} <= {r.get("id") for r in mine},
                   f"{len(theirs)} rows of pharmacy {OTHER_PID} returned")
        else:
            c.true("refused", st in (401, 403, 404), str(st))
        c.finish()

    @allure.story("TC-CZ-ALL-33: when the create request fails (500, mocked) a friendly error is shown, the drawer stays open with the typed "
                  "name, and a retry after the network recovers makes exactly one record")
    @pytest.mark.parametrize("key", ["income", "expense"])
    def test_failed_network(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        name = _qa(key, tag, "Net")
        page.route("**/secured/**", lambda route: route.fulfill(status=500, body='{"message":"mock failure"}')
                   if route.request.method == "POST" else route.continue_())
        try:
            cz.open_add().fill(name)
            g1 = cz.submit()
            kept = cz.name_input().input_value() if cz.drawer().is_visible() else None
        finally:
            page.unroute("**/secured/**")
        g2 = cz.submit() if cz.drawer().is_visible() else cz.create(name)
        copies = CzApi(page).find(spec, name)
        attach("network", {"failed": {k: g1[k] for k in ("status", "toast", "errors", "open")}, "kept": kept,
                           "retry": {k: g2[k] for k in ("status", "toast")}, "records": len(copies)})
        c = Checks()
        c.true("error shown", bool(g1["toast"]), repr(g1["toast"]))
        c.true("drawer stayed open with the name", kept == name, repr(kept))
        c.true("one record after retry", len(copies) == 1, str(len(copies)))
        c.finish()


# ================================================================================================================= misc
@allure.epic("Customization")
@allure.feature("All Customization lists")
class TestMisc:

    @allure.story("TC-CZ-ALL-23 / 24: own records can only be edited, never deleted (product owner, 2026-12-07): Edit offered, no Delete")
    @pytest.mark.parametrize("key", ["company", "generic", "income", "expense"])
    def test_own_record_edit_only(self, page, pharmacy, key, tag):
        cz = _cz(page, key)
        name = _qa(key, tag, "Del")
        _made(cz, key, name)
        cz.open().search(name)
        acts = cz.row_actions(name)
        attach("row actions", acts)
        assert acts["edit"] and not acts["delete"], f"expected Edit only on {name!r}: {acts}"

    @allure.story("TC-CZ-ALL-31: a created record carries the logged-in user and today's date (createdBy / createdAt)")
    @pytest.mark.parametrize("key", ["company", "income"])
    def test_audit_fields(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        name = _qa(key, tag, "Aud")
        _made(cz, key, name)
        rec = (CzApi(page).find(spec, name) or [{}])[0]
        attach("record", rec)
        keys = {k.lower() for k in rec}
        c = Checks()
        c.true("created-by recorded", any("createdby" in k or "created_by" in k for k in keys), str(sorted(keys)))
        c.true("created date recorded", any(k.startswith("created") and ("at" in k or "date" in k) for k in keys), str(sorted(keys)))
        c.finish()

    @allure.story("TC-CZ-ALL-32: accessibility - the search box and drawer inputs have labels, the icon-only Edit has an accessible name, and the "
                  "drawer works with the keyboard (Tab to Confirm, Escape closes)")
    @pytest.mark.ui
    @pytest.mark.parametrize("key", ["company", "income"])
    def test_accessibility(self, page, pharmacy, key, tag):
        spec = SPECS[key]
        cz = _cz(page, key)
        rows = [r for r in CzApi(page).all_rows(spec, "QA CZ") if r.get("global") is not True]
        edit_name = None
        if rows:
            cz.search(name_of(spec, rows[0]))
            ctl = cz.edit_control(name_of(spec, rows[0]))
            if ctl.count():
                edit_name = ctl.evaluate("e => e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText.trim() || "
                                         "(e.querySelector('[aria-label]') && e.querySelector('[aria-label]').getAttribute('aria-label'))")
        cz.open_add()
        labelled = cz.name_input().evaluate("e => !!(e.labels && e.labels.length) || !!e.getAttribute('aria-label')")
        page.keyboard.press("Escape")
        page.wait_for_timeout(800)
        closed = not cz.drawer().is_visible()
        attach("a11y", {"edit accessible name": edit_name, "name input labelled": labelled, "escape closes": closed})
        c = Checks()
        c.true("name input has a label", labelled, "")
        c.true("Escape closes the drawer", closed, "")
        c.true("Edit control has an accessible name", bool(edit_name), repr(edit_name))
        c.finish()
