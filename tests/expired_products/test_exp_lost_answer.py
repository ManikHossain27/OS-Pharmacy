"""Expired Products: the connection drops after the server has saved a return (TC-EXP-098).

Own light ``stock``: no ladder, only the small batch the test returns.
"""
from __future__ import annotations

import json
import time

import allure
import pytest

from tests.expired_products.conftest import Stock
from tests.expired_products.test_exp_return import _moved, _state
from tests.sale.returns.rt import attach

pytestmark = [pytest.mark.regression]


@pytest.fixture(scope="module")
def stock(ep):
    s = Stock(ep, time.strftime("%m%d%H%M%S"), ep.suppliers())
    yield s
    left = s.clean()
    assert not left, f"batches left: {left}"


@allure.epic("Expired Products")
@allure.feature("Return to supplier")
class TestLostAnswer:

    @allure.story("TC-EXP-098: the return is saved but its answer is lost: trying again does not credit the supplier a second time")
    def test_answer_lost(self, ep, page, xp, ret, stock, fresh):
        sup = stock.suppliers[1]
        no = fresh(-16, supplier=1, boxes=2)                              # 12 pieces, Tk 200
        before, answers = _state(ep), []
        xp.open("size=100").return_row(no)
        ret.edit_row(0)
        ret.set_qty(3)
        ret.update_cart()
        ret.go_to_checkout()
        ret.select_supplier(sup["supplierName"])

        def drop_first(route):
            if route.request.method != "POST":
                return route.fallback()
            r = route.fetch()                                             # the server does the work ...
            answers.append((r.status, r.text()))
            return route.abort("connectionreset") if len(answers) == 1 else route.fulfill(response=r)     # ... the first answer never arrives
        pattern = "**/inventories/return/*"
        page.route(pattern, drop_first)
        try:
            ret.complete_btn.click()
            toast = page.locator(".ant-message-notice, .ant-notification-notice, [role=alert], [data-sonner-toast], .Toastify__toast").first
            toast.wait_for(state="visible", timeout=10_000)
            message = toast.inner_text().strip()
            page.wait_for_timeout(5_000)
            first, sent = _moved(before, _state(ep)), len(answers)
            allure.attach(page.screenshot(), "after the lost answer", allure.attachment_type.PNG)
            seen = page.locator("body").inner_text()
            can_retry = ret.complete_btn.count() > 0 and ret.complete_btn.is_enabled()
            if can_retry:
                ret.complete_btn.click()
                page.wait_for_timeout(6_000)
                allure.attach(page.screenshot(), "after trying again", allure.attachment_type.PNG)
        finally:
            page.unroute(pattern)
        moved = _moved(before, _state(ep))
        left = ep.batch(stock.purchases[-1][1], no)["availableQuantity"]
        ids = [(json.loads(t).get("data") or json.loads(t))["id"] for s, t in answers if s < 300]
        cancelled = [ep.cancel_return(i)[0] for i in ids]
        after = _moved(before, _state(ep))
        facts = {"answers": [a[0] for a in answers], "message": message, "requests before the retry": sent, "can retry": can_retry, "after the first": first,
                 "after the retry": moved, "pieces left": left, "returns": ids, "cancelled": cancelled, "after cancelling": after}
        attach("facts", facts)
        attach("screen after the lost answer", seen)
        assert sent == 1 and answers[0][0] == 201 and first.get("pieces") == -3, f"the first return was not saved, nothing was tested: {facts}"
        assert len(ids) == 1 and moved == first, f"trying again booked another return: {facts}"
