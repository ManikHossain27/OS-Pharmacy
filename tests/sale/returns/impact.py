"""What a sale return changes outside the return itself: Dashboard (screen tiles and report API), payment accounts, product and batch
stock (API and My Products screen), the customer's wallet (API, Customer list and Customer Ledger closing balance).

    imp = Impact(page, rt)
    before = imp.look(customer="QA RN reg ...")
    ... do the return ...
    imp.check(before, imp.look(customer=...), {"cash": -50, "customer_return": 50, "profit": -48.2, "stock TEST PRODUCT": 1,
                                               "batch TEST PRODUCT QA_SALE_TP_1": 1, "wallet": -20})

Keys not named in ``want`` must not change, except the ones in ``FREE`` (they move with every sale and are checked only when named).
Wallet sign: Due positive, Advance negative (as the API and CustomerPage.balance give it).
"""
from __future__ import annotations

import math
import re

import allure

from pages.products.my_products_page import MyProductsPage
from pages.sale.customer_page import CustomerPage
from pages.sale.dashboard_page import DashboardPage
from tests.sale.returns.rt import RT, attach

DASH = ("sales", "due_sale", "customer_return", "profit", "customer_due", "units_in_stock", "stock_value", "treasury_total", "cash", "bank", "card", "mfs")
FREE = ("stock_value", "units_in_stock")          # follow the batch costs; checked when a test names them


class Impact:
    def __init__(self, page, rt: RT, products=("TEST PRODUCT", "3-C")):
        self.page, self.rt, self.products = page, rt, products

    def cost(self, product: str, batch: str | None = None) -> float:
        """Cost of one piece of ``batch`` (default: the batch the sales take first)."""
        rows = self.rt.batches(product)
        row = next((b for b in rows if b["batchNo"] == batch), rows[0]) if batch else rows[0]
        cost = row["cost"]
        return float(cost["price"] if isinstance(cost, dict) else cost)

    @allure.step("Read Dashboard, stock, accounts and wallet")
    def look(self, customer: str | None = None, screens: bool = True) -> dict:
        s: dict = {}
        dash = DashboardPage(self.page).open()
        api = dash.api()
        s.update({f"dash {k}": api[k] for k in DASH})
        if screens:
            ui = dash.ui()
            s.update({f"tile {k}": ui[k] for k in DASH if not math.isnan(ui.get(k, float("nan")))})
        for name, bal in self.rt.accounts().items():
            s[f"acct {name}"] = bal
        for name in self.products:
            s[f"stock {name}"] = float(self.rt.product(name)["quantity"])
            for b in self.rt.batches(name):
                key = f"batch {name} {b['batchNo']}"
                s[key] = s.get(key, 0) + float(b["availableQuantity"])
            if screens:
                s[f"screen stock {name}"] = self.screen_stock(name)
        if customer:
            cid = self.rt.customer_id(customer)
            s["wallet"] = self.rt.customer(cid)
            if screens:
                cp = CustomerPage(self.page)
                cp.open().search(customer)
                s["screen wallet"] = cp.balance(customer)
                s["ledger closing"] = self.ledger_closing(cp, customer)
        return s

    def screen_stock(self, name: str) -> float | None:
        mp = MyProductsPage(self.page)
        mp.open()
        mp.wait_loaded()
        mp.search(name)
        mp.row(name).wait_for(timeout=60_000)
        self.page.wait_for_timeout(1_500)
        m = re.search(r"([\d,]+(?:\.\d+)?) pcs", re.sub(r"\s+", " ", mp.row(name).inner_text()))
        return float(m.group(1).replace(",", "")) if m else None

    @staticmethod
    def ledger_closing(cp: CustomerPage, name: str) -> float:
        """Closing balance of the Customer Ledger drawer, signed like the wallet (Dr = Due +, Cr = Advance -)."""
        text = re.sub(r"\s+", " ", cp.ledger_text(name))
        m = re.search(r"Closing Balance Tk ([\d,]+(?:\.\d+)?) (Dr|Cr)", text)
        assert m, f"no Closing Balance in the ledger: {text[-300:]}"
        v = float(m.group(1).replace(",", ""))
        return v if m.group(2) == "Dr" else -v

    @staticmethod
    def expand(want: dict) -> dict:
        """One expected change applies to every place that shows it: 'cash' -> Dashboard API, Dashboard tile, CASH account; 'wallet' -> API,
        Customer list, ledger closing balance; 'stock X' -> API and My Products."""
        out = {}
        money = [want[m] for m in ("cash", "bank", "card", "mfs") if m in want]
        if money and "treasury_total" not in want:
            want = {**want, "treasury_total": round(sum(money), 2)}
        for k, v in want.items():
            if k in DASH:
                out[f"dash {k}"] = out[f"tile {k}"] = v
                if k in ("cash", "bank", "card", "mfs"):
                    out[f"acct {k.upper()}"] = v
            elif k == "wallet":
                out["wallet"] = out["screen wallet"] = out["ledger closing"] = v
            elif k.startswith("stock "):
                out[k] = out[f"screen {k}"] = v
            else:
                out[k] = v
        return out

    def check(self, before: dict, after: dict, want: dict, tol: float = 0.011) -> None:
        exp = self.expand(want)
        got = {k: round((after.get(k) or 0) - (before.get(k) or 0), 2) for k in set(before) | set(after)
               if isinstance(after.get(k, 0), (int, float)) and isinstance(before.get(k, 0), (int, float))}
        bad = []
        for k in sorted(set(got) | set(exp)):
            if k not in before and k not in after:
                if k.startswith(("tile ", "screen ", "ledger ")):
                    continue                                    # that screen was not read in this test
                bad.append(f"{k}: not shown (expected change {exp[k]})")
                continue
            lim = 1.0 if k.startswith("tile ") else tol         # the Dashboard tiles show whole Taka
            g, e = got.get(k, 0), exp.get(k)
            if e is None:
                free = any(k.endswith(f) for f in FREE) or k.startswith("acct ") and k.split(" ", 1)[1].lower() not in ("cash", "bank", "card", "mfs")
                if abs(g) > lim and not free:
                    bad.append(f"{k}: changed {g:+}, expected no change")
            elif abs(g - e) > lim + 1e-9:
                bad.append(f"{k}: changed {g:+}, expected {e:+}")
        attach("impact", {"expected": exp, "changed": {k: v for k, v in got.items() if v}, "before": before, "after": after})
        assert not bad, "what the return changed:\n  - " + "\n  - ".join(bad)
