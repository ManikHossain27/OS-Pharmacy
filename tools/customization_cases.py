"""Customization test cases (Company, Generic, Product Types, Payment Method, Income Category, Expense Category lists) for the Excel report.

The cases live in docs/CUSTOMIZATION.md (section 4 tables, columns ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks);
this module parses them into catalog `TC` rows so the doc stays the single source.
"""
from __future__ import annotations

import json
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "docs" / "CUSTOMIZATION.md"
BUGS = Path(__file__).resolve().parent.parent / "test_data" / "bug_logs.json"

PRECOND = "Logged in as pms_tc11@gmail.com (Owner); Manik Pharma B-1 selected and verified in the sidebar"
PRIORITY = {"P1": "High", "P2": "Medium", "P3": "Low"}
DATA = "Records named 'QA CZ <list> <run tag>'; no shared (tenant-global) record is edited or deleted"

FEATURES = {
    "TC-CZ-ALL": "All Customization lists",
    "TC-CZ-CO": "Company List",
    "TC-CZ-GN": "Generic List",
    "TC-CZ-PT": "Product Type List",
    "TC-CZ-PM": "Payment Method List",
    "TC-CZ-IC": "Income Category List",
    "TC-CZ-EC": "Expense Category List",
}


def _status(cell: str) -> str:
    c = cell.replace("*", "").strip().lower()
    for key, val in (("fail", "Fail"), ("pass", "Pass"), ("blocked", "Blocked")):
        if c.startswith(key):
            return val
    return "Not Run"


def _type(scn: str, steps: str, remarks: str) -> str:
    t = (scn + " " + steps + " " + remarks).lower()
    if "security" in t or "script" in t or "another pharmacy" in t:
        return "Security"
    if "boundar" in t or "length" in t or "255" in t:
        return "Boundary"
    if any(w in t for w in ("offered in", "follows", "moves the money", "in pos", "integration", "treasury", "report by")):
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
        if not line.startswith("| TC-CZ-"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        c += [""] * (9 - len(c))
        tid, scn, steps, exp, pri, st, actual, bug, remarks = c[:9]
        feature = FEATURES[tid.rsplit("-", 1)[0]]
        status = _status(st)
        out.append(TC(
            id=tid, module="Customization", feature=feature, sub=scn, scenario=scn, desc=scn + ".", steps=steps, expected=exp,
            ttype=_type(scn, steps, remarks), priority=PRIORITY.get(pri, "Medium"),
            severity=bug_sev.get(bug, PRIORITY.get(pri, "Medium")) if status == "Fail" else "", status=status, actual=actual,
            data=DATA, precond=PRECOND, evidence="", bug=bug, remarks=remarks,
        ))
    return out
