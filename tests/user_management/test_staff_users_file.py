"""The staff-users file loader (utils/staff_users.py): no browser, no real account - the files are built here with obvious dummy values."""
from __future__ import annotations

import json

import pytest

from utils.staff_users import StaffUser, load_staff_users, selected_staff_user

pytestmark = [pytest.mark.user_management, pytest.mark.calc]

DUMMY = {"label": "dummy1", "display_name": "Dummy One", "phone": "01000000000", "password": "dummy-not-a-real-password"}


def _write(tmp_path, payload) -> str:
    path = tmp_path / "staff_users.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_missing_file_means_no_users(tmp_path):
    assert load_staff_users(tmp_path / "nope.json") == []
    assert selected_staff_user(tmp_path / "nope.json") is None


def test_users_are_loaded_and_the_password_is_hidden(tmp_path):
    users = load_staff_users(_write(tmp_path, {"users": [DUMMY]}))
    assert users == [StaffUser("dummy1", "Dummy One", "01000000000", "dummy-not-a-real-password", "Pharmacist")]
    assert users[0].api_user_type == "PHARMACIST"
    assert "dummy-not-a-real-password" not in repr(users[0]), "the password must not appear in a repr (it ends up in logs and reports)"
    assert users[0].state_path.name == "staff_dummy1_state.json"


def test_a_bare_list_is_accepted(tmp_path):
    assert len(load_staff_users(_write(tmp_path, [DUMMY]))) == 1


@pytest.mark.parametrize("missing", ["label", "display_name", "phone", "password"])
def test_a_missing_field_is_named(tmp_path, missing):
    entry = {k: v for k, v in DUMMY.items() if k != missing}
    with pytest.raises(ValueError, match=missing):
        load_staff_users(_write(tmp_path, {"users": [entry]}))


def test_duplicate_labels_and_empty_lists_are_refused(tmp_path):
    with pytest.raises(ValueError, match="twice"):
        load_staff_users(_write(tmp_path, {"users": [DUMMY, DUMMY]}))
    with pytest.raises(ValueError, match="non-empty"):
        load_staff_users(_write(tmp_path, {"users": []}))


def test_label_selects_the_user(tmp_path, monkeypatch):
    other = dict(DUMMY, label="dummy2", display_name="Dummy Two")
    path = _write(tmp_path, {"users": [DUMMY, other]})
    assert selected_staff_user(path).label == "dummy1"
    monkeypatch.setenv("QA_STAFF_LABEL", "dummy2")
    assert selected_staff_user(path).display_name == "Dummy Two"
    monkeypatch.setenv("QA_STAFF_LABEL", "nobody")
    with pytest.raises(ValueError, match="nobody"):
        selected_staff_user(path)


def test_bad_json_is_reported(tmp_path):
    path = tmp_path / "staff_users.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_staff_users(path)


def test_example_file_is_valid_and_holds_placeholders_only():
    from utils.staff_users import ROOT
    users = load_staff_users(ROOT / "test_data" / "staff_users.example.json")
    assert users and users[0].password.startswith("<"), "the example file must carry placeholders, never a real password"


@pytest.mark.parametrize("typed,expected", [("Doctor", "DOCTOR"), ("doctor", "DOCTOR"), ("PHARMACIST", "PHARMACIST"), ("", "PHARMACIST")])
def test_user_type_is_normalised(tmp_path, typed, expected):
    assert load_staff_users(_write(tmp_path, {"users": [dict(DUMMY, user_type=typed)]}))[0].api_user_type == expected


@pytest.mark.parametrize("typed", ["Cashier", "Owner", "admin"])
def test_other_user_types_are_refused(tmp_path, typed):
    with pytest.raises(ValueError, match="user_type"):
        load_staff_users(_write(tmp_path, {"users": [dict(DUMMY, user_type=typed)]}))
