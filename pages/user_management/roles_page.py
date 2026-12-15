"""User Management > Roles & Permissions (route /roles).

List: tile "Total Roles", a search box (Search by role name), Add New Role, columns Roles Name / Total Users / Status / Action. A row has
view (every role), edit and delete (not on the locked Owner role) icons. The Add / Edit drawer has Role Name (#alias), a Status switch
and a permission grid: one row per screen, four cells View / Create / Edit / Delete (a cell without a box is not grantable), and an
"All Permissions" header row. Ticking Create / Edit / Delete ticks View; unticking View clears the other boxes of the row.
API: GET roles/pharmacy/{pharmacyId}, GET roles/pharmacy/{roleId}/{pharmacyId} (``screens``: ["SALE:VIEW", ...]),
GET roles/pharmacy/screens/{pharmacyId} (the grid catalogue), POST roles/pharmacy/{pharmacyId}, PUT / DELETE roles/pharmacy/{roleId}/{pharmacyId}.
"""
from __future__ import annotations

import json
import re

import allure

from pages.common.base_page import BasePage

ACTIONS = ("VIEW", "CREATE", "EDIT", "DELETE")
DRAWER = "[role=dialog]:visible, .ant-drawer-content:visible"
# Sidebar links as [label, href]: the <a> of a menu item has no text of its own, the label is in the surrounding menu item
_LINKS_JS = r"""() => [...document.querySelectorAll('aside a[href]')].map(a => {
    const item = a.closest('[role=menuitem]') || a.closest('li') || a.parentElement;
    const text = ((a.innerText || '').trim() || (item ? item.innerText : '')).replace(/\s+/g, ' ').trim();
    return [text, a.getAttribute('href')]; })"""


class RolesPage(BasePage):
    ROUTE = "/roles"

    def __init__(self, page):
        super().__init__(page)
        self.add_btn = page.get_by_role("button", name="Add New Role")
        self.search_box = page.get_by_placeholder("Search by role name")
        self.pharmacy_id = ""
        self.api_base = ""
        self.auth: dict = {}

    # ---------------------------------------------------------------- list
    @allure.step("Open Roles & Permissions")
    def open(self, route: str | None = None) -> "RolesPage":
        def _list(resp) -> bool:
            return resp.request.method == "GET" and re.search(r"roles/pharmacy/\d+\?", resp.url) is not None

        with self.page.expect_response(_list, timeout=120_000) as info:
            self.page.goto(self.ROUTE)
        m = re.search(r"(.*/secured/)roles/pharmacy/(\d+)\?", info.value.url)
        self.api_base, self.pharmacy_id = m.group(1), m.group(2)
        headers = info.value.request.all_headers()          # the SPA authenticates its API calls itself: reuse its header
        self.auth = {k: v for k, v in headers.items() if k.lower() == "authorization"}
        self.page.locator("tr.ant-table-row").first.wait_for(timeout=120_000)
        self.page.wait_for_timeout(1_000)
        return self

    def rows(self) -> list[dict]:
        out = []
        for tr in self.page.locator("tr.ant-table-row").all():
            cells = [c.strip() for c in tr.locator("td").all_inner_texts()]
            out.append({"name": cells[0], "users": int(cells[1] or 0), "status": cells[2], "icons": tr.locator("svg").count()})
        return out

    def names(self) -> list[str]:
        return [r["name"] for r in self.rows()]

    def row(self, name: str):
        first_cell = self.page.locator("td:first-child", has_text=re.compile(rf"^\s*{re.escape(name)}\s*$"))
        return self.page.locator("tr.ant-table-row").filter(has=first_cell).first

    def wait_for_list(self, name: str, present: bool = True, total: int | None = None, timeout: float = 20.0) -> None:
        """Wait until the list shows (or no longer shows) ``name`` and, when given, the Total Roles tile reads ``total``."""
        import time
        end = time.time() + timeout
        while time.time() < end:
            listed = name in self.names()
            if listed == present and (total is None or self.total_roles() == total):
                return
            self.page.wait_for_timeout(500)

    def drawer_open(self) -> bool:
        """True while the Add / Edit drawer is on screen (a closing drawer keeps its fields in the page for a moment)."""
        self.page.wait_for_timeout(1_500)
        return self.page.locator(".ant-drawer-open #alias, [role=dialog]:visible #alias").count() > 0

    def total_roles(self) -> int:
        m = re.search(r"Total Roles\s*(\d+)", self.page.locator("main").inner_text())
        return int(m.group(1)) if m else -1

    def search(self, text: str) -> "RolesPage":
        self.search_box.fill(text)
        self.page.wait_for_timeout(2_500)
        return self

    def _fetch(self, method: str, path: str):
        """Call the API from inside the page with the SPA's own credentials; (status, json or None)."""
        return self.page.evaluate(
            """async ([url, method, headers]) => {
                const r = await fetch(url, {method, headers, credentials: 'include'});
                let body = null; try { body = await r.json(); } catch (e) {}
                return [r.status, body]; }""", [self.api_base + path, method, self.auth])

    def api_call(self, method: str, path: str, body=None, raw: str | None = None) -> tuple:
        """Any call to the API from inside the page with the SPA's credentials: (status, response text). ``raw`` sends a string body as is."""
        return self.page.evaluate(
            """async ([url, method, headers, body, raw]) => {
                const init = {method, headers: {...headers}, credentials: 'include'};
                if (raw !== null) { init.body = raw; init.headers['Content-Type'] = 'application/json'; }
                else if (body !== null) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
                const r = await fetch(url, init);
                return [r.status, (await r.text()).slice(0, 400)]; }""",
            [self.api_base + path, method, self.auth, body, raw])

    def sidebar_leaves(self) -> list[str]:
        """Labels of every sidebar link, after opening every group."""
        self.page.evaluate("""() => { document.querySelectorAll('aside [role=menuitem][aria-expanded=false]').forEach(e => e.click()); }""")
        self.page.wait_for_timeout(1_200)
        self.page.evaluate("""() => { document.querySelectorAll('aside [role=menuitem][aria-expanded=false]').forEach(e => e.click()); }""")
        self.page.wait_for_timeout(1_200)
        return [label for label, _ in self.page.evaluate(_LINKS_JS) if label]

    def sidebar_links(self) -> dict:
        """Every sidebar link of the signed-in user as {label: href}, after opening every group."""
        self.sidebar_leaves()
        pairs = self.page.evaluate(_LINKS_JS)
        return {re.sub(r"\s*\d+$", "", label): href for label, href in pairs if label}

    def api_get(self, path: str):
        status, body = self._fetch("GET", path)
        assert status == 200, f"GET {path} -> {status}"
        return body

    def api_create(self, name: str, screens: list | None = None, active: bool = True) -> int:
        """Create a role through the API with the SPA's own credentials (set-up for tests that need many roles); returns the status."""
        return self.page.evaluate(
            """async ([url, headers, body]) => {
                const r = await fetch(url, {method: 'POST', headers: {...headers, 'Content-Type': 'application/json'},
                                            credentials: 'include', body: JSON.stringify(body)});
                return r.status; }""",
            [f"{self.api_base}roles/pharmacy/{self.pharmacy_id}", self.auth, {"alias": name, "active": active, "screens": screens or []}])

    def list_queries(self, action) -> list[str]:
        """Run ``action`` and return the query strings of the roles-list GET requests it caused."""
        queries: list[str] = []

        def _on(req) -> None:
            if req.method == "GET" and re.search(r"roles/pharmacy/\d+\?", req.url):
                queries.append(req.url.split("?", 1)[1])

        self.page.on("request", _on)
        try:
            action()
            self.page.wait_for_timeout(3_000)
        finally:
            self.page.remove_listener("request", _on)
        return queries

    def page_size_select(self):
        return self.page.locator("main .ant-select").last

    def page_size_options(self) -> list[str]:
        self.page_size_select().click()
        self.page.wait_for_timeout(900)
        options = [o.strip() for o in self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]
        self.page.keyboard.press("Escape")
        return options

    def set_page_size(self, size: int) -> list[str]:
        def _do() -> None:
            self.page_size_select().click()
            self.page.wait_for_timeout(700)
            self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
                has_text=re.compile(rf"^\s*{size}\s*$")).first.click()
        return self.list_queries(_do)

    def footer_text(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").inner_text())

    def api_roles(self) -> list[dict]:
        return self.api_get(f"roles/pharmacy/{self.pharmacy_id}?page=0&size=100")["content"]

    def api_role(self, role_id: int) -> dict:
        return self.api_get(f"roles/pharmacy/{role_id}/{self.pharmacy_id}")

    def role_id(self, name: str) -> int:
        return next(r["id"] for r in self.api_roles() if r["alias"] == name)

    # ---------------------------------------------------------------- drawer
    @property
    def drawer(self):
        return self.page.locator(DRAWER).last

    def open_add(self) -> "RolesPage":
        self.add_btn.click()
        self._grid_ready()
        return self

    def open_edit(self, name: str) -> "RolesPage":
        self.row(name).locator("svg").nth(1).click()
        self._grid_ready()
        return self

    def open_view(self, name: str) -> "RolesPage":
        self.row(name).locator("svg").first.click()
        self.page.get_by_text("Module Name").first.wait_for(timeout=60_000)
        self.page.wait_for_timeout(2_500)
        return self

    def _grid_ready(self) -> None:
        self.page.locator("#alias").wait_for(state="visible", timeout=60_000)
        self.drawer.get_by_text("All Permissions", exact=True).wait_for(timeout=60_000)
        self.drawer.get_by_text("Dashboard", exact=True).wait_for(timeout=60_000)
        self.page.wait_for_timeout(1_500)           # the stored values of an edited role arrive after the grid

    def set_name(self, name: str) -> "RolesPage":
        self.page.locator("#alias").fill(name)
        return self

    def name_value(self) -> str:
        return self.page.locator("#alias").input_value()

    def status_switch(self):
        return self.drawer.locator("button[role=switch]").first

    def is_active(self) -> bool:
        return self.status_switch().get_attribute("aria-checked") == "true"

    def toggle_status(self) -> "RolesPage":
        self.status_switch().click()
        return self

    _CELL_JS = """(el, [label, idx, click]) => {
        // a group heading (spanning the whole grid) can carry the same text as its first row ("Sale Return" > "Sale Return"): use the row
        const rowBoxes = sp => { let n = sp.parentElement.nextElementSibling; const cells = [];
            for (let i = 0; i < 4 && n; i++) { cells.push(n); n = n.nextElementSibling; }
            return cells.map(c => c.querySelector('input[type=checkbox]')); };
        const spans = [...el.querySelectorAll('span')].filter(x => x.innerText && x.innerText.trim() === label);
        const sp = [...spans].reverse().find(s => rowBoxes(s).some(Boolean));     // the row comes after its heading
        if (!sp) return 'missing';
        const boxes = rowBoxes(sp);
        if (click && boxes[idx]) boxes[idx].click();
        return boxes.map(b => b ? b.checked : null); }"""

    def perm(self, label: str) -> list:
        """[view, create, edit, delete] of one grid row; None where the screen has no such permission."""
        r = self.drawer.evaluate(self._CELL_JS, [label, 0, False])
        assert r != "missing", f"no grid row {label!r}"
        return r

    def toggle_perm(self, label: str, action: str) -> "RolesPage":
        self.drawer.evaluate(self._CELL_JS, [label, ACTIONS.index(action), True])
        self.page.wait_for_timeout(400)
        return self

    def checked_count(self) -> int:
        return self.drawer.evaluate("el => [...el.querySelectorAll('input[type=checkbox]')].filter(c => c.checked).length")

    def box_count(self) -> int:
        return self.drawer.locator("input[type=checkbox]").count()

    def grid_labels(self) -> list[str]:
        return self.drawer.evaluate("el => [...el.querySelectorAll('span')].map(s => s.innerText.trim()).filter(Boolean)")

    def errors(self) -> list[str]:
        return [t.strip() for t in self.page.locator(".ant-form-item-explain-error").all_inner_texts() if t.strip()]

    def cancel(self) -> "RolesPage":
        self.page.wait_for_timeout(600)                     # the drawer is still sliding in or out
        self.drawer.get_by_role("button", name="Cancel").click(timeout=20_000)
        self.page.wait_for_timeout(800)
        return self

    def submit(self, label: str = "Confirm New Role") -> tuple:
        """Click the drawer's confirm button once; (status, request json, response text) of the roles write call."""
        def _write(resp) -> bool:
            return resp.request.method in ("POST", "PUT") and "roles/pharmacy" in resp.url

        try:
            with self.page.expect_response(_write, timeout=15_000) as info:
                self.drawer.get_by_role("button", name=label).click()
            resp = info.value
            body = json.loads(resp.request.post_data or "{}")
            return resp.status, body, resp.text()
        except Exception:
            return None, {}, ""

    def submit_double_click(self, label: str = "Confirm New Role") -> list:
        codes: list[int] = []

        def _on(resp) -> None:
            if resp.request.method == "POST" and "roles/pharmacy" in resp.url:
                codes.append(resp.status)

        self.page.on("response", _on)
        try:
            self.drawer.get_by_role("button", name=label).dblclick()
            self.page.wait_for_timeout(5_000)
        finally:
            self.page.remove_listener("response", _on)
        return codes

    @allure.step("Create role {name}")
    def create(self, name: str, perms: dict | None = None, active: bool = True) -> tuple:
        self.open_add().set_name(name)
        for label, actions in (perms or {}).items():
            for action in actions:
                self.toggle_perm(label, action)
        if not active:
            self.toggle_status()
        return self.submit()

    @allure.step("Delete role {name}")
    def delete(self, name: str, confirm: bool = True):
        self.row(name).locator("svg").nth(2).click()
        self.page.get_by_text("It can't be brought back.").first.wait_for(timeout=15_000)
        if not confirm:
            self.page.get_by_role("button", name="Cancel").last.click()
            self.page.wait_for_timeout(800)
            return None
        with self.page.expect_response(lambda r: r.request.method == "DELETE" and "roles/pharmacy" in r.url, timeout=30_000) as info:
            self.page.get_by_role("button", name="Delete", exact=True).last.click()
        self.page.wait_for_timeout(1_500)
        return info.value.status

    def delete_quietly(self, name_prefix: str) -> None:
        """Clean-up helper: remove every QA role whose name starts with ``name_prefix`` by API (no UI), ignoring errors."""
        try:
            for role in self.api_roles():
                if role["alias"].startswith(name_prefix) and role.get("deletable", True) and role.get("userCount", 0) == 0:
                    self._fetch("DELETE", f"roles/pharmacy/{role['id']}/{self.pharmacy_id}")
        except Exception:
            pass
