"""Fixtures for the permission tests: a signed-in staff user next to the Owner's session.

The staff accounts are created by the product owner in User List and listed in ``test_data/staff_users.json`` (git-ignored; format in
``test_data/staff_users.example.json``, loader in ``utils/staff_users.py``). The session of the selected user (``QA_STAFF_LABEL``, default the
first) is reused from ``playwright/.auth/staff_<label>_state.json``; when it is missing or has expired the fixture signs the user in again
through ``LoginPage.login`` (the project's one login routine) and saves the new session, so a run longer than the token lifetime keeps going.
A session captured by hand (``tools/capture_login_state.py``) and named in ``AUTH_STATE_STAFF`` works without the JSON file. Without either the
tests skip. The automation never creates an account.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from config.settings import settings
from pages.user_management.staff_session import StaffSession
from pages.user_management.user_list_page import UserListPage
from tests.user_management.conftest import (  # noqa: F401
    context, page, pharmacy, roles, run_tag, users)
from utils.staff_users import StaffUser, selected_staff_user

# B-1 (602) has no 'QA Limited Staff' role: its staff user John Doe is a Pharmacist (User List, 2026-12-01)
STAFF_ROLE = os.getenv("QA_STAFF_ROLE", "Pharmacist" if os.getenv("QA_STAFF_LABEL") == "b1" else "QA Limited Staff")      # the role the staff user normally holds; tests put it back


@pytest.fixture(scope="session")
def staff_user() -> StaffUser | None:
    return selected_staff_user()


@pytest.fixture(scope="session")
def staff_name(staff_user) -> str:
    """The staff user's display name as User List shows it."""
    return os.getenv("QA_STAFF_NAME") or (staff_user.display_name if staff_user else "User manik")


@pytest.fixture(scope="session")
def staff_user_type(staff_user) -> str:
    """The staff user's User Type as the profile API reports it (PHARMACIST or DOCTOR)."""
    return os.getenv("QA_STAFF_TYPE", "").upper() or (staff_user.api_user_type if staff_user else "PHARMACIST")


@pytest.fixture(scope="session")
def staff_context(browser, staff_user):
    state = staff_user.state_path if staff_user else None
    override = os.getenv("AUTH_STATE_STAFF")
    state = state or (Path(override) if override else None)
    if state is not None and state.exists() and state.stat().st_size:
        ctx = browser.new_context(base_url=settings.base_url, storage_state=str(state), viewport={"width": 1500, "height": 900})
    elif staff_user is not None:
        ctx = browser.new_context(base_url=settings.base_url, viewport={"width": 1500, "height": 900})   # signed in by the fixture below
    else:
        pytest.skip("no staff user: add test_data/staff_users.json (see staff_users.example.json) or save a session with tools/capture_login_state.py")
    ctx.set_default_timeout(settings.default_timeout)
    yield ctx
    ctx.close()


@pytest.fixture(scope="session")
def staff_session(staff_context) -> StaffSession:
    return StaffSession(staff_context)


@pytest.fixture()
def staff(staff_session, staff_user) -> StaffSession:
    """The staff user's page on the dashboard, signed in again from the JSON file when the session is missing or expired."""
    try:
        staff_session.open("dashboard", wait_ms=6_000)
    except Exception:
        staff_session.profile = {}
    if staff_session.session_is_dead():
        if staff_user is None:
            pytest.skip("the saved staff session has expired and there is no test_data/staff_users.json to sign in again")
        staff_session.sign_in(staff_user, staff_user.state_path)
        staff_session.open("dashboard", wait_ms=6_000)
    if staff_session.session_is_dead():
        pytest.skip("the staff user could not be signed in")
    return staff_session


@pytest.fixture()
def assign(page, roles, users, qa_name, staff_name):
    """Factory: create a role with the given permissions, assign it to the staff user, return the role name. Always restores the staff role."""
    created: list[str] = []

    def _assign(perms: dict, label: str) -> str:
        name = qa_name(label)
        status, _, text = roles.create(name, perms)
        assert status == 201, f"the role was not created: {status} {text[:150]}"
        created.append(name)
        users.open()
        status, text = users.assign_role(staff_name, name)
        assert status == 200, f"the role was not assigned: {status} {text}"
        return name

    yield _assign
    try:                                                   # restore the staff user first: a role with a user cannot be deleted
        owner_users = UserListPage(page).open()
        if STAFF_ROLE not in owner_users.row_text(staff_name):
            owner_users.assign_role(staff_name, STAFF_ROLE)
    except Exception as e:
        import warnings
        warnings.warn(f"STAFF ROLE NOT RESTORED: {staff_name} should be {STAFF_ROLE!r}: {str(e)[:200]}")
