"""The expectation model of the incremental role test: which permissions the role holds after each step and which menu / page belongs to a screen.

Data lives in ``test_data/``: ``permission_catalogue.json`` (the grid: key, label, section, grantable actions of the 46 screens, 122 steps) and
``sidebar_map.json`` (sidebar labels that differ from the grid labels, screens without a sidebar link). Nothing here touches the browser.
Permission keys are ``KEY:ACTION`` (``SALE_RECORD:VIEW``), as the roles API stores them.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from config.settings import settings

DATA = Path(__file__).resolve().parent.parent / "test_data"
ORDER = ("VIEW", "CREATE", "EDIT", "DELETE")
STATE = settings.reports_dir / "incremental_role_state.json"

CATALOGUE: list[dict] = json.loads((DATA / "permission_catalogue.json").read_text(encoding="utf-8"))
SCREENS: dict[str, dict] = {s["key"]: s for s in CATALOGUE}
_MAP = json.loads((DATA / "sidebar_map.json").read_text(encoding="utf-8"))
LINK_SCREEN: dict = _MAP["link_screen"]
EXTRA_ROUTE: dict = _MAP["extra_route"]
LABEL_KEY = {s["label"]: s["key"] for s in CATALOGUE}

PAIRS = [(s["key"], a) for s in CATALOGUE for a in ORDER if a in s["actions"]]
STEPS = [(i, key, action) for i, (key, action) in enumerate(PAIRS, start=1)]      # (step number, screen key, action)


def implied(key: str, action: str) -> set[str]:
    """What one tick adds: the key itself and, for Create / Edit / Delete, the View of the same screen when the screen has a View box."""
    out = {f"{key}:{action}"}
    if action != "VIEW" and "VIEW" in SCREENS[key]["actions"]:
        out.add(f"{key}:VIEW")
    return out


def after(n: int) -> set[str]:
    """The permissions the role holds after step ``n`` (0 = none)."""
    perms: set[str] = set()
    for _, key, action in STEPS[:n]:
        perms |= implied(key, action)
    return perms


def extras_allowed() -> set[str]:
    """Stored View keys of screens that have no View box (SALE:VIEW-type): the app may keep them without a box."""
    return {f"{k}:VIEW" for k, s in SCREENS.items() if "VIEW" not in s["actions"]}


def granted_keys(perms: set[str]) -> set[str]:
    return {p.split(":")[0] for p in perms}


def screen_of(link_label: str) -> str | None:
    """The grid screen a sidebar label belongs to (None: no grid screen)."""
    return LINK_SCREEN[link_label] if link_label in LINK_SCREEN else LABEL_KEY.get(link_label)


def expected_links(owner_links: dict, perms: set[str]) -> set[str]:
    """Sidebar labels the role should show: the Owner's links whose screen holds at least one permission."""
    allowed = granted_keys(perms)
    return {label for label in owner_links if screen_of(label) in allowed}


def route_of(key: str, owner_links: dict) -> str | None:
    """The page of a screen: its first sidebar link, or the known extra route."""
    return next((href for label, href in owner_links.items() if screen_of(label) == key), None) or EXTRA_ROUTE.get(key)


def other_routes(owner_links: dict, perms: set[str]) -> dict[str, str]:
    """{route: label} of every page the role does NOT hold (the Dashboard is always open)."""
    allowed = granted_keys(perms)
    routes = {href: label for label, href in owner_links.items()}
    routes.update({route: key for key, route in EXTRA_ROUTE.items()})
    return {r: lab for r, lab in routes.items() if screen_of(lab) not in allowed and lab not in allowed and not r.rstrip("/").endswith("dashboard")}


# ---------------------------------------------------------------- recorded results (resume between runs)
def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_step(n: int, status: str, profile: list[str], gained: list[str], notes: list[str]) -> None:
    state = load_state()
    state[str(n)] = {"status": status, "profile": sorted(profile), "gained": gained, "notes": notes}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def run_range() -> tuple[int, int]:
    """(first, last) step of this run: ``INCR_FROM`` / ``INCR_TO``, else the first step not yet recorded and ``INCR_COUNT`` (default 8) steps."""
    done = [int(k) for k, v in load_state().items() if v.get("status") in ("pass", "fail")]
    lo = int(os.getenv("INCR_FROM") or (max(done) + 1 if done else 1))
    hi = int(os.getenv("INCR_TO") or lo + int(os.getenv("INCR_COUNT", "8")) - 1)
    return lo, hi
