"""User Management test cases (User List, Roles & Permissions) for the Excel report.

The cases live in docs/USER_ROLE_MANAGEMENT.md (section 4 tables, columns ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug |
Remarks); this module parses them into catalog `TC` rows so the doc stays the single source.
"""
from __future__ import annotations

import json
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "docs" / "USER_ROLE_MANAGEMENT.md"
BUGS = Path(__file__).resolve().parent.parent / "test_data" / "bug_logs.json"

PRECOND = "Logged in as pms_tc11@gmail.com (Owner); Manik Pharma selected and verified in the sidebar"
PRIORITY = {"P1": "High", "P2": "Medium", "P3": "Low"}
DATA = "Roles named 'QA Role <run tag>' are created and deleted by the tests; no user account is created and no password is typed"

SECTIONS = {
    "TC-USER": ("User Management", "User List"),
    "TC-ROLE": ("User Management", "Roles & Permissions"),
}


def _status(cell: str) -> str:
    c = cell.replace("*", "").strip().lower()
    for key, val in (("fail", "Fail"), ("pass", "Pass"), ("blocked", "Blocked")):
        if c.startswith(key):
            return val
    return "Not Run"


def _type(scn: str, steps: str) -> str:
    t = (scn + " " + steps).lower()
    if "boundar" in t or "2 to 60" in t or "between 0 and 100" in t:
        return "Boundary"
    if any(w in t for w in ("invalid", "refus", "reject", "block", "denied", "login", "required", "duplicate", "cannot", "not offered", "without")):
        return "Negative"
    return "Positive"


def load(TC) -> list:
    out = []
    if not DOC.exists():
        return out
    bug_sev = {b["Bug ID"]: b["Severity"] for b in json.loads(BUGS.read_text(encoding="utf-8"))} if BUGS.exists() else {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not (line.startswith("| TC-USER-") or line.startswith("| TC-ROLE-")):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        c += [""] * (9 - len(c))
        tid, scn, steps, exp, pri, st, actual, bug, remarks = c[:9]
        module, feature = SECTIONS[tid[:7]]
        status = _status(st)
        if status == "Blocked":
            remarks = (remarks + " Needs a staff account, a second login or a product-owner answer.").strip()
        out.append(TC(
            id=tid, module=module, feature=feature, sub=scn, scenario=scn, desc=scn + ".", steps=steps, expected=exp,
            ttype=_type(scn, steps), priority=PRIORITY.get(pri, "Medium"),
            severity=bug_sev.get(bug, PRIORITY.get(pri, "Medium")) if status == "Fail" else "", status=status, actual=actual,
            data=DATA, precond=PRECOND, evidence="", bug=bug, remarks=remarks,
        ))
    return out
