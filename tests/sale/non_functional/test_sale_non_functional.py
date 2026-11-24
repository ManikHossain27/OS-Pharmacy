"""Non-functional checks of the Sale module (NF-01, NF-07, NF-09, NF-11, NF-12): no-login access, HTML in names, load times, accessible names, audit log.

Not automated: NF-02 (needs another role), NF-08 (clearing cookies would end the shared session), NF-10 (cross-browser run).
"""
from __future__ import annotations

import re
import time

import allure
import pytest

from config.settings import settings
from pages.sale.customer_page import unique_phone
from tests.sale.conftest import PRODUCT
from tests.sale.helpers import term
from tests.sale.reconcile import make_sale

pytestmark = [pytest.mark.sale, pytest.mark.regression]

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"


def _history_text(sale_record) -> str:
    sale_record.open_row_action(0, "Sale Edit History")
    sale_record.page.get_by_text("Total Changes").first.wait_for(timeout=60_000)
    sale_record.page.wait_for_timeout(2_000)
    return re.sub(r"\s+", " ", sale_record.page.locator("[role=dialog]:visible").last.inner_text())


@allure.epic("Sale")
@allure.feature("Non-functional")
class TestNonFunctional:

    @allure.story("TC-SALE-NF-01: without a login the POS redirects to /login and the API answers 401")
    def test_unauthenticated_access(self, page):
        ctx = page.context.browser.new_context()
        try:
            p = ctx.new_page()
            p.goto(settings.base_url + "sale")
            p.wait_for_url("**/login*", timeout=60_000)
            assert ctx.request.get(API + f"customers/{settings.pharmacy_id}?page=0&size=1").status == 401
        finally:
            ctx.close()

    @allure.story("TC-SALE-NF-07: HTML in a customer name is shown as text and never runs")
    def test_xss_in_customer_name(self, customers, run_tag):
        name = f'<img src=x onerror="window.__xss=1"> QA {run_tag}'
        phone = customers.open().create(name)
        customers.open().search(phone)
        customers.page.wait_for_timeout(2_000)
        assert customers.page.evaluate("window.__xss") is None, "the injected script ran"
        assert customers.page.locator("main img[src='x']").count() == 0, "the injected <img> was rendered as HTML"

    @allure.story("TC-SALE-NF-09: the main sale screens open within 15 seconds")
    def test_screen_load_times(self, page, pharmacy):
        slow = []
        for path, ready in (("/dashboard", "Sale Summary"), ("/sale-record", "Sale Id/Date"), ("/customer", "Add New Customer"), ("/sale", "Cart Items")):
            started = time.time()
            page.goto(path)
            page.get_by_text(ready).first.wait_for(timeout=60_000)
            took = time.time() - started
            if took > 15:
                slow.append(f"{path}: {took:.1f}s")
        assert not slow, slow

    @allure.story("TC-SALE-NF-11: POS controls have accessible names")
    @allure.issue("BUG-SALE-033")
    def test_pos_controls_have_names(self, sale):
        unnamed = sale.page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('main input[type=radio], main input[role=combobox], main input[role=spinbutton], main textarea').forEach(el => {
                const lab = el.id && document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
                const wrapped = el.closest('label');
                const name = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.title
                    || (lab && lab.innerText.trim()) || (wrapped && wrapped.innerText.trim());
                if (!name) out.push((el.type || el.tagName) + '#' + (el.id || el.placeholder || ''));
            });
            return out; }""")
        assert not unnamed, f"{len(unnamed)} controls without an accessible name: {unnamed[:8]}"

    @allure.story("TC-SALE-NF-12: a security / audit log for loss sales, cancellations and invoice edits can be opened from the menu")
    @allure.issue("BUG-SALE-061")
    def test_audit_log_view_exists(self, page, pharmacy):
        page.goto("/dashboard")
        page.get_by_text("Sale Summary").first.wait_for(timeout=60_000)
        menu = page.locator("aside").inner_text() + " " + " ".join(page.locator("aside a").evaluate_all("els => els.map(e => e.getAttribute('href'))"))
        assert re.search(r"audit|security log|activity log", menu, re.I), "no audit / security log entry in the menu"
