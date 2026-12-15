"""Sale Record > row Actions > Sale Edit History: the 'Change History' drawer and its API.

API (found 2026-12-01): ``GET sales/history/{salePk}/{pharmacy}`` -> a Spring page (``content``, ``totalElements``, default ``size`` 20) of
entries ``{id, eventType ('EDIT'), changedAt (ms), changedBy {id, name, email}, changes [{fieldName, oldValue, newValue}]}``.
Field names seen: Status, Customer Info, Discount, Total Items, Total Price, Final Price, Paid Amount, Due Amount, Settlement Type,
Approximate Profit, ``Product n`` ("TEST PRODUCT | Qty: 2 | Total: 100.00") and ``Payment n`` ("PAY_SALE_... | Method: CASH | Amount: 100.00");
an added line has ``oldValue`` null, a removed one ``newValue`` null. The date search sends ``?changeDate=YYYY-MM-DD``. Only GET is allowed.

Drawer: 'Total Changes' badge, a 'Search by change date' date picker, then one header per entry ('01 Dec 2026, 01:20 pm' / 'Edit' badge /
'by <user>' / blue arrow). The arrow opens the entry (one at a time) and shows a Field Name / From / To table whose rows carry
``data-row-key`` = the field name. A sale never edited shows 'No change history found'.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from config.settings import settings
from pages.sale.sale_edit_page import API

DIALOG = "[role=dialog]:visible"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()


# ----------------------------------------------------------------------------------------------------------------------------- API
def raw_call(api, method: str, path: str, body: str | None = None, auth: bool = True) -> tuple[int, str]:
    """Any method on a secured path with the SPA's token (``api`` is a SaleApi that has seen a request); (status, body text)."""
    if not api.auth:
        api.page.reload()
        api.page.wait_for_timeout(4_000)
    headers = {**(api.auth if auth else {}), "Content-Type": "application/json"}
    return tuple(api.page.evaluate(
        """async ([u, m, h, b]) => { const r = await fetch(u, {method: m, headers: h, body: (m === 'GET' || m === 'DELETE') ? undefined : b});
             return [r.status, (await r.text()).slice(0, 2000)]; }""", [API + path, method, headers, body or "{}"]))


def history_page(api, sale_pk: int, pharmacy: str | None = None, **params) -> dict:
    """The whole page object of GET sales/history (``content``, ``totalElements``...)."""
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return api.get(f"sales/history/{sale_pk}/{pharmacy or settings.pharmacy_id}" + (f"?{query}" if query else ""))


def history(api, sale_pk: int, **params) -> list[dict]:
    """Entries of a sale (all of them: size 1000 unless ``size`` is given)."""
    params.setdefault("size", 1000)
    return history_page(api, sale_pk, **params).get("content", [])


def changes(entry: dict) -> dict[str, tuple]:
    """fieldName -> (oldValue, newValue) of one entry."""
    return {c["fieldName"]: (c.get("oldValue"), c.get("newValue")) for c in entry.get("changes", [])}


def money(value) -> float | None:
    """First number of a history value ('Tk 1,050.00', '100.00', '5%') or None."""
    m = re.search(r"-?[\d,]*\.?\d+", str(value or "").replace("Tk", ""))
    return float(m.group().replace(",", "")) if m else None


# ----------------------------------------------------------------------------------------------------------------------------- UI
@dataclass
class DrawerEntry:
    when: str
    event: str
    by: str
    fields: dict[str, tuple[str, str]] = field(default_factory=dict)


class SaleEditHistoryDrawer:
    def __init__(self, page):
        self.page = page

    @property
    def dialog(self):
        return self.page.locator(DIALOG).last

    def open(self, sale_record, index: int = 0) -> "SaleEditHistoryDrawer":
        """Sale Record (opened afresh) > row ``index`` > Sale Edit History; waits for the drawer and its data."""
        sale_record.open().open_row_action(index, "Sale Edit History")
        self.page.get_by_text("Total Changes").first.wait_for(timeout=60_000)
        self.page.wait_for_timeout(2_500)
        return self

    def close(self) -> None:
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(800)

    def total(self) -> int:
        badge = self.dialog.locator(".count-badge").first
        return int(re.sub(r"\D", "", badge.inner_text()) or -1)

    def text(self) -> str:
        return _norm(self.dialog.inner_text())

    def is_empty(self) -> bool:
        return self.dialog.get_by_text("No change history found").count() > 0

    def headers(self):
        return self.dialog.locator("div[style*='cursor: pointer']").filter(has_text=re.compile(r"by \S"))   # spans join without spaces: '...pmEditby Training Client'

    def entry_count(self) -> int:
        return self.headers().count()

    def _scroll_all(self) -> None:
        """Scroll the drawer body to the end (a lazy list would load more entries)."""
        body = self.dialog.locator(".ant-drawer-body")
        for _ in range(10):
            before = self.entry_count()
            body.evaluate("el => el.scrollTo(0, el.scrollHeight)")
            self.page.wait_for_timeout(1_200)
            if self.entry_count() == before:
                break

    def entries(self, expand: bool = True) -> list[DrawerEntry]:
        """Every entry, top to bottom; with ``expand`` each one is opened in turn and its Field / From / To rows are read."""
        self._scroll_all()
        out = []
        heads = self.headers()
        for i in range(heads.count()):
            head = heads.nth(i)
            spans = [s.strip() for s in head.locator("span").all_inner_texts() if s.strip()]
            when = spans[0] if spans else ""
            event = spans[1] if len(spans) > 1 else ""
            by = next((s[3:].strip() for s in spans if s.startswith("by ")), "")
            entry = DrawerEntry(when, event, by)
            if expand:
                head.locator("svg").last.click()
                self.page.wait_for_timeout(1_500)
                for row in self.dialog.locator("tr[data-row-key]").all():
                    cells = row.locator("td").all_inner_texts()
                    if len(cells) >= 3:
                        entry.fields[row.get_attribute("data-row-key")] = (_norm(cells[1]), _norm(cells[2]))
                head.locator("svg").last.click()
                self.page.wait_for_timeout(700)
            out.append(entry)
        return out

    # ---- date search
    @property
    def date_box(self):
        return self.dialog.get_by_placeholder("Search by change date")

    def _panel(self):
        return self.page.locator(".ant-picker-dropdown:not(.ant-picker-dropdown-hidden)").last

    def _show_month(self, iso: str) -> None:
        """Page the open picker to the month of ``iso`` (YYYY-MM-DD)."""
        for _ in range(36):
            if self._panel().locator(f"td[title='{iso}'].ant-picker-cell-in-view").count():
                return
            year = int(self._panel().locator(".ant-picker-year-btn").inner_text())
            month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].index(
                self._panel().locator(".ant-picker-month-btn").inner_text().strip()[:3]) + 1
            want = (int(iso[:4]), int(iso[5:7]))
            btn = ".ant-picker-header-prev-btn" if want < (year, month) else ".ant-picker-header-next-btn"
            self._panel().locator(btn).click()
            self.page.wait_for_timeout(300)

    def pick_date(self, iso: str) -> "SaleEditHistoryDrawer":
        self.date_box.click()
        self.page.wait_for_timeout(700)
        self._show_month(iso)
        self._panel().locator(f"td[title='{iso}']").first.click()
        self.page.wait_for_timeout(3_000)
        return self

    def date_disabled(self, iso: str) -> bool:
        """Whether the picker refuses ``iso`` (the cell carries ant-picker-cell-disabled); the picker is closed again."""
        self.date_box.click()
        self.page.wait_for_timeout(700)
        self._show_month(iso)
        cls = self._panel().locator(f"td[title='{iso}']").first.get_attribute("class") or ""
        self.page.keyboard.press("Escape")
        self.page.wait_for_timeout(500)
        return "disabled" in cls

    def clear_date(self) -> "SaleEditHistoryDrawer":
        self.date_box.hover()
        self.page.wait_for_timeout(400)
        clear = self.dialog.locator(".ant-picker-clear")
        if clear.count():
            clear.first.click()
        else:                                                   # no clear icon: empty the box by keyboard
            self.date_box.click()
            self.date_box.press("Control+a")
            self.date_box.press("Backspace")
            self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(3_000)
        return self
