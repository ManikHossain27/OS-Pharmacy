"""Fixtures for the User Management suites (Roles & Permissions, User List).

Runs in Manik Pharma on the Inventory suites' shared browser session (one login, one pharmacy selection). Roles created by a test are
named ``QA Role <run_tag> ...`` and are deleted again by the ``roles`` fixture, whatever the test did. No test creates a user account or
types a password: the staff accounts of the pharmacy are left untouched.
"""
from __future__ import annotations

import pytest

from pages.user_management.roles_page import RolesPage
from pages.user_management.user_list_page import UserListPage
from tests.inventory.default_mode.conftest import (  # noqa: F401
    context, page, pharmacy, run_tag)

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"


@pytest.fixture()
def roles(page, pharmacy, run_tag, storage_state_path) -> RolesPage:
    """The Roles page (opened). Every ``QA Role`` role is removed through the API after the test.
    When the Owner's session has expired (the page lands on /login), the Owner is signed in again from .env (``ensure_pharmacy``) and the page
    is opened once more, so a long unattended run keeps going."""
    from conftest import ensure_pharmacy
    try:
        rp = RolesPage(page).open()
    except Exception:
        ensure_pharmacy(page, storage_state_path)
        rp = RolesPage(page).open()
    yield rp
    try:
        rp.delete_quietly("QA Role")
    except Exception:
        pass


@pytest.fixture()
def users(page, pharmacy) -> UserListPage:
    return UserListPage(page)


@pytest.fixture()
def qa_name(run_tag):
    """A unique role name for this test run (2-60 characters)."""
    import time
    counter = {"n": 0}
    stamp = f"{run_tag}{int(time.time() * 1000) % 10000:04d}"          # unique even when a test is run twice in one minute

    def make(suffix: str = "") -> str:
        counter["n"] += 1
        return f"QA Role {stamp}-{counter['n']}{(' ' + suffix) if suffix else ''}"[:60]

    return make
