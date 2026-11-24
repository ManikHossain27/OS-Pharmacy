"""End-to-end permission check: a role with SPECIFIC permissions is created, assigned to a user, and the user's own login gets only that access.

For every scenario the test
  1. creates a role (``QA Role <tag> <scenario>``) in Roles & Permissions with exactly the listed permissions;
  2. assigns it to the staff user through User List > Edit User (the edit form has no password box);
  3. reloads the staff user's saved session (see conftest.py) and checks, from that user's side, the profile role, the sidebar links, every
     page behind a granted link (opens) and a sample of the other links (403 page) and the API (granted read 200, others 403);
  4. puts the staff user back on ``QA Limited Staff`` and deletes the temporary role, whatever the checks found.
The staff account is created by the product owner and signed in by a person: the automation never creates an account or types a password.
Tests assert the CORRECT behaviour; ``allure.issue`` names the bug that makes one fail today (docs/USER_ROLE_MANAGEMENT.md).
"""
from __future__ import annotations

import allure
import pytest

from config import settings


pytestmark = [pytest.mark.user_management, pytest.mark.regression, pytest.mark.security]


# scenario id -> (permissions to tick {grid row: [actions]}, API probes [(path, grid row that grants it)])
SCENARIOS = {
    "dashboard-only": ({"Dashboard": ["VIEW"]}, [(f"customers/{settings.pharmacy_id}?page=0&size=1", "Customer List"),
                                                   (f"pharmacy-products/{settings.pharmacy_id}?page=0&size=1&searchKey=", "My Products List")]),
    "customers-only": ({"Customer List": ["VIEW"], "Customer Payment": ["VIEW"]}, [(f"customers/{settings.pharmacy_id}?page=0&size=1", "Customer List"),
                                                                                   (f"pharmacy-products/{settings.pharmacy_id}?page=0&size=1&searchKey=", "My Products List")]),
    "products-only": ({"My Products List": ["VIEW"], "Product Catalog": ["VIEW"]}, [(f"customers/{settings.pharmacy_id}?page=0&size=1", "Customer List"),
                                                                                    (f"pharmacy-products/{settings.pharmacy_id}?page=0&size=1&searchKey=", "My Products List")]),
    "accounting-read": ({"Cash Closer": ["VIEW"], "Expenses": ["VIEW"], "Income": ["VIEW"]}, [(f"customers/{settings.pharmacy_id}?page=0&size=1", "Customer List"),
                                                                                              (f"pharmacy-products/{settings.pharmacy_id}?page=0&size=1&searchKey=", "My Products List")]),
}


@allure.epic("User Management")
@allure.feature("Role assignment end to end")
class TestAssignedRoleGivesOnlyItsPermissions:

    @allure.story("TC-ROLE-68: a user whose role grants only some screens sees, opens and calls only those")
    @pytest.mark.parametrize("scenario", list(SCENARIOS), ids=list(SCENARIOS))
    def test_only_the_assigned_permissions(self, scenario, assign, roles, users, staff, staff_name):
        perms, probes = SCENARIOS[scenario]
        granted = set(perms)                                              # grid rows with at least one permission ticked
        owner_links = roles.sidebar_links()                                # label -> href as the Owner sees them
        role_name = assign(perms, scenario)

        # the Owner's list shows the new assignment
        users.open()
        assert role_name in users.row_text(staff_name), f"User List shows {users.row_text(staff_name)!r}"

        # the staff user's own session
        staff.open("dashboard")
        assert staff.role_alias() == role_name, f"the profile says {staff.role_alias()!r}"
        seen = staff.links()
        expected = {label for label in owner_links if label in granted}
        extra = sorted(set(seen) - expected)
        missing = sorted(expected - set(seen))
        assert not extra and not missing, f"{scenario}: sidebar links not granted but shown {extra}; granted but missing {missing}; shown {sorted(seen)}"

        problems = []
        for label in sorted(expected):                                    # every granted page opens
            staff.open(owner_links[label].lstrip("/"), wait_ms=5_000)
            if staff.is_denied() or "/login" in staff.page.url:
                problems.append(f"granted {label} ({owner_links[label]}) is refused")
        forbidden = [lab for lab in owner_links if lab not in granted and not owner_links[lab].rstrip("/").endswith("dashboard")][:5]
        for label in forbidden:                                           # a sample of the others shows the 403 page
            staff.open(owner_links[label].lstrip("/"), wait_ms=5_000)
            if not staff.is_denied():
                problems.append(f"not granted {label} ({owner_links[label]}) opens: {staff.main_text()[:50]!r}")
        for path, row in probes:                                          # the API follows the same rule
            staff.open("dashboard", wait_ms=2_000)
            status, _ = staff.api("GET", path)
            want = 200 if row in granted else 403
            if status != want:
                problems.append(f"GET {path}: status {status}, expected {want}")
        assert not problems, "; ".join(problems)
