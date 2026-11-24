"""Staff users for the permission tests, read from a git-ignored JSON file.

The file lists accounts that the product owner created in User List for testing; the automation never creates an account. Default path
``test_data/staff_users.json`` (override with ``QA_STAFF_USERS_FILE``). Format (see ``test_data/staff_users.example.json``)::

    {"users": [{"label": "qa1", "display_name": "QA One", "phone": "01712345678", "password": "<the account's password>",
                "user_type": "Pharmacist"}]}

``user_type`` is the account's User Type, ``Pharmacist`` (default) or ``Doctor``; the login's profile must report the same type. ``label`` names the saved session file (``playwright/.auth/staff_<label>_state.json``), ``display_name`` is the name shown in User List,
``phone`` is what the login form takes. The password is only ever handed to ``LoginPage.login``; it is not logged and not shown in a repr.
``QA_STAFF_LABEL`` picks one user for a run (default: the first).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FILE = ROOT / "test_data" / "staff_users.json"
AUTH_DIR = ROOT / "playwright" / ".auth"
REQUIRED = ("label", "display_name", "phone", "password")
USER_TYPES = ("Pharmacist", "Doctor")


@dataclass(frozen=True)
class StaffUser:
    label: str
    display_name: str
    phone: str
    password: str = field(repr=False)
    user_type: str = "Pharmacist"

    @property
    def api_user_type(self) -> str:
        """The value the profile API reports (PHARMACIST / DOCTOR)."""
        return self.user_type.upper()

    @property
    def state_path(self) -> Path:
        """Where this user's saved session lives (``AUTH_STATE_STAFF`` overrides it for a single-user run)."""
        override = os.getenv("AUTH_STATE_STAFF")
        return Path(override) if override else AUTH_DIR / f"staff_{self.label}_state.json"


def users_file() -> Path:
    return Path(os.getenv("QA_STAFF_USERS_FILE", str(DEFAULT_FILE)))


def load_staff_users(path: Path | None = None) -> list[StaffUser]:
    """All users of the file; an empty list when the file does not exist. A malformed file raises ValueError naming the problem."""
    path = Path(path) if path else users_file()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from None
    entries = raw.get("users") if isinstance(raw, dict) else raw
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{path.name} must hold a non-empty list of users (key 'users')")
    users, labels = [], set()
    for index, entry in enumerate(entries, start=1):
        missing = [k for k in REQUIRED if not str(entry.get(k, "")).strip()]
        if missing:
            raise ValueError(f"{path.name}: user #{index} lacks {', '.join(missing)}")
        if entry["label"] in labels:
            raise ValueError(f"{path.name}: label {entry['label']!r} is used twice")
        labels.add(entry["label"])
        raw_type = str(entry.get("user_type") or "Pharmacist").strip()
        user_type = next((t for t in USER_TYPES if t.lower() == raw_type.lower()), None)
        if user_type is None:
            raise ValueError(f"{path.name}: user #{index} has user_type {raw_type!r}; use one of {', '.join(USER_TYPES)}")
        users.append(StaffUser(entry["label"].strip(), entry["display_name"].strip(), str(entry["phone"]).strip(), str(entry["password"]), user_type))
    return users


def selected_staff_user(path: Path | None = None) -> StaffUser | None:
    """The user of this run: ``QA_STAFF_LABEL`` or the first one; None when there is no file."""
    users = load_staff_users(path)
    if not users:
        return None
    wanted = os.getenv("QA_STAFF_LABEL")
    if not wanted:
        return users[0]
    for user in users:
        if user.label == wanted:
            return user
    raise ValueError(f"QA_STAFF_LABEL={wanted!r} is not in {users_file().name} (labels: {[u.label for u in users]})")
