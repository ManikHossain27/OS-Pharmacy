"""API helpers for the new Sale Return tests (TC-SALE-RN-*): make sales, return, exchange, cancel, and snapshot what a return must move."""
from __future__ import annotations

import datetime as dt
import json

import allure

from config.settings import settings
from pages.sale.sale_edit_page import API, SaleApi

PID = settings.pharmacy_id


def attach(name: str, data) -> None:
    allure.attach(json.dumps(data, indent=1, default=str, ensure_ascii=False)[:20_000], name, allure.attachment_type.JSON)


class RT:
    def __init__(self, page):
        self.page, self.api = page, SaleApi(page)
        self._ids: dict = {}
        self._products: dict = {}

    # ---------------------------------------------------------------- calls
    def call(self, method: str, path: str, body=None) -> tuple[int, dict | list | str]:
        if not self.api.auth:
            self.page.reload()
            self.page.wait_for_timeout(4_000)
        for attempt in range(2):
            status, text = self.page.evaluate(
                """async ([u, m, h, b]) => { const r = await fetch(u, {method: m, headers: h, credentials: 'include', body: m === 'GET' ? undefined : b});
                     return [r.status, await r.text()]; }""",
                [API + path, method, {**self.api.auth, "Content-Type": "application/json"}, json.dumps(body if body is not None else {})])
            if status != 401 or attempt:
                break
            self.api.refresh()                                   # expired token: renew and send once more (a 401 changed nothing)
        try:
            data = json.loads(text)
            data = data.get("data", data) if isinstance(data, dict) and status < 300 else data
        except Exception:
            data = text
        allure.attach(f"{method} {path}\n{json.dumps(body)}\n-> {status}\n{text[:3000]}", f"{method} {path.split('?')[0]}", allure.attachment_type.TEXT)
        return status, data

    def method_id(self, name: str) -> int:
        if not self._ids:
            for m in self.api.get(f"payment-methods/for-pharmacy/{PID}?size=50&page=0")["content"]:
                self._ids[m["paymentMethodName"].upper()] = m["id"]
        return self._ids[name.upper()]

    def accounts(self) -> dict[str, float]:
        return {m["paymentMethodName"]: float(m.get("balance") or 0)
                for m in self.api.get(f"payment-methods/for-pharmacy/{PID}?size=50&page=0")["content"]}

    def product(self, name: str) -> dict:
        for size in (50, 1000):                                  # the QA products are on the first page; others may be further back
            for p in self.api.get(f"pharmacy-products/{PID}?size={size}&page=0")["content"]:
                if p["productName"] == name:
                    return p
        raise AssertionError(f"product {name!r} not found")

    def pid(self, name: str) -> int:
        if name not in self._products:
            self._products[name] = self.product(name)["id"]
        return self._products[name]

    def batches(self, name: str) -> list[dict]:
        return self.api.get(f"stock-batches/{self.pid(name)}/{PID}?page=0&size=100")["content"]

    def customer(self, cid: int) -> float:
        return float(self.api.get(f"customers/id/{cid}/{PID}")["balance"])

    def customer_id(self, name: str) -> int:
        from urllib.parse import quote
        rows = self.api.get(f"customers/{PID}?page=0&size=20&searchKey={quote(name)}")["content"]
        hit = next((c for c in rows if c["customerName"] == name), None)
        assert hit, f"customer {name!r} not found"
        return hit["id"]

    def sale(self, pk: int) -> dict:
        return self.api.sale(pk)

    # ---------------------------------------------------------------- bodies
    def _line(self, name, qty, price, unit="PIECE", disc=0, dtype="PERCENTAGE") -> dict:
        box = self.product(name)["quantityInBox"] or 1
        per_pc = price / box if unit == "BOX" else price
        per_box = price if unit == "BOX" else price * box
        return {"pharmacyProduct": {"id": self.pid(name)}, "qty": qty, "qtyUnitType": unit, "retailPrice": per_pc, "retailPricePerBox": per_box,
                "wholesalePrice": per_pc, "wholesalePricePerBox": per_box, "discountType": dtype, "discountValue": disc}

    def tk_type(self) -> str:
        """The API name of a Taka discount, learned from a sale of this pharmacy that has one."""
        if not getattr(self, "_tk", None):
            found = next((s["discountType"] for pg in range(10) for s in self.api.get(f"sales/{PID}?page={pg}&size=50&saleType=SALE")["content"]
                          if s.get("discountType") not in (None, "PERCENTAGE")), None)
            self._tk = found or "FLAT"                               # the name seen in B-1 (a pharmacy without such a sale yet)
        return self._tk

    def pays(self, *pairs) -> list[dict]:
        return [{"paymentMethod": {"id": self.method_id(m)}, "amount": a} for m, a in pairs if a]

    def sell(self, lines=(("TEST PRODUCT", 2, 50),), customer: int | None = None, paid=None, method="CASH", settle=None, disc_tk=0,
             commission=0, mode="RETAIL", pays=None, vat=0) -> dict:
        """``pays``: several (method, amount) pairs instead of ``method`` / ``paid``. ``vat``: VAT % (no screen sets it, the server takes it); give ``paid`` with it."""
        items = [self._line(*ln) | {"id": None, "lineId": f"qa-{i}", "typedFields": ["qty", "retailPrice"]} for i, ln in enumerate(lines)]
        gross = sum(ln[1] * ln[2] for ln in lines)
        paid = gross - disc_tk if paid is None else paid
        body = {"customer": {"id": customer} if customer else None, "walkInCustomerDetail": "", "saleMode": mode,
                "discountType": self.tk_type() if disc_tk else "PERCENTAGE", "discountValue": disc_tk, "cardCommissionPercent": commission,
                "payments": self.pays(*(pays or [(method, paid)])), "cashReceived": False, "cashReceivedAmount": 0, "note": "QA return", "items": items,
                "settlementType": settle, "otpCode": "", "isRedeemPoints": False, "redeemedPoints": 0}
        if vat:
            body["vatPercent"] = vat
        st, data = self.call("POST", f"sales/create/{PID}", body)
        assert st < 300, f"set-up sale failed: {st} {str(data)[:300]}"
        return self.sale(data["id"])

    def ret(self, sale: dict, qtys, refunds=(), payments=(), exchange=(), disc_tk=0, note="", ids=None, commission=0) -> tuple[int, dict]:
        """``qtys``: pieces per sold line (0 skips). ``refunds`` / ``payments``: (method, amount) pairs. ``exchange``: _line tuples."""
        ids = ids or [i["id"] for i in sale["items"]]
        body = {"items": [{"saleItemId": i, "quantity": q} for i, q in zip(ids, qtys) if q], "exchangeItems": [self._line(*x) for x in exchange],
                "discountType": self.tk_type() if disc_tk else "PERCENTAGE", "discountValue": disc_tk, "cardCommissionPercent": commission,
                "payments": self.pays(*payments), "refunds": self.pays(*refunds), "note": note}
        return self.call("POST", f"sales/return/{sale['id']}/{PID}", body)

    def no_invoice(self, name="TEST PRODUCT", qty=1, price=2, batch_id=None, new=None, customer=None, refunds=(), payments=(), exchange=(),
                   detail="") -> tuple[int, dict]:
        line = self._line(name, qty, price)
        line.pop("discountType"), line.pop("discountValue")
        line.update({"batchId": batch_id} if batch_id else {"newBatch": new or {"batchNo": None, "expiryDate": None}})
        return self.call("POST", f"sales/return/no-invoice/{PID}", {
            "exchangeItems": [self._line(*x) for x in exchange], "discountType": "PERCENTAGE", "discountValue": 0, "cardCommissionPercent": 0,
            "payments": self.pays(*payments), "refunds": self.pays(*refunds), "note": "", "saleMode": "RETAIL",
            "customer": {"id": customer} if customer else None, "walkInCustomerDetail": detail, "items": [line]})

    def cancel(self, return_id: int) -> tuple[int, dict]:
        return self.call("PUT", f"sales/return/cancel/{return_id}/{PID}", {})

    # ---------------------------------------------------------------- config
    def config(self) -> dict:
        return self.api.get(f"sales-configs/{PID}")

    def set_config(self, **changes) -> None:
        keep = {k: v for k, v in self.config().items() if k not in ("createdAt", "createdBy", "updatedAt", "updatedBy")}
        st, data = self.call("PUT", f"sales-configs/update/{PID}", {**keep, **changes})
        assert st < 300, f"sales-configs update {changes} failed: {st} {str(data)[:300]}"
        now = self.config()
        assert all(now.get(k) == v or (k == "saleReturnDays" and not v and not now.get(k)) for k, v in changes.items()), f"not stored: {changes} -> {now}"

    # ---------------------------------------------------------------- snapshot
    def snap(self, customer: int | None = None, products=("TEST PRODUCT",)) -> dict:
        s = {f"acct {k}": v for k, v in self.accounts().items()}
        for name in products:
            s[f"stock {name}"] = float(self.product(name)["quantity"])
            for b in self.batches(name):
                key = f"batch {name} {b['batchNo']}"                 # two batch rows may carry one name: add them up
                s[key] = s.get(key, 0) + float(b["availableQuantity"])
        if customer:
            s["customer"] = self.customer(customer)
        summ = self.api.get(f"sales/return-summary/{PID}")
        s.update({f"sum {k}": float(v or 0) for k, v in summ.items()})
        return s


def diff(before: dict, after: dict) -> dict:
    return {k: round(after.get(k, 0) - before.get(k, 0), 2) for k in {*before, *after} if abs(after.get(k, 0) - before.get(k, 0)) > 0.005}


def expect(before: dict, after: dict, want: dict, ignore=("sum ", "batch ")) -> None:
    """Every figure changed by exactly ``want`` (absent = unchanged); ``ignore`` prefixes are checked only when named in ``want``."""
    got = diff(before, after)
    bad = [f"{k}: changed {got.get(k, 0):g}, expected {want.get(k, 0):g}" for k in sorted({*got, *want})
           if abs(got.get(k, 0) - want.get(k, 0)) > 0.011 and (k in want or not k.startswith(tuple(ignore)))]
    attach("changes", {"got": got, "want": want})
    assert not bad, "reconciliation mismatches:\n  - " + "\n  - ".join(bad)


def days_ago(ms: int) -> int:
    return (dt.date.today() - dt.date.fromtimestamp(ms / 1000)).days
