"""Civic controls: politics, people, decisions, journal prompts, finance and trade."""
from __future__ import annotations

import re

from .actions import Action, local, local_country
from .engine import and_, atom, context, emit, model, stamp, state
from .journal_desk import BUTTON, DECISION, INSTANCE, INDEX, KEY, MANUAL, STANDARD


KINDS = frozenset({
    "interest_group_stage",
    "interest_group_unstage",
    "interest_group_reset",
    "interest_group_commit",
    "character_interact",
    "decision_take",
    "journal_button",
    "confirm_popup_yes",
    "confirm_popup_no",
    "trade_subsidy",
    "declare_bankruptcy",
})

TRADE_SIDES = ("Export", "Import")
SUBSIDY_LEVELS = ("Low", "High", "Max")
REFORM_PANEL = "politics_panel_reform_government.gui"
REFORM_MARKER = 'datacontext = "[PoliticsPanel.AccessReformGovernment]"'
REFORM_TAB = "InformationPanelBar.IsPanelTabOpen('politics','interest_groups')"


def _cat(*fields):
    parts = []
    for i, field in enumerate(fields):
        if i:
            parts.append("'|'")
        parts.append(field)
    while len(parts) > 1:
        parts = ["Concatenate(" + parts[i] + "," + parts[i + 1] + ")"
                 if i + 1 < len(parts) else parts[i]
                 for i in range(0, len(parts), 2)]
    return parts[0]


def bit(expr):
    return "Select_CString(" + expr + ",'1','0')"


def _eq(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def _eq_index(value):
    if type(value) is not int or not 0 <= value < 1024:
        raise ValueError("control index out of range")
    return f"EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,'(int32){value}')"


def _rows(rows, prefix):
    return [row[len(prefix):] for row in rows if row.startswith(prefix)]


_executors = {}


def _register(*kinds):
    def deco(fn):
        for kind in kinds:
            _executors[kind] = fn
        return fn
    return deco


def _scan_choices(rows, seat):
    data = {}
    for row in rows:
        key, _, value = row.partition("|")
        data.setdefault(key, []).append(value)

    groups = {}
    for value in data.get("cc_ig_groups", []):
        fields = value.split("|")
        if len(fields) == 3:
            groups[fields[0]] = (fields[1] == "1", fields[2] == "1")
    staged = set(data.get("cc_ig_staged", []))
    potential = set(data.get("cc_ig_potential", []))
    independent_staged = set(data.get("cc_ig_staged_independent", []))
    for name in sorted(potential):
        if name not in staged:
            seat.choices.append(Action("interest_group_stage", (name,)))
    for name in sorted(independent_staged):
        seat.choices.append(Action("interest_group_unstage", (name,)))

    flags = data.get("cc_ig_flags", [])
    if len(flags) == 1:
        values = flags[0].split("|")
        if len(values) >= 3:
            changed, valid, asks = values[:3]
            if len(values) >= 6:
                seat.status["reform_context"] = {
                    "government_tag": values[3],
                    "player_tag": values[4],
                    "mode_open": values[5] == "1",
                }
            if changed == "1":
                seat.choices.append(Action("interest_group_reset", ()))
            if valid == "1":
                seat.choices.append(Action("interest_group_commit", (asks == "1",)))
    seat.status["government_staged"] = sorted(staged)
    seat.status["independent_potential"] = sorted(
        data.get("cc_ig_potential", []))
    seat.status["independent_staged"] = sorted(
        data.get("cc_ig_staged_independent", []))
    seen = set()
    for row in _character_rows(rows, "cc_char"):
        key = row["id"], row["index"], row["interaction"]
        if row["valid"] and key not in seen:
            seen.add(key)
            seat.choices.append(Action("character_interact", key))
    seat.status["character_interactions"] = len(seen)
    for value in data.get("cc_decision", []):
        fields = value.split("|")
        if len(fields) == 5:
            name, index, valid, asks, ignored = fields
            if valid == "1":
                seat.choices.append(Action("decision_take",
                                           (name, int(index), asks == "1")))
    for value in data.get("cc_journal", []):
        fields = value.split("|")
        if len(fields) == 7:
            key, instance, index, name, possible, asks, selected = fields
            if possible == "1":
                seat.choices.append(Action("journal_button",
                    (key, name, instance, int(index), asks == "1")))
    seat.status["decisions_available"] = len(data.get("cc_decision", []))
    seat.status["journal_buttons_available"] = len(data.get("cc_journal", []))
    subsidies = []
    for value in data.get("cc_goods", []):
        fields = value.split("|")
        if len(fields) != 15:
            continue
        goods = fields[0]
        position = 1
        for side in TRADE_SIDES:
            active = [level for level in SUBSIDY_LEVELS
                      if fields[position + SUBSIDY_LEVELS.index(level)] == "1"]
            valid = fields[position + 3:position + 6]
            can_clear = fields[position + 6] == "1"
            position += 7
            for level, ok in zip(SUBSIDY_LEVELS, valid):
                if ok == "1" and level not in active:
                    seat.choices.append(Action(
                        "trade_subsidy", (goods, side, level)))
            if active and can_clear:
                seat.choices.append(Action(
                    "trade_subsidy", (goods, side, "None")))
            subsidies.append({"goods": goods, "side": side, "active": active})
    seat.status["trade_subsidies"] = subsidies
    bankruptcy = data.get("cc_finance", [])
    if len(bankruptcy) == 1 and bankruptcy[0].split("|")[:1] == ["1"]:
        seat.choices.append(Action("declare_bankruptcy", ()))
    seat.status["can_declare_bankruptcy"] = bool(
        bankruptcy and bankruptcy[0].split("|")[:1] == ["1"])


def scan(b, turn, seat):
    tag = seat.tag
    y, m = map(int, turn.date.split(".")[:2])
    gate = local(tag, y, m)
    ig_gate = and_(gate, REFORM_TAB)
    reform = "ReformGovernment."
    interest = state("cc_ig_flags", and_(ig_gate, "ReformGovernment.GetCountry.IsLocalPlayer"),
        [emit("cc_ig_flags|", _cat(bit(reform + "HasMadeAnyChanges"),
            bit("IsValid(" + reform + "Confirm)"),
            bit("ShouldAskConfirmation(" + reform + "Confirm)"),
            reform + "GetCountry.GetTagName", "GetPlayer.GetTagName",
            bit("GetVariableSystem.Exists('reform_government')")))], .08)
    interest += context(local_country(), model("Country.AccessAllInterestGroups",
        state("cc_ig_groups", and_(ig_gate, "InterestGroup.GetCountry.IsLocalPlayer"),
            [emit("cc_ig_groups|", _cat("InterestGroup.GetNameNoFormatting",
                bit("InterestGroup.IsInGovernment"),
                bit("InterestGroup.GetParty.IsValid")))], .10)))
    interest += model(reform + "GetAllStagedInterestGroups",
        state("cc_ig_staged", and_(ig_gate, "ReformGovernment.GetCountry.IsLocalPlayer"),
            [emit("cc_ig_staged|", "InterestGroup.GetNameNoFormatting")], .10))
    interest += model(reform + "GetIndependentPotentialInterestGroups",
        state("cc_ig_potential", and_(ig_gate, "ReformGovernment.GetCountry.IsLocalPlayer"),
            [emit("cc_ig_potential|", "InterestGroup.GetNameNoFormatting")], .10))
    interest += model(reform + "GetIndependentStagedInterestGroups",
        state("cc_ig_staged_independent",
              and_(ig_gate, "ReformGovernment.GetCountry.IsLocalPlayer"),
              [emit("cc_ig_staged_independent|",
                    "InterestGroup.GetNameNoFormatting")], .10))
    rows = _reform_run(b, tag, y, m, interest, delay=1.0)
    body = _character_body(model("Character.GetInteractions",
        state("cc_char", gate, [emit("cc_char|", _character_row())], .10)))
    body += model("Country.GetDecisions",
        state("cc_decision", and_(gate, "Country.IsLocalPlayer"),
            [emit("cc_decision|", _cat("Decision.GetName", INDEX,
                bit("IsValid(" + DECISION + ")"),
                bit("ShouldAskConfirmation(" + DECISION + ")"),
                bit("GetPlayer.IsIgnoringDecision(Decision.Self)")))], .10))
    body += model("Country.AccessActiveJournalEntries",
        model("JournalEntry.GetScriptedButtons",
            state("cc_journal", and_(gate, STANDARD, MANUAL),
                [emit("cc_journal|", _cat(KEY, INSTANCE, INDEX,
                    "ScriptedButton.GetName",
                    bit(and_("ScriptedButton.IsPossible", "Not(ScriptedButton.IsOnCooldown)",
                             "IsValid(" + BUTTON + ")")),
                    bit("ShouldAskConfirmation(" + BUTTON + ")"),
                    bit("ScriptedButton.IsSelected")))], .10)))
    goods_fields = ["Goods.GetKey"]
    for side in TRADE_SIDES:
        goods_fields.extend(bit(f"Country.Has{side}Subventions{level}(Goods.Self)")
                            for level in SUBSIDY_LEVELS)
        goods_fields.extend(bit(f"IsValid(Country.Set{side}Subventions{level}(Goods.Self))")
                            for level in SUBSIDY_LEVELS)
        goods_fields.append(bit(f"IsValid(Country.Set{side}TariffsNone(Goods.Self))"))
    body += context("Country.GetCapital.GetMarket", model("Market.GetGoodsSortedByBalance",
        state("cc_goods", gate, [emit("cc_goods|", _cat(*goods_fields))], .10)))
    body += state("cc_finance", and_(gate, "Country.IsLocalPlayer"),
        [emit("cc_finance|", _cat(bit("IsValid(Country.DeclareBankruptcy)"),
                                  bit("ShouldAskConfirmation(Country.DeclareBankruptcy)")))], .10)
    rows += b.run(context(local_country(), body), gate, delay=1.1, timeout=30)
    _scan_choices(rows, seat)
    window = _confirmation_read(b, tag, y, m)
    if window is not None:
        seat.choices.append(Action("confirm_popup_yes", (window["description"],)))
        seat.choices.append(Action("confirm_popup_no", (window["description"],)))
    seat.status["civic_confirmation"] = window


def _group_read(b, tag, y, m):
    gate = and_(local(tag, y, m), REFORM_TAB)
    body = model("ReformGovernment.GetAllStagedInterestGroups",
        state("cc_ig_read", and_(gate, "ReformGovernment.GetCountry.IsLocalPlayer"),
            [emit("cc_ig_read|", "InterestGroup.GetNameNoFormatting")], .14))
    rows = _reform_run(b, tag, y, m, body, delay=.8)
    return sorted(_rows(rows, "cc_ig_read|"))


def _reform_run(b, tag, y, m, body, delay=.9, interactive=False):
    """Run inside the same reform-government panel context as the retail UI."""
    from . import config
    gate = local(tag, y, m)
    path = config.GAME / "gui" / REFORM_PANEL if config.GAME is not None else None
    if path is None or not path.exists():
        if interactive:
            return False
        return b.run(context(local_country(), body), gate, delay=delay, timeout=30)
    source = path.read_text("utf-8-sig")
    if source.count(REFORM_MARKER) != 1:
        raise RuntimeError("Politics reform panel version changed")
    opening = state("cc_ig_open", gate,
        ["InformationPanelBar.OpenPanelTabDontToggle('politics','interest_groups')"], .08)
    if interactive:
        mode = "GetVariableSystem.Exists('reform_government')"
        owned = "GetVariableSystem.Exists('cc_ig_reform_mode')"
        ready = "GetVariableSystem.Exists('cc_ig_reform_ready')"
        clean = and_(gate, REFORM_TAB, mode, owned,
                     "Not(ReformGovernment.HasMadeAnyChanges)")
        setup = state("cc_ig_reset_ready", clean,
                      ["GetVariableSystem.Clear('cc_ig_reform_ready')"], .04)
        setup += state(
            "cc_ig_mode_open",
            and_(gate, REFORM_TAB,
                 "Or(Not(" + mode + "),Or(Not(" + owned + "),"
                 "Not(ReformGovernment.HasMadeAnyChanges)))"),
            ["ReformGovernment.Reset",
             "GetVariableSystem.Set('reform_government','yes')",
             "GetVariableSystem.Set('cc_ig_reform_mode','owned')"], .08)
        setup += state(
            "cc_ig_mode_ready", and_(gate, REFORM_TAB, mode, owned, "Not(" + ready + ")"),
            ["GetVariableSystem.Set('cc_ig_reform_ready','yes')"], .45)
        body = setup + body
    panel = source.replace(REFORM_MARKER, REFORM_MARKER + "\n" + body, 1)
    closing = state("cc_ig_close", and_(gate, REFORM_TAB),
        ["InformationPanelBar.ClosePanel"], delay + .35)
    return b.run(opening + closing, gate, delay=delay + .65, timeout=max(30, delay + 10),
                 panels={REFORM_PANEL: panel})


def _close_reform_session(b, tag, y, m):
    """Leave government reform mode after a terminal action, matching the retail exit."""
    gate = local(tag, y, m)
    cleanup = state(
        "cc_ig_mode_close", gate,
        ["GetVariableSystem.Clear('reform_government')",
         "GetVariableSystem.Clear('cc_ig_reform_mode')",
         "GetVariableSystem.Clear('cc_ig_reform_ready')",
         "GetVariableSystem.Clear('cc_ig_confirm_pending')"], .08)
    b.run(context(local_country(), cleanup), gate, delay=.45, timeout=20)


def _government_read(b, tag, y, m):
    gate = local(tag, y, m)
    body = context(local_country(), model("Country.AccessAllInterestGroups",
        state("cc_gov_read", and_(gate, "InterestGroup.GetCountry.IsLocalPlayer",
                                 "InterestGroup.IsInGovernment"),
              [emit("cc_gov_read|", "InterestGroup.GetNameNoFormatting")], .12)))
    rows = b.run(context(local_country(), body), gate, delay=.8, timeout=30)
    return sorted(_rows(rows, "cc_gov_read|"))


def _result(kind, called, verified=None, before=None, after=None, **extra):
    out = {"kind": kind, "called": bool(called), "verified": verified,
           "before": before, "after": after}
    out.update(extra)
    return out


def _interest_run(b, tag, y, m, kind, args):
    gate = and_(local(tag, y, m), REFORM_TAB)
    reform = "ReformGovernment."
    mode = "GetVariableSystem.Exists('reform_government')"
    ready = "GetVariableSystem.Exists('cc_ig_reform_ready')"
    before = _group_read(b, tag, y, m)
    if kind in ("interest_group_stage", "interest_group_unstage"):
        name = args[0]
        staging = kind == "interest_group_stage"
        method = "StageInterestGroup" if staging else "UnstageInterestGroup"
        cmd = reform + method + "(InterestGroup.AccessSelf)"
        guard = and_(gate, mode, ready, "ReformGovernment.GetCountry.IsLocalPlayer",
                     "InterestGroup.GetCountry.IsLocalPlayer",
                     _eq("InterestGroup.GetNameNoFormatting", name),
                     "Not(InterestGroup.GetParty.IsValid)",
                     "Not(InterestGroup.IsInsurrectionary)")
        source = reform + ("GetIndependentPotentialInterestGroups" if staging
                           else "GetIndependentStagedInterestGroups")
        body = model(source,
            state("cc_ig_do", and_(guard, _eq("InterestGroup.GetNameNoFormatting", name)),
                  [cmd, emit("cc_ig_done|", atom(kind))], .14))
        called = sum(row == "cc_ig_done|" + kind
                     for row in _reform_run(
                         b, tag, y, m, body, delay=.8, interactive=True))
        after = _group_read(b, tag, y, m)
        wanted = name not in before if staging else name in before
        ok = (name in after) == staging
        return _result(kind, called, ok and wanted, before, after, group=name)

    cmd = reform + ("Reset" if kind == "interest_group_reset" else "Confirm")
    ready_guard = and_(gate, mode, ready,
                       "ReformGovernment.GetCountry.IsLocalPlayer")
    if kind == "interest_group_commit":
        ready_guard = and_(ready_guard, "IsValid(" + cmd + ")")
    if kind == "interest_group_commit":
        allow_ask = bool(args and args[0])
        ready_guard = and_(ready_guard, "ReformGovernment.HasMadeAnyChanges")
        if not allow_ask:
            ready_guard = and_(ready_guard,
                               "Not(ShouldAskConfirmation(" + cmd + "))")
    if kind == "interest_group_reset":
        calls = [cmd]
    elif args and args[0]:
        calls = ["GetVariableSystem.Set('cc_ig_confirm_pending','1')",
                 "PopupManager.AskConfirmation(" + cmd + ")"]
    else:
        calls = ["Execute(" + cmd + ")"]
    scan = state("cc_ig_do", ready_guard,
                 [emit("cc_ig_done|", atom(kind)), *calls], .18)
    rows = _reform_run(
        b, tag, y, m, scan, delay=.9, interactive=True)
    called = any(row == "cc_ig_done|" + kind for row in rows)
    confirmation = bool(kind == "interest_group_commit" and args and args[0])
    if confirmation:
        after = _group_read(b, tag, y, m)
        verified = None
    elif kind == "interest_group_reset":
        after = _group_read(b, tag, y, m)
        actual = _government_read(b, tag, y, m)
        verified = called and before != after and after == actual
        _close_reform_session(b, tag, y, m)
    elif kind == "interest_group_commit":
        after = _government_read(b, tag, y, m)
        verified = called and bool(before) and after == before
        _close_reform_session(b, tag, y, m)
    else:
        after = _group_read(b, tag, y, m)
        verified = False
    return _result(kind, called, verified, before, after,
                   confirmation_requested=confirmation)


def _character_row():
    character = "Character."
    interaction = "CharacterInteraction."
    return _cat(character + "GetIDString", character + "GetFullNameNoFormatting",
                INDEX,
                interaction + "GetName",
                bit(interaction + "IsCommandValid(Character.Self)"))


def _character_body(inner):
    """Attach the same interaction model to every confirmed seat-local source."""
    return (context("Country.GetRuler", inner)
            + model("Country.AccessAllInterestGroups",
                    context("InterestGroup.GetLeader", inner))
            + model("Country.AccessGenerals", inner))


def _character_rows(rows, prefix):
    out = []
    for value in _rows(rows, prefix + "|"):
        fields = value.split("|")
        if len(fields) == 5 and re.fullmatch(r"[0-9]+", fields[2]):
            out.append({"id": fields[0], "name": fields[1], "index": int(fields[2]),
                        "interaction": fields[3], "valid": fields[4] == "1"})
    return out


def _characters_read(b, tag, y, m):
    gate = local(tag, y, m)
    inner = model("Character.GetInteractions",
        state("cc_char", gate, [emit("cc_char|", _character_row())], .10))
    body = _character_body(inner)
    rows = b.run(context(local_country(), body), gate, delay=.9, timeout=30)
    unique = {}
    for row in _character_rows(rows, "cc_char"):
        unique[row["id"], row["index"]] = row
    return list(unique.values())


@_register("interest_group_stage")
def _interest_stage(b, tag, y, m, args):
    return _interest_run(b, tag, y, m, "interest_group_stage", args)


@_register("interest_group_unstage")
def _interest_unstage(b, tag, y, m, args):
    return _interest_run(b, tag, y, m, "interest_group_unstage", args)


@_register("interest_group_reset")
def _interest_reset(b, tag, y, m, args):
    return _interest_run(b, tag, y, m, "interest_group_reset", args)


@_register("interest_group_commit")
def _interest_commit(b, tag, y, m, args):
    return _interest_run(b, tag, y, m, "interest_group_commit", args)


@_register("character_interact")
def _character_interact(b, tag, y, m, args):
    character_id, index = str(args[0]), int(args[1])
    interaction_name = str(args[2]) if len(args) > 2 else None
    gate = local(tag, y, m)
    before = _characters_read(b, tag, y, m)
    match = and_(gate,
                 _eq("Character.GetIDString", character_id),
                 _eq_index(index),
                 "CharacterInteraction.IsCommandValid(Character.Self)")
    if interaction_name is not None:
        match = and_(match,
                     _eq("CharacterInteraction.GetName", interaction_name))
    inner = model("Character.GetInteractions",
        state("cc_char_do", match,
            [emit("cc_char_done|", atom(character_id + "|" + str(index))),
             "CharacterInteraction.ExecuteCommand(Character.Self)"], .14))
    body = _character_body(inner)
    rows = b.run(context(local_country(), body), gate, delay=.9, timeout=30)
    called = any(row == "cc_char_done|" + character_id + "|" + str(index)
                 for row in rows)
    after = _characters_read(b, tag, y, m)
    known = any(row["id"] == character_id and row["index"] == index
                and row["valid"] for row in before)
    current = any(row["id"] == character_id and row["index"] == index
                  and row["valid"] for row in after)
    return _result("character_interact", called, known and not current, before, after,
                   character_id=character_id, index=index,
                   interaction=interaction_name)


def _control_identity(kind, args):
    if kind == "decision_take":
        name, index = args[:2]
        return and_(_eq("Decision.GetName", name), _eq_index(index)), "Decision"
    if kind == "journal_button":
        key, name, instance, index = args[:4]
        return and_(_eq(KEY, key), _eq("ScriptedButton.GetName", name),
                    _eq(INSTANCE, instance), _eq_index(index)), "JournalEntry"
    raise ValueError("unknown civic control " + kind)


def _control_wrap(kind, inner):
    if kind == "decision_take":
        return model("Country.GetDecisions", inner)
    return model("Country.AccessActiveJournalEntries",
                 model("JournalEntry.GetScriptedButtons", inner))


def _confirmation_read(b, tag, y, m, *, bind=False):
    """Observe the ordinary confirmation currently covering the paused player."""
    from . import confirmation
    if confirmation.config.GAME is None:
        return None
    gate = local(tag, y, m)
    ticket = "cc_confirm_" + stamp()
    prefix = tag + "|desk_help|" + ticket + "|"
    binding = None
    if bind:
        binding = ("cc_confirm_desc_" + ticket, "cc_confirm_armed_" + ticket)
    panels = confirmation._panel(ticket, prefix, gate, False, bind=binding)
    rows = b.run("", gate, .80, timeout=30, panels=panels)
    present = any(row.startswith(prefix) for row in rows)
    if not present:
        return None
    values = confirmation._read(
        rows, prefix, confirmation.FIELDS.keys(),
        duplicate_fields=confirmation.FIELDS)
    values["ticket"] = ticket
    return values


def _confirmation_answer(b, tag, y, m, args):
    kind, description = args[0], args[1]
    gate = local(tag, y, m)
    from . import confirmation
    before = _confirmation_read(b, tag, y, m, bind=True)
    if before is None:
        return _result(kind, False, False, None, None)
    ticket = before["ticket"]
    desc_key, marker_key = (
        "cc_confirm_desc_" + ticket, "cc_confirm_armed_" + ticket)

    def clear_binding():
        b.run(state("cc_confirm_clear", gate, [
            "GetVariableSystem.Clear(" + atom(marker_key) + ")",
            "GetVariableSystem.Clear(" + atom(desc_key) + ")"], .04),
            gate, delay=.35, timeout=20, report=False)

    if before["description"] != description:
        clear_binding()
        return _result(kind, False, False, before, before,
                       reason="confirmation_changed")
    base = and_(
        gate,
        "GetVariableSystem.HasValue(" + atom(marker_key) + ",'armed')",
        "EqualTo_string(ConfirmationWindow.GetDesc,"
        "GetVariableSystem.Get(" + atom(desc_key) + "))",
    )
    parts = []
    if kind == "confirm_popup_yes" and before["required"] and not before["checked"]:
        parts.append(state("cc_confirm_tick", base,
                           ["ConfirmationWindow.ToggleRequiredCheckbox"], .08))
        ready_guard = and_(base, "ConfirmationWindow.CanConfirm")
    elif kind == "confirm_popup_yes":
        ready_guard = and_(base, "ConfirmationWindow.CanConfirm")
    else:
        ready_guard = base
    call = ("PopupManager.AnswerYes(ConfirmationWindow.Self)" if kind == "confirm_popup_yes"
            else "PopupManager.AnswerNo(ConfirmationWindow.Self)")
    parts.append(state("cc_confirm_answer", ready_guard,
                       ["GetVariableSystem.Clear(" + atom(marker_key) + ")",
                        "GetVariableSystem.Clear(" + atom(desc_key) + ")",
                        emit("cc_confirm_done|", atom(kind)), call], .32))
    panels = confirmation._panel(
        ticket, tag + "|desk_help|" + ticket + "|", gate, False,
        extra="".join(parts))
    # ConfirmationWindow is available only inside the stock popup data context.
    # Keep the outer start/end guard free of popup fields so the batch can finish.
    rows = b.run("", gate, delay=.90, timeout=30, panels=panels)
    called = any(row == "cc_confirm_done|" + kind for row in rows)
    if not called:
        clear_binding()
    after = _confirmation_read(b, tag, y, m)
    if called and after is None:
        cleanup = state("cc_confirm_reform_cleanup", gate,
                        ["GetVariableSystem.Clear('cc_ig_confirm_pending')"], .08)
        if kind == "confirm_popup_yes":
            cleanup += state("cc_confirm_reform_close",
                             and_(gate, "GetVariableSystem.Exists('reform_government')"),
                             ["GetVariableSystem.Clear('reform_government')",
                              "GetVariableSystem.Clear('cc_ig_reform_mode')"], .08)
        b.run(context(local_country(), cleanup), gate, delay=.4, timeout=20)
    return _result(kind, called, called and after is None,
                   before, after, description=description)


def _subsidy_rows(b, tag, y, m, prefix, include_valid=False):
    gate = local(tag, y, m)
    fields = ["Goods.GetKey"]
    for side in TRADE_SIDES:
        fields.extend(bit(f"Country.Has{side}Subventions{level}(Goods.Self)")
                      for level in SUBSIDY_LEVELS)
        if include_valid:
            fields.extend(bit(f"IsValid(Country.Set{side}Subventions{level}(Goods.Self))")
                          for level in SUBSIDY_LEVELS)
            fields.append(bit(f"IsValid(Country.Set{side}TariffsNone(Goods.Self))"))
    body = context("Country.GetCapital.GetMarket", model("Market.GetGoodsSortedByBalance",
        state(prefix, gate, [emit(prefix + "|", _cat(*fields))], .10)))
    rows = b.run(context(local_country(), body), gate, delay=.85, timeout=30)
    out = []
    for row in rows:
        value = row.split("|", 1)[-1]
        fields = value.split("|")
        if len(fields) != 7:
            continue
        out.append({"goods": fields[0], "Export": fields[1:4], "Import": fields[4:7]})
    return out


def _subsidy_state(rows, goods, side, level=None):
    row = next((item for item in rows if item["goods"] == goods), None)
    if row is None:
        return None
    active = row[side]
    if level is None:
        return active
    if level == "None":
        return not any(value == "1" for value in active)
    return active[SUBSIDY_LEVELS.index(level)] == "1"


def _control_read(b, tag, y, m, kind):
    gate = local(tag, y, m)
    if kind == "decision_take":
        row = _cat("Decision.GetName", INDEX, bit("IsValid(" + DECISION + ")"))
        inner = model("Country.GetDecisions",
            state("cc_ctl_read", and_(gate, "Country.IsLocalPlayer"),
                  [emit("cc_ctl_read|", row)], .10))
    else:
        row = _cat(KEY, INSTANCE, INDEX, "ScriptedButton.GetName",
                   bit("IsValid(" + BUTTON + ")"))
        inner = model("Country.AccessActiveJournalEntries",
            model("JournalEntry.GetScriptedButtons",
                state("cc_ctl_read", and_(gate, STANDARD, MANUAL),
                      [emit("cc_ctl_read|", row)], .10)))
    rows = b.run(context(local_country(), inner), gate, delay=.75, timeout=30)
    return rows


def _control_has(rows, kind, args):
    for row in rows:
        fields = row.split("|", 1)[-1].split("|")
        if kind == "decision_take":
            if len(fields) == 3 and fields[:2] == [args[0], str(args[1])] and fields[2] == "1":
                return True
        elif (len(fields) == 5 and fields[:4] ==
              [args[0], args[2], str(args[3]), args[1]] and fields[4] == "1"):
            return True
    return False


def _control_run(b, tag, y, m, kind, args):
    asks = bool(args[-1])
    cmd = DECISION if kind == "decision_take" else BUTTON
    identity, _ = _control_identity(kind, args)
    gate = local(tag, y, m)
    if kind == "journal_button":
        identity = and_(identity, MANUAL, "ScriptedButton.IsPossible",
                        "Not(ScriptedButton.IsOnCooldown)")
    guard = and_(gate, identity, "IsValid(" + cmd + ")")
    if asks:
        guard = and_(guard, "ShouldAskConfirmation(" + cmd + ")")
        action = "PopupManager.AskConfirmation(" + cmd + ")"
    else:
        guard = and_(guard, "Not(ShouldAskConfirmation(" + cmd + "))")
        action = "Execute(" + cmd + ")"
    before = _control_read(b, tag, y, m, kind)
    inner = _control_wrap(kind,
        state("cc_ctl_do", guard,
              [emit("cc_ctl_done|", atom(kind)), action], .16))
    rows = b.run(context(local_country(), inner), gate, delay=.90, timeout=30)
    called = any(row == "cc_ctl_done|" + kind for row in rows)
    after = _control_read(b, tag, y, m, kind)
    verified = None if asks else (called and not _control_has(after, kind, args))
    return _result(kind, called, verified, before, after,
                   confirmation_requested=asks)


@_register("decision_take")
def _decision_take(b, tag, y, m, args):
    return _control_run(b, tag, y, m, "decision_take", args)


@_register("journal_button")
def _journal_button(b, tag, y, m, args):
    return _control_run(b, tag, y, m, "journal_button", args)


@_register("trade_subsidy")
def _trade_subsidy(b, tag, y, m, args):
    goods, side, level = args
    if side not in TRADE_SIDES or level not in ("None", *SUBSIDY_LEVELS):
        raise ValueError("invalid trade subsidy direction or level")
    before = _subsidy_rows(b, tag, y, m, "cc_trade_before")
    if level == "None":
        method = side + "TariffsNone"
        active = [f"Country.Has{side}Subventions{item}(Goods.Self)"
                  for item in SUBSIDY_LEVELS]
    else:
        method = side + "Subventions" + level
        active = ["Not(Country.Has" + side + "Subventions" + level + "(Goods.Self))"]
    command = "Country.Set" + method + "(Goods.Self)"
    gate = local(tag, y, m)
    guard = and_(gate, "Goods.HasMarketContext",
                 "Goods.GetMarket.IsSame(Country.GetCapital.GetMarket)",
                 _eq("Goods.GetKey", goods), "IsValid(" + command + ")", *active)
    body = context("Country.GetCapital.GetMarket", model("Market.GetGoodsSortedByBalance",
        state("cc_trade_do", guard,
              [emit("cc_trade_done|", atom(goods)),
               "Execute(" + command + ")"], .14)))
    rows = b.run(context(local_country(), body), gate, delay=.85, timeout=30)
    called = any(row == "cc_trade_done|" + goods for row in rows)
    after = _subsidy_rows(b, tag, y, m, "cc_trade_after")
    current = _subsidy_state(after, goods, side, level)
    return _result("trade_subsidy", called, current is True,
                   before, after, goods=goods, side=side, level=level)


@_register("declare_bankruptcy")
def _declare_bankruptcy(b, tag, y, m, args):
    gate = local(tag, y, m)
    command = "Country.DeclareBankruptcy"
    def read_valid():
        rows = b.run(gate + state("cc_bankrupt_read", gate,
                                  [emit("cc_bankrupt_read|", bit("IsValid(" + command + ")"))],
                                  .08), gate, delay=.65, timeout=30)
        return any(row == "cc_bankrupt_read|1" for row in rows)
    before = read_valid()
    direct = state("cc_bankrupt_direct",
        and_(gate, "IsValid(" + command + ")",
             "Not(ShouldAskConfirmation(" + command + "))"),
        [emit("cc_bankrupt_done|", atom("direct")), "Execute(" + command + ")"], .12)
    asked = state("cc_bankrupt_ask",
        and_(gate, "IsValid(" + command + ")",
             "ShouldAskConfirmation(" + command + ")"),
        [emit("cc_bankrupt_done|", atom("ask")),
         "PopupManager.AskConfirmation(" + command + ")"], .12)
    rows = b.run(direct + asked, gate, delay=.85, timeout=30)
    markers = [row.split("|", 1)[1] for row in rows if row.startswith("cc_bankrupt_done|")]
    confirmation = "ask" in markers
    called = bool(markers)
    after = read_valid()
    return _result("declare_bankruptcy", called,
                   None if confirmation else (called and not after),
                   before, after, confirmation_requested=confirmation)


@_register("confirm_popup_yes")
def _confirm_popup_yes(b, tag, y, m, args):
    return _confirmation_answer(b, tag, y, m, ("confirm_popup_yes", *args))


@_register("confirm_popup_no")
def _confirm_popup_no(b, tag, y, m, args):
    return _confirmation_answer(b, tag, y, m, ("confirm_popup_no", *args))


def execute(b, tag, date, action):
    fn = _executors.get(action.kind)
    if fn is None:
        raise ValueError("unknown civic control " + action.kind)
    y, m = map(int, date.split(".")[:2])
    return fn(b, tag, y, m, action.args)


def group(action):
    kind, args = action.kind, action.args
    if kind in ("interest_group_stage", "interest_group_unstage"):
        return ("government_ig", args[0])
    if kind in ("interest_group_reset", "interest_group_commit"):
        return ("government",)
    if kind == "character_interact":
        return ("character", args[0], args[1])
    if kind == "decision_take":
        return ("decision", args[0], args[1])
    if kind == "journal_button":
        return ("journal", args[0], args[2], args[3])
    if kind in ("confirm_popup_yes", "confirm_popup_no"):
        return ("confirmation", args[0])
    if kind == "trade_subsidy":
        return ("trade_subsidy", args[0], args[1])
    if kind == "declare_bankruptcy":
        return ("bankruptcy",)
    return None
