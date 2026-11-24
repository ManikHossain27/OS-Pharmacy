"""Offline checks (no browser, no login) of the incremental role test's data, model and keyword runner."""
from __future__ import annotations

import json

import pytest

from utils import role_model as model
from utils.keywords import role_keywords  # noqa: F401  (registers the keywords)
from utils.keywords.runner import REGISTRY, run_flow

pytestmark = [pytest.mark.user_management, pytest.mark.regression]

FLOW = json.loads((model.DATA / "incremental_role_flow.json").read_text(encoding="utf-8"))
OWNER_LINKS = {"Dashboard": "/dashboard", "Sale": "/sale", "Sale Record": "/sale-record", "Customer List": "/customer", "Shortlist": "/requisition-shortlist",
               "Sale Config": "/settings/sale-config", "My Billing": "/my-billing", "Roles & Permissions": "/roles"}


class TestRoleModel:

    def test_122_steps_over_46_screens(self):
        assert len(model.SCREENS) == 46 and len(model.STEPS) == 122
        assert [n for n, _, _ in model.STEPS] == list(range(1, 123))

    def test_a_tick_adds_the_view_of_its_screen(self):
        assert model.implied("SALE_RECORD", "EDIT") == {"SALE_RECORD:EDIT", "SALE_RECORD:VIEW"}
        assert model.implied("SALE_RECORD", "VIEW") == {"SALE_RECORD:VIEW"}
        assert model.implied("SALE", "CREATE") == {"SALE:CREATE"}                # the Sale row has no View box

    def test_every_grantable_permission_is_granted_at_the_end(self):
        every = {f"{k}:{a}" for k, s in model.SCREENS.items() for a in s["actions"]}
        assert every <= model.after(122)
        assert model.after(122) - every == set()                                 # nothing outside the grid is ever implied

    def test_steps_only_grow_the_role(self):
        sizes = [len(model.after(n)) for n in range(123)]
        assert sizes == sorted(sizes) and sizes[0] == 0 and sizes[1] == 1

    def test_sidebar_follows_the_screens_with_a_permission(self):
        perms = model.after(1)                                                    # DASHBOARD:VIEW
        assert model.expected_links(OWNER_LINKS, perms) == {"Dashboard"}
        sale = {"SALE:CREATE", "SALE_RECORD:VIEW"}
        assert model.expected_links(OWNER_LINKS, sale) == {"Sale", "Sale Record"}
        assert "Sale Config" in model.expected_links(OWNER_LINKS, {"SETTINGS:VIEW"})
        assert "Shortlist" in model.expected_links(OWNER_LINKS, {"REQUISITION:VIEW"})
        assert "My Billing" not in model.expected_links(OWNER_LINKS, model.after(122))      # never for staff

    def test_pages_and_blocked_routes(self):
        assert model.route_of("SALE_RECORD", OWNER_LINKS) == "/sale-record"
        assert model.route_of("CASHIER", OWNER_LINKS) == "/cashier"              # no sidebar link: the known extra route
        blocked = model.other_routes(OWNER_LINKS, model.after(1))
        assert "/dashboard" not in blocked and "/sale" in blocked and "/cashier" in blocked and blocked["/roles"] == "Roles & Permissions"

    def test_run_range_resumes_after_the_recorded_steps(self, monkeypatch, tmp_path):
        monkeypatch.setattr(model, "STATE", tmp_path / "state.json")
        monkeypatch.delenv("INCR_FROM", raising=False)
        monkeypatch.delenv("INCR_TO", raising=False)
        monkeypatch.setenv("INCR_COUNT", "5")
        assert model.run_range() == (1, 5)
        model.save_step(1, "pass", ["A"], [], [])
        model.save_step(2, "fail", ["A", "B"], ["B"], [])
        model.save_step(3, "error", [], [], [])                                  # not a result: not counted
        assert model.run_range() == (3, 7)
        monkeypatch.setenv("INCR_FROM", "10")
        monkeypatch.setenv("INCR_TO", "12")
        assert model.run_range() == (10, 12)


class TestKeywordRunner:

    def test_every_keyword_of_the_flows_is_defined(self):
        used = {item["keyword"] for flow in (FLOW["flow"], FLOW["cleanup_flow"]) for item in flow}
        assert used <= set(REGISTRY), f"undefined keywords: {sorted(used - set(REGISTRY))}"

    def test_always_entries_run_after_a_failure_and_only_step_is_honoured(self):
        calls = []
        REGISTRY["t_a"] = lambda ctx: calls.append("a")
        REGISTRY["t_boom"] = lambda ctx: (_ for _ in ()).throw(RuntimeError("boom"))
        REGISTRY["t_skipped"] = lambda ctx: calls.append("skipped")
        REGISTRY["t_always"] = lambda ctx: calls.append("always")
        REGISTRY["t_first_only"] = lambda ctx: calls.append("first")
        try:
            ctx = type("C", (), {"n": 2})()
            flow = [{"keyword": "t_a"}, {"keyword": "t_first_only", "only_step": 1}, {"keyword": "t_boom"},
                    {"keyword": "t_skipped"}, {"keyword": "t_always", "always": True}]
            with pytest.raises(RuntimeError, match="boom"):
                run_flow(flow, ctx)
            assert calls == ["a", "always"]
        finally:
            for name in ("t_a", "t_boom", "t_skipped", "t_always", "t_first_only"):
                REGISTRY.pop(name, None)

    def test_an_unknown_keyword_is_reported_before_anything_runs(self):
        with pytest.raises(KeyError, match="no_such_keyword"):
            run_flow([{"keyword": "no_such_keyword"}], object())
