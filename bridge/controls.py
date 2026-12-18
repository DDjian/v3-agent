"""Pluggable control-group registry shared by the referee and the monthly director.

Each group module (domestic_controls, military_controls, ...) exposes:

    KINDS: set[str]
    scan(bridge, turn, seat)   # mutate seat.choices and seat.status in place
    execute(bridge, tag, date, action) -> JSON-serialisable dict
    group(action) -> hashable conflict key or None

Group files are discovered by presence. A group that has not been written yet is
skipped; import errors inside an existing group module are never swallowed.
"""
from __future__ import annotations

import importlib
import importlib.util

GROUPS = ("domestic", "military", "operations", "foreign", "civic", "m4", "command",
          "diplomacy", "war", "formation", "objective", "play", "screen", "wargoal",
          "m7_diplomacy")

REFORM_EDITS = {"party_stage", "party_unstage", "interest_group_stage", "interest_group_unstage"}


def _module_names():
    names = []
    for name in GROUPS:
        full = f"{__package__}.{name}_controls"
        if importlib.util.find_spec(full) is not None:
            names.append(full)
    return names


def modules():
    return [importlib.import_module(name) for name in _module_names()]


def kinds():
    out = set()
    for module in modules():
        out.update(module.KINDS)
    return out


def is_custom(kind):
    return kind in kinds()


def scan(bridge, turn, seat):
    for module in modules():
        module.scan(bridge, turn, seat)
    # Confirm is often disabled until the first edit in this same window.
    kinds = {a.kind for a in seat.choices}
    if kinds & REFORM_EDITS and "interest_group_commit" not in kinds:
        from .actions import Action
        seat.choices.append(Action("interest_group_commit", (False,)))
    if len(seat.choices) != len(set(seat.choices)):
        raise ValueError("Ambiguous control catalog")


def execute(bridge, tag, date, action):
    for module in modules():
        if action.kind in module.KINDS:
            return module.execute(bridge, tag, date, action)
    raise ValueError("No control executor for " + action.kind)


def group(action):
    for module in modules():
        if action.kind in module.KINDS:
            return module.group(action)
    return None
