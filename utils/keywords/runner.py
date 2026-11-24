"""A tiny keyword-driven runner: keywords are registered functions, a flow is a list of keyword names kept in a data file.

``@keyword("name")`` registers ``fn(ctx, **args)``. ``run_flow(flow, ctx)`` runs the entries of the flow in order, each as an Allure step titled
from the data. An entry may have ``args`` (keyword arguments), ``only_step`` (run only when ``ctx.n`` equals it) and ``always`` (run even
after an earlier keyword raised: clean-up and recording). The first exception is re-raised after the ``always`` entries ran.
"""
from __future__ import annotations

from typing import Callable

import allure

REGISTRY: dict[str, Callable] = {}


def keyword(name: str):
    def register(fn: Callable) -> Callable:
        if name in REGISTRY:
            raise ValueError(f"keyword {name!r} is registered twice")
        REGISTRY[name] = fn
        return fn
    return register


def run_flow(flow: list[dict], ctx) -> None:
    unknown = [item["keyword"] for item in flow if item["keyword"] not in REGISTRY]
    if unknown:
        raise KeyError(f"unknown keyword(s) in the flow: {unknown}; known: {sorted(REGISTRY)}")
    error: BaseException | None = None
    for item in flow:
        if "only_step" in item and getattr(ctx, "n", None) != item["only_step"]:
            continue
        if error is not None and not item.get("always"):
            continue
        try:
            with allure.step(item.get("title", item["keyword"])):
                REGISTRY[item["keyword"]](ctx, **item.get("args", {}))
        except BaseException as exc:                  # noqa: BLE001 - re-raised below, after the clean-up entries
            if error is None:
                error = exc
    if error is not None:
        raise error
