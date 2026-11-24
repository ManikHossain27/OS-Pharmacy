"""A signed-in STAFF user (not the Owner) in a second browser context, for the permission tests.

The session is not created here and no credential is typed: a person signs in once with ``tools/capture_login_state.py`` and the saved
storage state (cookies and local storage) is reused. ``AUTH_STATE_STAFF`` names the file; default ``playwright/.auth/staff_state.json``
(git-ignored like the Owner's state). The page reads the SPA's own bearer token from its API calls so tests can call the API as that user.
"""
from __future__ import annotations

import json
import re

from playwright.sync_api import BrowserContext

from config.settings import settings

API = "https://pms-sql-api.ems24.co/api/1.0.0/secured/"

# Sidebar links as [label, href]: the <a> of a menu item has no text of its own, the label is in the surrounding menu item
_LINKS_JS = r"""() => [...document.querySelectorAll('aside a[href]')].map(a => {
    const item = a.closest('[role=menuitem]') || a.closest('li') || a.parentElement;
    const text = ((a.innerText || '').trim() || (item ? item.innerText : '')).replace(/\s+/g, ' ').trim();
    return [text, a.getAttribute('href')]; })"""


class StaffSession:
    def __init__(self, context: BrowserContext):
        self.context = context
        self.page = context.new_page()
        self.auth = ""
        self.profile: dict = {}
        self.calls: list[tuple[str, str, int]] = []         # (method, path, status) of every ``api`` call, attached to Allure by conftest.py
        self.page.on("response", self._on)

    def _on(self, resp) -> None:
        if "/secured/" not in resp.url:
            return
        header = resp.request.all_headers().get("authorization")
        if header:
            self.auth = header
        if re.search(r"users/profile$", resp.url) and resp.request.method == "GET":
            try:
                self.profile = resp.json()
            except Exception:
                pass

    # ------------------------------------------------------------ sign-in
    def sign_in(self, user, state_path=None) -> "StaffSession":
        """Sign the staff user in through the login form (``LoginPage.login``: the only place a password is typed), pick the pharmacy
        when the picker shows and save the session to ``state_path`` for the next run. ``user`` is a ``utils.staff_users.StaffUser``."""
        from pages.common.login_page import LoginPage
        from pages.common.pharmacy_selection_page import PharmacySelectionPage

        self.auth, self.profile = "", {}
        LoginPage(self.page).login(user.phone, user.password)
        self.page.wait_for_timeout(3_000)
        picker = PharmacySelectionPage(self.page)
        if "/pharmacies" in self.page.url or not self.page.locator("aside").count():
            if picker.has_pharmacy(settings.pharmacy_name, timeout=20_000):
                picker.select(settings.pharmacy_name)
        self.page.wait_for_url(lambda u: "/login" not in u and "/pharmacies" not in u, timeout=settings.nav_timeout)
        if state_path:
            from pathlib import Path
            Path(state_path).parent.mkdir(parents=True, exist_ok=True)
            self.context.storage_state(path=str(state_path))
        return self

    def session_is_dead(self) -> bool:
        return "/login" in self.page.url or not self.auth or not self.profile

    # ------------------------------------------------------------ navigation
    def open(self, route: str = "dashboard", wait_ms: int = 9_000) -> "StaffSession":
        self.auth, self.profile = "", {}
        self.page.goto(settings.base_url + route.lstrip("/"), wait_until="domcontentloaded")
        # the app shell appears for a live session; an expired one is bounced to /login: do not wait the full timeout for it
        self.page.wait_for_function("() => document.querySelector('aside') !== null || location.pathname.includes('/login')", timeout=120_000)
        if "/login" in self.page.url:
            return self
        for _ in range(60):                                  # the SPA's own API calls carry the bearer token
            if self.auth:
                break
            self.page.wait_for_timeout(500)
        self.refresh_profile()                               # the SPA may serve its profile from a cache: ask the API directly
        self.page.wait_for_timeout(wait_ms)
        return self

    def refresh_profile(self) -> dict:
        if self.auth:
            status, body = self.api_json("users/profile")
            if status == 200 and body:
                self.profile = body
        return self.profile

    def menu(self) -> list[str]:
        """Top-level sidebar entries as text (the count badge of Due Collect is stripped)."""
        raw = self.page.evaluate(r"() => [...document.querySelectorAll('aside [role=menuitem]')].map(e => e.innerText.replace(/\s+/g, ' ').trim()).filter(Boolean)")
        return [re.sub(r"\s*\d+$", "", item) for item in raw]

    def links(self) -> dict:
        """Every sidebar link as {label: href}, after opening every group."""
        for _ in range(2):
            self.page.evaluate("() => document.querySelectorAll('aside [role=menuitem][aria-expanded=false]').forEach(e => e.click())")
            self.page.wait_for_timeout(1_000)
        pairs = self.page.evaluate(_LINKS_JS)
        return {re.sub(r"\s*\d+$", "", label): href for label, href in pairs if label}

    def main_text(self) -> str:
        loc = self.page.locator("main")
        return re.sub(r"\s+", " ", loc.first.inner_text()) if loc.count() else ""

    def is_denied(self) -> bool:
        text = self.main_text()
        return "not authorized" in text.lower() or text.startswith("403")

    # ------------------------------------------------------------ identity and API
    def role_alias(self) -> str:
        return ((self.profile.get("info") or {}).get("role") or {}).get("alias", "")

    def user_type(self) -> str:
        return (self.profile.get("info") or {}).get("userType", "")

    def permissions(self) -> list[str]:
        return list(self.profile.get("permissions") or [])

    def api(self, method: str, path: str, body=None) -> tuple:
        """Call the API as the staff user from inside the page: (status, response text)."""
        result = self.page.evaluate(
            r"""async ([url, method, auth, body]) => {
                const init = {method, headers: {authorization: auth}, credentials: 'include'};
                if (body !== null) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
                const r = await fetch(url, init);
                return [r.status, (await r.text()).slice(0, 300)]; }""",
            [API + path, method, self.auth, body])
        self.calls.append((method, path, result[0]))        # status only: no token, no body
        return result

    def api_json(self, path: str):
        status, text = self.api("GET", path)
        try:
            return status, json.loads(text)
        except Exception:
            return status, None
