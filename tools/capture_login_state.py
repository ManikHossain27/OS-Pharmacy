"""Open a Chromium window at the login page, wait while a PERSON signs in and picks the pharmacy, then save the session.

The script never types a phone number or a password: the person at the keyboard does that. When the browser reaches the dashboard the
session (cookies and local storage) is written to the given file, which a test run can reuse (``AUTH_STATE_STAFF=<file>``), so a second
role can be tested without any credential being stored or typed by the automation.

Usage:
    python tools/capture_login_state.py <output.json> [wait_minutes]
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config.settings import settings  # noqa: E402


def main() -> int:
    out = Path(sys.argv[1])
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 10
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(viewport={"width": 1366, "height": 800})
        page = context.new_page()
        page.goto(settings.base_url + "login", wait_until="domcontentloaded")
        print("Sign in in the window that opened and choose the pharmacy; waiting...", flush=True)
        deadline = time.time() + minutes * 60
        while time.time() < deadline:
            url = page.url
            if "/login" not in url and "/pharmacies" not in url and url.rstrip("/") != settings.base_url.rstrip("/"):
                page.wait_for_timeout(8_000)          # let the app finish writing its tokens
                context.storage_state(path=str(out))
                print(f"Saved the session to {out} (page {page.url})", flush=True)
                browser.close()
                return 0
            page.wait_for_timeout(1_000)
        print("Timed out waiting for the sign-in.", flush=True)
        browser.close()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
