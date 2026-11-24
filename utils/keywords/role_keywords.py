"""Keywords of the incremental role test (see ``test_data/incremental_role_flow.json`` for the order they run in).

Each keyword is ``fn(ctx)`` on a ``StepContext`` and uses page objects only (``RolesPage``, ``UserListPage``, ``StaffSession``,
``page_controls``); the expected values come from ``utils/role_model.py`` and the ``test_data`` files. A keyword that finds a wrong result adds a line
to ``ctx.problems`` (the step goes on, so one run shows every wrong thing); a keyword that cannot continue raises.

Sign-in: nothing here types a credential. The Owner is signed in by ``conftest.ensure_pharmacy`` (login from .env when the session expired) and the staff
user by ``StaffSession.sign_in`` (login from test_data/staff_users.json); both go through ``LoginPage.login``, the project's one login routine.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import allure

from config.settings import settings
from pages.user_management.page_controls import signature
from pages.user_management.roles_page import RolesPage
from pages.user_management.staff_session import StaffSession
from pages.user_management.user_list_page import UserListPage
from utils import role_model as model
from utils.keywords.runner import keyword

_OWNER_LINKS: dict = {}                                  # the Owner's sidebar {label: href}, read once per run


@dataclass
class StepContext:
    n: int
    key: str
    action: str
    page: object                                         # the Owner's page
    state_path: Path
    browser: object
    staff_user: object
    staff_name: str
    role_name: str
    roles: RolesPage | None = None
    users: UserListPage | None = None
    role_id: int | None = None
    saved: set = field(default_factory=set)
    staff_ctx: object = None
    staff: StaffSession | None = None
    profile: set = field(default_factory=set)
    gained: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    checked: bool = False                                # the staff user was signed in: the step has a result to record

    @property
    def screen(self) -> dict:
        return model.SCREENS[self.key]

    @property
    def previous(self) -> set:
        return model.after(self.n - 1)

    @property
    def wanted(self) -> set:
        return model.after(self.n)


# ------------------------------------------------------------------------------------------------ Owner side
@keyword("owner_ready")
def owner_ready(ctx: StepContext) -> None:
    try:                                                  # fast path: the Owner is still inside Manik Pharma, no dashboard / picker round trip
        ctx.roles = RolesPage(ctx.page).open()
    except Exception:
        from conftest import ensure_pharmacy              # lazy: the root conftest imports the fixtures that import this package
        ensure_pharmacy(ctx.page, ctx.state_path)         # signs in again from .env when the session expired, selects Manik Pharma
        ctx.roles = RolesPage(ctx.page).open()
    ctx.users = UserListPage(ctx.page)
    if not _OWNER_LINKS:
        links = ctx.roles.sidebar_links()
        assert links, "the Owner's sidebar has no links"
        _OWNER_LINKS.update(links)


@keyword("prepare_role")
def prepare_role(ctx: StepContext) -> None:
    """The role exists with exactly the previous permissions and is the staff user's role (set-up by API; the step itself is done in the UI)."""
    roles, users, name = ctx.roles, ctx.users, ctx.role_name
    pid = roles.pharmacy_id
    ctx.role_id = next((r["id"] for r in roles.api_roles() if r["alias"] == name), None)
    if ctx.role_id is None:
        status = roles.api_create(name, screens=sorted(ctx.previous))
        assert status == 201, f"set-up: the role was not created ({status})"
        ctx.role_id = next(r["id"] for r in roles.api_roles() if r["alias"] == name)
    else:
        stored = set(roles.api_role(ctx.role_id)["screens"])
        if stored - model.extras_allowed() != ctx.previous:
            status, text = roles.api_call("PUT", f"roles/pharmacy/{ctx.role_id}/{pid}",
                                          body={"alias": name, "active": True, "screens": sorted(ctx.previous)})
            assert status == 200, f"set-up: the role was not reset ({status} {text[:120]})"
    users.open()
    if name not in users.row_text(ctx.staff_name):
        status, text = users.assign_role(ctx.staff_name, name)
        assert status == 200, f"set-up: the role was not assigned ({status} {text})"


@keyword("edit_role_add_permission")
def edit_role_add_permission(ctx: StepContext) -> None:
    roles = ctx.roles
    roles.open()
    roles.open_edit(ctx.role_name)
    roles.toggle_perm(ctx.screen["label"], ctx.action)
    status, _, text = roles.submit("Confirm Edit Role")
    assert status == 200, f"step {ctx.n}: editing the role answered {status} {text[:150]}"


@keyword("verify_saved_role")
def verify_saved_role(ctx: StepContext) -> None:
    ctx.saved = set(ctx.roles.api_role(ctx.role_id)["screens"])
    core, stray = ctx.saved - model.extras_allowed(), ctx.saved & model.extras_allowed()
    if core != ctx.wanted:
        ctx.problems.append(f"1 saved role: missing {sorted(ctx.wanted - core)}, extra {sorted(core - ctx.wanted)}")
    if stray - ctx.wanted:
        ctx.notes.append(f"the app also stored {sorted(stray - ctx.wanted)} (View of a screen without a View box)")


# ------------------------------------------------------------------------------------------------ staff side
@keyword("staff_signs_in_fresh")
def staff_signs_in_fresh(ctx: StepContext) -> None:
    """A new browser context signed in as the staff user: the session saved before a role change does not survive it."""
    ctx.staff_ctx = ctx.browser.new_context(base_url=settings.base_url, viewport={"width": 1500, "height": 900})
    ctx.staff_ctx.set_default_timeout(settings.default_timeout)
    ctx.staff = StaffSession(ctx.staff_ctx)
    ctx.staff.sign_in(ctx.staff_user, None)
    ctx.staff.open("dashboard", wait_ms=4_000)
    assert not ctx.staff.session_is_dead(), "the staff user could not be signed in after the role change"
    ctx.profile = set(ctx.staff.permissions())
    ctx.checked = True


@keyword("verify_session_permissions")
def verify_session_permissions(ctx: StepContext) -> None:
    """The app lists API codes (READ_USER...), not the role's keys: the check is by change. Nothing is lost; the codes the new permission adds
    are recorded in the state file, which builds up the map from permission to code."""
    previous = model.load_state().get(str(ctx.n - 1), {}).get("profile")
    if previous is None:
        ctx.notes.append("2 no recorded session of the previous step: the change cannot be checked (run the steps in order)")
        return
    ctx.gained = sorted(ctx.profile - set(previous))
    if set(previous) - ctx.profile:
        ctx.problems.append(f"2 session lost permission codes: {sorted(set(previous) - ctx.profile)}")
    ctx.notes.append(f"2 {ctx.key}:{ctx.action} added session codes {ctx.gained}" if ctx.gained
                     else f"2 the session gained no permission code for {ctx.key}:{ctx.action}")


@keyword("verify_sidebar")
def verify_sidebar(ctx: StepContext) -> None:
    shown = set(ctx.staff.links())
    expected = model.expected_links(_OWNER_LINKS, ctx.wanted)
    if shown != expected:
        ctx.problems.append(f"3 sidebar: missing {sorted(expected - shown)}, extra {sorted(shown - expected)}")


@keyword("verify_page_and_controls")
def verify_page_and_controls(ctx: StepContext) -> None:
    """4: the page of the screen opens and shows no create / edit / delete control without its permission. 5: a newly granted Create shows its
    control; Edit / Delete need table rows and their icons carry no label, so they are reported as notes."""
    label, key, action, screen = ctx.screen["label"], ctx.key, ctx.action, ctx.screen
    route = model.route_of(key, _OWNER_LINKS)
    if route is None:
        ctx.notes.append(f"{label} has no sidebar link or known route: page and controls not checked")
        return
    have = {a for a in model.ORDER if f"{key}:{a}" in ctx.wanted}
    ctx.staff.open(route.lstrip("/"), wait_ms=5_000)
    if ctx.staff.is_denied() or "/login" in ctx.staff.page.url:
        ctx.problems.append(f"4 /{route.lstrip('/')} is refused although {key}:{action} is granted")
        return
    sig = signature(ctx.staff.page)
    ctx.notes.append(f"{label} controls {sig}")
    for act, count in (("CREATE", sig["create"]), ("EDIT", sig["edit"]), ("DELETE", sig["delete"])):
        if act not in have and count:
            ctx.problems.append(f"4 {label}: a {act.lower()} control shows without {key}:{act} ({count})")
    if action == "CREATE" and "VIEW" in screen["actions"] and not sig["create"]:
        ctx.problems.append(f"5 {label}: no create control although {key}:CREATE is granted")
    if action in ("EDIT", "DELETE"):
        ctx.notes.append(f"5 {label}: no table rows, the {action} control cannot be checked" if not sig["rows"] else
                         f"5 {label}: {sig['row_icons']} icon(s) in the row action cell with {sorted(have)} granted "
                         f"(View, Edit and Delete are plain icons: check by hand)")


@keyword("verify_other_pages_blocked")
def verify_other_pages_blocked(ctx: StepContext) -> None:
    opened = []
    for route, label in model.other_routes(_OWNER_LINKS, ctx.wanted).items():
        ctx.staff.open(route.lstrip("/"), wait_ms=4_000)
        if not ctx.staff.is_denied() and "/login" not in ctx.staff.page.url:
            opened.append(f"{route}: {ctx.staff.main_text()[:50]!r}")
    if opened:
        ctx.problems.append(f"6 pages that open with only {ctx.key}:{ctx.action}: {opened}")


@keyword("close_staff")
def close_staff(ctx: StepContext) -> None:
    if ctx.staff_ctx is not None:
        ctx.staff_ctx.close()


@keyword("record_step")
def record_step(ctx: StepContext) -> None:
    allure.attach("\n".join(ctx.notes) or "-", name=f"step {ctx.n} notes", attachment_type=allure.attachment_type.TEXT)
    if ctx.checked:                                       # a step that stopped before the staff sign-in has no result: it is run again
        model.save_step(ctx.n, "fail" if ctx.problems else "pass", sorted(ctx.profile), ctx.gained, ctx.notes)


# ------------------------------------------------------------------------------------------------ clean-up
@keyword("cleanup_incremental_role")
def cleanup_incremental_role(ctx: StepContext) -> None:
    """The staff user goes back to its normal role, the incremental role is deleted and the recorded results are removed."""
    from tests.user_management.permissions.conftest import STAFF_ROLE
    users, roles = ctx.users, ctx.roles
    users.open()
    if STAFF_ROLE not in users.row_text(ctx.staff_name):
        status, text = users.assign_role(ctx.staff_name, STAFF_ROLE)
        assert status == 200, f"the staff role was not restored ({status} {text})"
    role_id = next((r["id"] for r in roles.api_roles() if r["alias"] == ctx.role_name), None)
    if role_id is not None:
        status, _ = roles.api_call("DELETE", f"roles/pharmacy/{role_id}/{roles.pharmacy_id}")
        assert status in (200, 204), f"the incremental role was not deleted ({status})"
    model.STATE.unlink(missing_ok=True)
