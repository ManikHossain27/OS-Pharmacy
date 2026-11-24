"""One role, one pharmacy user: the role gains exactly ONE permission per step (Edit Role UI) until every grantable permission is granted.

Hybrid framework, in layers:
  data      ``test_data/permission_catalogue.json`` (the 122 steps), ``sidebar_map.json`` (menu labels), ``incremental_role_flow.json`` (keyword flow)
  model     ``utils/role_model.py``: the permissions the role holds after step n, the menus and pages that belong to them
  keywords  ``utils/keywords/role_keywords.py`` run in the order of the flow file by ``utils/keywords/runner.py``
  pages     ``RolesPage``, ``UserListPage``, ``StaffSession``, ``page_controls`` (Page Object Model)
  test      this file: one parametrised test per step; it only builds the context and runs the flow

After every step the staff user signs in again in a FRESH browser context and:
  1. saved role (API)         == previous permissions + the ticked key (+ the View the app adds for a Create / Edit / Delete)
  2. session permissions      : nothing is lost; the codes the new permission adds are recorded
  3. sidebar                  == the menus allowed so far
  4. a newly granted VIEW opens its page; no create / edit / delete control without its permission
  5. a newly granted CREATE / EDIT / DELETE shows its control (row icons need rows: otherwise noted)
  6. step 1: every other page is blocked by direct URL

No manual login. The Owner signs in from ``.env`` (LOGIN_PHONE / LOGIN_PASSWORD) and again whenever the session expires; the staff user from
``test_data/staff_users.json`` (see staff_users.example.json). Do not set ``AUTH_STATE`` or an empty ``LOGIN_PASSWORD`` for this run. Run::

    pytest tests/user_management/permissions/test_incremental_role.py -k step --headed-run                 # the next 8 steps (resumes)
    INCR_COUNT=122 pytest tests/user_management/permissions/test_incremental_role.py -k step --headed-run # all 122 steps (several hours)
    INCR_FROM=10 INCR_TO=20 pytest ... -k step                                                              # an explicit range (1-based)
    INCR_CLEANUP=1 pytest ... -k cleanup                    # staff user back on QA Limited Staff, role and recorded results removed

Results are kept in ``reports/incremental_role_state.json`` so a run resumes where the last stopped. The staff user stays on ``QA Incremental Role``
between runs: run the clean-up before other permission tests. The control checks (4, 5) are a heuristic (``page_controls.py``).
Tests assert the CORRECT behaviour; ``allure.issue`` names a bug if one is found.
"""
from __future__ import annotations

import json
import os

import allure
import pytest

from utils import role_model as model
from utils.keywords import role_keywords
from utils.keywords.runner import run_flow

pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security, pytest.mark.slow]

FLOW = json.loads((model.DATA / "incremental_role_flow.json").read_text(encoding="utf-8"))
ROLE = FLOW["role"]
LO, HI = model.run_range()


def _context(page, browser, storage_state_path, staff_user, staff_name, n=0, key="", action=""):
    if staff_user is None:
        pytest.skip("no test_data/staff_users.json: the staff user cannot be signed in (see test_data/staff_users.example.json)")
    return role_keywords.StepContext(n=n, key=key, action=action, page=page, state_path=storage_state_path, browser=browser,
                                     staff_user=staff_user, staff_name=staff_name, role_name=ROLE)


@allure.epic("User Management")
@allure.feature("Incremental role permissions")
class TestIncrementalRole:

    @allure.story("TC-ROLE-70: the permission grid equals the snapshot the 122 steps are built from")
    def test_catalogue_matches_the_snapshot(self, page, pharmacy):
        from pages.user_management.roles_page import RolesPage
        roles = RolesPage(page).open()
        live = roles.api_get(f"roles/pharmacy/screens/{roles.pharmacy_id}")
        got = {s["key"]: [a["action"] for a in s["actions"] if a["grantable"]] for s in live}
        want = {k: v["actions"] for k, v in model.SCREENS.items()}
        assert got == want, (f"the grid changed: new {sorted(set(got) - set(want))}, gone {sorted(set(want) - set(got))}, "
                             f"changed {sorted(k for k in got if k in want and got[k] != want[k])}: refresh test_data/permission_catalogue.json")
        assert len(model.STEPS) == sum(len(v) for v in want.values()) == 122

    @allure.story("TC-ROLE-71: one more permission per step (Edit Role): saved role, session, sidebar, page and controls follow")
    @pytest.mark.parametrize("n, key, action", [
        pytest.param(n, k, a, id=f"step{n:03d}-{k}-{a}",
                     marks=pytest.mark.skipif(not LO <= n <= HI, reason=f"outside this run's range {LO}..{HI} (INCR_FROM / INCR_TO / INCR_COUNT)"))
        for n, k, a in model.STEPS])
    def test_step(self, n, key, action, page, pharmacy, browser, storage_state_path, staff_user, staff_name):
        ctx = _context(page, browser, storage_state_path, staff_user, staff_name, n, key, action)
        run_flow(FLOW["flow"], ctx)
        assert not ctx.problems, f"step {n} ({key}:{action}): " + " | ".join(ctx.problems)

    @allure.story("TC-ROLE-72: clean-up: the staff user is back on QA Limited Staff and the incremental role is deleted")
    def test_cleanup(self, page, pharmacy, browser, storage_state_path, staff_user, staff_name):
        if os.getenv("INCR_CLEANUP") != "1":
            pytest.skip("set INCR_CLEANUP=1 to restore the staff role and remove the incremental role and its recorded results")
        run_flow(FLOW["cleanup_flow"], _context(page, browser, storage_state_path, staff_user, staff_name))
