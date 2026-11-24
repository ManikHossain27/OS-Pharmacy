"""Root pytest configuration: fixtures for browser / context / auth / pharmacy,
plus failure-evidence capture into Allure.

Auth strategy
-------------
Login happens ONCE per session against a throw-away context; the resulting
``storage_state`` is saved and reused by every test context, so individual tests
start already authenticated but still get a fresh, isolated context/page.
"""
from __future__ import annotations

import importlib.metadata
import json
import os
import platform
from pathlib import Path
from typing import Iterator

import allure
import pytest
from playwright.sync_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    sync_playwright,
)

from config import settings
from pages.common.pharmacy_selection_page import PharmacySelectionPage
from utils import auth
from utils.allure_repro import description_for, ids_from_item
from utils.helpers import attach_page_context, read_json, screenshot
from utils.logger import get_logger

log = get_logger("conftest")


# --------------------------------------------------------------------------- CLI
def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--env", action="store", default=None,
                     help="Override TEST_ENV (local|staging|prod)")
    parser.addoption("--headed-run", action="store_true", default=False,
                     help="Force headed browser regardless of .env")


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--env"):
        os.environ["TEST_ENV"] = config.getoption("--env")
    settings.ensure_dirs()
    # Allure environment.properties
    props = {
        "TEST_ENV": settings.env.name,
        "BASE_URL": settings.base_url,
        "BROWSER": settings.browser,
        "HEADLESS": str(settings.headless),
        "PHARMACY": settings.pharmacy_name,
        "DESTRUCTIVE_TESTS": str(settings.destructive_allowed),
        "TRACE": os.getenv("TRACE", "failed"),
        "PYTHON": platform.python_version(),
        "OS": platform.platform(),
        "PLAYWRIGHT": importlib.metadata.version("playwright"),
        "PYTEST": pytest.__version__,
    }
    out = settings.reports_dir / "allure-results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "environment.properties").write_text(
        "\n".join(f"{k}={v}" for k, v in props.items()), encoding="utf-8"
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip destructive tests unless explicitly enabled (and never on prod)."""
    if settings.destructive_allowed:
        return
    skip = pytest.mark.skip(reason="destructive tests disabled (RUN_DESTRUCTIVE_TESTS/prod guard)")
    for item in items:
        if "destructive" in item.keywords:
            item.add_marker(skip)


# ---------------------------------------------------------------- playwright core
@pytest.fixture(scope="session")
def playwright_instance() -> Iterator[Playwright]:
    with sync_playwright() as pw:
        yield pw


@pytest.fixture(scope="session")
def browser(playwright_instance: Playwright, pytestconfig: pytest.Config) -> Iterator[Browser]:
    headless = settings.headless and not pytestconfig.getoption("--headed-run")
    browser_type = getattr(playwright_instance, settings.browser)
    b = browser_type.launch(headless=headless, slow_mo=settings.slow_mo)
    log.info("Launched %s (headless=%s) against %s", settings.browser, headless, settings.base_url)
    yield b
    b.close()


# ------------------------------------------------------------------ auth session
@pytest.fixture(scope="session")
def storage_state_path(browser: Browser) -> Path:
    """Log in once, persist storage_state, return its path."""
    return auth.ensure_state(browser, settings.auth_state_path)


# Playwright trace of the main (Owner) context: TRACE=failed (default) keeps and attaches a trace.zip to Allure only for tests that fail or
# error, TRACE=all keeps every test's, TRACE=off disables it. Open one with: python -m playwright show-trace reports/traces/<file>.zip
# Not applied to the login tests (``unauth_page``) or the staff sign-in contexts: a trace records the values typed into fields.
TRACE_MODE = os.getenv("TRACE", "failed").strip().lower()


def _finish_trace(ctx: BrowserContext, node: pytest.Item) -> None:
    """Stop the trace; keep it (and attach it to Allure) for a failed test, or for every test with TRACE=all. Never breaks the teardown."""
    try:
        failed = any(getattr(getattr(node, f"rep_{when}", None), "failed", False) for when in ("setup", "call"))
        if failed or TRACE_MODE == "all":
            folder = settings.reports_dir / "traces"
            folder.mkdir(parents=True, exist_ok=True)
            name = "".join(c if c.isalnum() or c in "._-" else "_" for c in node.nodeid)[-150:]
            path = folder / f"{name}.zip"
            ctx.tracing.stop(path=str(path))
            allure.attach.file(str(path), name="trace (python -m playwright show-trace <file>)", extension="zip")
        else:
            ctx.tracing.stop()
    except Exception as exc:  # pragma: no cover - evidence is best effort
        log.warning("trace capture failed: %s", exc)


@pytest.fixture()
def context(browser: Browser, storage_state_path: Path, request: pytest.FixtureRequest) -> Iterator[BrowserContext]:
    ctx = browser.new_context(
        base_url=settings.base_url,
        storage_state=str(storage_state_path),
        viewport={"width": 1920, "height": 1000},
        record_video_dir=str(settings.reports_dir / "videos") if not settings.headless else None,
    )
    ctx.set_default_timeout(settings.default_timeout)
    tracing = TRACE_MODE in ("failed", "all")
    if tracing:
        try:
            ctx.tracing.start(screenshots=True, snapshots=True, sources=False)
        except Exception as exc:  # pragma: no cover
            tracing = False
            log.warning("trace not started: %s", exc)
    yield ctx
    if tracing:
        _finish_trace(ctx, request.node)
    ctx.close()


@pytest.fixture()
def unauth_page(browser: Browser) -> Iterator[Page]:
    """A page in a FRESH context with NO stored auth - for the login tests
    themselves (against an authenticated context ``/login`` just redirects away
    and the form never renders)."""
    ctx = browser.new_context(
        base_url=settings.base_url,
        viewport={"width": 1920, "height": 1000},
    )
    ctx.set_default_timeout(settings.default_timeout)
    pg = ctx.new_page()
    try:
        yield pg
    finally:
        ctx.close()


@pytest.fixture()
def page(context: BrowserContext) -> Iterator[Page]:
    pg = auth.install_relogin(context.new_page())        # a logout by the site is recovered on the next navigation
    console_errors: list[str] = []
    pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: console_errors.append(f"PAGEERROR: {e}"))
    pg._qa_console_errors = console_errors  # type: ignore[attr-defined]
    yield pg
    pg.close()


# ------------------------------------------------------------- domain fixtures
def ensure_pharmacy(page: Page, storage_state_path: Path) -> PharmacySelectionPage:
    """Ensure the active pharmacy is the configured one (PHARMACY_NAME, Manik Pharma B-1) and verified.

    Recovers from a dead/expired reused session: if landing on ``/login`` (the
    stored ``storage_state`` went stale), it re-authenticates in-place and
    regenerates the state file, then retries once.  If the pharmacy picker comes
    back truncated (a known staging outage, BUG-API-001), it skips rather than
    erroring the whole test.
    """
    picker = PharmacySelectionPage(page)

    def _goto_dashboard() -> None:
        page.goto(settings.base_url + "dashboard", wait_until="domcontentloaded")
        try:   # the dev build paints the sidebar late: wait for the shell, the picker or the login page before judging where we are
            page.wait_for_function(
                "() => document.querySelector('aside') !== null || location.pathname.includes('/pharmacies') || location.pathname.includes('/login')", timeout=settings.nav_timeout)
        except Exception:
            pass

    _goto_dashboard()
    if auth.ensure_logged_in(page, storage_state_path):
        _goto_dashboard()

    sidebar = page.locator("aside")
    already = sidebar.get_by_text(settings.pharmacy_name, exact=True)
    if not already.count():
        picker.open()
        if not picker.has_pharmacy(settings.pharmacy_name, timeout=8_000):
            pytest.skip(
                f"{settings.pharmacy_name!r} not in the pharmacy picker - staging "
                "instability (BUG-API-001: truncated pharmacy list / session churn)"
            )
        picker.select(settings.pharmacy_name)
    picker.assert_selected(settings.pharmacy_name)
    allure.attach(settings.pharmacy_name, name="active-pharmacy",
                  attachment_type=allure.attachment_type.TEXT)
    return picker


@pytest.fixture()
def pharmacy(page: Page, storage_state_path: Path) -> PharmacySelectionPage:
    """Per-test pharmacy guarantee (see ensure_pharmacy)."""
    return ensure_pharmacy(page, storage_state_path)


@pytest.fixture()
def products_data() -> dict:
    f = settings.test_data_dir / "products.json"
    return read_json(f) if f.exists() else {}


@pytest.fixture()
def validation_data() -> dict:
    f = settings.test_data_dir / "validation_data.json"
    return read_json(f) if f.exists() else {}


@pytest.fixture()
def inventory_data() -> dict:
    f = settings.test_data_dir / "inventory_data.json"
    return read_json(f) if f.exists() else {}


@pytest.fixture(autouse=True)
def _reproducing_steps(request: pytest.FixtureRequest) -> Iterator[None]:
    """Put the steps, expected result and known actual result of the test case and of each linked bug into the Allure description.
    Set after the test body: allure-pytest writes its own (docstring) description when the call starts."""
    yield
    try:
        stories, bugs = ids_from_item(request.node)
        text = description_for(stories, bugs)
        if text:
            allure.dynamic.description_html(text)
    except Exception as exc:  # pragma: no cover - the report must never break a test
        log.warning("reproducing steps not attached: %s", exc)


# ------------------------------------------------------------- failure evidence
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"rep_{report.when}", report)          # read by the trace fixture to keep a trace only for a failed test
    if report.when == "call":                            # the API calls the staff user made (method, path, status; never a token or body)
        try:
            for key in ("staff", "staff_session"):
                calls = getattr(item.funcargs.get(key), "calls", None)
                if calls is not None:
                    if calls:
                        allure.attach(chr(10).join(f"{m} {p} -> {st}" for m, p, st in calls), name="API calls as the staff user",
                                      attachment_type=allure.attachment_type.TEXT)
                    calls.clear()
                    break
        except Exception as exc:  # pragma: no cover
            log.warning("API call log not attached: %s", exc)
    if report.when not in ("setup", "call") or not report.failed:      # a set-up error (expired session...) gets evidence too
        return
    pg: Page | None = item.funcargs.get("page")
    if pg is None:                                      # staff tests use the staff session's page
        for key in ("staff", "staff_session"):
            holder = item.funcargs.get(key)
            if holder is not None and getattr(holder, "page", None) is not None:
                pg = holder.page
                break
    if pg is None:
        return
    try:
        shot = screenshot(pg, f"FAIL_{item.name}")
        try:                                            # the same screenshot inside reports/report.html (pytest-html)
            import base64
            import pytest_html
            report.extras = list(getattr(report, "extras", [])) + [
                pytest_html.extras.png(base64.b64encode(shot.read_bytes()).decode(), "failure screenshot")]
        except Exception as exc:  # pragma: no cover
            log.warning("screenshot not added to the HTML report: %s", exc)
        attach_page_context(pg, "failure-context")
        errs = getattr(pg, "_qa_console_errors", [])
        if errs:
            allure.attach("\n".join(errs[-50:]), name="console-errors",
                          attachment_type=allure.attachment_type.TEXT)
    except Exception as exc:  # pragma: no cover
        log.warning("evidence capture failed: %s", exc)
