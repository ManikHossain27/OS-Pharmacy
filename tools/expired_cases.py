"""Expired Products test cases for the Excel report.

The cases live in docs/EXPIRED_PRODUCTS.md (tables, columns ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks);
this module parses them into catalog `TC` rows so the doc stays the single source.
"""
from __future__ import annotations

import json
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "docs" / "EXPIRED_PRODUCTS.md"
BUGS = Path(__file__).resolve().parent.parent / "test_data" / "bug_logs.json"

PRECOND = "Logged in as the Owner; Manik Pharma B-1 selected and verified in the sidebar; batches with known expiry dates in stock"
PRIORITY = {"P1": "High", "P2": "Medium", "P3": "Low"}
DATA = "Products 'QA EXP ALPHA' (no generic), 'QA EXP BETA' and 'QA EXP GAMMA' (with a generic); batches QL*/QX* bought by the run"


def _feature(tid: str) -> str:
    n = int(tid.rsplit("-", 1)[1])
    if 98 <= n <= 108:
        return "Return to supplier"
    if n in (48, 95, 96, 97):                                # added later, out of the number ranges below
        return {48: "Search and filters", 95: "Integration", 96: "List and buckets", 97: "Integration"}[n]
    for last, name in ((24, "List and buckets"), (26, "Security"), (29, "List and buckets"), (42, "Search and filters"), (49, "Paging"),
                       (59, "Selection"), (79, "Return to supplier"), (89, "Integration")):
        if n <= last:
            return name
    return "Roles"


def _status(cell: str) -> str:
    c = cell.replace("*", "").strip().lower()
    for key, val in (("fail", "Fail"), ("pass", "Pass"), ("blocked", "Blocked")):
        if c.startswith(key):
            return val
    return "Not Run"


def _type(scn: str, steps: str, remarks: str) -> str:
    t = (scn + " " + steps + " " + remarks).lower()
    if "security" in t or "permission" in t or "without a login" in t:
        return "Security"
    if "boundar" in t or "limit" in t or "365" in t:
        return "Boundary"
    if any(w in t for w in ("integration", "dashboard", "my products", "purchase", "sale ", "stock adjust")):
        return "Integration"
    if any(w in t for w in ("refused", "reject", "duplicate", "empty", "cannot", "without", "no match", "read-only", "in use")):
        return "Negative"
    return "Positive"


def load(TC) -> list:
    out = []
    if not DOC.exists():
        return out
    bug_sev = {b["Bug ID"]: b["Severity"] for b in json.loads(BUGS.read_text(encoding="utf-8"))} if BUGS.exists() else {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| TC-EXP-"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        c += [""] * (9 - len(c))
        tid, scn, steps, exp, pri, st, actual, bug, remarks = c[:9]
        feature = _feature(tid)
        status = _status(st)
        out.append(TC(
            id=tid, module="Expired Products", feature=feature, sub=scn, scenario=scn, desc=scn + ".", steps=steps, expected=exp,
            ttype=_type(scn, steps, remarks), priority=PRIORITY.get(pri, "Medium"),
            severity=bug_sev.get(bug, PRIORITY.get(pri, "Medium")) if status == "Fail" else "", status=status, actual=actual,
            data=DATA, precond=PRECOND, evidence="", bug=bug, remarks=remarks,
        ))
    return out
