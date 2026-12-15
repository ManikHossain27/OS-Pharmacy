"""The six Customizations lists through one spec-driven page object (probed 2026-12-03, pharmacy 602).

Every list has: title, a search box (placeholder = the entity, e.g. 'Company'), Reset Filters, a 'Total ... n' tile, 'Add New ...' button
opening a drawer with one name field (+ extras) and 'Cancel' / 'Confirm New ...'; a table (name column(s) + Actions) and a pager
('Showing a-b of n', Previous / pages / Next, Go to, Items Per Page). Edit is an icon-only control in the Actions cell, shown on own rows.
List API: GET <api>?page=&size= (Spring page: content, totalElements).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import allure

from config.settings import settings
from pages.common.base_page import BasePage
from utils.constants import CUSTOMIZATION_EDIT_ICON

PID = settings.pharmacy_id
ROWS = "main tbody tr.ant-table-row"
DRAWER = ".ant-drawer-open [role=dialog], .ant-modal-wrap:not([style*='display: none']) .ant-modal-content"
FEEDBACK = ".ant-form-item-explain-error, .ant-message-notice, .ant-notification-notice"


@dataclass(frozen=True)
class Spec:
    key: str
    title: str                 # page heading and menu label
    route: str
    api: str                   # list API path (pharmacy filled in)
    entity: str                # 'Company' -> Add New Company / Confirm New Company / search placeholder
    name_id: str               # input id of the name field
    tile: str                  # 'Total Companies'
    name_attr: str             # name attribute in the list API rows
    shared: bool = True        # tenant-global list (rows of other pharmacies shown, read-only)
    extras: tuple = field(default_factory=tuple)

    @property
    def add_label(self) -> str:
        return f"Add New {self.entity}"

    @property
    def confirm_label(self) -> str:
        return f"Confirm New {self.entity}"


SPECS = {
    "company": Spec("company", "Company List", "companies", "companies/for-pharmacy/{pid}", "Company", "companyName", "Total Companies",
                    "companyName"),
    "generic": Spec("generic", "Generic List", "generics", "generics/for-pharmacy/{pid}", "Generic", "genericName", "Total Generics",
                    "genericName", extras=("therapeuticClass",)),
    "ptype": Spec("ptype", "Product Type List", "product-types", "product-types/for-pharmacy/{pid}", "Product Type", "name",
                  "Total Product Types", "name"),
    "payment": Spec("payment", "Payment Method List", "payment-methods", "payment-methods/for-pharmacy/{pid}", "Payment Method",
                    "paymentMethodName", "Total Payment Methods", "paymentMethodName", shared=False, extras=("parentPaymentMethod",)),
    "income": Spec("income", "Income Category List", "income-categories", "income-expense-categories/INCOME/{pid}", "Income Category",
                   "title", "Total Income Categories", "title", shared=False),
    "expense": Spec("expense", "Expense Category List", "expense-categories", "income-expense-categories/EXPENSE/{pid}", "Expense Category",
                    "title", "Total Expense Categories", "title", shared=False),
}
MENU = {"company": "Company List", "generic": "Generic List", "ptype": "Product Types List", "payment": "Payment Method List",
        "income": "Income Category List", "expense": "Expense Category List"}


def name_of(spec: Spec, row: dict) -> str:
    for k in (spec.name_attr, "name", "title", "companyName", "genericName", "paymentMethodName"):
        if row.get(k):
            return str(row[k])
    return ""


class CzList(BasePage):
    def __init__(self, page, spec: Spec):
        super().__init__(page)
        self.spec = spec

    # ------------------------------------------------------------------ navigation / reads
    def open(self, route: str | None = None) -> "CzList":
        self.goto_ready(self.base_url + (route or self.spec.route), self.page.get_by_text(self.spec.tile).first, timeout=120_000)
        self.settle()
        return self

    def settle(self, ms: int = 2_500) -> None:
        try:
            self.page.wait_for_load_state("networkidle", timeout=6_000)
        except Exception:
            pass
        self.page.wait_for_timeout(ms)

    def text(self) -> str:
        return re.sub(r"\s+", " ", self.page.locator("main").inner_text())

    def total_tile(self) -> int | None:
        m = re.search(re.escape(self.spec.tile) + r" \(?([\d,]+)\)?", self.text())
        return int(m.group(1).replace(",", "")) if m else None

    def pager_total(self) -> int | None:
        m = re.search(r"Showing [\d,]+-[\d,]+ of ([\d,]+)", self.text())
        return int(m.group(1).replace(",", "")) if m else None

    def names(self) -> list[str]:
        return [c.strip() for c in self.page.locator(f"{ROWS} td:first-child").all_inner_texts()]

    def rows(self) -> list[str]:
        return [re.sub(r"\s+", " ", r).strip() for r in self.page.locator(ROWS).all_inner_texts()]

    def row(self, name: str):
        return self.page.locator(ROWS).filter(has=self.page.locator("td:first-child", has_text=re.compile(rf"^\s*{re.escape(name)}\s*$"))).first

    def search_box(self):
        return self.page.locator("main").get_by_placeholder(re.compile(rf"^{re.escape(self.spec.entity.split()[0])}", re.I)).first.or_(
            self.page.locator("main input[type=text], main input:not([type])").first).first

    @allure.step("Search {text!r}")
    def search(self, text: str) -> "CzList":
        box = self.search_box()
        box.fill("")
        box.fill(text)
        self.page.keyboard.press("Enter")
        self.settle(3_000)
        return self

    def reset(self) -> "CzList":
        self.page.locator("main").get_by_role("button", name=re.compile("Reset", re.I)).first.click()
        self.settle(3_000)
        return self

    def has(self, name: str) -> bool:
        self.search(name)
        return self.row(name).count() > 0

    def edit_control(self, name: str):
        row = self.row(name)
        return row.locator(f"{CUSTOMIZATION_EDIT_ICON}, td:last-child button, td:last-child [role=button]").first

    def can_edit(self, name: str) -> bool:
        return self.edit_control(name).count() > 0

    def delete_control(self, name: str):
        return self.row(name).locator("td:last-child").get_by_role("button", name=re.compile("delete|remove", re.I)).or_(
            self.row(name).locator("td:last-child [aria-label*=delete i], td:last-child .anticon-delete")).first

    def row_actions(self, name: str) -> dict:
        """{'edit', 'delete', 'menu'}: what the row offers, including inside a three-dot menu (as the Accounting entries have)."""
        cell = self.row(name).locator("td:last-child")
        trigger = cell.locator(".ant-dropdown-trigger")
        menu: list = []
        if trigger.count():
            trigger.first.click()
            self.page.wait_for_timeout(900)
            menu = self.page.locator(".ant-dropdown:visible li").all_inner_texts()
            self.page.keyboard.press("Escape")
        words = " ".join(menu).lower()
        return {"edit": self.can_edit(name), "delete": self.delete_control(name).count() > 0 or "delete" in words or "remove" in words,
                "menu": menu, "icons": cell.locator("svg").count()}

    # ------------------------------------------------------------------ paging
    def page_numbers(self) -> list[str]:
        return [t.strip() for t in self.page.locator("main .ant-pagination-item").all_inner_texts()]

    def go_page(self, n: int) -> "CzList":
        self.page.locator(f"main .ant-pagination-item-{n}").first.click()
        self.settle(3_000)
        return self

    def next_page(self) -> "CzList":
        self.page.locator("main .ant-pagination-next, main button:has-text('Next')").first.click()
        self.settle(3_000)
        return self

    def set_page_size(self, size: int) -> "CzList":
        sel = self.page.locator("main .ant-select").filter(has_text=re.compile(r"^\s*\d+\s*$")).last
        if not sel.count():
            sel = self.page.locator("main .ant-pagination .ant-select, main .ant-select").last
        sel.click()
        self.page.wait_for_timeout(600)
        self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
            has_text=re.compile(rf"^\s*{size}\b")).first.click()
        self.settle(3_000)
        return self

    # ------------------------------------------------------------------ add / edit drawer
    def drawer(self):
        return self.page.locator(DRAWER).last

    def open_add(self) -> "CzList":
        self.page.get_by_role("button", name=re.compile(re.escape(self.spec.add_label), re.I)).first.click()
        self.drawer().wait_for(state="visible", timeout=10_000)
        self.page.wait_for_timeout(500)
        return self

    def name_input(self):
        return self.drawer().locator(f"#{self.spec.name_id}")

    def fill(self, name: str | None = None, **extras) -> "CzList":
        if name is not None:
            box = self.name_input()
            box.fill("")
            if name:
                box.fill(name)
        for k, v in extras.items():
            if k == "parentPaymentMethod":
                self.choose_parent(v)
            else:
                box = self.drawer().locator(f"#{k}")
                box.fill("")
                if v:
                    box.fill(str(v))
        return self

    def choose_parent(self, parent: str | None) -> None:
        if not parent:
            return
        sel = self.drawer().locator(".ant-select").first
        sel.click()
        self.page.wait_for_timeout(600)
        self.page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").filter(
            has_text=re.compile(rf"^\s*{re.escape(parent)}\s*$")).first.click()
        self.page.wait_for_timeout(400)

    def parent_options(self) -> list[str]:
        sel = self.drawer().locator(".ant-select").first
        sel.click()
        self.page.wait_for_timeout(800)
        opts = [t.strip() for t in self.page.locator(
            ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option").all_inner_texts()]
        self.page.keyboard.press("Escape")
        return opts

    def submit_button(self):
        return self.drawer().get_by_role("button", name=re.compile(r"Confirm|Update|Save", re.I)).last

    def submit(self, double: bool = False) -> dict:
        """Click the drawer's confirm button; {status, method, path, body, resp, writes, toast, errors, open} of what happened."""
        writes: list = []

        def _on(resp):
            req = resp.request
            if req.method in ("POST", "PUT", "PATCH", "DELETE") and "/secured/" in resp.url:
                try:
                    txt = resp.text()[:600]
                except Exception:
                    txt = ""
                writes.append({"status": resp.status, "method": req.method, "path": resp.url.split("/secured/")[1],
                               "body": req.post_data, "resp": txt})

        self.page.on("response", _on)
        try:
            btn = self.submit_button()
            if double:
                btn.dblclick()
            else:
                btn.click()
            try:
                self.page.locator(FEEDBACK).first.wait_for(state="visible", timeout=8_000)
            except Exception:
                pass
            self.page.wait_for_timeout(2_500)
        finally:
            self.page.remove_listener("response", _on)
        last = writes[-1] if writes else {"status": None, "method": "", "path": "", "body": None, "resp": ""}
        return {**last, "writes": writes, "toast": " | ".join(self.toast_messages()), "errors": self.drawer_errors(),
                "open": self.drawer().is_visible()}

    def drawer_errors(self) -> list[str]:
        try:
            return [t.strip() for t in self.drawer().locator(".ant-form-item-explain-error").all_inner_texts() if t.strip()]
        except Exception:
            return []

    def close_drawer(self, how: str = "cancel") -> bool:
        """Close by Cancel / the X icon / Escape. False when ``how`` == 'x' and the drawer has no X (seen 2026-12-06: Cancel only);
        the drawer is then closed with Cancel."""
        d = self.drawer()
        if not d.is_visible():
            return True
        x = self.page.locator(".ant-drawer-open .ant-drawer-close, .ant-modal-close")
        if how == "x" and not x.count():
            d.get_by_role("button", name=re.compile(r"^\s*Cancel\s*$", re.I)).first.click()
            self.page.wait_for_timeout(1_000)
            return False
        if how == "cancel":
            d.get_by_role("button", name=re.compile(r"^\s*Cancel\s*$", re.I)).first.click()
        elif how == "x":
            self.page.locator(".ant-drawer-open .ant-drawer-close, .ant-modal-close").last.click()
        else:
            self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(1_000)
        return True

    @allure.step("Create {name!r}")
    def create(self, name: str, double: bool = False, **extras) -> dict:
        self.open_add().fill(name, **extras)
        got = self.submit(double=double)
        if got["open"]:
            self.close_drawer()
        return got

    def open_edit(self, name: str) -> "CzList":
        self.search(name)
        self.edit_control(name).click()
        self.drawer().wait_for(state="visible", timeout=10_000)
        self.page.wait_for_timeout(600)
        return self

    @allure.step("Edit {name!r} -> {new!r}")
    def edit(self, name: str, new: str | None, **extras) -> dict:
        self.open_edit(name).fill(new, **extras)
        got = self.submit()
        if got["open"]:
            self.close_drawer()
        return got


# ------------------------------------------------------------------ API
class CzApi:
    """List reads and raw calls with the SPA's token (via SaleApi / raw_call)."""

    def __init__(self, page):
        from pages.sale.sale_edit_page import SaleApi
        self.api = SaleApi(page)

    def page_of(self, spec: Spec, page: int = 0, size: int = 20, pid=PID, **params) -> dict:
        q = "&".join([f"page={page}", f"size={size}"] + [f"{k}={v}" for k, v in params.items()])
        return self.api.get(spec.api.format(pid=pid) + "?" + q)

    def all_rows(self, spec: Spec, query: str | None = None, cap: int = 60) -> list[dict]:
        """Rows matching ``query`` (server search when the API takes one, else filtered here). The generics API ignores ``search`` and
        has ~3,500 rows sorted by name, so ``cap`` pages of 100 must cover the whole list."""
        out: list = []
        for p in range(cap):
            data = self.page_of(spec, p, 100, **({"search": query} if query else {}))
            content = data.get("content", data) if isinstance(data, dict) else data
            out += content
            if not isinstance(data, dict) or data.get("last", True) or not content:
                break
        if query:
            out = [r for r in out if query.lower() in name_of(spec, r).lower()]
        return out

    def find(self, spec: Spec, name: str) -> list[dict]:
        return [r for r in self.all_rows(spec, name) if name_of(spec, r).strip().lower() == name.strip().lower()]

    def total(self, spec: Spec) -> int:
        data = self.page_of(spec, 0, 1)
        return int(data.get("totalElements", len(data.get("content", [])))) if isinstance(data, dict) else len(data)

    def call(self, method: str, path: str, body=None) -> tuple[int, str]:
        from pages.sale.sale_edit_history_page import raw_call
        return raw_call(self.api, method, path, body if isinstance(body, (str, type(None))) else json.dumps(body))
