"""API helpers for the Expired Products tests (TC-EXP-*): own products, batches with a chosen expiry, returns, adjustments, and the list itself.

Everything is done on products named 'QA EXP ...' that only these tests use. Batches are bought on credit from the QA suppliers (no cash moves).
The screen's APIs: GET pharmacy-products/expired/{pid}?expired=&days=&searchKey=&companyId=&supplierId=&page=&size= and
GET pharmacy-products/expired/total-count/{pid}.
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import urlencode

from config.settings import settings
from tests.sale.returns.rt import RT

PID = settings.pharmacy_id
BUCKETS = {"expired": ("expired", None), "7": ("expiringWithin1Week", 7), "14": ("expiringWithin2Weeks", 14), "30": ("expiringWithin1Month", 30)}


def day(offset: int, hour: int = 0) -> int:
    """Local midnight (or ``hour`` o'clock) of today + ``offset`` days as epoch milliseconds: what the Inventory form sends."""
    d = dt.datetime.combine(dt.date.today() + dt.timedelta(days=offset), dt.time(hour))
    return int(d.timestamp() * 1000)


class EP(RT):
    """RT's API client (calls with the page's own token) plus products, purchases and the Expired Products endpoints."""

    # ------------------------------------------------------------ the screen's own APIs
    def raw_list(self, **params) -> tuple[int, dict | str]:
        q = {"page": 0, "size": 500, **params}
        q = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in q.items() if v is not None}
        return self.call("GET", f"pharmacy-products/expired/{PID}?{urlencode(q)}")

    def rows(self, **params) -> list[dict]:
        out, page = [], 0
        while True:
            st, data = self.raw_list(page=page, **params)
            assert st == 200, f"expired list answered {st}: {str(data)[:200]}"
            out += data["content"]
            page += 1
            if len(out) >= data["totalElements"] or not data["content"]:
                return out

    def summary(self) -> dict:
        st, data = self.call("GET", f"pharmacy-products/expired/total-count/{PID}")
        assert st == 200, f"summary answered {st}"
        return data

    def nav_count(self) -> int:
        st, data = self.call("GET", f"reports/navbar-counts/{PID}")
        assert st == 200, f"navbar-counts answered {st}"
        return data.get("expiredProductCount") or 0

    # ------------------------------------------------------------ data
    def suppliers(self) -> list[dict]:
        return self.api.get(f"suppliers/{PID}?page=0&size=50")["content"]

    def find_product(self, name: str) -> dict | None:
        from urllib.parse import quote
        rows = self.api.get(f"pharmacy-products/{PID}?size=50&page=0&searchKey={quote(name)}")["content"]
        return next((p for p in rows if p["productName"] == name), None)

    def pid(self, name: str) -> int:
        if name not in self._products:
            p = self.find_product(name)
            assert p, f"product {name!r} not found"
            self._products[name] = p["id"]
        return self._products[name]

    def product(self, name: str) -> dict:
        return self.find_product(name)

    def ensure_product(self, name: str, like: dict, per_box: int = 10, **extra) -> dict:
        """The product called ``name``; created with the company / type / generic ids of ``like`` when it is missing."""
        found = self.find_product(name)
        if found:
            return found
        inner = like.get("product") or {}
        body = {"productName": name, "strength": "10 MG", "quantityInBox": per_box, "costPerBox": 100, "retailPricePerBox": 150,
                "wholesalePricePerBox": 140, "medicine": True, "company": {"id": inner["company"]["id"]},
                "productType": {"id": like["productType"]["id"]}, "origin": "BANGLADESH", **extra}
        if inner.get("generic"):
            body["generic"] = {"id": inner["generic"]["id"]}
        st, data = self.call("POST", f"pharmacy-products/create/{PID}", body)
        assert st < 300, f"product {name!r} not created: {st} {str(data)[:300]}"
        return self.find_product(name)

    def buy(self, lines, supplier: int, note: str = "QA expired products") -> tuple[int, dict]:
        """One purchase on credit. ``lines``: dicts with product, batch, expiry (ms | None), boxes=1, cost=100 (per box), free=0."""
        items = []
        for ln in lines:
            p = self.find_product(ln["product"])
            box, boxes, cost = p["quantityInBox"] or 1, ln.get("boxes", 1), ln.get("cost", 100)
            items.append({"pharmacyProduct": {"id": p["id"]}, "boxQty": boxes, "btpVatPerBox": cost, "retailPricePerBox": ln.get("retail", 150),
                          "wholesalePricePerBox": 140, "rackNo": "", "quantityInBox": box, "totalQty": boxes * box, "freeQty": ln.get("free", 0),
                          "batchNo": ln["batch"], "expiryDate": ln["expiry"], "storageType": "RACK", "minQty": 0, "barcodeValue": None, "volume": "",
                          "totalItemPrice": boxes * cost, "specialDiscountType": None, "specialDiscountValue": None})
        return self.call("POST", f"inventories/create/{PID}", {
            "type": "PURCHASE", "mode": "DEFAULT", "supplierId": supplier, "invoiceNumber": "", "discountType": "PERCENTAGE", "discountValue": 0,
            "note": note, "payments": [], "items": items})

    def batch(self, product: str, batch_no: str) -> dict | None:
        rows = self.api.get(f"stock-batches/{self.pid(product)}/{PID}?page=0&size=500")["content"]
        return next((b for b in rows if b["batchNo"] == batch_no), None)

    def return_batches(self, supplier: int, lines) -> tuple[int, dict]:
        """``lines``: (stock batch id, batch no, pieces)."""
        return self.call("POST", f"inventories/return/{PID}", {
            "supplierId": supplier, "note": "QA expired products", "invoiceNumber": "", "demurrageType": "PERCENTAGE", "demurrageValue": 0,
            "items": [{"stockBatchId": i, "batchNo": no, "quantity": q, "returnQtyUnit": "PC"} for i, no, q in lines]})

    def cancel_return(self, return_id: int) -> tuple[int, dict]:
        return self.call("PUT", f"inventories/return/cancel/{return_id}/{PID}", {})

    def destroy(self, product: str, batch_no: str, pieces: int, kind: str = "DESTROYED") -> tuple[int, dict]:
        p, b = self.find_product(product), self.batch(product, batch_no)
        box = p["quantityInBox"] or 1
        return self.call("POST", f"inventories/create/{PID}", {
            "type": kind, "mode": "DEFAULT", "supplierId": None, "invoiceNumber": "", "discountType": "PERCENTAGE", "discountValue": 0, "note": "",
            "payments": [], "items": [{"pharmacyProduct": {"id": p["id"]}, "boxQty": pieces / box, "btpVatPerBox": 0, "retailPricePerBox": 0,
                                       "wholesalePricePerBox": 0, "specialDiscountType": None, "specialDiscountValue": None, "rackNo": "",
                                       "quantityInBox": box, "totalQty": pieces, "freeQty": 0, "batchNo": batch_no, "expiryDate": b["expiryDate"] or 0,
                                       "storageType": "RACK", "minQty": 0, "barcodeValue": None, "volume": "", "totalItemPrice": 0}]})
