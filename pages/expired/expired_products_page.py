"""Expired Products (sidebar > Expired Products, route /expired-products).

Four tiles (Expired, Expiring in <= 1 week / 2 weeks / 1 month: pieces in brackets, batches, cost value), filters (Product, Company, Supplier -
several allowed, Reset Filters), a chip row with the same four buckets, an 'Expires within N days' box and the batch table. The filters live in
the URL (searchKey, companyId, supplierId, withinDays, page, size). With Inventory Return CREATE the rows have tick boxes, a 'Return to supplier'
icon and a selection bar (Cancel, Select all items (n), Return to supplier (n)); returning opens /inventory-return with the batches in its cart.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import allure
from playwright.sync_api import Locator, Page

from pages.common.base_page import BasePage

OPTION = ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option"
LIST_API = re.compile(r"/pharmacy-products/expired/\d+\?")
CHIPS = ("Expired", "≤ 1 week", "≤ 2 weeks", "≤ 1 month")


def num(text: str) -> float:
    m = re.search(r"-?[\d,]+(?:\.\d+)?", text or "")
    return float(m.group().replace(",", "")) if m else float("nan")


@dataclass
class Row:
    product: str
    details: list[str]          # every line of the Product Details cell
    batch: str
    company: str
    qty: float
    value: float
    supplier: str
    phone: str
    status: str                 # 'Expired 3d ago' | '5d left'
    expiry: str                 # '15 Dec 2026'


class ExpiredProductsPage(BasePage):
    ROUTE = "/expired-products"

    def __init__(self, page: Page):
        super().__init__(page)
        self.main = page.locator("main")
        self.title = self.main.get_by_text("Expired Products List", exact=True)
        self.search_box = page.get_by_placeholder("Search by product name, generic, strength, type....")
        self.days_box = page.get_by_placeholder("how many")
        self.rows = page.locator("main tbody tr.ant-table-row")
        self.reset_btn = self.main.get_by_role("button", name="Reset Filters")
        self.empty = self.main.get_by_text("No expired products found")
        self._pending: set = set()                          # the screen's API requests that have not answered yet
        self._lists = 0                                     # list requests sent so far
        page.on("request", self._on_request)
        page.on("requestfinished", lambda q: self._pending.discard(q))
        page.on("requestfailed", lambda q: self._pending.discard(q))

    def _on_request(self, q) -> None:
        if q.method == "GET" and "/pharmacy-products/expired/" in q.url:
            self._pending.add(q)
            self._lists += "/total-count/" not in q.url

    # ------------------------------------------------------------------ opening / waiting
    @allure.step("Open Expired Products {query}")
    def open(self, query: str = "") -> "ExpiredProductsPage":
        self.page.goto(self.ROUTE + (f"?{query}" if query else ""), wait_until="domcontentloaded")
        return self.wait_loaded()

    def wait_loaded(self) -> "ExpiredProductsPage":
        self.title.wait_for(state="visible", timeout=120_000)
        self.page.locator("main tbody tr.ant-table-row, main .ant-table-placeholder").first.wait_for(state="visible", timeout=90_000)
        return self.settle()

    def settle(self, since: int | None = None) -> "ExpiredProductsPage":
        """Until no list request is running. The table keeps the OLD rows while the next ones load (no spinner), so the requests are watched
        (the search box waits 400 ms before it asks). ``since``: the value of ``_lists`` before the action; with 40 rows on the page the request
        leaves up to 4 s after the click, so it is waited for (at most 8 s: an action that changes nothing sends none)."""
        for _ in range(40 if since is not None else 0):
            if self._lists > since:
                break
            self.page.wait_for_timeout(200)
        self.page.wait_for_timeout(900)
        for _ in range(300):
            if not self._pending:
                break
            self.page.wait_for_timeout(200)
        self.page.wait_for_function("() => !document.querySelector('main .ant-spin-spinning')", timeout=60_000)
        self.page.wait_for_timeout(500)
        return self

    def params(self) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(urlparse(self.page.url).query).items()}

    # ------------------------------------------------------------------ tiles and chips
    def tiles(self) -> list[dict]:
        """[{label, pieces, batches, value, text}] in screen order."""
        out = []
        for card in self.main.locator(".stat-card").all():
            text = re.sub(r"\s+", " ", card.inner_text()).strip()
            m = re.match(r"(.+?) ?\( ?([\d,.]+) ?\) ([\d,]+) batches (.+)$", text)
            assert m, f"unexpected tile text {text!r}"
            out.append({"label": m.group(1).strip(), "pieces": num(m.group(2)), "batches": num(m.group(3)), "value": num(m.group(4)), "text": text})
        return out

    def chip(self, label: str) -> Locator:
        return self.main.locator("button.app-chip").filter(has_text=re.compile(rf"^\s*{re.escape(label)}"))

    def chip_counts(self) -> dict[str, float]:
        return {c: num(self.chip(c).locator("b").inner_text()) for c in CHIPS}

    def selected_chips(self) -> list[str]:
        return [c for c in CHIPS if self.chip(c).get_attribute("aria-pressed") == "true"]

    @allure.step("Choose the chip {label}")
    def choose(self, label: str) -> "ExpiredProductsPage":
        since = self._lists
        self.chip(label).click()
        return self.settle(since)

    @allure.step("Expires within {days} days")
    def within(self, days) -> "ExpiredProductsPage":
        """Type in the box and leave it (the box corrects an out-of-range number when it loses the focus)."""
        since = self._lists
        self.days_box.click()
        self.days_box.press("Control+A")
        self.days_box.press("Delete")
        if days not in (None, ""):
            self.page.keyboard.type(str(days), delay=150)          # at a person's speed: each key asks the list again
            self.page.wait_for_timeout(500)
        self.days_box.press("Tab")
        return self.settle(since)

    # ------------------------------------------------------------------ filters
    @allure.step("Search {text!r}")
    def search(self, text: str) -> "ExpiredProductsPage":
        since = self._lists
        self.search_box.fill(text)
        return self.settle(since)

    def _select(self, label: str) -> Locator:
        return self.main.locator(".ant-col", has_text=re.compile(rf"^\s*{label}")).locator(".ant-select").first

    def options(self, label: str, text: str = "") -> list[str]:
        self._select(label).click()
        if text:
            self.page.keyboard.type(text)
        self.page.wait_for_timeout(2_500)
        out = [t.strip() for t in self.page.locator(OPTION).all_inner_texts()]
        self.page.keyboard.press("Escape")
        return out

    @allure.step("Filter {label} = {name}")
    def pick(self, label: str, name: str) -> "ExpiredProductsPage":
        self._select(label).click()
        self.page.keyboard.type(name)
        option = self.page.locator(OPTION).filter(has_text=re.compile(rf"^\s*{re.escape(name)}\s*$")).first
        option.wait_for(state="visible", timeout=30_000)
        before, since = self.page.url, self._lists
        option.click()
        self.page.wait_for_function("u => location.href !== u", arg=before, timeout=15_000)      # the filter is applied through the URL
        self.page.keyboard.press("Escape")
        return self.settle(since)

    def filter_text(self, label: str) -> str:
        return re.sub(r"\s+", " ", self._select(label).inner_text()).strip()

    @allure.step("Reset Filters")
    def reset(self) -> "ExpiredProductsPage":
        since = self._lists
        self.reset_btn.click()
        return self.settle(since)

    # ------------------------------------------------------------------ table
    def headers(self) -> list[str]:
        return [t.strip() for t in self.main.locator("thead th").all_inner_texts() if t.strip()]

    def data(self) -> list[Row]:
        """The rows of the table, read in one go (a row-by-row read can fall into a redraw)."""
        raw = self.page.evaluate("""() => [...document.querySelectorAll('main tbody tr.ant-table-row')].map(tr => [...tr.querySelectorAll('td')]
            .filter(td => !td.classList.contains('ant-table-selection-column')).map(td => td.innerText.split('\\n').map(x => x.trim()).filter(Boolean)))""")
        return [Row(d[0] if d else "", d, b[0], b[1] if len(b) > 1 else "", num(q[0]), num(q[1]), s[0], s[1] if len(s) > 1 else "", e[0],
                    e[1] if len(e) > 1 else "") for d, b, q, s, e, *_ in raw]

    def row(self, batch: str) -> Locator:
        return self.rows.filter(has=self.page.get_by_text(batch, exact=True))

    def showing(self) -> tuple[int, int, int]:
        m = re.search(r"Showing\s+(\d+)\s*-\s*(\d+)\s+of\s+([\d,]+)", re.sub(r"\s+", " ", self.main.inner_text()))
        return (int(m.group(1)), int(m.group(2)), int(m.group(3).replace(",", ""))) if m else (0, 0, 0)

    # ------------------------------------------------------------------ selection and return
    @allure.step("Tick batch {batch}")
    def tick(self, batch: str) -> None:
        self.row(batch).locator(".ant-checkbox-input").click()
        self.page.wait_for_timeout(300)

    def tick_page(self) -> None:
        self.main.locator("thead .ant-checkbox-input").first.click()
        self.page.wait_for_timeout(300)

    def ticked(self) -> int:
        return self.rows.locator(".ant-checkbox-input:checked").count()

    def bar_button(self, name: str) -> Locator:
        return self.main.get_by_role("button", name=re.compile(rf"^\s*{name}"))

    def bar_visible(self) -> bool:
        return self.bar_button(r"Return to supplier \(").count() > 0

    def selected_count(self) -> int:
        b = self.bar_button(r"Return to supplier \(")
        return int(num(b.inner_text().split("(")[1])) if b.count() else 0

    @allure.step("Return the selected batches")
    def return_selected(self) -> None:
        self.bar_button(r"Return to supplier \(").click()
        self.page.wait_for_url("**/inventory-return*", timeout=60_000)
        self.page.locator("#productId").wait_for(state="visible", timeout=90_000)
        self.page.wait_for_timeout(800)

    @allure.step("Return batch {batch} with the row icon")
    def return_row(self, batch: str) -> None:
        self.row(batch).locator("td").last.locator("div[style*='cursor']").first.click()
        self.page.wait_for_url("**/inventory-return*", timeout=60_000)
        self.page.locator("#productId").wait_for(state="visible", timeout=90_000)
        self.page.wait_for_timeout(800)
