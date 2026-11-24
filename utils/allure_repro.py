"""Reproducing steps for the Allure report: the description of a test lists the steps, expected result and known actual result of the test case
(``TC-...`` in the story title, from the catalog built from docs/*.md) and of every bug (``allure.issue("BUG-...")``, from test_data/bug_logs.json).
"""
from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from pathlib import Path

BUGS = Path(__file__).resolve().parent.parent / "test_data" / "bug_logs.json"
TC_ID = re.compile(r"TC-[A-Z]+(?:-[A-Z0-9]+)+")
BUG_ID = re.compile(r"BUG-[A-Z]+-\d+")


@lru_cache(maxsize=1)
def _cases() -> dict:
    try:
        from tools import test_case_catalog as catalog
        return {row["Test Case ID"]: row for row in catalog.all_rows()}
    except Exception:                                   # the report must never break a test run
        return {}


@lru_cache(maxsize=1)
def _bugs() -> dict:
    try:
        return {b["Bug ID"]: b for b in json.loads(BUGS.read_text(encoding="utf-8"))}
    except Exception:
        return {}


def _text(value) -> str:
    """Steps as an ordered list when they are numbered ('1. ... 2. ...'), otherwise plain lines."""
    value = str(value or "").strip()
    if not value:
        return "<i>-</i>"
    parts = [p.strip() for p in re.split(r"(?:^|\s)\d+\.\s+", value) if p.strip()]
    if len(parts) > 1 and re.match(r"\s*1\.\s", value):
        return "<ol>" + "".join(f"<li>{html.escape(p)}</li>" for p in parts) + "</ol>"
    return html.escape(value).replace("\n", "<br>")


def _block(title: str, fields: list[tuple[str, str]]) -> str:
    rows = "".join(f"<div><b>{html.escape(label)}</b>: {_text(value)}</div>" if label in ("Steps",) else
                   f"<p><b>{html.escape(label)}</b>: {html.escape(str(value or '-'))}</p>" for label, value in fields)
    return f"<h4>{html.escape(title)}</h4>{rows}"


def description_for(story_titles: list[str], bug_ids: list[str]) -> str:
    """HTML for the test's description; '' when nothing is known."""
    out = []
    cases, bugs = _cases(), _bugs()
    for tc in dict.fromkeys(i for t in story_titles for i in TC_ID.findall(t)):
        row = cases.get(tc)
        if row:
            out.append(_block(f"Test case {tc}: {row.get('Test Scenario', '')}", [
                ("Preconditions", row.get("Preconditions")), ("Steps", row.get("Reproducing Steps")),
                ("Expected", row.get("Expected Result")), ("Status in the report", row.get("Status"))]))
    for bid in dict.fromkeys(bug_ids):
        bug = bugs.get(bid)
        if bug:
            out.append(_block(f"Bug {bid}: {bug.get('Title', '')}", [
                ("Severity / Priority", f"{bug.get('Severity', '-')} / {bug.get('Priority', '-')}"), ("Description", bug.get("Description")),
                ("Preconditions", bug.get("Preconditions")), ("Steps", bug.get("Steps to Reproduce")),
                ("Expected", bug.get("Expected Result")), ("Actual", bug.get("Actual Result")),
                ("Status", bug.get("Status")), ("Evidence", bug.get("Evidence")), ("Remarks", bug.get("Remarks"))]))
    return "".join(out)


def ids_from_item(item) -> tuple[list[str], list[str]]:
    """(story titles, bug ids) of a pytest item from its allure markers and name."""
    stories, bugs = [], []
    for mark in item.iter_markers():
        if mark.name == "allure_label" and mark.kwargs.get("label_type") == "story":
            stories += [str(a) for a in mark.args]
        elif mark.name == "allure_link" and mark.kwargs.get("link_type") == "issue":
            bugs += BUG_ID.findall(" ".join([str(mark.kwargs.get("name", ""))] + [str(a) for a in mark.args]))
    stories.append(item.name)
    stories += BUG_ID.findall(" ".join(stories))        # 'TC-.. / BUG-SALE-010' in a story title also names the bug
    bugs += [b for s in stories for b in BUG_ID.findall(s)]
    return stories, bugs
