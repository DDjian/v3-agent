"""War and peace controls backed by vanilla 1.15.3 GUI bindings."""
from __future__ import annotations

from .actions import Action, eq
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import cat, gate


WAR_GOAL_SET = "war_goal_set"
WAR_PROPOSE = "war_propose"
WAR_WHITE_PEACE = "war_white_peace"
WAR_ACCEPT_SET = "war_accept_set"
WAR_CAPITULATE = "war_capitulate"
KINDS = frozenset({
    WAR_GOAL_SET, WAR_PROPOSE, WAR_WHITE_PEACE, WAR_ACCEPT_SET, WAR_CAPITULATE,
})

_TOGGLE_GOAL = "WarGoal.ToggleIsPressedInPotentialPeaceDeal(GetPlayer.Self)"
_VALID_GOAL = "IsValid(" + _TOGGLE_GOAL + ")"
# The structured holder/target expression is not evaluated in the war-goal
# datamodel.  Keep the working native name and discard dynamic tooltip labels.
_GOAL_TARGET = "WarGoal.GetNameNoFormatting"
_PRESSED = "Select_CString(WarGoal.IsPressedInPotentialPeaceDeal(GetPlayer.Self),'1','0')"
_PROPOSE = "War.ProposePeaceDeal(GetPlayer.Self)"
_VALID_PROPOSE = "IsValid(" + _PROPOSE + ")"
_WHITE = "War.SetWhitePeace(GetPlayer.Self)"
_VALID_WHITE = "IsValid(" + _WHITE + ")"
_ACCEPT = "War.ToggleAcceptPeace(GetPlayer.Self)"
_CAPITULATE = "War.Capitulate(GetPlayer.Self)"
_VALID_CAPITULATE = "IsValid(" + _CAPITULATE + ")"
_ACTIVE = "Select_CString(War.HasActivePeaceDeal,'1','0')"
_ACCEPTING = "Select_CString(War.WouldAcceptActivePeaceDeal(GetPlayer.Self),'1','0')"
_RATIFY = "Select_CString(War.MustRatifyPeaceDeal(GetPlayer.Self),'1','0')"
_WHITE_PROPOSED = "Select_CString(War.HasProposedWhitePeaceDeal(GetPlayer.Self),'1','0')"

_GOAL_SOURCES = (
    ("attackers", "m5w_ga", "War.GetAttackersWarGoals"),
    ("defenders", "m5w_gd", "War.GetDefendersWarGoals"),
)


def war_goal_set(war_name, war_start, side, goal_name, goal_type, desired):
    """Set one valid attacker/defender war goal to the desired pressed state."""
    if side not in ("attackers", "defenders"):
        raise ValueError("side must be attackers or defenders")
    return Action(WAR_GOAL_SET, (
        str(war_name), str(war_start), side, str(goal_name), str(goal_type),
        bool(desired),
    ))


def war_action(kind, war_name, war_start, desired=None):
    """Build a war-level action; only acceptance carries a desired boolean."""
    if kind == WAR_ACCEPT_SET:
        return Action(kind, (str(war_name), str(war_start), bool(desired)))
    if kind in (WAR_PROPOSE, WAR_WHITE_PEACE, WAR_CAPITULATE):
        return Action(kind, (str(war_name), str(war_start)))
    raise ValueError("not a war-level kind: " + str(kind))


def _war_key_expr():
    return cat("War.GetNameNoFormatting", "War.GetStartDate")


def _war_cond(g, war_name, war_start):
    return and_(
        g,
        eq("War.GetNameNoFormatting", war_name),
        eq("War.GetStartDate", war_start),
    )


def _read_body(g):
    war_fields = cat(
        "War.GetNameNoFormatting", "War.GetStartDate",
        _ACTIVE, _WHITE_PROPOSED, _ACCEPTING, _RATIFY,
    )
    body = state(
        "m5w_war", and_(g, "War.IsValid"),
        [emit("m5w_w|", war_fields)], .12,
    )
    for prefix, valid in (
        ("m5w_prop", _VALID_PROPOSE),
        ("m5w_white", _VALID_WHITE),
        ("m5w_cap", _VALID_CAPITULATE),
    ):
        body += state(
            prefix, and_(g, valid),
            [emit(prefix + "|", _war_key_expr())], .1,
        )
    for _side, prefix, source in _GOAL_SOURCES:
        fields = cat(
            "War.GetNameNoFormatting", "War.GetStartDate",
            _GOAL_TARGET,
            "WarGoal.GetType.GetNameNoFormatting",
            _PRESSED,
        )
        body += model(source, state(
            prefix, and_(g, _VALID_GOAL),
            [emit(prefix + "|", fields)], .1,
        ))
    return model("Country.AccessWars", body)


def _parse(rows):
    war_rows, goal_rows = [], []
    available = {"propose": set(), "white": set(), "capitulate": set()}
    markers = {"m5w_prop": "propose", "m5w_white": "white", "m5w_cap": "capitulate"}
    for raw in rows or ():
        row = str(raw)
        if row.startswith("m5w_w|"):
            parts = row[6:].split("|")
            if len(parts) == 6:
                war_rows.append(((parts[0], parts[1]), {
                    "name": parts[0], "start": parts[1],
                    "active": parts[2] == "1",
                    "white_proposed": parts[3] == "1",
                    "accepting": parts[4] == "1",
                    "must_ratify": parts[5] == "1",
                }))
            continue
        for marker, kind in markers.items():
            if row.startswith(marker + "|"):
                parts = row[len(marker) + 1:].split("|")
                if len(parts) == 2:
                    available[kind].add((parts[0], parts[1]))
                break
        else:
            for side, prefix, _source in _GOAL_SOURCES:
                if not row.startswith(prefix + "|"):
                    continue
                parts = row[len(prefix) + 1:].split("|")
                if len(parts) == 5 and _legal_goal_name(parts[2]):
                    key = (parts[0], parts[1], side, parts[2], parts[3])
                    goal_rows.append((key, {"pressed": parts[4] == "1"}))
                break

    war_counts, goal_counts = {}, {}
    for key, _value in war_rows:
        war_counts[key] = war_counts.get(key, 0) + 1
    for key, _value in goal_rows:
        goal_counts[key] = goal_counts.get(key, 0) + 1
    wars = dict(war_rows)
    goals = dict(goal_rows)
    return {
        "wars": {key: value for key, value in wars.items() if war_counts[key] == 1},
        "goals": {key: value for key, value in goals.items() if goal_counts[key] == 1},
        "ambiguous_wars": {key for key, count in war_counts.items() if count != 1},
        "ambiguous_goals": {key for key, count in goal_counts.items() if count != 1},
        "available": available,
    }


def _legal_goal_name(name):
    try:
        atom(name)
    except ValueError:
        return False
    return True


def _read(b, tag, date):
    g = gate(tag, date)
    rows = b.run(
        context(actor(tag), _read_body(g)), guard=g, delay=.9, timeout=24,
    )
    return _parse(rows)


def _war_view(data, key):
    war = data["wars"].get(key)
    goals = [
        {"side": goal_key[2], "name": goal_key[3], "type": goal_key[4],
         "pressed": value["pressed"]}
        for goal_key, value in sorted(data["goals"].items())
        if (goal_key[0], goal_key[1]) == key
    ]
    return {"war": war, "goals": goals}


def _scan_actions(data):
    actions = set()
    for key, goal in data["goals"].items():
        war_name, war_start, side, goal_name, goal_type = key
        if (war_name, war_start) not in data["wars"]:
            continue
        actions.add(war_goal_set(
            war_name, war_start, side, goal_name, goal_type, not goal["pressed"],
        ))
    for key, war in data["wars"].items():
        war_name, war_start = key
        if key in data["available"]["propose"]:
            actions.add(war_action(WAR_PROPOSE, war_name, war_start))
        if key in data["available"]["white"]:
            actions.add(war_action(WAR_WHITE_PEACE, war_name, war_start))
        if war["active"] and war["must_ratify"]:
            actions.add(war_action(WAR_ACCEPT_SET, war_name, war_start,
                                   not war["accepting"]))
        if key in data["available"]["capitulate"]:
            actions.add(war_action(WAR_CAPITULATE, war_name, war_start))
    return sorted(actions, key=lambda action: (action.kind, action.args))


def scan(b, turn, seat) -> None:
    for action in _scan_actions(_read(b, seat.tag, turn.date)):
        seat.choices.append(action)


def _marker(rows, label):
    return sum(1 for row in rows or () if str(row) == label + "|1") == 1


def _result(kind, args, called, before, after, verified, reason=None):
    result = {
        "kind": kind, "args": list(args), "called": called,
        "before": before, "after": after, "verified": bool(verified),
    }
    if reason:
        result["reason"] = reason
    return result


def _unavailable(kind, args, data, key, reason):
    view = _war_view(data, key)
    return _result(kind, args, False, view, view, False, reason)


def _same_desired(kind, args, data, key, reason="already_in_desired_state"):
    view = _war_view(data, key)
    return _result(kind, args, False, view, view, True, reason)


def _execute_goal(b, tag, date, args):
    war_name, war_start, side, goal_name, goal_type, desired = args
    key = (war_name, war_start)
    goal_key = (war_name, war_start, side, goal_name, goal_type)
    before = _read(b, tag, date)
    current = before["goals"].get(goal_key)
    if (key not in before["wars"] or goal_key in before["ambiguous_goals"]
            or current is None):
        return _unavailable(WAR_GOAL_SET, args, before, key, "goal_unavailable")
    if current["pressed"] == desired:
        return _same_desired(WAR_GOAL_SET, args, before, key)
    source = dict((name, source) for name, _prefix, source in _GOAL_SOURCES)[side]
    g = gate(tag, date)
    target = and_(
        _war_cond(g, war_name, war_start),
        eq(_GOAL_TARGET, goal_name),
        eq("WarGoal.GetType.GetNameNoFormatting", goal_type),
        _VALID_GOAL,
        "Not(" + eq(_PRESSED, "1" if desired else "0") + ")",
    )
    body = model("Country.AccessWars", model(source, state(
        "m5w_xg", target,
        [emit("m5w_xg|", atom("1")), "Execute(" + _TOGGLE_GOAL + ")"], .1,
    )))
    rows = b.run(context(actor(tag), body), guard=g, delay=.9, timeout=24)
    called = _marker(rows, "m5w_xg")
    after = _read(b, tag, date)
    pressed = after["goals"].get(goal_key, {}).get("pressed")
    verified = called and pressed == desired
    return _result(
        WAR_GOAL_SET, args, called, _war_view(before, key),
        _war_view(after, key), verified,
    )


def _execute_war(b, tag, date, action):
    kind, args = action.kind, action.args
    war_name, war_start = str(args[0]), str(args[1])
    key = (war_name, war_start)
    before = _read(b, tag, date)
    if before["wars"].get(key) is None:
        return _unavailable(kind, args, before, key, "war_unavailable")
    g = gate(tag, date)
    cond = _war_cond(g, war_name, war_start)
    label = "m5w_xw"
    if kind == WAR_ACCEPT_SET:
        desired = bool(args[2])
        war = before["wars"][key]
        if not (war["active"] and war["must_ratify"]):
            return _unavailable(kind, args, before, key, "acceptance_unavailable")
        if war["accepting"] == desired:
            return _same_desired(kind, args, before, key)
        cond = and_(
            cond, "War.HasActivePeaceDeal",
            "War.MustRatifyPeaceDeal(GetPlayer.Self)",
            "Not(" + eq(_ACCEPTING, "1" if desired else "0") + ")",
        )
        command = _ACCEPT
    elif kind == WAR_PROPOSE:
        if key not in before["available"]["propose"]:
            return _unavailable(kind, args, before, key, "proposal_unavailable")
        cond = and_(cond, _VALID_PROPOSE)
        command = _PROPOSE
    elif kind == WAR_WHITE_PEACE:
        if key not in before["available"]["white"]:
            return _unavailable(kind, args, before, key, "white_peace_unavailable")
        cond = and_(cond, _VALID_WHITE)
        command = _WHITE
    else:
        if key not in before["available"]["capitulate"]:
            return _unavailable(kind, args, before, key, "capitulation_unavailable")
        cond = and_(cond, _VALID_CAPITULATE)
        command = _CAPITULATE
    body = model("Country.AccessWars", state(
        label, cond, [emit(label + "|", atom("1")), "Execute(" + command + ")"], .1,
    ))
    rows = b.run(context(actor(tag), body), guard=g, delay=.9, timeout=24)
    called = _marker(rows, label)
    after = _read(b, tag, date)
    before_view, after_view = _war_view(before, key), _war_view(after, key)
    if kind == WAR_ACCEPT_SET:
        after_war = after["wars"].get(key)
        verified = called and (
            after_war is None or after_war["accepting"] == bool(args[2])
        )
    elif kind == WAR_PROPOSE:
        after_war = after["wars"].get(key)
        verified = called and (
            after_war is None or not before["wars"][key]["active"] and after_war["active"]
        )
    else:
        verified = called and before_view != after_view
    return _result(kind, args, called, before_view, after_view, verified)


def execute(b, tag, date, action):
    if action.kind == WAR_GOAL_SET:
        return _execute_goal(b, tag, date, action.args)
    if action.kind in (WAR_PROPOSE, WAR_WHITE_PEACE, WAR_ACCEPT_SET, WAR_CAPITULATE):
        return _execute_war(b, tag, date, action)
    raise ValueError("unknown war control " + action.kind)


def group(action):
    if action.kind in KINDS:
        return ("war", str(action.args[0]), str(action.args[1]))
    return None
