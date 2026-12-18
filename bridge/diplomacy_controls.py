"""M5 diplomacy controls: party reform, strategic interests and dependencies."""
from __future__ import annotations

from .actions import Action, local, local_country
from .engine import and_, atom, context, emit, model, state
from .journal_desk import plain


KINDS = frozenset({
    "party_stage", "party_unstage", "overlord_action", "subject_action",
})
REFORM_PANEL = "politics_panel_reform_government.gui"
REFORM_MARKER = 'datacontext = "[PoliticsPanel.AccessReformGovernment]"'
REFORM_TAB = "InformationPanelBar.IsPanelTabOpen('politics','interest_groups')"
OVERLORD_ACTIONS = "Country.GetAvailableOverlordDiploActions"
SUBJECT_ACTIONS = "Country.GetAvailableSubjectDiploActions"


def _rows(rows, prefix):
    return [row[len(prefix):] for row in rows if row.startswith(prefix)]


def _dedupe(values):
    return list(dict.fromkeys(values))


def _eq(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def _bit(expr):
    return f"Select_CString({expr},'1','0')"


def _cat(*fields, separated=True):
    parts = []
    for index, field in enumerate(fields):
        if index and separated:
            parts.append("'|'")
        parts.append(field)
    while len(parts) > 1:
        parts = [
            f"Concatenate({parts[i]},{parts[i + 1]})"
            if i + 1 < len(parts) else parts[i]
            for i in range(0, len(parts), 2)
        ]
    return parts[0]


def _safe(value):
    return " ".join(str(value).split()).replace("|", "/")[:100]


def _panel_run(b, tag, y, m, body, *, interactive=False, delay=.9):
    """Run code in the stock reform panel datacontext without replacing its callbacks."""
    from . import config
    gate = local(tag, y, m)
    path = config.GAME / "gui" / REFORM_PANEL if config.GAME is not None else None
    if path is None or not path.exists():
        if interactive:
            return []
        return b.run(context(local_country(), body), gate, delay=delay, timeout=30)
    source = path.read_text("utf-8-sig")
    if source.count(REFORM_MARKER) != 1:
        raise RuntimeError("Politics reform panel version changed")
    opening = state("dc_party_open", gate,
        ["InformationPanelBar.OpenPanelTabDontToggle('politics','interest_groups')"], .08)
    if interactive:
        mode = "GetVariableSystem.Exists('reform_government')"
        owned = "GetVariableSystem.Exists('cc_ig_reform_mode')"
        ready = "GetVariableSystem.Exists('cc_ig_reform_ready')"
        setup = state(
            "dc_party_mode",
            and_(gate, REFORM_TAB,
                 "Or(Not(" + mode + "),Or(Not(" + owned + "),"
                 "Not(ReformGovernment.HasMadeAnyChanges)))"),
            ["ReformGovernment.Reset",
             "GetVariableSystem.Set('reform_government','yes')",
             "GetVariableSystem.Set('cc_ig_reform_mode','owned')"], .08)
        setup += state(
            "dc_party_ready",
            and_(gate, REFORM_TAB, mode, owned, "Not(" + ready + ")"),
            ["GetVariableSystem.Set('cc_ig_reform_ready','yes')"], .45)
        body = setup + body
    panel = source.replace(REFORM_MARKER, REFORM_MARKER + "\n" + body, 1)
    closing = state("dc_party_close", and_(gate, REFORM_TAB),
        ["InformationPanelBar.ClosePanel"], delay + .35)
    return b.run(opening + closing, gate, delay=delay + .65, timeout=30,
                 panels={REFORM_PANEL: panel})


def _party_read(b, tag, y, m, prefix, source):
    gate = and_(local(tag, y, m), REFORM_TAB)
    field = "Party.GetNameNoFormatting"
    guard = and_(gate, "ReformGovernment.GetCountry.IsLocalPlayer", "Party.IsValid")
    if source == "ReformGovernment.GetAllPotentialParties":
        guard = and_(guard, "Party.CanJoinGovernment")
    body = model(source, state(prefix, guard, [emit(prefix + "|", field)], .10))
    rows = _panel_run(b, tag, y, m, body, delay=.75)
    return sorted(_dedupe(_rows(rows, prefix + "|")))


def _party_scan(b, tag, y, m, seat):
    potential = _party_read(
        b, tag, y, m, "dc_party_potential",
        "ReformGovernment.GetAllPotentialParties")
    staged = _party_read(
        b, tag, y, m, "dc_party_staged",
        "ReformGovernment.GetAllStagedParties")
    for name in potential:
        if name:
            seat.choices.append(Action("party_stage", (name,)))
    for name in staged:
        if name:
            seat.choices.append(Action("party_unstage", (name,)))
    seat.status["party_potential"] = potential
    seat.status["party_staged"] = staged


def scan(b, turn, seat):
    y, m = map(int, turn.date.split(".")[:2])
    tag = str(seat.tag)
    _party_scan(b, tag, y, m, seat)
    _dependency_scan(b, tag, y, m, seat)


def _party_action(b, tag, y, m, kind, args):
    if not args or not isinstance(args[0], str) or not args[0].strip():
        raise ValueError("party name is required")
    name = args[0]
    staging = kind == "party_stage"
    source = ("ReformGovernment.GetAllPotentialParties" if staging
              else "ReformGovernment.GetAllStagedParties")
    prefix = "dc_party_stage" if staging else "dc_party_unstage"
    verb = "StageParty" if staging else "UnstageParty"
    command = f"ReformGovernment.{verb}(Party.AccessSelf)"
    gate = and_(local(tag, y, m), REFORM_TAB,
                "ReformGovernment.GetCountry.IsLocalPlayer",
                "GetVariableSystem.Exists('reform_government')",
                "GetVariableSystem.Exists('cc_ig_reform_mode')",
                "GetVariableSystem.Exists('cc_ig_reform_ready')",
                _eq("Party.GetNameNoFormatting", name),
                "Party.CanJoinGovernment" if staging else "Party.IsValid")
    body = model(source, state(
        "dc_party_do", gate,
        [command, emit("dc_party_done|", atom(kind))], .18))
    # Closing the reform panel discards its draft. Observe it before teardown.
    ready = and_(local(tag, y, m), REFORM_TAB, "ReformGovernment.GetCountry.IsLocalPlayer",
                 "GetVariableSystem.Exists('cc_ig_reform_ready')")
    body += model("ReformGovernment.GetAllStagedParties", state(
        "dc_party_read", ready, [emit("dc_party_after|", "Party.GetNameNoFormatting")], .55))
    body += state("dc_party_observed", ready, [emit("dc_party_observed|", atom("1"))], .8)
    rows = _panel_run(b, tag, y, m, body, interactive=True, delay=1.0)
    called = "dc_party_done|" + kind in rows
    after = sorted(set(_rows(rows, "dc_party_after|")))
    ok = name in after if staging else name not in after
    return {"kind": kind, "called": called, "verified": called and ok and "dc_party_observed|1" in rows,
            "draft_only": True, "persisted": False,
            "before": None, "after": after, "party": name}


def _dependency_source(kind):
    if kind == "overlord_action":
        return "Country.GetSubjects", OVERLORD_ACTIONS
    return "Country.GetOverlord", SUBJECT_ACTIONS


def _dependency_wrap(inner, kind):
    if kind == "overlord_action":
        return context(local_country(), model("Country.GetSubjects", inner))
    return context("AccessPlayer.AccessOverlord", inner)


def _dependency_fields():
    action = "DiplomaticAction."
    return _cat(
        action + "GetType.GetKey",
        action + "GetFirstCountry.GetIDString",
        action + "GetFirstCountry.GetTagName",
        action + "GetSecondCountry.GetIDString",
        action + "GetSecondCountry.GetTagName",
        _cat(
            _bit(action + "IsActivePact"),
            _bit(action + "RequiresConfirmation"),
            _bit("ShouldAskConfirmation(" + action + "ExecuteAction)"),
            _bit(action + "RequiresApproval"),
            separated=False,
        ),
        action + "GetType.GetNameNoFormatting",
    )


def _dependency_rows(rows, prefix):
    out = []
    for raw in rows:
        if not raw.startswith(prefix + "|"):
            continue
        fields = raw[len(prefix) + 1:].split("|", 6)
        if len(fields) != 7 or len(fields[5]) != 4:
            continue
        out.append({
            "type": fields[0], "first_id": fields[1], "first": fields[2],
            "other_id": fields[3], "other": fields[4],
            "active": fields[5][0] == "1",
            "confirm": fields[5][1] == "1",
            "ask": fields[5][2] == "1",
            "approval": fields[5][3] == "1",
            "title": _safe(fields[6]),
        })
    return out


def _dependency_read(b, tag, y, m, kind):
    prefix = "dc_" + kind
    _, source = _dependency_source(kind)
    guard = and_(
        "DiplomaticAction.GetFirstCountry.IsPlayer",
        "IsValid(DiplomaticAction.ExecuteAction)",
        "Not(DiplomaticAction.HasIncompleteTargetData)",
        "Not(DiplomaticAction.ViolatesSovereignty)",
    )
    inner = model(source, state(
        prefix, guard, [emit(prefix + "|", _dependency_fields())], .12))
    rows = b.run(
        _dependency_wrap(inner, kind),
        local(tag, y, m), delay=1.15, timeout=30,
    )
    unique = {}
    for row in _dependency_rows(rows, prefix):
        key = (row["type"], row["first_id"], row["other_id"])
        unique[key] = row
    return list(unique.values())


def _dependency_probe_fields():
    action = "DiplomaticAction."
    return _cat(
        action + "GetType.GetKey",
        action + "GetFirstCountry.GetIDString",
        action + "GetFirstCountry.GetTagName",
        action + "GetSecondCountry.GetIDString",
        action + "GetSecondCountry.GetTagName",
        _cat(
            _bit("IsValid(" + action + "ExecuteAction)"),
            _bit(action + "IsActivePact"),
            _bit(action + "RequiresApproval"),
            separated=False,
        ),
        "GetDesc(" + action + "ExecuteAction)",
    )


def _dependency_probe_rows(rows, prefix):
    out = []
    for raw in rows:
        if not raw.startswith(prefix + "|"):
            continue
        fields = raw[len(prefix) + 1:].split("|", 6)
        if len(fields) != 7 or len(fields[5]) != 3 or set(fields[5]) - {"0", "1"}:
            continue
        out.append({
            "type": fields[0], "first_id": fields[1], "first": fields[2],
            "second_id": fields[3], "second": fields[4],
            "valid": fields[5][0] == "1",
            "active": fields[5][1] == "1",
            "approval": fields[5][2] == "1",
            "reason": _safe(plain(fields[6])),
        })
    return out


def _dependency_probe(b, tag, y, m, kind, action_type, other, other_id,
                      first_id=None, first=None):
    expr = "GetCountryDiplomaticAction(" + atom(action_type) + ",GetPlayer.Self,Country.Self)"
    gate = and_(
        local(tag, y, m),
        _eq("Country.GetIDString", other_id),
        _eq("Country.GetTagName", other),
        _eq("DiplomaticAction.GetType.GetKey", action_type),
        "DiplomaticAction.GetFirstCountry.IsPlayer",
        _eq("DiplomaticAction.GetSecondCountry.GetIDString", other_id),
        _eq("DiplomaticAction.GetSecondCountry.GetTagName", other),
    )
    if first_id is not None:
        gate = and_(gate, _eq("DiplomaticAction.GetFirstCountry.GetIDString", first_id))
    if first is not None:
        gate = and_(gate, _eq("DiplomaticAction.GetFirstCountry.GetTagName", first))
    inner = context(expr, state(
        "dc_dependency_probe", gate,
        [emit("dc_dependency_probe|", _dependency_probe_fields())], .10,
    ))
    rows = b.run(
        _dependency_wrap(inner, kind), local(tag, y, m),
        delay=.95, timeout=24,
    )
    probes = _dependency_probe_rows(rows, "dc_dependency_probe")
    return probes[0] if len(probes) == 1 else None


def _dependency_probe_matches(probe, action_type, first_id, first, other_id, other):
    return bool(
        probe
        and probe["type"] == action_type
        and probe["first_id"] == str(first_id)
        and probe["first"] == first
        and probe["second_id"] == str(other_id)
        and probe["second"] == other
    )


def _waiting_response_reason(reason):
    if not reason:
        return False
    if "等待" in reason and any(word in reason for word in ("回应", "答复", "回复")):
        return True
    text = reason.casefold()
    return (
        any(word in text for word in ("wait", "await", "pending"))
        and any(word in text for word in ("response", "reply", "answer"))
    )


def _dependency_scan(b, tag, y, m, seat):
    for kind in ("overlord_action", "subject_action"):
        rows = _dependency_read(b, tag, y, m, kind)
        for row in rows:
            seat.choices.append(Action(kind, (
                row["type"], row["other"], int(row["other_id"]), row["title"],
            )))
        seat.status[kind + "s"] = len(rows)


def _dependency_action(b, tag, y, m, kind, args):
    action_type, other, other_id = str(args[0]), str(args[1]), int(args[2])
    before = _dependency_read(b, tag, y, m, kind)
    matches = [
        row for row in before
        if row["type"] == action_type and row["other"] == other
        and int(row["other_id"]) == other_id
    ]
    if len(matches) != 1:
        return {"kind": kind, "called": False, "verified": False,
                "dispatched": False, "approval_pending": False,
                "before": before, "after": before, "other": other,
                "action": action_type, "detail": "dependency action unavailable"}
    row = matches[0]
    before_probe = _dependency_probe(
        b, tag, y, m, kind, action_type, other, other_id,
        row["first_id"], row["first"],
    )
    if (not before_probe or not before_probe["valid"] or not _dependency_probe_matches(
            before_probe, action_type, row["first_id"], row["first"], other_id, other
    )):
        return {"kind": kind, "called": False, "verified": False,
                "dispatched": False, "approval_pending": False,
                "before": before, "after": before, "other": other,
                "action": action_type, "detail": "dependency action readback mismatch"}
    _, source = _dependency_source(kind)
    command = "DiplomaticAction.ExecuteAction"
    guard = and_(
        _eq("DiplomaticAction.GetType.GetKey", action_type),
        "DiplomaticAction.GetFirstCountry.IsPlayer",
        _eq("DiplomaticAction.GetFirstCountry.GetIDString", row["first_id"]),
        _eq("DiplomaticAction.GetFirstCountry.GetTagName", row["first"]),
        _eq("DiplomaticAction.GetSecondCountry.GetIDString", other_id),
        _eq("DiplomaticAction.GetSecondCountry.GetTagName", other),
        "IsValid(DiplomaticAction.ExecuteAction)",
        "Not(DiplomaticAction.HasIncompleteTargetData)",
        "Not(DiplomaticAction.ViolatesSovereignty)",
    )
    inner = model(source, state(
        "dc_dependency_do", guard,
        [emit("dc_dependency_done|", atom(kind)), f"Execute({command})"], .18))
    rows = b.run(
        _dependency_wrap(inner, kind), local(tag, y, m),
        delay=1.45, timeout=30,
    )
    called = "dc_dependency_done|" + kind in rows
    after = _dependency_read(b, tag, y, m, kind)
    after_probe = _dependency_probe(
        b, tag, y, m, kind, action_type, other, other_id,
        before_probe["first_id"], before_probe["first"],
    )
    confirmed = bool(
        called and _dependency_probe_matches(
            after_probe, action_type, before_probe["first_id"], before_probe["first"],
            before_probe["second_id"], before_probe["second"],
        )
    )
    changed = bool(confirmed and after_probe["active"] != before_probe["active"])
    pending = bool(
        confirmed and not changed and after_probe["approval"] and not after_probe["valid"]
        and not _waiting_response_reason(before_probe["reason"])
        and _waiting_response_reason(after_probe["reason"])
    )
    verified = True if changed else (None if pending else False)
    return {
        "kind": kind, "called": bool(called), "verified": verified,
        "dispatched": bool(changed or pending),
        "before": before, "after": after, "other": other,
        "before_probe": before_probe, "after_probe": after_probe,
        "action": action_type, "approval_pending": pending,
    }


_executors = {
    "party_stage": lambda b, tag, y, m, args:
        _party_action(b, tag, y, m, "party_stage", args),
    "party_unstage": lambda b, tag, y, m, args:
        _party_action(b, tag, y, m, "party_unstage", args),
    "overlord_action": lambda b, tag, y, m, args:
        _dependency_action(b, tag, y, m, "overlord_action", args),
    "subject_action": lambda b, tag, y, m, args:
        _dependency_action(b, tag, y, m, "subject_action", args),
}


def execute(b, tag, date, action):
    fn = _executors.get(action.kind)
    if fn is None:
        raise ValueError("unknown diplomacy control " + action.kind)
    y, m = map(int, date.split(".")[:2])
    return fn(b, tag, y, m, action.args)


def group(action):
    if action.kind in ("party_stage", "party_unstage"):
        return ("government_party", action.args[0])
    if action.kind in ("overlord_action", "subject_action"):
        return ("dependency", action.kind, action.args[0], action.args[2])
    return None
