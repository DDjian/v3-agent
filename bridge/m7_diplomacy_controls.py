"""Parameter-aware diplomatic controls backed by the stock 1.15.3 GUI.

The older control groups cover zero-input actions.  This group opens the same
draft panels as the game, enumerates their live choices, and verifies a
command from a fresh read:

* state-targeted diplomatic plays and return-state plays;
* state- and goods-assisted war goals;
* state, goods, and monetary treaty articles;
* general diplomatic actions that require one or two states.

An emitted marker only proves that a stock callback ran.  A result is verified
only when an independently read play, war goal, pending proposal, or enforced
treaty changes with the selected country, type, and parameters.  GUI model
indices are used solely to join child rows within one read and never enter a
difference fingerprint.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import os
import re

from . import config
from . import foreign_controls as legacy
from .actions import Action, local, local_country
from .engine import and_, atom, context, emit, model, state

PLAYS = legacy.PLAYS
OVERVIEW = "diplomatic_overview.gui"
POPUPS = "popups.gui"
TREATY = "treaty_draft_panel.gui"
WARGOAL = "add_wargoal_panel.gui"
RIGHT_CLICK = "right_click_menu.gui"
HUD = "ingame_hud.gui"
TOPFRONTEND = "topfrontend.gui"

KINDS = frozenset({
    "play_start_state", "play_start_return_state",
    "wargoal_add_state", "wargoal_add_goods",
    "treaty_send_state", "treaty_send_goods", "treaty_send_money",
    "foreign_action_first_state", "foreign_action_second_state",
    "foreign_action_two_states",
})

_GOAL_COLLECTIONS = (
    ("initiator_primary", "DiplomaticPlay.GetInitiatorPrimaryWarGoals"),
    ("target_primary", "DiplomaticPlay.GetTargetPrimaryWarGoals"),
    ("initiator_secondary", "DiplomaticPlay.GetInitiatorSecondaryWarGoals"),
    ("target_secondary", "DiplomaticPlay.GetTargetSecondaryWarGoals"),
)
_TREATY_SIDES = {
    "mutual": (
        "TreatyDraft.GetPotentialMutualAgreements",
        "TreatyDraft.GetSelectedMutualAgreements",
        "TreatyDraft.GetLeftCountry",
    ),
    "offer": (
        "TreatyDraft.GetPotentialOffers",
        "TreatyDraft.GetSelectedOffers",
        "TreatyDraft.GetLeftCountry",
    ),
    "demand": (
        "TreatyDraft.GetPotentialDemands",
        "TreatyDraft.GetSelectedDemands",
        "TreatyDraft.GetRightCountry",
    ),
}


def _or(*parts):
    if not parts:
        return "no"
    value = parts[0]
    for part in parts[1:]:
        value = "Or(" + value + "," + part + ")"
    return value


def _cat(*fields):
    return legacy._cat(*fields)


def _bit(expr):
    return legacy._bit(expr)


def _eq_str(expr, value):
    return legacy._eq_str(expr, value)


def _eq_int(expr, value):
    return legacy._eq_int(expr, value)


def _milli(expr):
    return ("ToString_int32(FixedPointToInt(Multiply_CFixedPoint(" + expr
            + ",'(CFixedPoint)1000')))")


def _fixed_literal(milli):
    if isinstance(milli, bool) or not isinstance(milli, int) or milli < 0:
        raise ValueError("invalid fixed-point quantity")
    return f"(CFixedPoint){milli // 1000}.{milli % 1000:03d}"


def _rows(rows, prefix):
    return [row[len(prefix):] for row in rows if row.startswith(prefix)]


def _marker(rows, name):
    return sum(row == name + "|1" for row in rows) == 1


def _display(value, limit=100):
    return legacy._display(str(value).replace("|", "/"), limit)


def _fingerprint(*parts):
    return legacy._fingerprint(*parts)


def _result(kind, called, verified, before=None, after=None, **extra):
    return legacy._result(kind, called, verified, before, after, **extra)


def _int_id(value, label):
    text = str(value)
    if not re.fullmatch(r"[0-9]{1,10}", text):
        raise ValueError("invalid " + label)
    number = int(text)
    if number >= 4294967295:
        raise ValueError("invalid " + label)
    return str(number)


def _int(value, label):
    return int(_int_id(value, label))


def _atom_arg(value, label):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("invalid " + label)
    text = str(value)
    try:
        atom(text)
    except ValueError as exc:
        raise ValueError("invalid " + label) from exc
    return text


def _safe_arg(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    if not isinstance(value, str) or not (1 <= len(value) <= 200):
        return False
    return not re.search(r"[|\x00-\x1f\x7f]", value)


def _add(seat, kind, *args, seen=None):
    if not all(_safe_arg(value) for value in args):
        return
    choice = Action(kind, tuple(args))
    if seen is not None:
        if choice in seen:
            return
        seen.add(choice)
    elif choice in seat.choices:
        return
    seat.choices.append(choice)


def _bits(value, length, label):
    if len(value) != length or set(value) - {"0", "1"}:
        raise ValueError("bad " + label)
    return [item == "1" for item in value]


def _read_panel(name):
    if config.GAME is None:
        raise ValueError("游戏 GUI 目录未配置，无法绑定 " + name)
    path = config.GAME / "gui" / name
    if not path.is_file():
        raise ValueError("缺少原版 GUI 文件: " + str(path))
    return path.read_text("utf-8-sig")


def _insert_after_line(source, marker, body, label):
    if source.count(marker) != 1:
        raise ValueError(label + " 原版绑定不唯一: " + marker)
    start = source.index(marker)
    end = source.find("\n", start)
    if end < 0:
        raise ValueError(label + " 原版绑定缺少换行")
    return source[:end + 1] + body + "\n" + source[end + 1:]


def _panel_body(name, marker, body, label):
    return _insert_after_line(_read_panel(name), marker, body, label)


def _overview(body):
    return _panel_body(
        OVERVIEW, 'name = "diplomatic_overview_panel"', body, "外交总览",
    )


def _popup(name, body):
    return _panel_body(
        POPUPS, 'name = "' + name + '"', body, "原版弹窗 " + name,
    )


def _treaty_panel(body):
    return _panel_body(
        TREATY, 'datacontext = "[TreatyDraftPanel.GetDraft]"', body, "条约草案",
    )


def _wargoal_panel(body):
    return _panel_body(
        WARGOAL,
        'datacontext = "[AddWarGoalPanel.AccessDiplomaticPlay]"',
        body,
        "战争目标草案",
    )


def _right_click_panel(body, *, both_menus=False):
    # Keep the existing right-menu binding for war goals.  Parameterized
    # treaties can also open the left menu for demands/mutual agreements.
    right = 'name = "article_input_right_click_menu_right"'
    left = 'name = "article_input_right_click_menu_left"'
    source = _read_panel(RIGHT_CLICK)
    if source.count(right) != 1:
        raise ValueError("条约/战争目标输入菜单 原版绑定不唯一: " + right)
    markers = (right, left) if both_menus else (right,)
    for marker in markers:
        source = _insert_after_line(
            source, marker, body, "条约/战争目标输入菜单")
    return source


def _hud_panel(body):
    return _panel_body(HUD, 'name = "ingame_hud"', body, "游戏 HUD")


def _topfrontend_panel(body):
    return _panel_body(
        TOPFRONTEND, 'name = "topfrontend"', body, "顶栏来函",
    )


def _panels(**parts):
    out = {}
    if parts.get("overview") is not None:
        out[OVERVIEW] = _overview(parts["overview"])
    if parts.get("play_popup") is not None:
        out[POPUPS] = _popup("diplomatic_play_confirmation",
                             parts["play_popup"])
    elif parts.get("action_popup") is not None:
        out[POPUPS] = _popup("diplomatic_action_window",
                             parts["action_popup"])
    if parts.get("treaty") is not None:
        out[TREATY] = _treaty_panel(parts["treaty"])
    if parts.get("wargoal") is not None:
        out[WARGOAL] = _wargoal_panel(parts["wargoal"])
    if parts.get("right_click") is not None:
        out[RIGHT_CLICK] = _right_click_panel(
            parts["right_click"],
            both_menus=bool(parts.get("right_click_both")),
        )
    if parts.get("hud") is not None:
        out[HUD] = _hud_panel(parts["hud"])
    if parts.get("topfrontend"):
        out[TOPFRONTEND] = _topfrontend_panel(parts["topfrontend"])
    return out


def _open_overview(gate):
    return state(
        "m7d_open_overview",
        gate,
        ["InformationPanelBar.OpenPanelTabDontToggle('diplomatic_overview','default')"],
        .06,
    )


def _close_panel(prefix, gate, delay=1.70):
    return state(
        prefix + "_close",
        gate,
        ["InformationPanelBar.ClosePanel"],
        delay,
    )


# ---------------------------------------------------------------------------
# World inventory.  Countries, states, plays, and actions all come from the
# live overview rather than a partner allow-list.
# ---------------------------------------------------------------------------

def _world_body(gate, *, states=False, plays=False, returns=False,
                actions=False, signable=False):
    body = state(
        "m7w_self",
        and_(gate, "Country.IsValid", "Country.IsLocalPlayer"),
        [emit("m7w_self|", _cat(
            "Country.GetIDString",
            "Country.GetTagName",
            "ToString_int32(GetDataModelSize(DiplomaticOverviewPanel.GetCountries))",
        ))],
        .06,
    )
    country = state(
        "m7w_country",
        gate,
        [emit("m7w_country|", _cat(
            "Country.GetIDString",
            "Country.GetTagName",
            "Country.GetNameNoFormatting",
            _bit(local_country() + ".CanSignTreatyWith(Country.Self)"),
        ))],
        .10,
    )
    if states:
        country += state(
            "m7w_state_head",
            gate,
            [emit("m7w_state_head|", _cat(
                "Country.GetIDString",
                "ToString_int32(GetDataModelSize(Country.AccessStates))",
            ))],
            .12,
        )
        state_body = state(
            "m7w_state",
            gate,
            [emit("m7w_state|", _cat(
                "State.GetCountry.GetIDString",
                "State.GetCountry.GetTagName",
                "State.GetIDString",
                "State.GetNameNoFormatting",
            ))],
            .16,
        )
        if plays or returns:
            state_body += state(
                "m7w_state_count",
                gate,
                [emit("m7w_state_count|", _cat(
                    "State.GetCountry.GetIDString",
                    "State.GetIDString",
                    "ToString_int32(GetDataModelSize(State.GetPotentialDiploPlays))",
                    "ToString_int32(GetDataModelSize("
                    "State.GetReturnStateToSubjectCandidates))",
                ))],
                .18,
            )
        if plays:
            command = "DiplomaticPlayType.GetStartCommandState(GetPlayer,State.Self)"
            state_body += model(
                "State.GetPotentialDiploPlays",
                state(
                    "m7w_state_play",
                    gate,
                    [emit("m7w_state_play|", _cat(
                        "State.GetCountry.GetIDString",
                        "State.GetCountry.GetTagName",
                        "State.GetIDString",
                        "State.GetNameNoFormatting",
                        "DiplomaticPlayType.GetTooltipTag",
                        "DiplomaticPlayType.GetName",
                        _bit(and_(
                            "State.IsValid",
                            "IsValid(" + command + ")",
                        )),
                    ))],
                    .22,
                ),
            )
        if returns:
            play_type = "GetDiplomaticPlayType('dp_return_state_to_subject')"
            command = (
                play_type + ".GetStartCommandStateWithDefinition(GetPlayer,"
                "State.Self,Country.GetDefinition)"
            )
            state_body += model(
                "State.GetReturnStateToSubjectCandidates",
                state(
                    "m7w_return_play",
                    gate,
                    [emit("m7w_return_play|", _cat(
                        "State.GetCountry.GetIDString",
                        "State.GetCountry.GetTagName",
                        "State.GetIDString",
                        "State.GetNameNoFormatting",
                        "Country.GetIDString",
                        "Country.GetTagName",
                        "Country.GetDefinition.GetNameDef",
                        "Country.GetNameNoFormatting",
                        play_type + ".GetTooltipTag",
                        play_type + ".GetName",
                        _bit(and_(
                            "State.IsValid",
                            "Country.IsValid",
                            "IsValid(" + command + ")",
                        )),
                    ))],
                    .22,
                ),
            )
        country += model("Country.AccessStates", state_body)
    if actions:
        a = "DiplomaticAction."
        action_flags = legacy._concat([
            _bit(a + "GetType.CanSelectFirstState"),
            _bit(a + "GetType.CanSelectSecondState"),
            _bit(a + "GetType.MustSelectFirstState"),
            _bit(a + "GetType.MustSelectSecondState"),
            _bit("IsValid(" + a + "ExecuteAction)"),
            _bit(a + "IsActivePact"),
            _bit(a + "RequiresApproval"),
            _bit(a + "RequiresConfirmation"),
            _bit("ShouldAskConfirmation(" + a + "ExecuteAction)"),
            _bit(a + "HasIncompleteTargetData"),
            _bit(a + "ViolatesSovereignty"),
            _bit("IsValid(" + a + "ExecuteAction)"),
        ])
        country += state(
            "m7w_action_head",
            gate,
            [emit("m7w_action_head|", _cat(
                "Country.GetIDString",
                "ToString_int32(GetDataModelSize(Country.GetAllGeneralDiploActions))",
            ))],
            .24,
        )
        # Non-state actions may have no target scope. Count them without
        # promoting optional country fields into the emitted flag.
        relevant = and_(a + "GetType.CanSelectAnyState", a + "GetFirstCountry.IsValid",
                        a + "GetSecondCountry.IsValid")
        country += model(
            "Country.GetAllGeneralDiploActions",
            state(
                "m7w_action_skip", and_(gate, "Not(" + relevant + ")"),
                [emit("m7w_action_skip|", "Country.GetIDString")], .26,
            ) + state(
                "m7w_action",
                and_(gate, "Country.IsValid", relevant),
                [emit("m7w_action|", _cat(
                    "Country.GetIDString",
                    a + "GetType.GetKey",
                    a + "GetType.GetNameNoFormatting",
                    a + "GetFirstCountry.GetIDString",
                    a + "GetFirstCountry.GetTagName",
                    a + "GetSecondCountry.GetIDString",
                    a + "GetSecondCountry.GetTagName",
                    action_flags,
                ))],
                .26,
            ),
        )
    return body + model("DiplomaticOverviewPanel.GetCountries", country)


def _read_world(b, tag, y, m, *, states=False, plays=False, returns=False,
                actions=False, signable=False):
    if (plays or returns) and not states:
        raise ValueError("state play scan requires states=True")
    gate = local(tag, y, m)
    panel = _world_body(
        gate, states=states, plays=plays, returns=returns,
        actions=actions, signable=signable,
    )
    body = _open_overview(gate) + _close_panel("m7w", gate, 1.72)
    rows = b.run(
        context(local_country(), body),
        gate,
        delay=2.15,
        timeout=45,
        panels=_panels(overview=panel),
    )
    self_rows = _rows(rows, "m7w_self|")
    if len(self_rows) != 1:
        raise ValueError("missing local country identity")
    p = self_rows[0].split("|", 2)
    if len(p) != 3:
        raise ValueError("bad local country row")
    self_id, self_tag, country_count = (
        _int_id(p[0], "self country id"), p[1], _int(p[2], "country count"))
    if self_tag != tag:
        raise ValueError("local country changed during diplomacy scan")

    raw_countries = _rows(rows, "m7w_country|")
    if len(raw_countries) != country_count:
        raise ValueError("incomplete countries in diplomacy scan")
    countries = []
    by_id = {}
    for value in raw_countries:
        p = value.split("|", 3)
        if len(p) != 4 or len(p[3]) != 1 or p[3] not in ("0", "1"):
            raise ValueError("bad country row")
        cid = _int_id(p[0], "country id")
        row = {
            "id": cid,
            "tag": p[1],
            "name": _display(p[2]),
            "signable": p[3] == "1",
        }
        if cid in by_id:
            raise ValueError("duplicate country id")
        by_id[cid] = row
        countries.append(row)

    states_out = []
    state_meta = {}
    if states:
        heads = {}
        for value in _rows(rows, "m7w_state_head|"):
            p = value.split("|", 1)
            if len(p) != 2:
                raise ValueError("bad state count row")
            cid = _int_id(p[0], "state owner id")
            if cid in heads:
                raise ValueError("duplicate state count row")
            heads[cid] = _int(p[1], "state count")
        if set(heads) != set(by_id):
            raise ValueError("state count rows do not cover countries")
        raw_states = _rows(rows, "m7w_state|")
        if sum(heads.values()) != len(raw_states):
            raise ValueError("incomplete states in diplomacy scan")
        seen_states = set()
        for value in raw_states:
            p = value.split("|", 3)
            if len(p) != 4:
                raise ValueError("bad state row")
            owner_id = _int_id(p[0], "state owner id")
            sid = _int_id(p[2], "state id")
            if sid in seen_states:
                raise ValueError("duplicate state id")
            seen_states.add(sid)
            states_out.append({
                "owner_id": owner_id, "owner_tag": p[1],
                "state_id": sid, "state": _display(p[3]),
            })
        if plays or returns:
            meta = {}
            for value in _rows(rows, "m7w_state_count|"):
                p = value.split("|", 3)
                if len(p) != 4:
                    raise ValueError("bad state child count")
                key = (_int_id(p[0], "state owner"),
                       _int_id(p[1], "state id"))
                if key in meta:
                    raise ValueError("duplicate state child count")
                meta[key] = (
                    _int(p[2], "play count"),
                    _int(p[3], "return count"),
                )
            state_keys = {
                (row["owner_id"], row["state_id"]) for row in states_out
            }
            if set(meta) != state_keys:
                raise ValueError("state count rows do not cover states")
            state_meta = meta

    state_plays = []
    if plays:
        raw = _rows(rows, "m7w_state_play|")
        expected = sum(counts[0] for counts in state_meta.values())
        if len(raw) != expected:
            raise ValueError("incomplete state diplomatic play scan")
        for value in raw:
            p = value.split("|", 6)
            if len(p) != 7 or p[6] not in ("0", "1"):
                raise ValueError("bad state play row")
            if p[6] == "0":
                continue
            state_plays.append({
                "owner_id": _int_id(p[0], "state play owner"),
                "owner_tag": p[1],
                "state_id": _int_id(p[2], "state play id"),
                "state": _display(p[3]),
                "play_key": _atom_arg(p[4], "diplomatic play key"),
                "play": _display(p[5]),
            })

    return_plays = []
    if returns:
        raw = _rows(rows, "m7w_return_play|")
        expected = sum(counts[1] for counts in state_meta.values())
        if len(raw) != expected:
            raise ValueError("incomplete return-state play scan")
        for value in raw:
            p = value.split("|", 10)
            if len(p) != 11 or p[10] not in ("0", "1"):
                raise ValueError("bad return-state play row")
            if p[10] == "0":
                continue
            return_plays.append({
                "owner_id": _int_id(p[0], "return play owner"),
                "owner_tag": p[1],
                "state_id": _int_id(p[2], "return play state"),
                "state": _display(p[3]),
                "subject_id": _int_id(p[4], "return play subject"),
                "subject_tag": p[5],
                "subject_definition": _atom_arg(
                    p[6], "return-state country definition"),
                "subject": _display(p[7]),
                "play_key": _atom_arg(p[8], "return play key"),
                "play": _display(p[9]),
            })

    action_rows = []
    if actions:
        action_heads = {}
        for value in _rows(rows, "m7w_action_head|"):
            p = value.split("|", 1)
            if len(p) != 2:
                raise ValueError("bad action count row")
            scope = _int_id(p[0], "action scope")
            if scope in action_heads:
                raise ValueError("duplicate action count row")
            action_heads[scope] = _int(p[1], "action count")
        if set(action_heads) != set(by_id):
            raise ValueError("action count rows do not cover countries")
        raw = _rows(rows, "m7w_action|")
        action_counts = Counter()
        skip_counts = Counter(_rows(rows, "m7w_action_skip|"))
        all_actions = []
        for value in raw:
            p = value.split("|", 7)
            if len(p) != 8:
                raise ValueError("bad general diplomatic action row")
            scope_id = _int_id(p[0], "action scope country")
            flags = _bits(p[7], 12, "general action flags")
            action = {
                "scope_country_id": scope_id,
                "type": _atom_arg(p[1], "diplomatic action type"),
                "name": _display(p[2]),
                "first_id": _int_id(p[3], "action first country"),
                "first_tag": p[4],
                "second_id": _int_id(p[5], "action second country"),
                "second_tag": p[6],
                "can_first": flags[0], "can_second": flags[1],
                "must_first": flags[2], "must_second": flags[3],
                "valid": flags[4], "active": flags[5],
                "approval": flags[6], "confirm": flags[7],
                "ask": flags[8], "incomplete": flags[9],
                "violates_sovereignty": flags[10],
                "can_open": flags[11],
            }
            all_actions.append(action)
            action_counts[scope_id] += 1
        emitted_counts = Counter(skip_counts)
        emitted_counts.update(action_counts)
        if set(emitted_counts) - set(action_heads) or any(
                emitted_counts[scope] != count
                for scope, count in action_heads.items()):
            raise ValueError("incomplete general diplomatic action scan")
        action_rows = [
            row for row in all_actions
            if row["scope_country_id"] == row["second_id"]
            and row["first_id"] == self_id
            and row["first_tag"] == self_tag
        ]

    return {
        "self_id": self_id,
        "self_tag": self_tag,
        "countries": countries,
        "countries_by_id": by_id,
        "states": states_out,
        "state_plays": state_plays,
        "return_plays": return_plays,
        "actions": action_rows,
    }


# ---------------------------------------------------------------------------
# Active plays, war goals, and proposals.  Each reader emits explicit counts so
# a missing or partial read can never look like an empty collection.
# ---------------------------------------------------------------------------

def _play_fp(initiator_id, target_id, start, play_key):
    return _fingerprint("play", initiator_id, target_id, start, play_key)


def _read_active_plays(b, tag, y, m):
    gate = local(tag, y, m)
    p = "DiplomaticPlay."
    fields = _cat(
        p + "GetInitiator.GetIDString", p + "GetInitiator.GetTagName",
        p + "GetTarget.GetIDString", p + "GetTarget.GetTagName",
        p + "GetStartDate", p + "GetDiplomaticPlayType.GetTooltipTag",
        p + "GetDiplomaticPlayType.GetName", p + "GetName",
        _bit(p + "CanAddWarGoal(GetPlayer.Self)"),
    )
    body = state(
        "m7p_count",
        gate,
        [emit("m7p_count|",
              "ToString_int32(GetDataModelSize(" + PLAYS + "))")],
        .06,
    )
    body += model(
        PLAYS,
        state("m7p_row", gate, [emit("m7p_row|", fields)], .12),
    )
    rows = b.run(context(local_country(), body), gate, delay=1.05, timeout=24)
    raw = _rows(rows, "m7p_row|")
    counts = _rows(rows, "m7p_count|")
    if len(counts) != 1 or _int(counts[0], "active play count") != len(raw):
        raise ValueError("incomplete active diplomatic play read")
    out = []
    seen = set()
    for value in raw:
        p = value.split("|", 8)
        if len(p) != 9 or p[8] not in ("0", "1"):
            raise ValueError("bad active diplomatic play row")
        row = {
            "initiator_id": _int_id(p[0], "play initiator"),
            "initiator": p[1],
            "target_id": _int_id(p[2], "play target"),
            "target": p[3],
            "start": p[4],
            "play_key": _atom_arg(p[5], "play type"),
            "play": _display(p[6]),
            "name": _display(p[7]),
            "can_add_wargoal": p[8] == "1",
        }
        row["fingerprint"] = _play_fp(
            row["initiator_id"], row["target_id"], row["start"],
            row["play_key"])
        if row["fingerprint"] in seen:
            raise ValueError("duplicate active diplomatic play identity")
        seen.add(row["fingerprint"])
        out.append(row)
    return out


def _goal_expr():
    return "WarGoal."


def _goal_base_fields(collection):
    w = _goal_expr()
    return _cat(
        atom(collection),
        "DiplomaticPlay.GetInitiator.GetIDString",
        "DiplomaticPlay.GetTarget.GetIDString",
        "DiplomaticPlay.GetStartDate",
        "DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag",
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
        w + "GetHolder.GetIDString",
        w + "GetHolder.GetTagName",
        w + "GetType.GetNameNoFormatting",
        w + "GetNameNoFormatting",
        _bit(w + "HoldsArticle"),
    )


def _goal_collection_body(gate, collection, source):
    w = _goal_expr()
    art = w + "GetArticleDraft."
    ident = _cat(
        atom(collection),
        "DiplomaticPlay.GetInitiator.GetIDString",
        "DiplomaticPlay.GetTarget.GetIDString",
        "DiplomaticPlay.GetStartDate",
        "DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag",
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
    )
    body = state(
        "m7g_goal",
        and_(gate, w + "IsValid"),
        [emit("m7g_goal|", _goal_base_fields(collection))],
        .10,
    )
    body += state(
        "m7g_goal_target",
        and_(gate, w + "IsValid", w + "GetTarget.IsValid"),
        [emit("m7g_goal_target|", _cat(
            ident,
            w + "GetTarget.GetIDString",
            w + "GetTarget.GetTagName",
        ))],
        .12,
    )
    # GetTargetState needs a nested datacontext; chaining .GetIDString directly
    # triggers the non-const promote error logged in 01_play_round1_read.json.
    body += context(
        "WarGoal.GetTargetState",
        state(
            "m7g_goal_target_state",
            and_(gate, "State.IsValid"),
            [emit("m7g_goal_target_state|", _cat(
                ident, "State.GetIDString"))],
            .14,
        ),
    )
    flags = legacy._concat([
        _bit(art + "RequiresInput('state')"),
        _bit(art + "RequiresInput('goods')"),
        _bit(art + "HasType('goods_transfer')"),
        _bit(art + "HasType('money_transfer')"),
        _bit(art + "HasType('bankroll')"),
        _bit(art + "HasType('acquire_monopoly_for_company')"),
    ])
    body += state(
        "m7g_goal_article",
        and_(gate, w + "IsValid", w + "HoldsArticle"),
        [emit("m7g_goal_article|", _cat(
            ident,
            art + "GetArticleType.GetTooltipTag",
            _milli(art + "GetQuantity"),
            flags,
        ))],
        .15,
    )
    # A child datacontext is instantiated even when its trigger is false, so
    # non-article WarGoals would evaluate empty ArticleDraft/State/Goods scopes.
    # Chain only after HoldsArticle and the concrete input flag have passed;
    # State.GetID and Goods.GetKey are the const-safe verification identifiers.
    body += state(
        "m7g_goal_state",
        and_(
            gate, w + "IsValid", w + "HoldsArticle",
            art + "RequiresInput('state')",
            art + "GetState.IsValid",
        ),
        [emit("m7g_goal_state|", _cat(
            ident, "ToString_int32(" + art + "GetState.GetID)"))],
        .18,
    )
    body += state(
        "m7g_goal_goods",
        and_(
            gate, w + "IsValid", w + "HoldsArticle",
            _or(art + "RequiresInput('goods')",
                art + "HasType('goods_transfer')"),
            art + "GetGoods.IsValid",
        ),
        [emit("m7g_goal_goods|", _cat(
            ident, art + "GetGoods.GetKey"))],
        .18,
    )
    return model(source, body)


def _goal_fp(row):
    article = row.get("article_type")
    if article is None:
        return _fingerprint(
            "goal", row["play_fp"], row["collection"], row["holder_id"],
            row["target_id"], row["type_key"], None, row.get("target_state_id"),
            None, None, None, None, None, len(row.get("flags") or ""),
        )
    return _fingerprint(
        "goal", row["play_fp"], row["collection"], row["holder_id"],
        row["target_id"], row["type_key"], article,
        row.get("target_state_id"), row.get("state_id"),
        row.get("goods_key"), row.get("company_fp"),
        row.get("building_key"), row.get("quantity_milli"),
        row.get("flags"),
    )


def _goal_semantic_fp(row):
    """Fingerprint a demand without its side-specific collection."""
    return _fingerprint(
        "goal-demand", row["play_fp"], row["holder_id"], row["target_id"],
        row["type_key"], row.get("article_type"), row.get("target_state_id"),
        row.get("state_id"), row.get("goods_key"), row.get("company_fp"),
        row.get("building_key"), row.get("quantity_milli"),
        row.get("flags"),
    )


def _read_play_goals(b, tag, y, m):
    gate = local(tag, y, m)
    count_body = ""
    for collection, source in _GOAL_COLLECTIONS:
        count_body += state(
            "m7g_count",
            and_(gate, "DiplomaticPlay.IsValid"),
            [emit("m7g_count|", _cat(
                "DiplomaticPlay.GetInitiator.GetIDString",
                "DiplomaticPlay.GetTarget.GetIDString",
                "DiplomaticPlay.GetStartDate",
                "DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag",
                atom(collection),
                "ToString_int32(GetDataModelSize(" + source + "))",
            ))],
            .08,
        )
    body = model(PLAYS, count_body)
    for collection, source in _GOAL_COLLECTIONS:
        body += model(PLAYS, _goal_collection_body(gate, collection, source))
    rows = b.run(context(local_country(), body), gate, delay=1.25, timeout=32)
    raw = _rows(rows, "m7g_goal|")
    counts = {}
    for value in _rows(rows, "m7g_count|"):
        p = value.split("|", 5)
        if len(p) != 6:
            raise ValueError("bad war goal count row")
        key = (
            _play_fp(_int_id(p[0], "goal initiator"),
                     _int_id(p[1], "goal target"), p[2],
                     _atom_arg(p[3], "goal play type")),
            _atom_arg(p[4], "goal collection"),
        )
        if key in counts:
            raise ValueError("duplicate war goal count")
        counts[key] = _int(p[5], "war goal count")
    raw_keys = Counter()
    records = {}
    for value in _rows(rows, "m7g_goal|"):
        p = value.split("|", 10)
        if len(p) != 11 or p[10] not in ("0", "1"):
            raise ValueError("bad war goal row")
        slot = _int_id(p[5], "goal slot")
        play_fp = _play_fp(
            _int_id(p[1], "goal initiator"),
            _int_id(p[2], "goal target"),
            p[3],
            _atom_arg(p[4], "goal play type"),
        )
        collection = _atom_arg(p[0], "goal collection")
        ident = (collection, play_fp, slot)
        if ident in records:
            raise ValueError("duplicate war goal slot")
        holder_id = _int_id(p[6], "war goal holder")
        raw_name = p[9]
        records[ident] = {
            "collection": collection,
            "play_fp": play_fp,
            "slot": slot,
            "holder_id": holder_id,
            "holder_tag": p[7],
            "target_id": None,
            "target_tag": None,
            "type_key": _atom_arg(p[8], "war goal type"),
            "raw_name": raw_name,
            "name": _display(raw_name),
            "holds_article": p[10] == "1",
            "target_state_id": None,
            "article_type": None,
            "quantity_milli": None,
            "flags": None,
            "state_id": None,
            "state": None,
            "state_owner_id": None,
            "goods_key": None,
            "goods": None,
            "company_fp": None,
            "company": None,
            "building_key": None,
            "building": None,
        }
        raw_keys[(play_fp, collection)] += 1
    for key, count in counts.items():
        if raw_keys.get(key, 0) != count:
            raise ValueError("war goal rows do not match play counts")
    if set(raw_keys) - set(counts):
        raise ValueError("war goal rows without play counts")
    for value in _rows(rows, "m7g_goal_target|"):
        p = value.split("|", 7)
        if len(p) != 8:
            raise ValueError("bad war goal target value")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records or records[ident]["target_id"] is not None:
            raise ValueError("unmapped or duplicate war goal target")
        records[ident]["target_id"] = _int_id(p[6], "war goal target")
        records[ident]["target_tag"] = p[7]
    for value in _rows(rows, "m7g_goal_target_state|"):
        p = value.split("|", 6)
        if len(p) != 7:
            raise ValueError("bad war goal target-state value")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records:
            raise ValueError("unmapped war goal target-state value")
        records[ident]["target_state_id"] = _int_id(p[6], "target state")
    for value in _rows(rows, "m7g_goal_article|"):
        p = value.split("|", 8)
        if len(p) != 9:
            raise ValueError("bad war goal article row")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records or records[ident]["article_type"] is not None:
            raise ValueError("unmapped or duplicate war goal article")
        records[ident]["article_type"] = _atom_arg(p[6], "war goal article")
        records[ident]["quantity_milli"] = _int(p[7], "war goal quantity")
        records[ident]["flags"] = _bits(p[8], 6, "war goal article flags")
    for value in _rows(rows, "m7g_goal_state|"):
        p = value.split("|", 8)
        if len(p) not in (7, 9):
            raise ValueError("bad war goal state input")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records or records[ident]["state_id"] is not None:
            raise ValueError("unmapped or duplicate war goal state input")
        records[ident]["state_id"] = _int_id(p[6], "war goal state")
        if len(p) == 9:
            records[ident].update({
                "state": _display(p[7]),
                "state_owner_id": _int_id(p[8], "war goal state owner"),
            })
    for value in _rows(rows, "m7g_goal_goods|"):
        p = value.split("|", 7)
        if len(p) not in (7, 8):
            raise ValueError("bad war goal goods input")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records or records[ident]["goods_key"] is not None:
            raise ValueError("unmapped or duplicate war goal goods input")
        records[ident]["goods_key"] = _atom_arg(p[6], "war goal goods")
        if len(p) == 8:
            records[ident]["goods"] = _display(p[7])
    for value in _rows(rows, "m7g_goal_company|"):
        p = value.split("|", 9)
        if len(p) != 10:
            raise ValueError("bad war goal company input")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records:
            raise ValueError("unmapped war goal company input")
        records[ident].update({
            "company_fp": _fingerprint(
                p[6], _int_id(p[7], "company country"),
                _int_id(p[8], "company state"), p[9]),
            "company": _display(p[9]),
        })
    for value in _rows(rows, "m7g_goal_building|"):
        p = value.split("|", 7)
        if len(p) != 8:
            raise ValueError("bad war goal building input")
        ident = (p[0], _play_fp(
            _int_id(p[1], "goal initiator"), _int_id(p[2], "goal target"),
            p[3], _atom_arg(p[4], "goal play type")), p[5])
        if ident not in records:
            raise ValueError("unmapped war goal building input")
        records[ident].update({
            "building_key": _atom_arg(p[6], "war goal building"),
            "building": _display(p[7]),
        })
    out = []
    for row in records.values():
        flags = row["flags"]
        if row["holds_article"] != (flags is not None):
            raise ValueError("war goal article does not match HoldsArticle")
        if (row["state_id"] is not None) != bool(flags and flags[0]):
            raise ValueError("war goal state input does not match article")
        if (row["goods_key"] is not None) != bool(flags and (flags[1] or flags[2])):
            raise ValueError("war goal goods input does not match article")
        row["fingerprint"] = _goal_fp(row)
        row["semantic_fingerprint"] = _goal_semantic_fp(row)
        out.append(row)
    return out


def _treaty_reader_fields():
    t = "Treaty."
    return [
        t + "GetFirstCountry.GetIDString",
        t + "GetFirstCountry.GetTagName",
        t + "GetSecondCountry.GetIDString",
        t + "GetSecondCountry.GetTagName",
        t + "GetStartDate",
        "ToString_int32(" + t + "GetBindingDays)",
        _bit(t + "IsDraft"),
        _bit(t + "IsEnforced"),
        "ToString_int32(GetDataModelSize(" + t + "GetAllArticles))",
        t + "GetNameNoFormatting",
    ]


def _article_base_fields():
    a = "Article."
    return [
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
        a + "GetFirstOrSourceCountry.GetIDString",
        a + "GetSecondOrTargetCountry.GetIDString",
        a + "GetArticleType.GetNameNoFormatting",
        a + "GetNameNoFormatting",
        _milli(a + "GetQuantity"),
        "Concatenate6(" + ",".join((
            _bit(a + "RequiresInput('state')"),
            _bit(a + "RequiresInput('goods')"),
            _bit(a + "HasType('goods_transfer')"),
            _bit(a + "HasType('money_transfer')"),
            _bit(a + "HasType('bankroll')"),
            _bit(a + "HasType('acquire_monopoly_for_company')"),
        )) + ")",
    ]


def _article_rows(gate, prefix, parent_fields):
    a = "Article."
    idx = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
    body = state(
        prefix,
        gate,
        [emit(prefix + "|", _cat(*parent_fields, *_article_base_fields()))],
        .22,
    )
    # Chained Article.GetState.GetIDString / Article.GetCompany.GetState fail
    # the non-const promote (error.1.log 13:57:53); enter each datacontext.
    body += context(
        "Article.GetState",
        state(
            prefix + "_state",
            and_(gate, "State.IsValid"),
            [emit(prefix + "_state|", _cat(
                *parent_fields, idx, "State.GetIDString"))],
            .24,
        ),
    )
    body += context(
        "Article.GetGoods",
        state(
            prefix + "_goods",
            and_(gate, "Goods.IsValid"),
            [emit(prefix + "_goods|", _cat(
                *parent_fields, idx, "Goods.GetKey"))],
            .26,
        ),
    )
    body += context(
        "Article.GetCompany",
        context(
            "Company.GetState",
            state(
                prefix + "_company",
                and_(gate, "Company.IsValid", "State.IsValid"),
                [emit(prefix + "_company|", _cat(
                    *parent_fields, idx,
                    "Company.GetCompanyType.GetKey",
                    "Company.GetCountry.GetIDString",
                    "State.GetIDString",
                    "Company.GetNameNoFormatting"))],
                .28,
            ),
        ),
    )
    body += context(
        "Article.GetBuildingType",
        state(
            prefix + "_building",
            and_(gate, "Article.HasType('acquire_monopoly_for_company')"),
            [emit(prefix + "_building|", _cat(
                *parent_fields, idx, "BuildingType.GetKey"))],
            .30,
        ),
    )
    return body


def _proposal_article_parent_fields():
    p, t = "Proposal.", "Treaty."
    return [
        p + "GetActor.GetIDString", p + "GetRecipient.GetIDString",
        "Select_CString(" + p + "GetTreaty.IsValid,"
        + p + "GetTreaty.GetNameNoFormatting," + p + "GetToolTip)",
        t + "GetFirstCountry.GetIDString", t + "GetSecondCountry.GetIDString",
        t + "GetStartDate", "ToString_int32(" + t + "GetBindingDays)",
        t + "GetNameNoFormatting",
        "ToString_int32(GetDataModelSize(" + t + "GetAllArticles))",
    ]


def _enforced_article_parent_fields():
    t = "Treaty."
    return [
        t + "GetFirstCountry.GetIDString", t + "GetSecondCountry.GetIDString",
        t + "GetStartDate", "ToString_int32(" + t + "GetBindingDays)",
        t + "GetNameNoFormatting",
        "ToString_int32(GetDataModelSize(" + t + "GetAllArticles))",
    ]


def _draft_article_parent_fields():
    return _enforced_article_parent_fields()


def _proposal_body(gate):
    p = "Proposal."
    a = "DiplomaticAction."
    t = "Treaty."
    idx = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
    count_state = state(
        "m7q_count",
        gate,
        [emit("m7q_count|",
              "ToString_int32(GetDataModelSize(TopFrontend.AccessProposals))")],
        .06,
    )
    body = state(
        "m7q_proposal",
        gate,
        [emit("m7q_proposal|", _cat(
            idx,
            p + "GetActor.GetIDString", p + "GetActor.GetTagName",
            p + "GetRecipient.GetIDString", p + "GetRecipient.GetTagName",
            "Select_CString(" + p + "GetTreaty.IsValid,"
            + p + "GetTreaty.GetNameNoFormatting," + p + "GetToolTip)",
        ))],
        .10,
    )
    action_expr = "Proposal.GetDiplomaticAction"
    action_common = [
        p + "GetActor.GetIDString", p + "GetRecipient.GetIDString",
        "Proposal.GetDiplomaticAction.GetType.GetKey",
        "Proposal.GetDiplomaticAction.GetFirstCountry.GetIDString",
        "Proposal.GetDiplomaticAction.GetSecondCountry.GetIDString",
    ]
    action = context(
        action_expr,
        state(
            "m7q_action",
            and_(
                gate,
                _or(
                    "IsValid(" + action_expr + ".AcceptActionProposal)",
                    "IsValid(" + action_expr + ".DeclineActionProposal)",
                ),
            ),
            [emit("m7q_action|", _cat(
                idx,
                a + "GetType.GetKey",
                a + "GetType.GetNameNoFormatting",
                a + "GetFirstCountry.GetIDString",
                a + "GetFirstCountry.GetTagName",
                a + "GetSecondCountry.GetIDString",
                a + "GetSecondCountry.GetTagName",
            ))],
            .14,
        )
        # Direct DiplomaticAction.GetFirstState.GetIDString fails non-const
        # promote (topfrontend.gui 60/66); read through nested State contexts.
        + context(
            "DiplomaticAction.GetFirstState",
            state(
                "m7q_action_first_state",
                and_(gate, "State.IsValid"),
                [emit("m7q_action_first_state|", _cat(
                    *action_common, "State.GetIDString"))],
                .16,
            ),
        )
        + context(
            "DiplomaticAction.GetSecondState",
            state(
                "m7q_action_second_state",
                and_(gate, "State.IsValid"),
                [emit("m7q_action_second_state|", _cat(
                    *action_common, "State.GetIDString"))],
                .16,
            ),
        ),
    )
    # Treaty data functions need an actual Treaty datacontext (topfrontend
    # otherwise reports: No context supplied ... wanted type 'Treaty').
    treaty = context(
        "Proposal.GetTreaty",
        state(
            "m7q_treaty",
            and_(gate, "Treaty.IsValid"),
            [emit("m7q_treaty|", _cat(
                idx, *_treaty_reader_fields(),
            ))],
            .18,
        )
        + model(
            "Treaty.GetAllArticles",
            _article_rows(
                gate, "m7q_article",
                _proposal_article_parent_fields(),
            ),
        ),
    )
    return count_state + model(
        "TopFrontend.AccessProposals",
        body + action + treaty,
    )


def _parse_article_base(value, label="article"):
    p = value.split("|", 6)
    if len(p) != 7:
        raise ValueError("bad treaty " + label + " row")
    article_type = _display(p[3])
    return {
        "index": _int_id(p[0], label + " index"),
        "first_id": _int_id(p[1], "article first"),
        "second_id": _int_id(p[2], "article second"),
        "type": article_type,
        "type_name": article_type,
        "name": _display(p[4]),
        "quantity_milli": _int(p[5], "article quantity"),
        "state_id": None,
        "goods_key": None,
        "company_key": None,
        "company_country_id": None,
        "company_state_id": None,
        "company_fp": None,
        "company": None,
        "building_key": None,
        "flags": _bits(p[6], 6, "article flags"),
    }


def _split_article_row(value, parent_width, label):
    p = value.split("|", parent_width)
    if len(p) != parent_width + 1:
        raise ValueError("bad " + label + " parent row")
    parent = tuple(p[:parent_width])
    article_index, sep, tail = p[parent_width].partition("|")
    if not sep:
        raise ValueError("bad " + label + " index row")
    return parent, _int(article_index, label + " index"), tail


def _apply_article_optional(article, kind, value, label):
    p = value.split("|")
    if kind == "state":
        if len(p) != 1:
            raise ValueError("bad " + label + " state")
        article["state_id"] = _int_id(p[0], label + " state")
    elif kind == "goods":
        if len(p) != 1:
            raise ValueError("bad " + label + " goods")
        article["goods_key"] = _atom_arg(p[0], label + " goods")
    elif kind == "company":
        if len(p) != 4:
            raise ValueError("bad " + label + " company")
        company_key = _atom_arg(p[0], label + " company type")
        company_country = _int_id(p[1], label + " company country")
        company_state = _int_id(p[2], label + " company state")
        article.update({
            "company_key": company_key,
            "company_country_id": company_country,
            "company_state_id": company_state,
            "company_fp": _fingerprint(
                company_key, company_country, company_state),
            "company": _display(p[3]),
        })
    elif kind == "building":
        if len(p) != 1:
            raise ValueError("bad " + label + " building")
        article["building_key"] = _atom_arg(p[0], label + " building")
    else:
        raise ValueError("unknown article field " + kind)


def _read_proposals(b, tag, y, m):
    gate = local(tag, y, m)
    body = _proposal_body(gate)
    rows = b.run(
        context(local_country(), state("m7q_wait", gate, [], .64)),
        gate,
        delay=1.05,
        timeout=24,
        panels=_panels(topfrontend=body),
    )
    counts = _rows(rows, "m7q_count|")
    raw = _rows(rows, "m7q_proposal|")
    if len(counts) != 1 or _int(counts[0], "proposal count") != len(raw):
        raise ValueError("incomplete proposal read")
    proposals = {}
    for value in raw:
        p = value.split("|", 5)
        if len(p) != 6:
            raise ValueError("bad proposal row")
        slot = _int_id(p[0], "proposal slot")
        if slot in proposals:
            raise ValueError("duplicate proposal slot")
        proposals[slot] = {
            "slot": slot,
            "actor_id": _int_id(p[1], "proposal actor"),
            "actor_tag": p[2],
            "recipient_id": _int_id(p[3], "proposal recipient"),
            "recipient_tag": p[4],
            "raw_name": p[5],
            "name": _display(p[5]),
            "action": None,
            "treaty": None,
            "articles": [],
            "ambiguous": False,
        }
    actions_by_signature = defaultdict(list)
    for value in _rows(rows, "m7q_action|"):
        p = value.split("|", 6)
        if len(p) != 7:
            raise ValueError("bad action proposal row")
        slot = _int_id(p[0], "proposal slot")
        if slot not in proposals or proposals[slot]["action"] is not None:
            raise ValueError("unmapped or duplicate action proposal")
        action = {
            "type": _atom_arg(p[1], "proposal action type"),
            "name": _display(p[2]),
            "first_id": _int_id(p[3], "proposal action first"),
            "first_tag": p[4],
            "second_id": _int_id(p[5], "proposal action second"),
            "second_tag": p[6],
            "first_state_id": None,
            "second_state_id": None,
        }
        proposals[slot]["action"] = action
        actions_by_signature[(
            str(proposals[slot]["actor_id"]),
            str(proposals[slot]["recipient_id"]),
            action["type"], str(action["first_id"]), str(action["second_id"]),
        )].append(slot)
    for suffix, field in (
            ("m7q_action_first_state", "first_state_id"),
            ("m7q_action_second_state", "second_state_id")):
        for value in _rows(rows, suffix + "|"):
            p = value.split("|", 5)
            if len(p) != 6:
                raise ValueError("bad action proposal state row")
            signature = (p[0], p[1], _atom_arg(p[2], "action state type"),
                         str(_int_id(p[3], "action state first")),
                         str(_int_id(p[4], "action state second")))
            matches = actions_by_signature.get(signature, ())
            if not matches:
                raise ValueError("action proposal state has no proposal")
            if len(matches) != 1:
                continue
            action = proposals[matches[0]]["action"]
            if action[field] is not None:
                raise ValueError("duplicate action proposal state")
            action[field] = _int_id(p[5], "action proposal state")
    treaty_slots = set()
    article_totals = {}
    parent_map = defaultdict(list)
    parent_key_by_slot = {}
    for value in _rows(rows, "m7q_treaty|"):
        p = value.split("|", 10)
        if len(p) != 11:
            raise ValueError("bad treaty proposal row")
        slot = _int_id(p[0], "proposal slot")
        if slot not in proposals or slot in treaty_slots:
            raise ValueError("unmapped or duplicate treaty proposal")
        treaty_slots.add(slot)
        article_totals[slot] = _int(p[9], "proposal treaty article count")
        proposals[slot]["treaty"] = {
            "first_id": _int_id(p[1], "treaty first"),
            "first_tag": p[2],
            "second_id": _int_id(p[3], "treaty second"),
            "second_tag": p[4],
            "start": p[5],
            "binding": _int(p[6], "treaty binding"),
            "draft": p[7] == "1",
            "enforced": p[8] == "1",
            "raw_name": p[10],
            "name": _display(p[10]),
        }
    for slot in treaty_slots:
        row = proposals[slot]
        treaty = row["treaty"]
        parent = (
            str(row["actor_id"]), str(row["recipient_id"]), row["raw_name"],
            str(treaty["first_id"]), str(treaty["second_id"]),
            treaty["start"], str(treaty["binding"]), treaty["raw_name"],
            str(article_totals[slot]),
        )
        parent_map[parent].append(slot)
        parent_key_by_slot[slot] = parent

    articles = defaultdict(dict)
    ambiguous_bases = Counter()
    pending_optional = []
    for value in _rows(rows, "m7q_article|"):
        parent, index, tail = _split_article_row(
            value, 9, "proposal article")
        slots = parent_map.get(parent, ())
        if not slots:
            raise ValueError("proposal article has no parent treaty")
        article = _parse_article_base(str(index) + "|" + tail, "proposal")
        if len(slots) != 1:
            ambiguous_bases[parent] += 1
            continue
        slot = slots[0]
        if index in articles[slot]:
            raise ValueError("duplicate proposal article index")
        articles[slot][index] = article
    for suffix, kind in (
            ("m7q_article_state", "state"),
            ("m7q_article_goods", "goods"),
            ("m7q_article_company", "company"),
            ("m7q_article_building", "building")):
        for value in _rows(rows, suffix + "|"):
            parent, index, tail = _split_article_row(
                value, 9, "proposal article " + kind)
            slots = parent_map.get(parent, ())
            if not slots:
                raise ValueError("proposal article field has no parent treaty")
            if len(slots) == 1:
                pending_optional.append(
                    (slots[0], index, kind, tail))
    for slot, count in article_totals.items():
        parent = parent_key_by_slot[slot]
        slots = parent_map[parent]
        if len(slots) != 1:
            proposals[slot]["ambiguous"] = True
            if ambiguous_bases[parent] != sum(
                    article_totals[item] for item in slots):
                raise ValueError("incomplete ambiguous proposal articles")
            continue
        if set(articles[slot]) != set(range(count)):
            raise ValueError("incomplete proposal treaty articles")
        proposals[slot]["articles"] = [
            articles[slot][index] for index in range(count)]
    seen_optional = set()
    for slot, index, kind, tail in pending_optional:
        key = (slot, index, kind)
        article = articles.get(slot, {}).get(index)
        if article is None or key in seen_optional:
            raise ValueError("unmapped or duplicate proposal article field")
        seen_optional.add(key)
        _apply_article_optional(article, kind, tail, "proposal")
    return list(proposals.values())


def _treaty_value(value):
    p = value.split("|", 10)
    if len(p) != 10:
        raise ValueError("bad treaty row")
    return {
        "first_id": _int_id(p[0], "treaty first"),
        "first_tag": p[1],
        "second_id": _int_id(p[2], "treaty second"),
        "second_tag": p[3],
        "start": p[4],
        "binding": _int(p[5], "treaty binding"),
        "draft": p[6] == "1",
        "enforced": p[7] == "1",
        "article_count": _int(p[8], "treaty article count"),
        "raw_name": p[9],
        "name": _display(p[9]),
    }


def _read_enforced_treaties(b, tag, y, m):
    """Read Country.GetInForceTreaties without reusing the proposal UI."""
    gate = local(tag, y, m)
    idx = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
    treaty = state(
        "m7e_treaty",
        gate,
        [emit("m7e_treaty|", _cat(idx, *_treaty_reader_fields()))],
        .12,
    )
    treaty += model(
        "Treaty.GetAllArticles",
        _article_rows(gate, "m7e_article", _enforced_article_parent_fields()),
    )
    body = state(
        "m7e_count",
        gate,
        [emit("m7e_count|", "ToString_int32("
              "GetDataModelSize(Country.GetInForceTreaties))")],
        .06,
    ) + model("Country.GetInForceTreaties", treaty)
    rows = b.run(
        context(local_country(), body), gate, delay=1.15, timeout=28)
    counts = _rows(rows, "m7e_count|")
    raw = _rows(rows, "m7e_treaty|")
    if len(counts) != 1 or _int(counts[0], "enforced treaty count") != len(raw):
        raise ValueError("incomplete enforced treaty read")
    records = {}
    totals = {}
    for value in raw:
        slot, _, rest = value.partition("|")
        slot = _int_id(slot, "enforced treaty slot")
        if slot in records:
            raise ValueError("duplicate enforced treaty slot")
        treaty_row = _treaty_value(rest)
        totals[slot] = treaty_row.pop("article_count")
        records[slot] = {"slot": slot, "treaty": treaty_row, "articles": []}
    parent_map = defaultdict(list)
    parent_key_by_slot = {}
    for slot, record in records.items():
        treaty = record["treaty"]
        parent = (
            str(treaty["first_id"]), str(treaty["second_id"]),
            treaty["start"], str(treaty["binding"]),
            treaty["raw_name"], str(totals[slot]),
        )
        parent_map[parent].append(slot)
        parent_key_by_slot[slot] = parent
    articles = defaultdict(dict)
    ambiguous_bases = Counter()
    pending_optional = []
    for value in _rows(rows, "m7e_article|"):
        parent, index, tail = _split_article_row(
            value, 6, "enforced treaty article")
        slots = parent_map.get(parent, ())
        if not slots:
            raise ValueError("enforced article has no parent treaty")
        article = _parse_article_base(str(index) + "|" + tail, "enforced")
        if len(slots) != 1:
            ambiguous_bases[parent] += 1
            continue
        slot = slots[0]
        if index in articles[slot]:
            raise ValueError("duplicate enforced treaty article index")
        articles[slot][index] = article
    for suffix, kind in (
            ("m7e_article_state", "state"),
            ("m7e_article_goods", "goods"),
            ("m7e_article_company", "company"),
            ("m7e_article_building", "building")):
        for value in _rows(rows, suffix + "|"):
            parent, index, tail = _split_article_row(
                value, 6, "enforced treaty article " + kind)
            slots = parent_map.get(parent, ())
            if not slots:
                raise ValueError("enforced article field has no parent treaty")
            if len(slots) == 1:
                pending_optional.append((slots[0], index, kind, tail))
    for slot, count in totals.items():
        parent = parent_key_by_slot[slot]
        slots = parent_map[parent]
        if len(slots) != 1:
            records[slot]["ambiguous"] = True
            if ambiguous_bases[parent] != sum(totals[item] for item in slots):
                raise ValueError("incomplete ambiguous enforced articles")
            continue
        if set(articles[slot]) != set(range(count)):
            raise ValueError("incomplete enforced treaty articles")
        records[slot]["articles"] = [
            articles[slot][index] for index in range(count)]
    seen_optional = set()
    for slot, index, kind, tail in pending_optional:
        key = (slot, index, kind)
        article = articles.get(slot, {}).get(index)
        if article is None or key in seen_optional:
            raise ValueError("unmapped or duplicate enforced article field")
        seen_optional.add(key)
        _apply_article_optional(article, kind, tail, "enforced")
    for slot, record in records.items():
        if record.get("ambiguous"):
            continue
        records[slot]["fingerprint"] = _treaty_fp(
            records[slot]["treaty"], records[slot]["articles"])
    return list(records.values())


def _proposal_action_fp(row):
    action = row.get("action")
    if not action:
        return None
    return _fingerprint(
        "action-proposal", row["actor_id"], row["recipient_id"],
        action["type"], action["first_id"], action["second_id"],
        action["first_state_id"], action["second_state_id"],
    )


def _article_fp(article):
    return _fingerprint(
        article["first_id"], article["second_id"], article.get("type"),
        article.get("state_id"), article.get("goods_key"),
        article.get("company_fp"), article.get("building_key"),
        article.get("quantity_milli"), tuple(article.get("flags") or ()),
    )


def _treaty_fp(treaty, articles, *, proposal=False):
    return _fingerprint(
        "proposal-treaty" if proposal else "enforced-treaty",
        treaty["first_id"], treaty["second_id"], treaty.get("start"),
        treaty.get("binding"), treaty.get("draft"), treaty.get("enforced"),
        tuple(sorted(_article_fp(item) for item in articles)),
    )


def _treaty_article_fp(row):
    """Pair plus complete clause identity, independent of UI slot and title."""
    treaty = row.get("treaty") or row
    return _fingerprint(
        treaty.get("first_id"), treaty.get("second_id"),
        tuple(sorted(_article_fp(item) for item in row.get("articles", ()))),
    )


def _article_parameter_fp(article):
    return _fingerprint(
        article.get("first_id"), article.get("second_id"),
        article.get("type"), article.get("state_id"),
        article.get("goods_key"), article.get("company_fp"),
        article.get("building_key"), article.get("quantity_milli"),
    )


def _read_treaty_drafts(b, tag, y, m):
    gate = local(tag, y, m)
    idx = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
    treaty = state(
        "m7td_row",
        gate,
        [emit("m7td_row|", _cat(idx, *_treaty_reader_fields()))],
        .12,
    )
    treaty += model(
        "Treaty.GetAllArticles",
        _article_rows(gate, "m7td_article", _draft_article_parent_fields()),
    )
    body = state(
        "m7td_count",
        gate,
        [emit("m7td_count|", "ToString_int32("
              "GetDataModelSize(Country.GetDraftTreaties))")],
        .06,
    ) + model("Country.GetDraftTreaties", treaty)
    rows = b.run(
        context(local_country(), body), gate, delay=1.15, timeout=28)
    counts = _rows(rows, "m7td_count|")
    raw = _rows(rows, "m7td_row|")
    if len(counts) != 1 or _int(counts[0], "draft treaty count") != len(raw):
        raise ValueError("incomplete draft treaty read")
    records = {}
    totals = {}
    for value in raw:
        slot, _, rest = value.partition("|")
        slot = _int_id(slot, "draft treaty slot")
        if not rest or slot in records:
            raise ValueError("bad draft treaty row")
        treaty_row = _treaty_value(rest)
        totals[slot] = treaty_row.pop("article_count")
        records[slot] = {
            "slot": slot,
            "treaty": treaty_row,
            "first_id": treaty_row["first_id"],
            "second_id": treaty_row["second_id"],
            "name": treaty_row["name"],
            "articles": [],
            "ambiguous": False,
        }
    parent_map = defaultdict(list)
    parent_key_by_slot = {}
    for slot, record in records.items():
        treaty_row = record["treaty"]
        parent = (
            str(treaty_row["first_id"]), str(treaty_row["second_id"]),
            treaty_row["start"], str(treaty_row["binding"]),
            treaty_row["raw_name"], str(totals[slot]),
        )
        parent_map[parent].append(slot)
        parent_key_by_slot[slot] = parent
    articles = defaultdict(dict)
    ambiguous_bases = Counter()
    pending_optional = []
    for value in _rows(rows, "m7td_article|"):
        parent, index, tail = _split_article_row(
            value, 6, "draft treaty article")
        slots = parent_map.get(parent, ())
        if not slots:
            raise ValueError("draft article has no parent treaty")
        article = _parse_article_base(str(index) + "|" + tail, "draft")
        if len(slots) != 1:
            ambiguous_bases[parent] += 1
            continue
        slot = slots[0]
        if index in articles[slot]:
            raise ValueError("duplicate draft treaty article index")
        articles[slot][index] = article
    for suffix, kind in (
            ("m7td_article_state", "state"),
            ("m7td_article_goods", "goods"),
            ("m7td_article_company", "company"),
            ("m7td_article_building", "building")):
        for value in _rows(rows, suffix + "|"):
            parent, index, tail = _split_article_row(
                value, 6, "draft treaty article " + kind)
            slots = parent_map.get(parent, ())
            if not slots:
                raise ValueError("draft article field has no parent treaty")
            if len(slots) == 1:
                pending_optional.append((slots[0], index, kind, tail))
    for slot, count in totals.items():
        parent = parent_key_by_slot[slot]
        slots = parent_map[parent]
        if len(slots) != 1:
            records[slot]["ambiguous"] = True
            if ambiguous_bases[parent] != sum(totals[item] for item in slots):
                raise ValueError("incomplete ambiguous draft articles")
            continue
        if set(articles[slot]) != set(range(count)):
            raise ValueError("incomplete draft treaty articles")
        records[slot]["articles"] = [
            articles[slot][index] for index in range(count)]
    seen_optional = set()
    for slot, index, kind, tail in pending_optional:
        key = (slot, index, kind)
        article = articles.get(slot, {}).get(index)
        if article is None or key in seen_optional:
            raise ValueError("unmapped or duplicate draft article field")
        seen_optional.add(key)
        _apply_article_optional(article, kind, tail, "draft")
    return list(records.values())


# ---------------------------------------------------------------------------
# Parameterized treaties.  The draft panel is the only authority for eligible
# articles and valid input values. Discovery opens the stock input menu,
# reads its options, then closes it without adding an article. Proposal and
# enforcement are read from separate objects after SendProposal.
# ---------------------------------------------------------------------------

def _treaty_pair_guard(self_id, target_id):
    return _or(
        and_(
            _eq_str("TreatyDraft.GetFirstCountry.GetIDString", self_id),
            _eq_str("TreatyDraft.GetSecondCountry.GetIDString", target_id),
        ),
        and_(
            _eq_str("TreatyDraft.GetFirstCountry.GetIDString", target_id),
            _eq_str("TreatyDraft.GetSecondCountry.GetIDString", self_id),
        ),
    )


def _treaty_target_pair_guard(target_id, self_tag):
    # GetMetaPlayer.GetPlayedOrObservedCountry.GetIDString did not bind in
    # the treaty panel root (m7tp_target_pair probe stayed silent while
    # m7tp_root reported first=1 second=30). Bind the player by literal tag
    # plus the target id, allowing either draft orientation.
    return _or(
        and_(
            _eq_str("TreatyDraft.GetFirstCountry.GetIDString", target_id),
            _eq_str("TreatyDraft.GetSecondCountry.GetTagName", self_tag),
        ),
        and_(
            _eq_str("TreatyDraft.GetSecondCountry.GetIDString", target_id),
            _eq_str("TreatyDraft.GetFirstCountry.GetTagName", self_tag),
        ),
    )


def _open_treaty_body(gate, target_id, target_tag):
    """Open the overview and arm the target-country row in its own panel.

    DiplomaticOverviewPanel.GetCountries is only valid inside the stock
    overview panel, so it cannot be iterated from the astra widget or a
    treaty panel. Arm one hand-off state, open the overview, and let the
    panel-injected state below click the exact country row.
    """
    return context(
        local_country(),
        state(
            "m7to_arm",
            and_(gate, "Not(GetVariableSystem.Exists('m7to_arm'))"),
            [
                emit("m7to_arm|", atom("1")),
                "GetVariableSystem.Set('m7to_arm','1')",
                "InformationPanelBar.OpenPanelTabDontToggle("
                "'diplomatic_overview','default')",
            ],
            .08,
        ),
    )


def _treaty_open_panel(gate, target_id, target_tag):
    """Overview-panel hand-off: open the stock treaty draft for one country."""
    return model(
        "DiplomaticOverviewPanel.GetCountries",
        state(
            "m7to_open",
            and_(
                gate,
                "GetVariableSystem.Exists('m7to_arm')",
                "Not(GetVariableSystem.Exists('m7to_clicked'))",
                "Country.IsValid",
                _eq_str("Country.GetIDString", target_id),
                _eq_str("Country.GetTagName", target_tag),
                local_country() + ".CanSignTreatyWith(Country.Self)",
            ),
            [
                emit("m7to_open|", atom("1")),
                "GetVariableSystem.Set('m7to_clicked','1')",
                "InformationPanelBar.OpenTreatyDraftPanelForNewDraft("
                "GetPlayer.Self,Country.Self)",
            ],
            .10,
        ),
    )


def _treaty_menu_body(gate, self_id, target_id):
    pair = _treaty_pair_guard(self_id, target_id)
    body = state(
        "m7tm_pair",
        pair,
        [emit("m7tm_pair|", _cat(
            "TreatyDraft.GetFirstCountry.GetIDString",
            "TreatyDraft.GetSecondCountry.GetIDString",
        ))],
        .10,
    )
    flags = legacy._concat([
        _bit("ArticleType.IsVisible(Country.Self,"
             "TreatyDraft.GetOtherCountry(Country.Self).Self)"),
        _bit("ArticleType.IsAvailable(Country.Self,"
             "TreatyDraft.GetOtherCountry(Country.Self).Self)"),
        # Old captures carry CanIncludeArticleType in slot 3. Not evaluated here.
        atom("0"),
        _bit("ArticleType.RequiresAnyInput"),
        _bit("ArticleType.HasType('goods_transfer')"),
        _bit("ArticleType.HasType('money_transfer')"),
        _bit("ArticleType.HasType('bankroll')"),
        _bit("ArticleType.HasType('acquire_monopoly_for_company')"),
        _bit("Not(ArticleType.HasFlag('is_money_transfer'))"),
    ])
    for side, (source, _selected, owner) in _TREATY_SIDES.items():
        body += state(
            "m7tm_count_" + side,
            pair,
            [emit("m7tm_count|", _cat(
                atom(side),
                "ToString_int32(GetDataModelSize(" + source + "))",
            ))],
            .12,
        )
        body += context(owner, model(source, state(
            "m7tm_article_" + side,
            pair,
            [emit("m7tm_article|", _cat(
                atom(side),
                "ArticleType.GetTooltipTag",
                "ArticleType.GetNameNoFormatting",
                "ToString_int32(ArticleType.GetNumInputs)",
                flags,
            ))],
            .16,
        )))
    return body


def _parse_treaty_menu(rows, self_id, target_id):
    pair = _rows(rows, "m7tm_pair|")
    if len(pair) != 1:
        raise ValueError("missing treaty draft pair")
    pair_ids = pair[0].split("|", 1)
    if (len(pair_ids) != 2
            or {pair_ids[0], pair_ids[1]} != {str(self_id), str(target_id)}):
        raise ValueError("wrong treaty draft pair")
    counts = {}
    for value in _rows(rows, "m7tm_count|"):
        side, rest = value.split("|", 1)
        if side in counts:
            raise ValueError("duplicate treaty option count")
        counts[side] = _int(rest, "treaty option count")
    raw = _rows(rows, "m7tm_article|")
    actual = Counter()
    out = []
    for value in raw:
        p = value.split("|", 4)
        if len(p) != 5 or len(p[4]) != 9 or set(p[4]) - {"0", "1"}:
            raise ValueError("bad treaty option row")
        side = p[0]
        if side not in _TREATY_SIDES:
            raise ValueError("unknown treaty option side")
        actual[side] += 1
        bits = _bits(p[4], 9, "treaty option flags")
        out.append({
            "side": side,
            "type": _atom_arg(p[1], "treaty article type"),
            "name": _display(p[2]),
            "input_count": _int(p[3], "treaty input count"),
            "visible": bits[0],
            "available": bits[1],
            "can_include": None if bits[3] else bits[2],
            "requires_any": bits[3],
            "goods_transfer": bits[4],
            "money_transfer": bits[5],
            "bankroll": bits[6],
            "company": bits[7],
            "not_money_flag": bits[8],
        })
    if set(counts) != set(_TREATY_SIDES) or any(
            counts[side] != actual[side] for side in _TREATY_SIDES):
        raise ValueError("incomplete treaty option scan")
    return out


def _treaty_add_guard(gate, pair, side, article_type):
    source, _selected, owner = _TREATY_SIDES[side]
    return and_(
        gate, pair,
        _eq_str("ArticleType.GetTooltipTag", article_type),
        "ArticleType.IsVisible(Country.Self,"
        "TreatyDraft.GetOtherCountry(Country.Self).Self)",
        "ArticleType.IsAvailable(Country.Self,"
        "TreatyDraft.GetOtherCountry(Country.Self).Self)",
    ), source, owner


def _treaty_input_fields(a="ArticleDraft."):
    return [
        a + "RequiresInput('state')",
        a + "RequiresInput('goods')",
        a + "RequiresInput('country')",
        a + "RequiresInput('strategic_region')",
        a + "RequiresInput('law_type')",
        a + "RequiresInput('ship')",
        a + "RequiresInput('text')",
        a + "HasType('goods_transfer')",
        a + "HasType('money_transfer')",
        a + "HasType('acquire_monopoly_for_company')",
    ]


def _treaty_shape_fields(a="ArticleDraft."):
    return _cat(
        a + "GetArticleType.GetTooltipTag",
        a + "GetArticleType.GetNameNoFormatting",
        legacy._concat([_bit(expr) for expr in _treaty_input_fields(a)]),
        a + "GetFirstOrSource.GetIDString",
        a + "GetSecondOrTarget.GetIDString",
    )


def _treaty_quantity_fields(a="ArticleDraft."):
    return [
        "ToString_int32(" + a + "GetMinValidQuantity)",
        "ToString_int32(" + a + "GetMaxValidQuantity)",
        _milli(a + "GetQuantity"),
        _bit(a + "HasAllRequiredInputsSet"),
        _bit(a + "IsPossible"),
    ]


def _treaty_full_fields(a="ArticleDraft."):
    return _cat(
        a + "GetArticleType.GetTooltipTag",
        a + "GetArticleType.GetNameNoFormatting",
        legacy._concat([_bit(expr) for expr in _treaty_input_fields(a)]),
        *_treaty_quantity_fields(a),
        a + "GetFirstOrSource.GetIDString",
        a + "GetSecondOrTarget.GetIDString",
    )


def _treaty_menu_visible(gate, pair, article_type, prefix):
    return and_(
        gate, pair,
        "PdxGuiWidget.IsVisible",
        "PdxGuiWidget.HasContext('TreatyDraft')",
        "GetVariableSystem.Exists('" + prefix + "_menu_opened')",
        _eq_str("ArticleDraft.GetArticleType.GetTooltipTag", article_type),
    )


def _treaty_menu_open(gate, pair, side, article_type, prefix):
    menu = ("article_input_right_click_menu_right"
            if side == "offer"
            else "article_input_right_click_menu_left")
    available, source, owner = _treaty_add_guard(gate, pair, side, article_type)
    guard = and_(available, "Not(GetVariableSystem.Exists('" + prefix + "_menu_opened'))")
    return context(owner, model(source, state(
        prefix + "_open_menu",
        guard,
        [
            "GetVariableSystem.Set('" + prefix + "_menu_opened','1')",
            emit(prefix + "_menu_opened|", atom("1")),
            "RightClickMenuManager.Close",
            "RightClickMenuManager.ToggleArticleTypeInput("
            "TreatyDraft.Self,ArticleType.Self,Country.Self,"
            "PdxGuiWidget.AccessSelf,'" + menu + "')",
        ],
        .18,
    )))


def _treaty_discovery_menu_panel(gate, pair, side, article_type,
                                  prefix="m7tp"):
    a = "ArticleDraft."
    menu = _treaty_menu_visible(gate, pair, article_type, prefix)
    shape_done = "GetVariableSystem.Exists('" + prefix + "_shape_done')"
    body = state(
        prefix + "_menu_shape",
        and_(menu, "Not(" + shape_done + ")"),
        [
            emit(prefix + "_menu_target|", atom("1")),
            emit(prefix + "_shape|", _treaty_shape_fields()),
            "GetVariableSystem.Set('" + prefix + "_shape_done','1')",
        ],
        .14,
    )
    body += state(
        prefix + "_state_count",
        and_(menu, shape_done, a + "RequiresInput('state')"),
        [emit(prefix + "_state_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidStates))")],
        .16,
    )
    body += model("ArticleDraft.GetValidStates", state(
        prefix + "_state",
        and_(menu, shape_done, a + "RequiresInput('state')"),
        [emit(prefix + "_state|", _cat(
            "State.GetIDString", "State.GetNameNoFormatting",
            "State.GetCountry.GetIDString", "State.GetCountry.GetTagName",
        ))],
        .18,
    ))
    body += state(
        prefix + "_goods_count",
        and_(menu, shape_done, a + "RequiresInput('goods')"),
        [emit(prefix + "_goods_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidGoods))")],
        .16,
    )
    body += model("ArticleDraft.GetValidGoods", state(
        prefix + "_goods",
        and_(menu, shape_done, a + "RequiresInput('goods')"),
        [emit(prefix + "_goods|", _cat(
            "Goods.GetKey", "Goods.GetNameNoFormatting"))],
        .18,
    ))
    # Money articles have no goods input, so their range is safe to read
    # directly.  A goods transfer must wait until SetGood has taken effect.
    body += state(
        prefix + "_range",
        and_(
            menu, shape_done,
            "Not(" + a + "RequiresInput('goods'))",
            _or(a + "HasType('money_transfer')", a + "HasType('bankroll')"),
        ),
        [emit(prefix + "_range|", _cat(*_treaty_quantity_fields()))],
        .16,
    )
    body += state(
        prefix + "_menu_done",
        and_(menu, shape_done,
             "Not(GetVariableSystem.Exists('" + prefix + "_menu_closed'))"),
        [
            "GetVariableSystem.Set('" + prefix + "_menu_closed','1')",
            "GetVariableSystem.Set('" + prefix + "_menu_done','1')",
            "RightClickMenuManager.Close",
        ],
        .30,
    )
    body += state(
        prefix + "_menu_timeout",
        and_(gate, "GetVariableSystem.Exists('" + prefix + "_menu_opened')",
             "Not(GetVariableSystem.Exists('" + prefix + "_menu_closed'))"),
        [
            "GetVariableSystem.Set('" + prefix + "_menu_closed','1')",
            "RightClickMenuManager.Close",
        ],
        1.10,
    )
    return body


def _treaty_article_panel(gate, pair, side, article_type):
    return (
        state(
            "m7tp_pre_reset",
            and_(pair, "Not(GetVariableSystem.Exists('m7tp_pre_reset_done'))"),
            [
                "TreatyDraft.ResetAll",
                "GetVariableSystem.Set('m7tp_pre_reset_done','1')",
            ],
            .05,
        )
        + _treaty_menu_open(gate, pair, side, article_type, "m7tp")
        + _treaty_finish_states(
            gate, pair, prefix="m7tp", ready_var="m7tp_menu_done",
            active_var="m7tp_menu_opened", fallback_delay=1.70)
    )


def _treaty_finish_states(gate, pair, prefix="m7tp", reset=True,
                          ready_var=None, fallback_delay=1.10,
                          active_var="m7tp_added"):
    """Reset the temporary treaty draft and close after the reader finishes."""
    done_var = prefix + "_finish_done"
    closed_var = prefix + "_closed"
    active = "GetVariableSystem.Exists('" + active_var + "')"
    reset_calls = (["TreatyDraft.ResetAll"] if reset else []) + [
        "GetVariableSystem.Set('" + done_var + "','1')"]
    done = "GetVariableSystem.Exists('" + done_var + "')"
    states = ""
    if ready_var is not None:
        states += state(
            prefix + "_reset",
            and_(gate, pair, "GetVariableSystem.Exists('" + ready_var + "')",
                 "Not(" + done + ")"),
            reset_calls,
            .16,
        )
        states += state(
            prefix + "_fallback",
            and_(gate, pair, active,
                 "Not(GetVariableSystem.Exists('" + ready_var + "'))",
                 "Not(" + done + ")"),
            reset_calls,
            fallback_delay,
        )
    else:
        states += state(
            prefix + "_reset",
            and_(gate, pair, "Not(" + done + ")"),
            reset_calls,
            .55,
        )
    states += state(
        prefix + "_fallback_empty",
        and_(gate, "Not(" + active + ")",
             "Not(" + done + ")"),
        ["GetVariableSystem.Set('" + done_var + "','1')"],
        .90 if ready_var is not None else .20,
    )
    states += state(
        prefix + "_close",
        and_(gate, done,
             "Not(GetVariableSystem.Exists('" + closed_var + "'))"),
        [
            "GetVariableSystem.Set('" + closed_var + "','1')",
            "InformationPanelBar.ClosePanel",
        ],
        .10,
    )
    states += state(
        prefix + "_timeout_close",
        and_(gate, "Not(GetVariableSystem.Exists('" + closed_var + "'))"),
        [
            "GetVariableSystem.Set('" + closed_var + "','1')",
            "InformationPanelBar.ClosePanel",
        ],
        max(1.35, fallback_delay + .45),
    )
    return states


def _parse_menu_article(value):
    p = value.split("|", 9)
    if len(p) != 10 or len(p[2]) != 10 or set(p[2]) - {"0", "1"}:
        raise ValueError("bad parameterized article row")
    flags = _bits(p[2], 10, "article input types")
    return {
        "type": _atom_arg(p[0], "article type"),
        "name": _display(p[1]),
        "flags": {
            "state": flags[0], "goods": flags[1], "country": flags[2],
            "region": flags[3], "law": flags[4], "ship": flags[5],
            "text": flags[6], "goods_transfer": flags[7],
            "money_transfer": flags[8], "company": flags[9],
        },
        "min_quantity": _int(p[3], "article minimum quantity"),
        "max_quantity": _int(p[4], "article maximum quantity"),
        "quantity_milli": _int(p[5], "article quantity"),
        "complete": p[6] == "1",
        "possible": p[7] == "1",
        "first_id": _int_id(p[8], "article first country"),
        "second_id": _int_id(p[9], "article second country"),
        "state_id": None,
        "goods_key": None,
    }


def _apply_selected_article_values(info, state_values, goods_values, label):
    if len(state_values) > 1 or len(goods_values) > 1:
        raise ValueError("duplicate " + label + " input value")
    if state_values:
        if not info["flags"]["state"]:
            raise ValueError("unexpected " + label + " state value")
        info["state_id"] = _int_id(state_values[0], label + " state")
    if goods_values:
        if not info["flags"]["goods"]:
            raise ValueError("unexpected " + label + " goods value")
        info["goods_key"] = _atom_arg(goods_values[0], label + " goods")


def _parse_treaty_shape(value):
    p = value.split("|", 4)
    if len(p) != 5 or len(p[2]) != 10 or set(p[2]) - {"0", "1"}:
        raise ValueError("bad parameterized article shape")
    flags = _bits(p[2], 10, "article input types")
    return {
        "type": _atom_arg(p[0], "article type"),
        "name": _display(p[1]),
        "flags": {
            "state": flags[0], "goods": flags[1], "country": flags[2],
            "region": flags[3], "law": flags[4], "ship": flags[5],
            "text": flags[6], "goods_transfer": flags[7],
            "money_transfer": flags[8], "company": flags[9],
        },
        # Quantity functions are intentionally absent until the stock menu
        # has a selected goods input (or for non-goods articles).
        "min_quantity": 0,
        "max_quantity": 0,
        "quantity_milli": 0,
        "complete": False,
        "possible": False,
        "first_id": _int_id(p[3], "article first country"),
        "second_id": _int_id(p[4], "article second country"),
        "state_id": None,
        "goods_key": None,
    }


def _apply_treaty_range(info, value):
    p = value.split("|", 4)
    if len(p) != 5 or p[3] not in ("0", "1") or p[4] not in ("0", "1"):
        raise ValueError("bad parameterized article quantity read")
    info["min_quantity"] = _int(p[0], "article minimum quantity")
    info["max_quantity"] = _int(p[1], "article maximum quantity")
    info["quantity_milli"] = _int(p[2], "article quantity")
    info["complete"] = p[3] == "1"
    info["possible"] = p[4] == "1"
    if info["min_quantity"] < 0 or info["max_quantity"] < info["min_quantity"]:
        raise ValueError("invalid article quantity range")


def _parse_treaty_article_panel(rows):
    menu_read = _marker(rows, "m7tp_menu_target")
    legacy_read = _marker(rows, "m7tp_added")
    if not menu_read and not legacy_read:
        return None
    if menu_read:
        shapes = _rows(rows, "m7tp_shape|")
        if len(shapes) != 1:
            raise ValueError("missing parameterized treaty article shape")
        info = _parse_treaty_shape(shapes[0])
        ranges = _rows(rows, "m7tp_range|")
        if len(ranges) > 1:
            raise ValueError("duplicate parameterized treaty quantity read")
        if ranges:
            _apply_treaty_range(info, ranges[0])
        elif info["flags"]["money_transfer"] and not info["flags"]["goods"]:
            raise ValueError("missing parameterized treaty quantity range")
    else:
        counts = _rows(rows, "m7tp_count|")
        bases = _rows(rows, "m7tp_article|")
        if len(counts) != 1 or _int(
                counts[0], "selected article count") != len(bases):
            raise ValueError("incomplete selected treaty article read")
        if len(bases) != 1:
            return None
        info = _parse_menu_article(bases[0])
    _apply_selected_article_values(
        info,
        _rows(rows, "m7tp_state_value|"),
        _rows(rows, "m7tp_goods_value|"),
        "selected article",
    )
    if info["min_quantity"] < 0 or info["max_quantity"] < info["min_quantity"]:
        raise ValueError("invalid article quantity range")
    state_counts = _rows(rows, "m7tp_state_count|")
    goods_counts = _rows(rows, "m7tp_goods_count|")
    state_rows = _rows(rows, "m7tp_state|")
    goods_rows = _rows(rows, "m7tp_goods|")
    if info["flags"]["state"]:
        if len(state_counts) != 1 or _int(
                state_counts[0], "article state count") != len(state_rows):
            raise ValueError("incomplete article state inputs")
    elif state_counts or state_rows:
        raise ValueError("unexpected article state inputs")
    if info["flags"]["goods"]:
        if len(goods_counts) != 1 or _int(
                goods_counts[0], "article goods count") != len(goods_rows):
            raise ValueError("incomplete article goods inputs")
    elif goods_counts or goods_rows:
        raise ValueError("unexpected article goods inputs")
    info["states"] = []
    info["goods"] = []
    for value in state_rows:
        p = value.split("|", 3)
        if len(p) != 4:
            raise ValueError("bad article state input")
        info["states"].append({
            "id": _int_id(p[0], "article state"),
            "name": _display(p[1]),
            "owner_id": _int_id(p[2], "article state owner"),
            "owner_tag": p[3],
        })
    for value in goods_rows:
        p = value.split("|", 1)
        if len(p) != 2:
            raise ValueError("bad article goods input")
        info["goods"].append({
            "key": _atom_arg(p[0], "article goods"),
            "name": _display(p[1]),
        })
    return info


def _supported_treaty_input(info):
    flags = info["flags"]
    state = flags["state"]
    goods = flags["goods"]
    money = flags["money_transfer"]
    other = any((flags["country"], flags["region"], flags["law"],
                 flags["ship"], flags["text"], flags["company"]))
    if other or sum((state, goods, money)) != 1:
        return None
    if state:
        return "state"
    if goods:
        return "goods"
    return "money"


def _read_treaty_article(b, tag, y, m, target_id, target_tag, side,
                         article_type):
    gate = local(tag, y, m)
    pair = _treaty_target_pair_guard(target_id, tag)
    clear = state(
        "m7tp_clear",
        gate,
        [
            "InformationPanelBar.ClosePanel",
            "GetVariableSystem.Clear('m7tp_menu_opened')",
            "GetVariableSystem.Clear('m7tp_shape_done')",
            "GetVariableSystem.Clear('m7tp_menu_closed')",
            "GetVariableSystem.Clear('m7tp_menu_done')",
            "GetVariableSystem.Clear('m7tp_pre_reset_done')",
            "GetVariableSystem.Clear('m7tp_finish_done')",
            "GetVariableSystem.Clear('m7tp_closed')",
            "GetVariableSystem.Clear('m7to_arm')",
            "GetVariableSystem.Clear('m7to_clicked')",
        ],
        .02,
    )
    panel = (
        state(
            "m7tp_probe",
            and_(gate, "TreatyDraft.GetFirstCountry.IsValid",
                 "TreatyDraft.GetSecondCountry.IsValid"),
            [emit("m7tp_root|", _cat(
                "TreatyDraft.GetFirstCountry.GetIDString",
                "TreatyDraft.GetSecondCountry.GetIDString"))],
            .06,
        )
        + state(
            "m7tp_pair_probe",
            and_(gate, pair),
            [emit("m7tp_pair_ok|", atom("1"))],
            .08,
        )
        + _treaty_article_panel(gate, pair, side, article_type)
    )
    rows = b.run(
        clear + _open_treaty_body(gate, target_id, target_tag), gate,
        delay=2.45, timeout=45,
        panels=_panels(
            overview=_treaty_open_panel(gate, target_id, target_tag),
            treaty=panel,
            right_click=_treaty_discovery_menu_panel(
                gate, pair, side, article_type),
            right_click_both=True,
        ),
    )
    return _parse_treaty_article_panel(rows)


def _treaty_goods_range_panel(gate, pair, side, article_type,
                              goods_key, goods_name):
    return state(
        "m7tg_pre_reset",
        and_(pair, "Not(GetVariableSystem.Exists('m7tg_pre_reset_done'))"),
        [
            "TreatyDraft.ResetAll",
            "GetVariableSystem.Set('m7tg_pre_reset_done','1')",
        ],
        .05,
    ) + _treaty_menu_open(
        gate, pair, side, article_type, "m7tg")


def _treaty_goods_range_menu_panel(gate, pair, side, article_type,
                                   goods_key, goods_name, prefix="m7tg"):
    a = "ArticleDraft."
    menu = _treaty_menu_visible(gate, pair, article_type, prefix)
    shape_done = "GetVariableSystem.Exists('" + prefix + "_shape_done')"
    body = state(
        prefix + "_menu_shape",
        and_(menu, "Not(" + shape_done + ")"),
        [
            emit(prefix + "_menu_target|", atom("1")),
            emit(prefix + "_shape|", _treaty_shape_fields()),
            "GetVariableSystem.Set('" + prefix + "_shape_done','1')",
        ],
        .14,
    )
    body += state(
        prefix + "_goods_count",
        and_(menu, shape_done, a + "RequiresInput('goods')"),
        [emit(prefix + "_goods_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidGoods))")],
        .16,
    )
    body += model("ArticleDraft.GetValidGoods", state(
        prefix + "_goods",
        and_(menu, shape_done, a + "RequiresInput('goods')"),
        [emit(prefix + "_goods|", _cat(
            "Goods.GetKey", "Goods.GetNameNoFormatting"))],
        .16,
    ))
    body += model("ArticleDraft.GetValidGoods", state(
        prefix + "_pick",
        and_(
            menu, shape_done,
            "Not(GetVariableSystem.Exists('" + prefix + "_picked'))",
            _eq_str("Goods.GetKey", goods_key),
            _eq_str("Goods.GetNameNoFormatting", goods_name),
        ),
        [
            "GetVariableSystem.Set('" + prefix + "_picked','1')",
            emit(prefix + "_picked|", atom("1")),
            "ArticleDraft.SetGood(Goods.Self)",
        ],
        .22,
    ))
    # SetGood is a callback.  Wait one state before asking the model whether
    # the good exists; only then may quantity/validity triggers be evaluated.
    body += state(
        prefix + "_goods_present",
        and_(
            gate, "GetVariableSystem.Exists('" + prefix + "_picked')",
            "ArticleDraft.HasInputValue('goods')",
            "Not(GetVariableSystem.Exists('" + prefix + "_goods_ready'))",
        ),
        [
            "GetVariableSystem.Set('" + prefix + "_goods_ready','1')",
            emit(prefix + "_goods_ready|", atom("1")),
        ],
        .16,
    )
    after = and_(
        gate, pair, menu,
        "GetVariableSystem.Exists('" + prefix + "_goods_ready')",
        "Goods.IsValid",
        _eq_str("Goods.GetKey", goods_key),
        _eq_str("Goods.GetNameNoFormatting", goods_name),
        "Not(GetVariableSystem.Exists('" + prefix + "_read_done'))",
    )
    body += context(
        "ArticleDraft.GetGoods",
        state(
            prefix + "_after",
            after,
            [
                emit(prefix + "_after|", _treaty_full_fields()),
                emit(prefix + "_after_goods|", "Goods.GetKey"),
                "GetVariableSystem.Set('" + prefix + "_read_done','1')",
                "RightClickMenuManager.Close",
            ],
            .20,
        ),
    )
    body += state(
        prefix + "_menu_timeout",
        and_(
            gate, "GetVariableSystem.Exists('" + prefix + "_menu_opened')",
            "Not(GetVariableSystem.Exists('" + prefix + "_read_done'))",
        ),
        ["RightClickMenuManager.Close"],
        1.70,
    )
    return body


def _read_treaty_goods_range(b, tag, y, m, target_id, target_tag, side,
                             article_type, goods_key, goods_name):
    gate = local(tag, y, m)
    pair = _treaty_target_pair_guard(target_id, tag)
    clear = state(
        "m7tg_clear",
        gate,
        [
            "InformationPanelBar.ClosePanel",
            "GetVariableSystem.Clear('m7tg_menu_opened')",
            "GetVariableSystem.Clear('m7tg_shape_done')",
            "GetVariableSystem.Clear('m7tg_picked')",
            "GetVariableSystem.Clear('m7tg_goods_ready')",
            "GetVariableSystem.Clear('m7tg_pre_reset_done')",
            "GetVariableSystem.Clear('m7tg_read_done')",
            "GetVariableSystem.Clear('m7tg_finish_done')",
            "GetVariableSystem.Clear('m7tg_closed')",
            "GetVariableSystem.Clear('m7to_arm')",
            "GetVariableSystem.Clear('m7to_clicked')",
        ],
        .02,
    )
    panel = (
        _treaty_goods_range_panel(
            gate, pair, side, article_type, goods_key, goods_name)
        + _treaty_finish_states(
            gate, pair, prefix="m7tg", ready_var="m7tg_read_done",
            active_var="m7tg_menu_opened", fallback_delay=2.10)
    )
    rows = b.run(
        clear + _open_treaty_body(gate, target_id, target_tag), gate,
        delay=2.80, timeout=52,
        panels=_panels(
            overview=_treaty_open_panel(gate, target_id, target_tag),
            treaty=panel,
            right_click=_treaty_goods_range_menu_panel(
                gate, pair, side, article_type, goods_key, goods_name),
            right_click_both=True,
        ),
    )
    if not (_marker(rows, "m7tg_menu_target")
            or _marker(rows, "m7tp_added")):
        return None
    if not _marker(rows, "m7tg_picked"):
        return None
    goods_counts = _rows(rows, "m7tg_goods_count|")
    goods_rows = _rows(rows, "m7tg_goods|")
    if len(goods_counts) != 1 or _int(
            goods_counts[0], "article goods count") != len(goods_rows):
        raise ValueError("incomplete article goods options")
    matches = []
    for value in goods_rows:
        p = value.split("|", 1)
        if len(p) != 2:
            raise ValueError("bad article goods option")
        if p[0] == goods_key and _display(p[1]) == goods_name:
            matches.append((p[0], _display(p[1])))
    if len(matches) != 1:
        return None
    after = _rows(rows, "m7tg_after|")
    if len(after) != 1:
        raise ValueError("missing article state after goods input")
    info = _parse_menu_article(after[0])
    _apply_selected_article_values(
        info,
        _rows(rows, "m7tg_after_state|"),
        _rows(rows, "m7tg_after_goods|"),
        "article goods range",
    )
    if (info["type"] != article_type or not info["flags"]["goods"]
            or info["goods_key"] != goods_key):
        return None
    # _parse_treaty_send_point_from_probe expects the selected goods list on
    # both the static article probe and the post-SetGood range probe.
    info["goods"] = [{"key": goods_key, "name": goods_name}]
    return info


def _treaty_candidates(b, tag, y, m, world, target):
    gate = local(tag, y, m)
    pair = _treaty_pair_guard(world["self_id"], target["id"])
    reset = state(
        "m7tm_reset",
        and_(pair, "Not(GetVariableSystem.Exists('m7tm_reset_done'))"),
        [
            "TreatyDraft.ResetAll",
            "GetVariableSystem.Set('m7tm_reset_done','1')",
        ],
        .55,
    )
    close = state(
        "m7tm_close",
        and_(pair, "GetVariableSystem.Exists('m7tm_reset_done')",
             "Not(GetVariableSystem.Exists('m7tm_closed'))"),
        [
            "GetVariableSystem.Set('m7tm_closed','1')",
            "InformationPanelBar.ClosePanel",
        ],
        .10,
    )
    panel = _treaty_menu_body(
        gate, world["self_id"], target["id"]) + reset + close
    clear_open = state(
        "m7tm_clear_open",
        gate,
        [
            "InformationPanelBar.ClosePanel",
            "GetVariableSystem.Clear('m7to_arm')",
            "GetVariableSystem.Clear('m7to_clicked')",
            "GetVariableSystem.Clear('m7tm_reset_done')",
            "GetVariableSystem.Clear('m7tm_closed')",
        ],
        .02,
    )
    rows = b.run(
        clear_open + _open_treaty_body(gate, target["id"], target["tag"]), gate,
        delay=1.65, timeout=42,
        panels=_panels(
            overview=_treaty_open_panel(gate, target["id"], target["tag"]),
            treaty=panel,
        ),
    )
    options = _parse_treaty_menu(rows, world["self_id"], target["id"])
    counts = Counter(
        (row["side"], row["type"]) for row in options
        if row["visible"] and row["available"]
        and (row["requires_any"] or row["goods_transfer"]
             or row["money_transfer"] or row["bankroll"]))
    out = []
    seen = set()
    for option in options:
        if (not option["visible"] or not option["available"]
                or counts[(option["side"], option["type"])] != 1):
            continue
        if not (option["requires_any"] or option["goods_transfer"]
                or option["money_transfer"] or option["bankroll"]):
            continue
        info = _read_treaty_article(
            b, tag, y, m, target["id"], target["tag"],
            option["side"], option["type"])
        if info is None:
            continue
        input_kind = _supported_treaty_input(info)
        if input_kind is None:
            continue
        base = {
            "target_tag": target["tag"], "target_id": target["id"],
            "side": option["side"], "type": option["type"],
            "type_name": option["name"], "name": info["name"],
            "input": input_kind, "first_id": info["first_id"],
            "second_id": info["second_id"],
        }
        if input_kind == "state":
            state_counts = Counter(
                (row["id"], row["name"], row["owner_id"], row["owner_tag"])
                for row in info["states"])
            for state_row in info["states"]:
                identity = (
                    state_row["id"], state_row["name"],
                    state_row["owner_id"], state_row["owner_tag"])
                key = (
                    target["id"], option["side"], option["type"],
                    "state", state_row["id"])
                if state_counts[identity] != 1 or key in seen:
                    continue
                seen.add(key)
                out.append({
                    **base,
                    "state_id": state_row["id"],
                    "state_name": state_row["name"],
                    "state_owner_id": state_row["owner_id"],
                    "state_owner_tag": state_row["owner_tag"],
                    "quantity_milli": info["quantity_milli"],
                    "min_quantity": info["min_quantity"],
                    "max_quantity": info["max_quantity"],
                })
        elif input_kind == "goods":
            good_counts = Counter(
                (row["key"], row["name"]) for row in info["goods"])
            for good in info["goods"]:
                if good_counts[(good["key"], good["name"])] != 1:
                    continue
                fine = _read_treaty_goods_range(
                    b, tag, y, m, target["id"], target["tag"],
                    option["side"], option["type"],
                    good["key"], good["name"])
                if fine is None:
                    continue
                editable = (
                    fine["flags"]["goods_transfer"]
                    or fine["max_quantity"] > fine["min_quantity"])
                quantities = (
                    _quantity_candidates(
                        fine["min_quantity"], fine["max_quantity"],
                        fine["quantity_milli"])
                    if editable else [fine["quantity_milli"]]
                )
                for quantity in quantities:
                    key = (
                        target["id"], option["side"], option["type"],
                        "goods", good["key"], quantity)
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append({
                        **base,
                        "goods_key": good["key"],
                        "goods_name": good["name"],
                        "quantity_milli": quantity,
                        "min_quantity": fine["min_quantity"],
                        "max_quantity": fine["max_quantity"],
                    })
        else:
            for quantity in _quantity_candidates(
                    info["min_quantity"], info["max_quantity"],
                    info["quantity_milli"]):
                key = (
                    target["id"], option["side"], option["type"],
                    "money", quantity)
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    **base, "quantity_milli": quantity,
                    "min_quantity": info["min_quantity"],
                    "max_quantity": info["max_quantity"],
                })
    return out


def _treaty_send_point(kind, args):
    values = list(map(str, args))
    if kind == "treaty_send_state":
        if len(values) != 9:
            raise ValueError("bad treaty state action")
        target_tag, target_id, side, type_key, type_name, first_id, second_id, \
            state_id, state_name = values
        return {
            "target_tag": target_tag,
            "target_id": _int_id(target_id, "treaty target"),
            "side": side, "type": _atom_arg(type_key, "treaty article"),
            "type_name": _display(type_name), "kind": kind,
            "first_id": _int_id(first_id, "article first"),
            "second_id": _int_id(second_id, "article second"),
            "state_id": _int_id(state_id, "article state"),
            "state_name": _display(state_name),
        }
    if kind == "treaty_send_goods":
        if len(values) != 10:
            raise ValueError("bad treaty goods action")
        target_tag, target_id, side, type_key, type_name, first_id, second_id, \
            goods_key, goods_name, quantity = values
        return {
            "target_tag": target_tag,
            "target_id": _int_id(target_id, "treaty target"),
            "side": side, "type": _atom_arg(type_key, "treaty article"),
            "type_name": _display(type_name), "kind": kind,
            "first_id": _int_id(first_id, "article first"),
            "second_id": _int_id(second_id, "article second"),
            "goods_key": _atom_arg(goods_key, "article goods"),
            "goods_name": _display(goods_name),
            "quantity_milli": _int(quantity, "article quantity"),
        }
    if len(values) != 8:
        raise ValueError("bad treaty money action")
    target_tag, target_id, side, type_key, type_name, first_id, second_id, \
        quantity = values
    return {
        "target_tag": target_tag,
        "target_id": _int_id(target_id, "treaty target"),
        "side": side, "type": _atom_arg(type_key, "treaty article"),
        "type_name": _display(type_name), "kind": kind,
        "first_id": _int_id(first_id, "article first"),
        "second_id": _int_id(second_id, "article second"),
        "quantity_milli": _int(quantity, "article quantity"),
    }


def _treaty_send_check_guard(gate, pair, article_type, point, prefix,
                             quantity_ready):
    common = and_(
        gate, pair,
        _treaty_menu_visible(gate, pair, article_type, prefix),
        "GetVariableSystem.Exists('" + prefix + "_input_ready')",
        quantity_ready,
        _eq_str("ArticleDraft.GetArticleType.GetTooltipTag", article_type),
        _eq_str("ArticleDraft.GetFirstOrSource.GetIDString", point["first_id"]),
        _eq_str("ArticleDraft.GetSecondOrTarget.GetIDString", point["second_id"]),
    )
    if point["kind"] == "treaty_send_state":
        return and_(
            common,
            "State.IsValid",
            _eq_str("State.GetIDString", point["state_id"]),
            _eq_str("State.GetNameNoFormatting", point["state_name"]),
            "ArticleDraft.HasAllRequiredInputsSet",
            "ArticleDraft.IsPossible",
            "TreatyDraft.CanIncludeArticleDraft(ArticleDraft.Self)",
        ), "ArticleDraft.GetState"
    quantity = _eq_str(
        _milli("ArticleDraft.GetQuantity"),
        str(point["quantity_milli"]),
    )
    if point["kind"] == "treaty_send_goods":
        return and_(
            common,
            "Goods.IsValid",
            _eq_str("Goods.GetKey", point["goods_key"]),
            _eq_str("Goods.GetNameNoFormatting", point["goods_name"]),
            quantity,
            "ArticleDraft.HasAllRequiredInputsSet",
            "ArticleDraft.IsPossible",
            "TreatyDraft.CanIncludeArticleDraft(ArticleDraft.Self)",
        ), "ArticleDraft.GetGoods"
    return and_(
        common,
        quantity,
        "ArticleDraft.HasAllRequiredInputsSet",
        "ArticleDraft.IsPossible",
        "TreatyDraft.CanIncludeArticleDraft(ArticleDraft.Self)",
    ), None


def _treaty_send_menu_panel(gate, pair, side, article_type, point, *,
                            quantity_editable=False, prefix="m7ts"):
    a = "ArticleDraft."
    menu = _treaty_menu_visible(gate, pair, article_type, prefix)
    shape_done = "GetVariableSystem.Exists('" + prefix + "_shape_done')"
    body = state(
        prefix + "_menu_shape",
        and_(menu, "Not(" + shape_done + ")"),
        [
            emit(prefix + "_menu_target|", atom("1")),
            emit(prefix + "_shape|", _treaty_shape_fields()),
            "GetVariableSystem.Set('" + prefix + "_shape_done','1')",
        ],
        .14,
    )

    if point["kind"] == "treaty_send_state":
        body += state(
            prefix + "_state_count",
            and_(menu, shape_done, a + "RequiresInput('state')"),
            [emit(prefix + "_state_count|", "ToString_int32("
                  "GetDataModelSize(ArticleDraft.GetValidStates))")],
            .16,
        )
        body += model("ArticleDraft.GetValidStates", state(
            prefix + "_pick_state",
            and_(
                menu, shape_done,
                "Not(GetVariableSystem.Exists('" + prefix + "_picked'))",
                _eq_str("State.GetIDString", point["state_id"]),
                _eq_str("State.GetNameNoFormatting", point["state_name"]),
            ),
            [
                "GetVariableSystem.Set('" + prefix + "_picked','1')",
                emit(prefix + "_picked|", atom("state")),
                "ArticleDraft.SetState(State.Self)",
            ],
            .22,
        ))
        input_ready = context(
            "ArticleDraft.GetState",
            state(
                prefix + "_input_ready",
                and_(
                    menu, "GetVariableSystem.Exists('" + prefix + "_picked')",
                    "State.IsValid",
                    _eq_str("State.GetIDString", point["state_id"]),
                    _eq_str("State.GetNameNoFormatting", point["state_name"]),
                    "Not(GetVariableSystem.Exists('"
                    + prefix + "_input_ready'))",
                ),
                [
                    "GetVariableSystem.Set('" + prefix + "_input_ready','1')",
                    emit(prefix + "_input_ready|", atom("state")),
                ],
                .18,
            ),
        )
    elif point["kind"] == "treaty_send_goods":
        body += state(
            prefix + "_goods_count",
            and_(menu, shape_done, a + "RequiresInput('goods')"),
            [emit(prefix + "_goods_count|", "ToString_int32("
                  "GetDataModelSize(ArticleDraft.GetValidGoods))")],
            .16,
        )
        body += model("ArticleDraft.GetValidGoods", state(
            prefix + "_pick_goods",
            and_(
                menu, shape_done,
                "Not(GetVariableSystem.Exists('" + prefix + "_picked'))",
                _eq_str("Goods.GetKey", point["goods_key"]),
                _eq_str("Goods.GetNameNoFormatting", point["goods_name"]),
            ),
            [
                "GetVariableSystem.Set('" + prefix + "_picked','1')",
                emit(prefix + "_picked|", atom("goods")),
                "ArticleDraft.SetGood(Goods.Self)",
            ],
            .22,
        ))
        # Do not ask whether the good exists, read a range, or test validity
        # until SetGood has taken effect.
        body += state(
            prefix + "_goods_present",
            and_(
                gate, "GetVariableSystem.Exists('" + prefix + "_picked')",
                "ArticleDraft.HasInputValue('goods')",
                "Not(GetVariableSystem.Exists('" + prefix + "_goods_ready'))",
            ),
            [
                "GetVariableSystem.Set('" + prefix + "_goods_ready','1')",
                emit(prefix + "_goods_ready|", atom("1")),
            ],
            .16,
        )
        input_ready = context(
            "ArticleDraft.GetGoods",
            state(
                prefix + "_input_ready",
                and_(
                    menu,
                    "GetVariableSystem.Exists('" + prefix + "_goods_ready')",
                    "Goods.IsValid",
                    _eq_str("Goods.GetKey", point["goods_key"]),
                    _eq_str("Goods.GetNameNoFormatting", point["goods_name"]),
                    "Not(GetVariableSystem.Exists('"
                    + prefix + "_input_ready'))",
                ),
                [
                    "GetVariableSystem.Set('" + prefix + "_input_ready','1')",
                    emit(prefix + "_input_ready|", atom("goods")),
                ],
                .18,
            ),
        )
    else:
        input_ready = state(
            prefix + "_input_ready",
            and_(menu, shape_done,
                 "Not(GetVariableSystem.Exists('" + prefix + "_input_ready'))"),
            [
                "GetVariableSystem.Set('" + prefix + "_input_ready','1')",
                emit(prefix + "_input_ready|", atom("money")),
            ],
            .16,
        )
    body += input_ready

    if quantity_editable:
        body += state(
            prefix + "_set_quantity",
            and_(
                gate, pair, menu, shape_done,
                "GetVariableSystem.Exists('" + prefix + "_input_ready')",
                "Not(GetVariableSystem.Exists('" + prefix + "_quantity_set'))",
            ),
            [
                "GetVariableSystem.Set('" + prefix + "_quantity_set','1')",
                emit(prefix + "_quantity|", atom("1")),
                "ArticleDraft.SetQuantity("
                + atom(_fixed_literal(point["quantity_milli"])) + ")",
            ],
            .20,
        )
    quantity_ready = (
        "GetVariableSystem.Exists('" + prefix + "_quantity_set')"
        if quantity_editable
        else "Not(GetVariableSystem.Exists('"
             + prefix + "_quantity_set'))"
    )
    guard, scope = _treaty_send_check_guard(
        gate, pair, article_type, point, prefix, quantity_ready)
    read = state(
        prefix + "_check_input",
        and_(guard,
             "Not(GetVariableSystem.Exists('" + prefix + "_input_checked'))"),
        [
            "GetVariableSystem.Set('" + prefix + "_input_checked','1')",
            emit(prefix + "_input|", _treaty_full_fields()),
            emit(prefix + "_input_value|", _treaty_shape_fields()),
        ],
        .18,
    )
    add = state(
        prefix + "_add_article",
        and_(
            guard,
            "GetVariableSystem.Exists('" + prefix + "_input_checked')",
            "Not(GetVariableSystem.Exists('" + prefix + "_menu_added'))",
        ),
        [
            "GetVariableSystem.Set('" + prefix + "_menu_added','1')",
            "GetVariableSystem.Set('" + prefix + "_menu_closed','1')",
            emit(prefix + "_added|", atom("1")),
            "TreatyDraft.AddArticleDraft(ArticleDraft.Self)",
            "RightClickMenuManager.Close",
        ],
        .18,
    )
    body += context(scope, read + add) if scope else read + add
    body += state(
        prefix + "_menu_timeout",
        and_(
            gate, "GetVariableSystem.Exists('" + prefix + "_menu_opened')",
            "Not(GetVariableSystem.Exists('" + prefix + "_menu_closed'))",
        ),
        [
            "GetVariableSystem.Set('" + prefix + "_menu_closed','1')",
            "RightClickMenuManager.Close",
        ],
        2.40,
    )
    return body


def _treaty_send_main_panel(gate, pair, side, article_type, point,
                            quantity_editable):
    _source, selected_source, _owner = _TREATY_SIDES[side]
    body = state(
        "m7ts_pre_reset",
        and_(pair, "Not(GetVariableSystem.Exists('m7ts_pre_reset_done'))"),
        [
            "TreatyDraft.ResetAll",
            "GetVariableSystem.Set('m7ts_pre_reset_done','1')",
        ],
        .05,
    ) + _treaty_menu_open(
        gate, pair, side, article_type, "m7ts")
    body += state(
        "m7ts_count",
        and_(
            gate, pair,
            "GetVariableSystem.Exists('m7ts_menu_added')",
            "Not(GetVariableSystem.Exists('m7ts_count_done'))",
        ),
        [
            emit("m7ts_count|", "ToString_int32(GetDataModelSize("
                  + selected_source + "))"),
            "GetVariableSystem.Set('m7ts_count_done','1')",
        ],
        .12,
    )
    selected_count = "GetDataModelSize(" + selected_source + ")"
    watch = and_(
        gate, pair,
        "GetVariableSystem.Exists('m7ts_menu_added')",
        "GetVariableSystem.Exists('m7ts_count_done')",
        _eq_int(selected_count, 1),
        _eq_str("ArticleDraft.GetArticleType.GetTooltipTag", article_type),
        _eq_str("ArticleDraft.GetFirstOrSource.GetIDString",
                point["first_id"]),
        _eq_str("ArticleDraft.GetSecondOrTarget.GetIDString",
                point["second_id"]),
        "Not(GetVariableSystem.Exists('m7ts_ready_done'))",
    )
    item = state(
        "m7ts_ready",
        watch,
        [
            emit("m7ts_ready|", _treaty_full_fields()),
            "GetVariableSystem.Set('m7ts_ready_done','1')",
        ],
        .20,
    )
    if point["kind"] == "treaty_send_state":
        item += context(
            "ArticleDraft.GetState",
            state(
                "m7ts_ready_state",
                and_(
                    gate, "GetVariableSystem.Exists('m7ts_ready_done')",
                    "Not(GetVariableSystem.Exists('m7ts_ready_state_done'))",
                    "State.IsValid",
                ),
                [
                    emit("m7ts_ready_state|", "State.GetIDString"),
                    "GetVariableSystem.Set('m7ts_ready_state_done','1')",
                ],
                .18,
            ),
        )
    elif point["kind"] == "treaty_send_goods":
        item += context(
            "ArticleDraft.GetGoods",
            state(
                "m7ts_ready_goods",
                and_(
                    gate, "GetVariableSystem.Exists('m7ts_ready_done')",
                    "Not(GetVariableSystem.Exists('m7ts_ready_goods_done'))",
                    "Goods.IsValid",
                ),
                [
                    emit("m7ts_ready_goods|", "Goods.GetKey"),
                    "GetVariableSystem.Set('m7ts_ready_goods_done','1')",
                ],
                .18,
            ),
        )
    # Recheck the exact selected article immediately before SendProposal;
    # opening the menu or selecting a candidate is never sufficient.
    send_guard = and_(
        gate, pair,
        "GetVariableSystem.Exists('m7ts_menu_added')",
        "GetVariableSystem.Exists('m7ts_ready_done')",
        _eq_int(selected_count, 1),
        _eq_str("ArticleDraft.GetArticleType.GetTooltipTag", article_type),
        _eq_str("ArticleDraft.GetFirstOrSource.GetIDString",
                point["first_id"]),
        _eq_str("ArticleDraft.GetSecondOrTarget.GetIDString",
                point["second_id"]),
        "Not(GetVariableSystem.Exists('m7ts_sent'))",
        "IsValid(TreatyDraft.SendProposal)",
        "Not(ShouldAskConfirmation(TreatyDraft.SendProposal))",
    )
    if point["kind"] != "treaty_send_state":
        send_guard = and_(
            send_guard,
            _eq_str(_milli("ArticleDraft.GetQuantity"),
                    str(point["quantity_milli"])),
        )
    scope = None
    if point["kind"] == "treaty_send_state":
        scope = "ArticleDraft.GetState"
        send_guard = and_(
            send_guard,
            "GetVariableSystem.Exists('m7ts_ready_state_done')",
            "State.IsValid",
            _eq_str("State.GetIDString", point["state_id"]),
        )
    elif point["kind"] == "treaty_send_goods":
        scope = "ArticleDraft.GetGoods"
        send_guard = and_(
            send_guard,
            "GetVariableSystem.Exists('m7ts_ready_goods_done')",
            "Goods.IsValid",
            _eq_str("Goods.GetKey", point["goods_key"]),
        )
    send = state(
        "m7ts_send",
        send_guard,
        [
            "GetVariableSystem.Set('m7ts_sent','1')",
            emit("m7ts_called|", atom("1")),
            "Execute(TreatyDraft.SendProposal)",
            "TreatyDraft.ResetAll",
            "InformationPanelBar.ClosePanel",
        ],
        .15,
    )
    item += context(scope, send) if scope else send
    body += model(selected_source, item)
    body += state(
        "m7ts_finish",
        and_(
            gate, pair,
            "GetVariableSystem.Exists('m7ts_menu_opened')",
            "Not(GetVariableSystem.Exists('m7ts_sent'))",
        ),
        [
            "RightClickMenuManager.Close",
            "TreatyDraft.ResetAll",
            "InformationPanelBar.ClosePanel",
            "GetVariableSystem.Set('m7ts_finished','1')",
        ],
        3.50,
    )
    return body


def _treaty_send_parts(gate, target_id, point, *, self_tag,
                       quantity_editable=False):
    pair = _treaty_target_pair_guard(target_id, self_tag)
    side = point["side"]
    article_type = point["type"]
    return (
        _treaty_send_main_panel(
            gate, pair, side, article_type, point, quantity_editable),
        _treaty_send_menu_panel(
            gate, pair, side, article_type, point,
            quantity_editable=quantity_editable),
    )


def _treaty_send_panel(gate, target_id, point, *, self_tag,
                       quantity_editable=False):
    treaty, menu = _treaty_send_parts(
        gate, target_id, point, self_tag=self_tag,
        quantity_editable=quantity_editable)
    return treaty + menu


def _treaty_parameter_key(row):
    return (
        row["actor_id"], row["recipient_id"], bool(row.get("ambiguous")),
        tuple(sorted(_article_parameter_fp(item) for item in row["articles"])),
    )


def _enforced_parameter_key(row):
    treaty = row["treaty"]
    return (
        treaty["first_id"], treaty["second_id"], bool(row.get("ambiguous")),
        tuple(sorted(_article_parameter_fp(item) for item in row["articles"])),
    )


def _draft_parameter_key(row):
    treaty = row["treaty"]
    return (
        treaty["first_id"], treaty["second_id"], bool(row.get("ambiguous")),
        tuple(sorted(_article_parameter_fp(item) for item in row["articles"])),
    )


def _treaty_delta(before, after, key):
    old = Counter(key(row) for row in before)
    fresh = []
    for row in after:
        current = key(row)
        if old[current]:
            old[current] -= 1
        else:
            fresh.append(row)
    return fresh


def _article_matches_point(article, point, *, quantity=True):
    if article.get("type") not in (point["type"], point.get("type_name")):
        return False
    if (article.get("first_id"), article.get("second_id")) != (
            point["first_id"], point["second_id"]):
        return False
    if point["kind"] == "treaty_send_state":
        return article.get("state_id") == point["state_id"]
    if point["kind"] == "treaty_send_goods":
        if article.get("goods_key") != point["goods_key"]:
            return False
    if not quantity:
        return True
    try:
        actual = int(article.get("quantity_milli"))
        expected = int(point["quantity_milli"])
    except (TypeError, ValueError):
        return False
    return actual == expected


def _single_article_matches(row, point):
    articles = row.get("articles", ())
    return bool(
        not row.get("ambiguous")
        and len(articles) == 1
        and _article_matches_point(articles[0], point, quantity=True)
    )


def _proposal_matches_point(row, point, self_id):
    treaty = row.get("treaty")
    return bool(
        row.get("actor_id") == self_id
        and row.get("recipient_id") == point["target_id"]
        and not row.get("ambiguous")
        and (treaty is None or {
            treaty.get("first_id"), treaty.get("second_id")}
            == {self_id, point["target_id"]})
        and _single_article_matches(row, point)
    )


def _draft_matches_point(row, point, self_id):
    return bool(
        {row.get("first_id"), row.get("second_id")}
        == {self_id, point["target_id"]}
        and _single_article_matches(row, point)
    )


def _enforced_matches_point(row, point, self_id):
    treaty = row["treaty"]
    return bool(
        {treaty.get("first_id"), treaty.get("second_id")}
        == {self_id, point["target_id"]}
        and _single_article_matches(row, point)
    )


def _treaty_send_result(b, tag, y, m, action):
    kind, args = action.kind, action.args
    point = _treaty_send_point(kind, args)
    if point["side"] not in _TREATY_SIDES:
        raise ValueError("unknown treaty side")
    world = _read_world(
        b, tag, y, m, states=False, signable=True)
    target = world["countries_by_id"].get(point["target_id"])
    if (target is None or target["tag"] != point["target_tag"]
            or not target["signable"]
            or world["self_id"] == point["target_id"]):
        return _result(
            kind, False, False, stage="unavailable",
            params_verified=False, proposal_verified=False,
            effective=False, detail="treaty target or signability changed")
    before_proposals = _read_proposals(b, tag, y, m)
    before_enforced = _read_enforced_treaties(b, tag, y, m)
    before_drafts = _read_treaty_drafts(b, tag, y, m)
    if any({row["first_id"], row["second_id"]}
           == {world["self_id"], point["target_id"]}
           for row in before_drafts):
        return _result(
            kind, False, False, before_proposals, before_proposals,
            stage="draft-exists", params_verified=False,
            proposal_verified=False, effective=False,
            detail="an unsent treaty draft already addresses this country")
    gate = local(tag, y, m)
    clear = state(
        "m7ts_clear",
        gate,
        [
            "InformationPanelBar.ClosePanel",
            "GetVariableSystem.Clear('m7ts_menu_opened')",
            "GetVariableSystem.Clear('m7ts_shape_done')",
            "GetVariableSystem.Clear('m7ts_picked')",
            "GetVariableSystem.Clear('m7ts_goods_ready')",
            "GetVariableSystem.Clear('m7ts_input_ready')",
            "GetVariableSystem.Clear('m7ts_quantity_set')",
            "GetVariableSystem.Clear('m7ts_input_checked')",
            "GetVariableSystem.Clear('m7ts_menu_added')",
            "GetVariableSystem.Clear('m7ts_menu_closed')",
            "GetVariableSystem.Clear('m7ts_count_done')",
            "GetVariableSystem.Clear('m7ts_ready_done')",
            "GetVariableSystem.Clear('m7ts_ready_state_done')",
            "GetVariableSystem.Clear('m7ts_ready_goods_done')",
            "GetVariableSystem.Clear('m7ts_sent')",
            "GetVariableSystem.Clear('m7ts_finished')",
            "GetVariableSystem.Clear('m7ts_pre_reset_done')",
            "GetVariableSystem.Clear('m7to_arm')",
            "GetVariableSystem.Clear('m7to_clicked')",
        ],
        .02,
    )
    # Read the selected draft before choosing whether the live quantity input
    # needs SetQuantity.  This first run never sends.
    probe = _read_treaty_article(
        b, tag, y, m, point["target_id"], point["target_tag"],
        point["side"], point["type"])
    if probe is None:
        return _result(
            kind, False, False, before_proposals, before_proposals,
            stage="unavailable", params_verified=False,
            proposal_verified=False, effective=False,
            detail="treaty article is no longer available")
    params = _parse_treaty_send_point_from_probe(kind, point, probe)
    live_range = probe
    if kind == "treaty_send_goods":
        live_range = _read_treaty_goods_range(
            b, tag, y, m, point["target_id"], point["target_tag"],
            point["side"], point["type"],
            point["goods_key"], point["goods_name"])
        if live_range is None:
            return _result(
                kind, False, False, before_proposals, before_proposals,
                stage="unavailable", params_verified=False,
                proposal_verified=False, effective=False,
                detail="treaty goods input changed before send")
        params = _parse_treaty_send_point_from_probe(
            kind, point, live_range)
    if kind in ("treaty_send_goods", "treaty_send_money"):
        point["min_quantity"] = live_range["min_quantity"]
        point["max_quantity"] = live_range["max_quantity"]
    has_quantity = kind in ("treaty_send_money", "treaty_send_goods")
    quantity_editable = has_quantity and point["max_quantity"] > point["min_quantity"]
    if has_quantity and not (
            point["min_quantity"] * 1000 <= point["quantity_milli"]
            <= point["max_quantity"] * 1000):
        return _result(
            kind, False, False, before_proposals, before_proposals,
            stage="unavailable", params_verified=False,
            proposal_verified=False, effective=False,
            detail="treaty quantity outside live input range")
    panel, menu = _treaty_send_parts(
        gate, point["target_id"], point, self_tag=tag,
        quantity_editable=quantity_editable)
    send_panels = _panels(
        overview=_treaty_open_panel(
            gate, point["target_id"], point["target_tag"]),
        treaty=panel, right_click=menu, right_click_both=True,
    )
    rows = b.run(
        clear + _open_treaty_body(
            gate, point["target_id"], point["target_tag"]), gate,
        delay=4.00, timeout=60,
        panels=send_panels,
    )
    called = _marker(rows, "m7ts_called")
    ready = _rows(rows, "m7ts_ready|")
    counts = _rows(rows, "m7ts_count|")
    if len(counts) > 1:
        raise ValueError("duplicate selected draft count")
    if counts and _int(counts[0], "selected draft count") != len(ready):
        raise ValueError("incomplete selected draft read")
    ready_state = _rows(rows, "m7ts_ready_state|")
    ready_goods = _rows(rows, "m7ts_ready_goods|")
    if len(ready) == 1:
        draft_fact = _parse_menu_article(ready[0])
        _apply_selected_article_values(
            draft_fact, ready_state, ready_goods, "sent treaty article")
    else:
        if ready_state or ready_goods:
            raise ValueError("treaty ready state without article")
        draft_fact = None
    draft_verified = bool(
        draft_fact
        and _article_matches_point(draft_fact, point, quantity=True))
    params_verified = draft_verified
    after_proposals = _read_proposals(b, tag, y, m)
    after_enforced = _read_enforced_treaties(b, tag, y, m)
    after_drafts = _read_treaty_drafts(b, tag, y, m)
    new_proposals = [
        row for row in _treaty_delta(
            before_proposals, after_proposals, _treaty_parameter_key)
        if _proposal_matches_point(row, point, world["self_id"])
    ]
    new_enforced = [
        row for row in _treaty_delta(
            before_enforced, after_enforced, _enforced_parameter_key)
        if _enforced_matches_point(row, point, world["self_id"])
    ]
    new_drafts = [
        row for row in _treaty_delta(
            before_drafts, after_drafts, _draft_parameter_key)
        if _draft_matches_point(row, point, world["self_id"])
    ]
    in_force = bool(called and draft_verified and new_enforced)
    proposed = bool(called and draft_verified and new_proposals)
    verified = bool(in_force or proposed)
    stage = (
        "in_force" if in_force
        else "proposed" if proposed
        else "called-unverified" if called
        else "draft-read" if draft_verified
        else "not-called"
    )
    return _result(
        kind, called, verified, before_proposals, after_proposals,
        stage=stage, params_verified=params_verified,
        proposal_verified=proposed, effective=in_force,
        draft_verified=draft_verified,
        before_drafts=before_drafts, after_drafts=after_drafts,
        new_drafts=new_drafts,
        before_enforced=before_enforced, after_enforced=after_enforced,
        new_proposals=new_proposals, new_enforced=new_enforced,
        draft=draft_fact, probe=probe, params=params,
        quantity_editable=quantity_editable,
    )


def _parse_treaty_send_point_from_probe(kind, point, probe):
    """Bind the UI re-read to the requested state/goods/quantity."""
    if probe["type"] != point["type"]:
        raise ValueError("treaty probe article changed")
    if (probe["first_id"], probe["second_id"]) != (
            point["first_id"], point["second_id"]):
        raise ValueError("treaty probe parties changed")
    if kind == "treaty_send_state":
        matches = [row for row in probe["states"]
                   if row["id"] == point["state_id"]
                   and row["name"] == point["state_name"]]
        if len(matches) != 1:
            raise ValueError("treaty state input no longer unique")
    elif kind == "treaty_send_goods":
        matches = [row for row in probe["goods"]
                   if row["key"] == point["goods_key"]
                   and row["name"] == point["goods_name"]]
        if len(matches) != 1:
            raise ValueError("treaty goods input no longer unique")
    elif point["quantity_milli"] < probe["min_quantity"] * 1000 \
            or point["quantity_milli"] > probe["max_quantity"] * 1000:
        raise ValueError("treaty quantity outside live draft range")
    return probe


# ---------------------------------------------------------------------------
# State-targeted diplomatic plays.  The overview opens the exact confirmation
# window; the popup probe rechecks every identity field before ConfirmAction.
# ---------------------------------------------------------------------------

def _play_confirm_fields():
    c = "DiplomaticPlayConfirmation."
    return _cat(
        c + "GetType.GetTooltipTag",
        c + "GetType.GetName",
        c + "GetInitiatorCountry.GetIDString",
        c + "GetInitiatorCountry.GetTagName",
        c + "GetTargetCountry.GetIDString",
        c + "GetTargetCountry.GetTagName",
        _bit("IsValid(" + c + "ConfirmAction)"),
        _bit(c + "WillForceDiplomaticPlay"),
        _bit(c + "WillCallInObligation"),
    )


def _play_confirm_guard(candidate, self_id, self_tag):
    c = "DiplomaticPlayConfirmation."
    definition = candidate.get("subject_definition")
    guard = and_(
        "GetVariableSystem.Exists('m7ps_opened')",
        "PdxGuiWidget.IsVisible",
        _eq_str(c + "GetType.GetTooltipTag", candidate["play_key"]),
        _eq_str(c + "GetInitiatorCountry.GetIDString", self_id),
        _eq_str(c + "GetInitiatorCountry.GetTagName", self_tag),
        _eq_str(c + "GetTargetCountry.GetIDString", candidate["owner_id"]),
        _eq_str(c + "GetTargetCountry.GetTagName", candidate["owner_tag"]),
        # DiplomaticPlayConfirmation exposes type/initiator/target/definition;
        # it has no GetTargetState promote. The state ID is bound at the stock
        # State.GetPotentialDiploPlays click and rechecked in the after-state
        # war goal delta.
        "IsValid(" + c + "ConfirmAction)",
    )
    if definition is not None:
        guard = and_(
            guard,
            c + "GetCountryDefinition.IsValid",
            _eq_str(c + "GetCountryDefinition.GetNameDef", definition),
        )
    return guard


def _play_confirm_optional_facts(gate):
    c = "DiplomaticPlayConfirmation."
    visible = and_(
        gate, "PdxGuiWidget.IsVisible",
        "GetVariableSystem.Exists('m7ps_opened')",
    )
    return state(
        "m7ps_fact_definition",
        and_(visible, c + "GetCountryDefinition.IsValid",
             "Not(GetVariableSystem.Exists('m7ps_definition_seen'))"),
        [
            "GetVariableSystem.Set('m7ps_definition_seen','1')",
            emit("m7ps_definition|",
                 c + "GetCountryDefinition.GetNameDef"),
        ],
        .42,
    )


def _play_confirm_open_widget(gate, candidate, self_id):
    owner_match = and_(
        _eq_str("State.GetCountry.GetIDString", candidate["owner_id"]),
        _eq_str("State.GetCountry.GetTagName", candidate["owner_tag"]),
        _eq_str("State.GetIDString", candidate["state_id"]),
    )
    opened = "GetVariableSystem.Exists('m7ps_opened')"
    if candidate["kind"] == "standard":
        command = "DiplomaticPlayType.GetStartCommandState(GetPlayer,State.Self)"
        guard = and_(
            gate, owner_match, "State.IsValid",
            _eq_str("DiplomaticPlayType.GetTooltipTag", candidate["play_key"]),
            "IsValid(" + command + ")",
            "Not(" + opened + ")",
        )
        calls = [
            "GetVariableSystem.Set('m7ps_opened','1')",
            emit("m7ps_open|", atom("1")),
            "DiplomaticPlayType.ShowConfirmationState(State.Self)",
        ]
    else:
        play_type = "GetDiplomaticPlayType('dp_return_state_to_subject')"
        command = (
            play_type + ".GetStartCommandStateWithDefinition(GetPlayer,"
            "State.Self,Country.GetDefinition)"
        )
        guard = and_(
            gate, owner_match, "State.IsValid", "Country.IsValid",
            _eq_str(play_type + ".GetTooltipTag", candidate["play_key"]),
            _eq_str("Country.GetIDString", candidate["subject_id"]),
            _eq_str("Country.GetTagName", candidate["subject_tag"]),
            _eq_str("Country.GetDefinition.GetNameDef",
                    candidate["subject_definition"]),
            "IsValid(" + command + ")",
            "Not(" + opened + ")",
        )
        calls = [
            "GetVariableSystem.Set('m7ps_opened','1')",
            emit("m7ps_open|", atom("1")),
            play_type + ".ShowConfirmationStateWithDefinition("
            "State.Self,Country.GetDefinition)",
        ]
    return state("m7ps_choose", guard, calls, .34)


def _play_open_body(gate, candidate, self_id):
    return model(
        "DiplomaticOverviewPanel.GetCountries",
        state(
            "m7ps_country",
            and_(gate, _eq_str("Country.GetIDString", candidate["owner_id"]),
                 _eq_str("Country.GetTagName", candidate["owner_tag"])),
            [emit("m7ps_country|", atom("1"))],
            .08,
        )
        + model(
            "Country.AccessStates",
            state(
                "m7ps_state",
                and_(gate, _eq_str("State.GetIDString", candidate["state_id"])),
                [],
                .10,
            )
            + model(
                "State.GetPotentialDiploPlays" if candidate["kind"] == "standard"
                else "State.GetReturnStateToSubjectCandidates",
                _play_confirm_open_widget(gate, candidate, self_id),
            ),
        ),
    )


def _play_confirm_panel(candidate, gate, self_id, self_tag):
    c = "DiplomaticPlayConfirmation."
    guard = _play_confirm_guard(candidate, self_id, self_tag)
    # A plain confirmation sends a demand that the AI may accept, leaving no
    # diplomatic play to read back. Stock popups.gui:3164-3178 exposes
    # ToggleForceDiplomaticPlay to bypass the demand and start the play now.
    toggle = state(
        "m7ps_force_toggle",
        and_(
            gate, guard, "IsValid(" + c + "ConfirmAction)",
            "Not(" + c + "WillCallInObligation)",
            "Not(" + c + "WillForceDiplomaticPlay)",
        ),
        [
            emit("m7ps_forced|", atom("1")),
            c + "ToggleForceDiplomaticPlay",
        ],
        .22,
    )
    safe = and_(
        gate, guard, "IsValid(" + c + "ConfirmAction)",
        c + "WillForceDiplomaticPlay",
        "Not(" + c + "WillCallInObligation)",
    )
    commit = state(
        "m7ps_commit",
        and_(safe, "Not(GetVariableSystem.Exists('m7ps_committed'))"),
        [
            "GetVariableSystem.Set('m7ps_committed','1')",
            emit("m7ps_called|", atom("1")),
            "Execute(" + c + "ConfirmAction)",
            "PopupManager.HideDiplomaticPlayConfirmation",
        ],
        .32,
    )
    mismatch = state(
        "m7ps_confirm_mismatch",
        and_(gate, "Not(" + safe + ")",
             "Not(GetVariableSystem.Exists('m7ps_seen'))"),
        [
            "GetVariableSystem.Set('m7ps_seen','1')",
            emit("m7ps_confirm|", _play_confirm_fields()),
            emit("m7ps_blocked|", atom("1")),
            "PopupManager.HideDiplomaticPlayConfirmation",
        ],
        .86,
    )
    return _play_confirm_optional_facts(gate) + toggle + commit + mismatch


def _normalise_play_candidate(row):
    out = dict(row)
    out["kind"] = "return" if "subject_definition" in row else "standard"
    return out


def _play_confirm_candidate(world, *, state_id, owner_id, owner_tag,
                            play_key, state_name=None, play_name=None,
                            subject_id=None, subject_tag=None,
                            subject_definition=None):
    rows = world["return_plays"] if subject_definition is not None else world["state_plays"]
    matches = [
        _normalise_play_candidate(row)
        for row in rows
        if row["state_id"] == state_id
        and row["owner_id"] == owner_id and row["owner_tag"] == owner_tag
        and row["play_key"] == play_key
        and row.get("can_start", True)
        and (state_name is None or row["state"] == state_name)
        and (play_name is None or row["play"] == play_name)
        and (subject_definition is None or (
            row["subject_id"] == subject_id
            and row["subject_tag"] == subject_tag
            and row["subject_definition"] == subject_definition
        ))
    ]
    if len(matches) != 1:
        return None
    return matches[0]


def _peek_play_fields(rows):
    values = _rows(rows, "m7ps_confirm|")
    if not values:
        return None
    if len(values) != 1:
        raise ValueError("duplicate play confirmation row")
    p = values[0].split("|", 8)
    if len(p) != 9 or set(p[6:]) - {"0", "1"}:
        raise ValueError("bad play confirmation row")
    state_values = _rows(rows, "m7ps_state|")
    definition_values = _rows(rows, "m7ps_definition|")
    if len(state_values) > 1 or len(definition_values) > 1:
        raise ValueError("duplicate play confirmation option")
    return {
        "play_key": _atom_arg(p[0], "confirmed play type"),
        "play": _display(p[1]),
        "initiator_id": _int_id(p[2], "confirmed initiator"),
        "initiator": p[3],
        "target_id": _int_id(p[4], "confirmed target"),
        "target": p[5],
        "state_id": (None if not state_values else _int_id(
            state_values[0], "confirmed state")),
        "definition": None if not definition_values else definition_values[0],
        "valid": p[6] == "1",
        "force": p[7] == "1",
        "call_obligation": p[8] == "1",
    }


def _run_play_confirmation(b, tag, y, m, candidate, *, execute):
    gate = local(tag, y, m)
    world = _read_world(
        b, tag, y, m, states=True,
        plays=candidate["kind"] == "standard",
        returns=candidate["kind"] == "return",
    )
    if world["self_id"] == candidate["owner_id"]:
        return False, False, None
    current = _play_confirm_candidate(
        world,
        state_id=candidate["state_id"],
        owner_id=candidate["owner_id"],
        owner_tag=candidate["owner_tag"],
        play_key=candidate["play_key"],
        state_name=candidate["state"],
        play_name=candidate["play_name"],
        subject_id=candidate.get("subject_id"),
        subject_tag=candidate.get("subject_tag"),
        subject_definition=candidate.get("subject_definition"),
    )
    if current is None:
        return False, False, None
    prefix_clear = state(
        "m7ps_clear",
        gate,
        [
            "GetVariableSystem.Clear('m7ps_opened')",
            "GetVariableSystem.Clear('m7ps_committed')",
            "GetVariableSystem.Clear('m7ps_seen')",
            "GetVariableSystem.Clear('m7ps_state_seen')",
            "GetVariableSystem.Clear('m7ps_definition_seen')",
        ],
        .02,
    )
    opening = _open_overview(gate)
    overview = _play_open_body(gate, current, world["self_id"])
    if execute:
        popup = _play_confirm_panel(
            current, gate, world["self_id"], world["self_tag"])
    else:
        c = "DiplomaticPlayConfirmation."
        safe = and_(
            gate, _play_confirm_guard(
                current, world["self_id"], world["self_tag"]),
            "IsValid(" + c + "ConfirmAction)",
            "Not(" + c + "WillForceDiplomaticPlay)",
            "Not(" + c + "WillCallInObligation)",
        )
        popup = _play_confirm_optional_facts(gate) + state(
            "m7ps_peek",
            and_(gate, safe, "Not(GetVariableSystem.Exists('m7ps_seen'))"),
            [
                "GetVariableSystem.Set('m7ps_seen','1')",
                emit("m7ps_confirm|", _play_confirm_fields()),
                "PopupManager.HideDiplomaticPlayConfirmation",
            ],
            .42,
        ) + state(
            "m7ps_peek_block",
            and_(gate, "Not(" + safe + ")",
                 "Not(GetVariableSystem.Exists('m7ps_seen'))"),
            [
                "GetVariableSystem.Set('m7ps_seen','1')",
                emit("m7ps_confirm|", _play_confirm_fields()),
                emit("m7ps_blocked|", atom("1")),
                "PopupManager.HideDiplomaticPlayConfirmation",
            ],
            .58,
        )
    close = _close_panel("m7ps", gate, 1.65)
    rows = b.run(
        context(local_country(), prefix_clear + opening + close),
        gate,
        delay=2.05,
        timeout=38,
        panels=_panels(overview=overview, play_popup=popup),
    )
    called = _marker(rows, "m7ps_called")
    blocked = _marker(rows, "m7ps_blocked")
    fact = _peek_play_fields(rows)
    if fact is not None:
        fact["self_id"] = world["self_id"]
        fact["self_tag"] = world["self_tag"]
    return called, blocked, fact


def _play_start_result(b, tag, y, m, kind, args):
    if kind == "play_start_state":
        target, target_id, state_id, state_name, play_key, play_name = (
            str(args[0]), _int_id(args[1], "target country"),
            _int_id(args[2], "target state"), _display(args[3]),
            _atom_arg(args[4], "play type"), _display(args[5]))
        candidate = {
            "kind": "standard", "owner_id": target_id, "owner_tag": target,
            "state_id": state_id, "state": state_name, "play_key": play_key,
            "play_name": play_name,
        }
    else:
        (owner, owner_id, state_id, state_name, subject, subject_id,
         definition, play_key, play_name) = (
            str(args[0]), _int_id(args[1], "target country"),
            _int_id(args[2], "target state"), _display(args[3]),
            str(args[4]), _int_id(args[5], "subject country"),
            _atom_arg(args[6], "subject definition"),
            _atom_arg(args[7], "play type"), _display(args[8]))
        candidate = {
            "kind": "return", "owner_id": owner_id, "owner_tag": owner,
            "state_id": state_id, "state": state_name,
            "subject_id": subject_id, "subject_tag": subject,
            "subject_definition": definition,
            "play_key": play_key, "play_name": play_name,
        }

    def matches(confirmation, blocked):
        return bool(
            confirmation is not None and not blocked
            and confirmation["valid"]
            and not confirmation["call_obligation"]
            and not confirmation["force"]
            and confirmation["state_id"] in (None, candidate["state_id"])
            and confirmation["self_id"] == confirmation["initiator_id"]
            and confirmation["self_tag"] == confirmation["initiator"]
            and confirmation["play_key"] == candidate["play_key"]
            and confirmation["target_id"] == candidate["owner_id"]
            and confirmation["target"] == candidate["owner_tag"]
            and (candidate["kind"] != "return"
                 or confirmation["definition"]
                 == candidate["subject_definition"])
        )

    called, blocked, peek_confirmation = _run_play_confirmation(
        b, tag, y, m, candidate, execute=False)
    if not matches(peek_confirmation, blocked):
        return _result(kind, False, False, stage="unavailable",
                       detail="play confirmation no longer matches or uses an implicit option",
                       confirmation=peek_confirmation)
    self_id = peek_confirmation["self_id"]
    self_tag = peek_confirmation["self_tag"]

    before_plays = _read_active_plays(b, tag, y, m)
    before_goals = _read_play_goals(b, tag, y, m)
    called, blocked, _confirmation_after = _run_play_confirmation(
        b, tag, y, m, candidate, execute=True)
    after_plays = _read_active_plays(b, tag, y, m)
    after_goals = _read_play_goals(b, tag, y, m)

    before_counts = Counter(row["fingerprint"] for row in before_plays)
    fresh = [
        row for row in after_plays
        if before_counts[row["fingerprint"]] == 0
        and row["initiator_id"] == self_id
        and row["initiator"] == self_tag
        and row["target_id"] == candidate["owner_id"]
        and row["target"] == candidate["owner_tag"]
        and row["play_key"] == candidate["play_key"]
    ]
    fresh.sort(key=lambda row: row["start"])
    state_goal = None
    if len(fresh) == 1:
        new_fp = fresh[-1]["fingerprint"]
        state_goals = [
            row for row in _new_rows_delta(
                before_goals, after_goals, lambda goal: goal["semantic_fingerprint"])
            if row["play_fp"] == new_fp
            and row["target_id"] == candidate["owner_id"]
            and row["holder_id"] in (self_id, candidate.get("subject_id"))
            and candidate["state_id"] in (
                row.get("target_state_id"), row.get("state_id"))
        ]
        state_goal = state_goals[0] if len(state_goals) == 1 else None
    verified = bool(called and not blocked and state_goal)
    return _result(
        kind, called, verified, before_plays, after_plays,
        stage="effective" if verified else ("called-unverified" if called else "not-started"),
        blocked=blocked, confirmation=peek_confirmation,
        force_requested=True,
        target_tag=candidate["owner_tag"], target_id=candidate["owner_id"],
        state_id=candidate["state_id"], state_name=candidate["state"],
        play_key=candidate["play_key"], play_name=play_name,
        before_goals=before_goals, after_goals=after_goals,
        new_play=fresh[-1] if len(fresh) == 1 else None,
        matching_state_goal=state_goal,
    )


# ---------------------------------------------------------------------------
# War goals.  Parameterized demands are edited through the stock right-click
# input template created by ToggleWarGoalArticleTypeInput, copied back to the
# selected WarGoalDraft, and committed with the stock AddWarGoal command.
# ---------------------------------------------------------------------------

def _wargoal_play_guard(play):
    return and_(legacy._play_guard(play),
                _eq_str("DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag", play["play_key"]))


def _open_wargoal_body(gate, play):
    guard = and_(
        gate, _wargoal_play_guard(play),
        "DiplomaticPlay.CanAddWarGoal(GetPlayer.Self)",
    )
    return context(
        local_country(),
        model(
            PLAYS,
            state(
                "m7wg_open",
                guard,
                ["InformationPanelBar.OpenAddWarGoalPanel("
                 "DiplomaticPlay.Self,GetPlayer.Self)"],
                .08,
            ),
        ),
    )


def _wargoal_draft_fields():
    w = "WarGoalDraft."
    return _cat(
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
        w + "GetNameNoFormatting",
        w + "GetHolder.GetIDString",
        w + "GetHolder.GetTagName",
        _bit(w + "GetTarget.IsValid"),
        _bit(w + "HoldsArticle"),
    )


def _read_wargoal_types(b, tag, y, m, play):
    gate = local(tag, y, m)
    panel = state(
        "m7wt_count",
        and_(gate, _wargoal_play_guard(play),
             "Not(AddWarGoalPanel.HasSelectedWarGoalType)"),
        [emit("m7wt_count|", "ToString_int32("
              "GetDataModelSize(AddWarGoalPanel.AccessShownWarGoalTypes))"),
         emit("m7wt_play|", _cat(
             "DiplomaticPlay.GetInitiator.GetIDString", "DiplomaticPlay.GetTarget.GetIDString",
             "DiplomaticPlay.GetStartDate", "DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag",
             "ToString_int32(DiplomaticPlay.GetEscalation)", "DiplomaticPlay.GetPhaseName",
             _bit("DiplomaticPlay.IsTargetOrInitiator(GetPlayer.Self)"),
             _bit("DiplomaticPlay.CanAddWarGoal(GetPlayer.Self)")))],
        .30,
    )
    panel += model(
        "AddWarGoalPanel.AccessShownWarGoalTypes",
        state(
            "m7wt_row",
            and_(gate, _wargoal_play_guard(play),
                 "Not(AddWarGoalPanel.HasSelectedWarGoalType)"),
            [emit("m7wt_row|", _cat(
                "WarGoalType.GetNameNoFormatting",
                "WarGoalType.GetNameNoFormatting",
            ))],
            .36,
        ),
    )
    panel += _close_panel("m7wt", gate, 1.05)
    rows = b.run(
        _open_wargoal_body(gate, play), gate, delay=1.35, timeout=26,
        panels=_panels(wargoal=panel),
    )
    raw = _rows(rows, "m7wt_row|")
    counts = _rows(rows, "m7wt_count|")
    if len(counts) != 1 or _int(counts[0], "war goal type count") != len(raw):
        raise ValueError("incomplete war goal type scan")
    out = []
    seen = set()
    for value in raw:
        p = value.split("|", 1)
        if len(p) != 2:
            raise ValueError("bad war goal type row")
        key = _atom_arg(p[0], "war goal type key")
        if key in seen:
            raise ValueError("duplicate war goal type")
        seen.add(key)
        out.append({"key": key, "name": _display(p[1])})
    return out


def _wargoal_select_body(gate, play, type_key):
    choose = model(
        "AddWarGoalPanel.AccessShownWarGoalTypes",
        state(
            "m7wd_choose",
            and_(
                gate, _wargoal_play_guard(play),
                "Not(AddWarGoalPanel.HasSelectedWarGoalType)",
                _eq_str("WarGoalType.GetNameNoFormatting", type_key),
            ),
            ["AddWarGoalPanel.SetSelectedWarGoalType(WarGoalType.Self)"],
            .28,
        ),
    )
    # Selection can precede the data-model refresh. In the AUS capture a
    # count of zero was followed by three rows. Sample the count after the
    # row callbacks and still reject any disagreement.
    selected = and_(gate, _wargoal_play_guard(play),
                    "AddWarGoalPanel.HasSelectedWarGoalType")
    ready = and_(selected, "WarGoalDraft.IsValid",
                 _eq_str("WarGoalDraft.GetType.GetNameNoFormatting", type_key))
    drafts = state(
        "m7wd_count",
        selected,
        [emit("m7wd_count|", "ToString_int32("
              "GetDataModelSize(AddWarGoalPanel.AccessShownWarGoals))")],
        .80,
    )
    drafts += model(
        "AddWarGoalPanel.AccessShownWarGoals",
        state(
            "m7wd_row",
            ready,
            [emit("m7wd_row|", _wargoal_draft_fields())],
            .58,
        )
        + state(
            "m7wd_target_value",
            and_(ready, "WarGoalDraft.GetTarget.IsValid"),
            [emit("m7wd_target|", _cat(
                "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
                "WarGoalDraft.GetTarget.GetIDString",
                "WarGoalDraft.GetTarget.GetTagName",
            ))],
            .60,
        )
        + context(
            "WarGoalDraft.GetTargetState",
            state(
                "m7wd_target_state_value",
                and_(ready, "State.IsValid"),
                [emit("m7wd_target_state|", _cat(
                    "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
                    "State.GetIDString",
                    "State.GetNameNoFormatting",
                    "State.GetCountry.GetIDString",
                    "State.GetCountry.GetTagName",
                ))],
                .62,
            ),
        )
        + state(
            "m7wd_article",
            and_(ready, "WarGoalDraft.HoldsArticle"),
            [emit("m7wd_article|", _cat(
                "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
                "WarGoalDraft.GetArticleType.GetTooltipTag",
                "WarGoalDraft.GetArticleType.GetNameNoFormatting",
                "Concatenate5(" + ",".join((
                    _bit("WarGoalDraft.GetArticleType.RequiresAnyInput"),
                    _bit("WarGoalDraft.GetArticleDraft.RequiresInput('state')"),
                    _bit("WarGoalDraft.GetArticleDraft.RequiresInput('goods')"),
                    _bit("WarGoalDraft.GetArticleDraft.HasType('goods_transfer')"),
                    _bit("WarGoalDraft.GetArticleDraft.HasType("
                         "'acquire_monopoly_for_company')"),
                )) + ")",
            ))],
            .64,
        )
        + state(
            "m7wd_article_info",
            and_(ready, "WarGoalDraft.HoldsArticle"),
            [emit("m7wd_article_info|", _cat(
                "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
                _bit("WarGoalDraft.GetArticleType.RequiresAnyInput"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('state')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('goods')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('country')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('strategic_region')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('law_type')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('ship')"),
                _bit("WarGoalDraft.GetArticleDraft.RequiresInput('text')"),
                _bit("WarGoalDraft.GetArticleDraft.HasType('goods_transfer')"),
                _bit("WarGoalDraft.GetArticleDraft.HasType('acquire_monopoly_for_company')"),
            ))],
            .65,
        ),
    )
    return choose + drafts


def _parse_wargoal_drafts(rows, type_key):
    raw = _rows(rows, "m7wd_row|")
    counts = _rows(rows, "m7wd_count|")
    if len(counts) != 1 or _int(counts[0], "shown war goal count") != len(raw):
        raise ValueError(f"incomplete shown war goal scan: {type_key}, counts={counts}, rows={len(raw)}")
    records = {}
    for value in raw:
        p = value.split("|", 5)
        if len(p) != 6 or p[4] not in ("0", "1") or p[5] not in ("0", "1"):
            raise ValueError("bad shown war goal row")
        slot = _int_id(p[0], "war goal draft slot")
        if slot in records:
            raise ValueError("duplicate war goal draft slot")
        records[slot] = {
            "slot": slot,
            "type_key": type_key,
            "name": _display(p[1]),
            "draft_name": _display(p[1]),
            "raw_name": p[1],
            "holder_id": _int_id(p[2], "war goal draft holder"),
            "holder_tag": p[3],
            "target_valid": p[4] == "1",
            "target_id": None,
            "target_tag": None,
            "target_state_id": None,
            "target_state_name": None,
            "target_state_owner_id": None,
            "target_state_owner_tag": None,
            "holds_article": p[5] == "1",
            "article_type": None,
            "article": None,
            "flags": None,
        }
    targets = {}
    for value in _rows(rows, "m7wd_target|"):
        p = value.split("|", 2)
        if len(p) != 3:
            raise ValueError("bad shown war goal target row")
        slot = _int_id(p[0], "war goal target slot")
        if slot not in records or slot in targets:
            raise ValueError("unmapped or duplicate war goal target")
        targets[slot] = (
            _int_id(p[1], "war goal target"), p[2])
    target_states = {}
    for value in _rows(rows, "m7wd_target_state|"):
        p = value.split("|", 4)
        if len(p) != 5:
            raise ValueError("bad shown war goal target-state row")
        slot = _int_id(p[0], "war goal target-state slot")
        if slot not in records or slot in target_states:
            raise ValueError("unmapped or duplicate war goal target-state")
        target_states[slot] = {
            "id": _int_id(p[1], "war goal target state"),
            "name": _display(p[2]),
            "owner_id": _int_id(p[3], "war goal target-state owner"),
            "owner_tag": _atom_arg(p[4], "war goal target-state owner tag"),
        }
    for slot, record in records.items():
        if record["target_valid"] != (slot in targets):
            raise ValueError("incomplete shown war goal targets")
        if slot in targets:
            record["target_id"], record["target_tag"] = targets[slot]
        if slot in target_states:
            ts = target_states[slot]
            record.update({
                "target_state_id": ts["id"],
                "target_state_name": ts["name"],
                "target_state_owner_id": ts["owner_id"],
                "target_state_owner_tag": ts["owner_tag"],
            })
    info = {}
    for value in _rows(rows, "m7wd_article_info|"):
        p = value.split("|", 10)
        if len(p) != 11:
            raise ValueError("bad shown war goal article row")
        slot = _int_id(p[0], "war goal draft slot")
        if slot not in records or slot in info:
            raise ValueError("unmapped or duplicate war goal article")
        flags = _bits(p[1:], 10, "war goal input flags")
        info[slot] = flags
    for slot, record in records.items():
        if not record["holds_article"]:
            continue
        flags = info.get(slot)
        if flags is None:
            raise ValueError("missing war goal article flags")
        record["flags"] = {
            "requires_any": flags[0], "state": flags[1], "goods": flags[2],
            "country": flags[3], "region": flags[4], "law": flags[5],
            "ship": flags[6], "text": flags[7],
            "goods_transfer": flags[8], "company": flags[9],
        }
    identities = defaultdict(list)
    articles = {}
    for value in _rows(rows, "m7wd_article|"):
        p = value.split("|", 3)
        if len(p) != 4 or len(p[3]) != 5 or set(p[3]) - {"0", "1"}:
            raise ValueError("bad shown war goal article type")
        slot = _int_id(p[0], "war goal draft slot")
        if slot not in records or slot in articles:
            raise ValueError("unmapped or duplicate war goal article type")
        articles[slot] = (
            _atom_arg(p[1], "war goal article type"), _display(p[2]))
    for slot, record in records.items():
        if record["holds_article"]:
            if slot not in articles:
                raise ValueError("missing shown war goal article type")
            record["article_type"], record["article_name"] = articles[slot]
    for record in records.values():
        key = (
            record["type_key"], record["holder_id"], record["target_id"],
            record["target_state_id"], record["article_type"],
            record["holds_article"],
        )
        identities[key].append(record)
    for values in identities.values():
        for record in values:
            record["unique"] = len(values) == 1
    return list(records.values())


def _read_wargoal_drafts(b, tag, y, m, play, type_key):
    gate = local(tag, y, m)
    panel = _wargoal_select_body(gate, play, type_key)
    panel += _close_panel("m7wd", gate, 1.60)
    rows = b.run(
        _open_wargoal_body(gate, play), gate, delay=2.05, timeout=28,
        panels=_panels(wargoal=panel),
    )
    return _parse_wargoal_drafts(rows, type_key)


def _menu_base_fields():
    a = "ArticleDraft."
    return _cat(
        a + "GetArticleType.GetTooltipTag",
        a + "GetArticleType.GetNameNoFormatting",
        legacy._concat([
            _bit(a + "RequiresInput('state')"),
            _bit(a + "RequiresInput('goods')"),
            _bit(a + "RequiresInput('country')"),
            _bit(a + "RequiresInput('strategic_region')"),
            _bit(a + "RequiresInput('law_type')"),
            _bit(a + "RequiresInput('ship')"),
            _bit(a + "RequiresInput('text')"),
            _bit(a + "HasType('goods_transfer')"),
            _bit(a + "HasType('money_transfer')"),
            _bit(a + "HasType('acquire_monopoly_for_company')"),
        ]),
        "ToString_int32(" + a + "GetMinValidQuantity)",
        "ToString_int32(" + a + "GetMaxValidQuantity)",
        _milli(a + "GetQuantity"),
        _bit(a + "HasAllRequiredInputsSet"),
        _bit(a + "IsPossible"),
    )


def _menu_body(gate, play, draft):
    a = "ArticleDraft."
    menu = and_(
        gate, "PdxGuiWidget.IsVisible",
        "GetVariableSystem.Exists('m7wm_menu_opened')",
    )
    base = state(
        "m7wi_base",
        menu,
        [emit("m7wi_base|", _menu_base_fields())],
        .26,
    )
    state_count = state(
        "m7wi_state_count",
        and_(menu, a + "RequiresInput('state')"),
        [emit("m7wi_state_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidStates))")],
        .28,
    )
    state_rows = model(
        "ArticleDraft.GetValidStates",
        state(
            "m7wi_state",
            menu,
            [emit("m7wi_state|", _cat(
                "State.GetIDString", "State.GetNameNoFormatting",
                "State.GetCountry.GetIDString", "State.GetCountry.GetTagName",
            ))],
            .30,
        ),
    )
    goods_count = state(
        "m7wi_goods_count",
        and_(menu, a + "RequiresInput('goods')"),
        [emit("m7wi_goods_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidGoods))")],
        .30,
    )
    goods_rows = model(
        "ArticleDraft.GetValidGoods",
        state(
            "m7wi_goods",
            menu,
            [emit("m7wi_goods|", _cat(
                "Goods.GetKey", "Goods.GetNameNoFormatting"))],
            .32,
        ),
    )
    return base + state_count + state_rows + goods_count + goods_rows


def _optional_scope_guards(expr, expected):
    if expected is None:
        return ["Not(" + expr + ".IsValid)"]
    return [
        expr + ".IsValid",
        _eq_str(expr + ".GetIDString", expected),
    ]


def _menu_choice_body(gate, play, draft, *, execute=False,
                      kind=None, point=None):
    choose = model(
        "AddWarGoalPanel.AccessShownWarGoalTypes",
        state(
            "m7wm_type",
            and_(
                gate, _wargoal_play_guard(play),
                "Not(AddWarGoalPanel.HasSelectedWarGoalType)",
                _eq_str("WarGoalType.GetNameNoFormatting", draft["type_key"]),
            ),
            ["AddWarGoalPanel.SetSelectedWarGoalType(WarGoalType.Self)"],
            .22,
        ),
    )
    match = and_(
        gate, _wargoal_play_guard(play),
        "AddWarGoalPanel.HasSelectedWarGoalType",
        "WarGoalDraft.IsValid",
        _eq_str("WarGoalDraft.GetType.GetNameNoFormatting", draft["type_key"]),
        _eq_str("WarGoalDraft.GetNameNoFormatting", draft["name"]),
        _eq_str("WarGoalDraft.GetHolder.GetIDString", draft["holder_id"]),
        *_optional_scope_guards(
            "WarGoalDraft.GetTarget", draft["target_id"]),
        *_optional_scope_guards("WarGoalDraft.GetTargetState", draft["target_state_id"]),
        "WarGoalDraft.HoldsArticle",
        _eq_str("WarGoalDraft.GetArticleType.GetTooltipTag",
                draft["article_type"]),
    )
    wait = state(
        "m7wm_open_menu",
        and_(match, "Not(GetVariableSystem.Exists('m7wm_menu_opened'))"),
        [
            "GetVariableSystem.Set('m7wm_menu_opened','1')",
            "RightClickMenuManager.ToggleWarGoalArticleTypeInput("
            "WarGoalDraft.Self,PdxGuiWidget.AccessSelf,"
            "'article_input_right_click_menu_right')",
        ],
        .45,
    )
    panel = choose + model("AddWarGoalPanel.AccessShownWarGoals", wait)
    if not execute:
        panel += state(
            "m7wm_close",
            and_(gate, "GetVariableSystem.Exists('m7wm_menu_opened')"),
            ["RightClickMenuManager.Close"],
            1.00,
        )
        panel += _close_panel("m7wm", gate, 1.90)
    else:
        panel += state(
            "m7wm_close",
            and_(gate, "Not(GetVariableSystem.Exists('m7wm_committed'))"),
            ["InformationPanelBar.ClosePanel"],
            2.50,
        )
    return panel


def _draft_play_guard(play, draft):
    p = "WarGoalDraft.GetDiplomaticPlay."
    return and_(
        _eq_str(p + "GetInitiator.GetIDString", play["initiator_id"]),
        _eq_str(p + "GetTarget.GetIDString", play["target_id"]),
        _eq_str(p + "GetStartDate", play["start"]),
        _eq_str(p + "GetDiplomaticPlayType.GetTooltipTag", play["play_key"]),
        _eq_str("WarGoalDraft.GetNameNoFormatting", draft["name"]),
        _eq_str("WarGoalDraft.GetHolder.GetIDString", draft["holder_id"]),
        *_optional_scope_guards(
            "WarGoalDraft.GetTarget", draft["target_id"]),
        *_optional_scope_guards("WarGoalDraft.GetTargetState", draft["target_state_id"]),
        "WarGoalDraft.HoldsArticle",
        _eq_str("WarGoalDraft.GetArticleType.GetTooltipTag",
                draft["article_type"]),
    )


def _expected_article_guard(draft, kind, point, *, war_goal=False):
    a = "WarGoalDraft.GetArticleDraft." if war_goal else "ArticleDraft."
    parts = [_eq_str(a + "GetArticleType.GetTooltipTag", draft["article_type"])]
    if kind == "wargoal_add_state":
        parts += [
            a + "GetState.IsValid",
            _eq_str(a + "GetState.GetIDString", point["state_id"]),
        ]
    else:
        parts += [
            a + "GetGoods.IsValid",
            _eq_str(a + "GetGoods.GetKey", point["goods_key"]),
        ]
        if point.get("set_quantity", True):
            parts.append(
                _eq_str(_milli(a + "GetQuantity"), str(point["quantity_milli"])))
        if point.get("set_quantity", True) and (
                "min_quantity" in point and "max_quantity" in point):
            parts += [
                "GreaterThanOrEqualTo_int32(FixedPointToInt("
                + a + "GetQuantity),'(int32)"
                + str(point["min_quantity"]) + "')",
                "LessThanOrEqualTo_int32(FixedPointToInt("
                + a + "GetQuantity),'(int32)"
                + str(point["max_quantity"]) + "')",
            ]
    return and_(*parts)


def _execute_article_steps(gate, play, draft, kind, point):
    watch = and_(gate, _draft_play_guard_from_any(play, draft))
    a = "ArticleDraft."
    body = state(
        "m7wm_article_base",
        watch,
        [emit("m7wm_article|", _cat(
            a + "GetArticleType.GetTooltipTag",
            "Concatenate6(" + ",".join((
                _bit(a + "RequiresInput('state')"),
                _bit(a + "RequiresInput('goods')"),
                _bit(a + "RequiresInput('country')"),
                _bit(a + "RequiresInput('strategic_region')"),
                _bit(a + "RequiresInput('law_type')"),
                _bit(a + "RequiresInput('ship')"),
            )) + ")",
        ))],
        .24,
    )
    if kind == "wargoal_add_state":
        body += model(
            "ArticleDraft.GetValidStates",
            state(
                "m7wm_pick_state",
                and_(
                    watch, "Not(GetVariableSystem.Exists('m7wm_selected'))",
                    _eq_str("State.GetIDString", point["state_id"]),
                    _eq_str("State.GetNameNoFormatting", point["state_name"]),
                ),
                [
                    "GetVariableSystem.Set('m7wm_selected','1')",
                    emit("m7wm_pick|", atom("1")),
                    "ArticleDraft.SetState(State.Self)",
                ],
                .30,
            ),
        )
    else:
        body += model(
            "ArticleDraft.GetValidGoods",
            state(
                "m7wm_pick_goods",
                and_(
                    watch, "Not(GetVariableSystem.Exists('m7wm_selected'))",
                    _eq_str("Goods.GetKey", point["goods_key"]),
                    _eq_str("Goods.GetNameNoFormatting", point["goods_name"]),
                ),
                [
                    "GetVariableSystem.Set('m7wm_selected','1')",
                    emit("m7wm_pick|", atom("1")),
                    "ArticleDraft.SetGood(Goods.Self)",
                ],
                .30,
            ),
        )
        if point.get("set_quantity", True):
            body += state(
                "m7wm_quantity",
                and_(
                    watch,
                    "GetVariableSystem.Exists('m7wm_selected')",
                    "Not(GetVariableSystem.Exists('m7wm_quantity_set'))",
                ),
                [
                    "GetVariableSystem.Set('m7wm_quantity_set','1')",
                    emit("m7wm_quantity|", atom("1")),
                    "ArticleDraft.SetQuantity("
                    + atom(_fixed_literal(point["quantity_milli"])) + ")",
                ],
                .30,
            )
    quantity_ready = (
        "GetVariableSystem.Exists('m7wm_quantity_set')"
        if kind != "wargoal_add_state" and point.get("set_quantity", True)
        else "Not(GetVariableSystem.Exists('m7wm_quantity_set'))"
    )
    read_guard = and_(
        watch,
        "GetVariableSystem.Exists('m7wm_selected')",
        quantity_ready,
        _expected_article_guard(draft, kind, point),
        "ArticleDraft.HasAllRequiredInputsSet",
        "ArticleDraft.IsPossible",
        "ArticleDraft.CanAddWarGoal(GetPlayer.Self,"
        "WarGoalDraft.GetDiplomaticPlay.Self)",
        "IsValid(WarGoalDraft.GetDiplomaticPlay.AddTreatyWarGoal("
        "WarGoalDraft.Self,ArticleDraft.Self))",
        "Not(GetVariableSystem.Exists('m7wm_copied'))",
    )
    body += state(
        "m7wm_copy",
        read_guard,
        [
            "GetVariableSystem.Set('m7wm_copied','1')",
            emit("m7wm_copied|", atom("1")),
            "WarGoalDraft.SetArticleInputsFromDraft(ArticleDraft.Self)",
        ],
        .32,
    )
    copied = and_(
        watch,
        "GetVariableSystem.Exists('m7wm_copied')",
        _expected_article_guard(draft, kind, point, war_goal=True),
        "IsValid(WarGoalDraft.GetDiplomaticPlay.AddWarGoal(WarGoalDraft.Self))",
        "Not(GetVariableSystem.Exists('m7wm_committed'))",
    )
    body += state(
        "m7wm_commit",
        copied,
        [
            "GetVariableSystem.Set('m7wm_committed','1')",
            emit("m7wm_called|", atom("1")),
            "Execute(WarGoalDraft.GetDiplomaticPlay.AddWarGoal(WarGoalDraft.Self))",
            "RightClickMenuManager.Close",
            "InformationPanelBar.OpenPreviousPanel",
        ],
        .32,
    )
    return body


def _draft_play_guard_from_any(play, draft):
    w = "WarGoalDraft."
    return and_(
        _wargoal_play_guard(play),
        w + "IsValid",
        w + "HoldsArticle",
        _eq_str(w + "GetNameNoFormatting", draft["name"]),
        _eq_str(w + "GetHolder.GetIDString", draft["holder_id"]),
        *_optional_scope_guards(w + "GetTarget", draft["target_id"]),
        _eq_str(w + "GetArticleType.GetTooltipTag", draft["article_type"]),
    )


def _parse_wargoal_menu(rows):
    bases = _rows(rows, "m7wi_base|")
    if len(bases) != 1:
        raise ValueError("missing war goal input menu row")
    p = bases[0].split("|")
    if len(p) != 8 or len(p[2]) != 10 or set(p[2]) - {"0", "1"}:
        raise ValueError("bad war goal input menu row")
    flags = _bits(p[2], 10, "war goal input types")
    info = {
        "article_type": _atom_arg(p[0], "war goal article type"),
        "name": _display(p[1]),
        "flags": {
            "state": flags[0], "goods": flags[1], "country": flags[2],
            "region": flags[3], "law": flags[4], "ship": flags[5],
            "text": flags[6], "goods_transfer": flags[7],
            "money_transfer": flags[8], "company": flags[9],
        },
        "min_quantity": _int(p[3], "minimum war goal quantity"),
        "max_quantity": _int(p[4], "maximum war goal quantity"),
        "quantity_milli": _int(p[5], "war goal quantity"),
        "complete": p[6] == "1",
        "possible": p[7] == "1",
        "states": [],
        "goods": [],
    }
    if info["min_quantity"] < 0 or info["max_quantity"] < info["min_quantity"]:
        raise ValueError("invalid war goal quantity range")
    state_counts = _rows(rows, "m7wi_state_count|")
    goods_counts = _rows(rows, "m7wi_goods_count|")
    state_rows = _rows(rows, "m7wi_state|")
    goods_rows = _rows(rows, "m7wi_goods|")
    if info["flags"]["state"]:
        if len(state_counts) != 1 or _int(
                state_counts[0], "war goal state count") != len(state_rows):
            raise ValueError("incomplete war goal state options")
    elif state_counts or state_rows:
        raise ValueError("unexpected war goal state options")
    if info["flags"]["goods"]:
        if len(goods_counts) != 1 or _int(
                goods_counts[0], "war goal goods count") != len(goods_rows):
            raise ValueError("incomplete war goal goods options")
    elif goods_counts or goods_rows:
        raise ValueError("unexpected war goal goods options")
    for value in state_rows:
        q = value.split("|", 3)
        if len(q) != 4:
            raise ValueError("bad war goal state option")
        info["states"].append({
            "id": _int_id(q[0], "war goal option state"),
            "name": _display(q[1]),
            "owner_id": _int_id(q[2], "war goal option state owner"),
            "owner_tag": q[3],
        })
    for value in goods_rows:
        q = value.split("|", 1)
        if len(q) != 2:
            raise ValueError("bad war goal goods option")
        info["goods"].append({
            "key": _atom_arg(q[0], "war goal option goods"),
            "name": _display(q[1]),
        })
    return info


def _quantity_candidates(minimum, maximum, current):
    units = range(max(0, minimum), maximum + 1)
    values = {unit * 1000 for unit in units}
    values.add(current)
    return sorted(
        value for value in values
        if minimum * 1000 <= value <= maximum * 1000 and value >= 0
    )


def _read_wargoal_menu(b, tag, y, m, play, draft):
    gate = local(tag, y, m)
    clear = state(
        "m7wm_clear",
        gate,
        [
            "GetVariableSystem.Clear('m7wm_menu_opened')",
            "GetVariableSystem.Clear('m7wm_selected')",
            "GetVariableSystem.Clear('m7wm_quantity_set')",
            "GetVariableSystem.Clear('m7wm_copied')",
            "GetVariableSystem.Clear('m7wm_committed')",
        ],
        .02,
    )
    panel = _menu_choice_body(gate, play, draft, execute=False)
    menu = _menu_body(gate, play, draft)
    rows = b.run(
        clear + _open_wargoal_body(gate, play), gate,
        delay=2.35, timeout=42,
        panels=_panels(wargoal=panel, right_click=menu),
    )
    return _parse_wargoal_menu(rows)


def _wargoal_goods_menu(gate, goods_key, goods_name):
    # The exact article type is checked by the enclosing draft selection.
    # Keeping the menu guard free of an article literal lets this builder
    # serve every parameterized goods demand.
    guard = and_(gate, "GetVariableSystem.Exists('m7wm_menu_opened')")
    body = state(
        "m7wg_goods_count",
        guard,
        [emit("m7wg_goods_count|", "ToString_int32("
              "GetDataModelSize(ArticleDraft.GetValidGoods))")],
        .22,
    )
    body += model("ArticleDraft.GetValidGoods", state(
        "m7wg_goods",
        guard,
        [emit("m7wg_goods|", _cat(
            "Goods.GetKey", "Goods.GetNameNoFormatting"))],
        .24,
    ))
    body += model("ArticleDraft.GetValidGoods", state(
        "m7wg_pick",
        and_(
            guard, "Not(GetVariableSystem.Exists('m7wg_picked'))",
            _eq_str("Goods.GetKey", goods_key),
            _eq_str("Goods.GetNameNoFormatting", goods_name),
        ),
        [
            "GetVariableSystem.Set('m7wg_picked','1')",
            emit("m7wg_picked|", atom("1")),
            "ArticleDraft.SetGood(Goods.Self)",
        ],
        .26,
    ))
    body += state(
        "m7wg_after",
        and_(guard, "GetVariableSystem.Exists('m7wg_picked')"),
        [emit("m7wg_after|", _menu_base_fields())],
        .28,
    )
    return body


def _read_wargoal_goods_range(b, tag, y, m, play, draft,
                              goods_key, goods_name):
    gate = local(tag, y, m)
    clear = state(
        "m7wg_clear",
        gate,
        [
            "GetVariableSystem.Clear('m7wm_menu_opened')",
            "GetVariableSystem.Clear('m7wg_picked')",
        ],
        .02,
    )
    panel = _menu_choice_body(gate, play, draft, execute=False)
    rows = b.run(
        clear + _open_wargoal_body(gate, play), gate,
        delay=2.35, timeout=42,
        panels=_panels(
            wargoal=panel,
            right_click=_wargoal_goods_menu(gate, goods_key, goods_name),
        ),
    )
    if not _marker(rows, "m7wg_picked"):
        return None
    counts = _rows(rows, "m7wg_goods_count|")
    goods_rows = _rows(rows, "m7wg_goods|")
    if len(counts) != 1 or _int(
            counts[0], "war goal goods count") != len(goods_rows):
        raise ValueError("incomplete war goal goods scan")
    matches = []
    for value in goods_rows:
        p = value.split("|", 1)
        if len(p) != 2:
            raise ValueError("bad war goal goods option")
        if p[0] == goods_key and _display(p[1]) == goods_name:
            matches.append((p[0], _display(p[1])))
    if len(matches) != 1:
        return None
    after = _rows(rows, "m7wg_after|")
    if len(after) != 1:
        raise ValueError("missing war goal range after goods input")
    p = after[0].split("|", 7)
    if len(p) != 8 or len(p[2]) != 10 or set(p[2]) - {"0", "1"}:
        raise ValueError("bad war goal goods range row")
    flags = _bits(p[2], 10, "war goal input flags")
    minimum = _int(p[3], "war goal minimum quantity")
    maximum = _int(p[4], "war goal maximum quantity")
    current = _int(p[5], "war goal quantity")
    if minimum < 0 or maximum < minimum:
        raise ValueError("invalid war goal quantity range after goods input")
    return {
        "article_type": _atom_arg(p[0], "war goal article type"),
        "name": _display(p[1]),
        "flags": {
            "state": flags[0], "goods": flags[1], "country": flags[2],
            "region": flags[3], "law": flags[4], "ship": flags[5],
            "text": flags[6], "goods_transfer": flags[7],
            "money_transfer": flags[8], "company": flags[9],
        },
        "min_quantity": minimum,
        "max_quantity": maximum,
        "quantity_milli": current,
        "complete": p[6] == "1",
        "possible": p[7] == "1",
    }


def _wargoal_supported(draft):
    if not draft.get("holds_article"):
        # Non-article state-targeted war goals are individual WarGoalDraft rows,
        # each already bound to one target state (no right-click ArticleDraft).
        return ("wargoal_add_state" if draft.get("target_state_id") else None)
    flags = draft.get("flags") or {}
    if flags.get("state") and not any((
            flags.get("goods"), flags.get("country"), flags.get("region"),
            flags.get("law"), flags.get("ship"), flags.get("text"),
            flags.get("goods_transfer"), flags.get("money_transfer"),
            flags.get("company"))):
        return "wargoal_add_state"
    if flags.get("goods") and not any((
            flags.get("state"), flags.get("country"), flags.get("region"),
            flags.get("law"), flags.get("ship"), flags.get("text"),
            flags.get("money_transfer"), flags.get("company"))):
        return "wargoal_add_goods"
    return None


def _wargoal_common_args(play, draft):
    return [
        play["fingerprint"], play["initiator_id"], play["target_id"],
        play["start"], play["play_key"], play["play"],
        draft["type_key"], draft["name"], draft["name"],
        draft["holder_id"], draft["holder_tag"],
        draft["target_id"] or "-", draft["target_state_id"] or "-",
        draft["article_type"] or "-",
    ]


def _wargoal_point(kind, args):
    values = list(map(str, args))
    needed = 16 if kind == "wargoal_add_state" else 17
    if len(values) != needed:
        raise ValueError("bad " + kind + " action")
    (play_fp, initiator_id, target_id, start, play_key, play_name,
     type_key, type_name, draft_name, holder_id, holder_tag,
     draft_target, draft_state, article_type, *tail) = values
    play = {
        "fingerprint": str(play_fp),
        "initiator_id": _int_id(initiator_id, "wargoal play initiator"),
        "target_id": _int_id(target_id, "wargoal play target"),
        "start": str(start),
        "play_key": _atom_arg(play_key, "wargoal play type"),
        "play": _display(play_name),
    }
    expected_fp = _play_fp(
        play["initiator_id"], play["target_id"], play["start"],
        play["play_key"])
    if play_fp != expected_fp:
        raise ValueError("wargoal play fingerprint mismatch")
    draft = {
        "type_key": _atom_arg(type_key, "war goal type"),
        "name": _display(type_name),
        "draft_name": _display(draft_name),
        "holder_id": _int_id(holder_id, "war goal holder"),
        "holder_tag": holder_tag,
        "target_id": None if draft_target == "-" else _int_id(
            draft_target, "war goal draft target"),
        "target_state_id": None if draft_state == "-" else _int_id(
            draft_state, "war goal draft target state"),
        "article_type": (None if article_type == "-" else
                         _atom_arg(article_type, "war goal article type")),
    }
    point = {"play": play, "draft": draft, "kind": kind}
    if kind == "wargoal_add_state":
        point["state_id"] = _int_id(tail[0], "war goal state")
        point["state_name"] = _display(tail[1])
    else:
        point["goods_key"] = _atom_arg(tail[0], "war goal goods")
        point["goods_name"] = _display(tail[1])
        point["quantity_milli"] = _int(tail[2], "war goal quantity")
    return point


def _wargoal_scan_candidates(b, tag, y, m):
    out = []
    seen = set()
    plays = _read_active_plays(b, tag, y, m)
    for play in plays:
        if not play["can_add_wargoal"]:
            continue
        types = _read_wargoal_types(b, tag, y, m, play)
        for item in types:
            drafts = _read_wargoal_drafts(
                b, tag, y, m, play, item["key"])
            for draft in drafts:
                if not draft["unique"]:
                    continue
                kind = _wargoal_supported(draft)
                if kind is None:
                    continue
                common = _wargoal_common_args(play, draft)
                if not draft["holds_article"]:
                    if (kind != "wargoal_add_state"
                            or draft.get("target_state_owner_id") != play["target_id"]):
                        continue
                    key = (play["fingerprint"], draft["type_key"],
                           "state-direct", draft["holder_id"],
                           draft["target_state_id"])
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(_wargoal_point(kind, (
                        *common, draft["target_state_id"],
                        draft["target_state_name"])))
                    continue
                if not draft["article_type"]:
                    continue
                menu = _read_wargoal_menu(b, tag, y, m, play, draft)
                if menu["article_type"] != draft["article_type"]:
                    continue
                if kind == "wargoal_add_state":
                    counts = Counter(
                        (row["id"], row["name"], row["owner_id"], row["owner_tag"])
                        for row in menu["states"])
                    for option in menu["states"]:
                        identity = (
                            option["id"], option["name"],
                            option["owner_id"], option["owner_tag"])
                        key = (play["fingerprint"], draft["type_key"],
                               draft["article_type"], "state", option["id"])
                        if counts[identity] != 1 or key in seen:
                            continue
                        seen.add(key)
                        out.append(_wargoal_point(kind, (
                            *common, option["id"], option["name"])))
                else:
                    goods_counts = Counter(
                        (row["key"], row["name"]) for row in menu["goods"])
                    for good in menu["goods"]:
                        if goods_counts[(good["key"], good["name"])] != 1:
                            continue
                        live = _read_wargoal_goods_range(
                            b, tag, y, m, play, draft,
                            good["key"], good["name"])
                        if live is None:
                            continue
                        editable = (
                            live["flags"]["goods_transfer"]
                            or live["max_quantity"] > live["min_quantity"])
                        quantities = (
                            _quantity_candidates(
                                live["min_quantity"], live["max_quantity"],
                                live["quantity_milli"])
                            if editable else [live["quantity_milli"]]
                        )
                        for quantity in quantities:
                            key = (
                                play["fingerprint"], draft["type_key"],
                                draft["article_type"], "goods",
                                good["key"], quantity)
                            if key in seen:
                                continue
                            seen.add(key)
                            point = _wargoal_point(kind, (
                                *common, good["key"], good["name"], quantity))
                            point["min_quantity"] = live["min_quantity"]
                            point["max_quantity"] = live["max_quantity"]
                            point["set_quantity"] = editable
                            out.append(point)
    return out


def _find_wargoal_draft(drafts, point):
    draft = point["draft"]
    matches = [
        row for row in drafts
        if row["unique"] and row["holds_article"] == bool(draft["article_type"])
        and row["type_key"] == draft["type_key"]
        and row["holder_id"] == draft["holder_id"]
        and row["target_id"] == draft["target_id"]
        and row["target_state_id"] == draft["target_state_id"]
        and row["article_type"] == draft["article_type"]
    ]
    return matches[0] if len(matches) == 1 else None


def _new_rows_delta(before, after, fingerprint):
    old = Counter(fingerprint(row) for row in before)
    out = []
    for row in after:
        key = fingerprint(row)
        if old[key]:
            old[key] -= 1
        else:
            out.append(row)
    return out


def _wargoal_matches(row, point):
    draft = point["draft"]
    play = point["play"]
    expected_target = draft["target_id"] or play["target_id"]
    if (row["play_fp"] != play["fingerprint"]
            or row["holder_id"] != draft["holder_id"]
            or row["target_id"] != expected_target
            or row["type_key"] != draft["type_key"]
            or row.get("article_type") != draft["article_type"]):
        return False
    if point["kind"] == "wargoal_add_state":
        if point["state_id"] not in (
                row.get("target_state_id"), row.get("state_id")):
            return False
        if (draft["target_state_id"] is not None
                and row.get("target_state_id") != draft["target_state_id"]):
            return False
        return True
    return (
        row.get("goods_key") == point["goods_key"]
        and row.get("quantity_milli") == point["quantity_milli"]
        and (draft["target_state_id"] is None
             or row.get("target_state_id") == draft["target_state_id"])
    )


def _wargoal_direct_add_panel(gate, play, draft):
    """Select a non-article state war-goal type and add its exact state draft."""
    choose = model(
        "AddWarGoalPanel.AccessShownWarGoalTypes",
        state(
            "m7wda_choose",
            and_(
                gate, _wargoal_play_guard(play),
                "Not(AddWarGoalPanel.HasSelectedWarGoalType)",
                _eq_str("WarGoalType.GetNameNoFormatting", draft["type_key"]),
            ),
            ["AddWarGoalPanel.SetSelectedWarGoalType(WarGoalType.Self)"],
            .18,
        ),
    )
    guard = and_(
        gate, _wargoal_play_guard(play),
        "AddWarGoalPanel.HasSelectedWarGoalType",
        "WarGoalDraft.IsValid", "Not(WarGoalDraft.HoldsArticle)",
        _eq_str("WarGoalDraft.GetType.GetNameNoFormatting", draft["type_key"]),
        _eq_str("WarGoalDraft.GetHolder.GetIDString", draft["holder_id"]),
        _eq_str("WarGoalDraft.GetHolder.GetTagName", draft["holder_tag"]),
        "State.IsValid",
        _eq_str("State.GetIDString", draft["target_state_id"]),
        _eq_str("State.GetCountry.GetIDString", draft["target_state_owner_id"]),
        _eq_str("State.GetCountry.GetTagName", draft["target_state_owner_tag"]),
        "IsValid(AddWarGoalPanel.AccessDiplomaticPlay.AddWarGoal("
        "WarGoalDraft.Self))",
        "Not(GetVariableSystem.Exists('m7wda_committed'))",
    )
    draft_add = model(
        "AddWarGoalPanel.AccessShownWarGoals",
        context(
            "WarGoalDraft.GetTargetState",
            state(
                "m7wda_add", guard,
                [
                    "GetVariableSystem.Set('m7wda_committed','1')",
                    emit("m7wda_called|", atom("1")),
                    "Execute(AddWarGoalPanel.AccessDiplomaticPlay."
                    "AddWarGoal(WarGoalDraft.Self))",
                    "InformationPanelBar.ClosePanel",
                ],
                .26,
            ),
        ),
    )
    fallback = state(
        "m7wda_finish",
        and_(gate, "Not(GetVariableSystem.Exists('m7wda_committed'))"),
        ["InformationPanelBar.ClosePanel"],
        1.30,
    )
    return choose + draft_add + fallback


def _wargoal_execute(b, tag, y, m, action):
    point = _wargoal_point(action.kind, action.args)
    play = point["play"]
    draft = point["draft"]
    before_plays = _read_active_plays(b, tag, y, m)
    current_play = [
        row for row in before_plays if row["fingerprint"] == play["fingerprint"]]
    if len(current_play) != 1 or not current_play[0]["can_add_wargoal"]:
        return _result(
            action.kind, False, False, stage="unavailable",
            detail="diplomatic play is no longer available for a war goal",
            play=play, draft=draft, point=point)
    play = current_play[0]
    point["play"] = play
    types = _read_wargoal_types(b, tag, y, m, play)
    if sum(row["key"] == draft["type_key"] for row in types) != 1:
        return _result(
            action.kind, False, False, stage="unavailable",
            detail="war goal type is no longer offered", play=play,
            draft=draft, point=point)
    drafts = _read_wargoal_drafts(b, tag, y, m, play, draft["type_key"])
    live_draft = _find_wargoal_draft(drafts, point)
    if live_draft is None:
        return _result(
            action.kind, False, False, stage="unavailable",
            detail="war goal draft is no longer unique", play=play,
            draft=draft, point=point)
    draft = live_draft
    point["draft"] = draft
    kind = _wargoal_supported(draft)
    if kind != action.kind:
        return _result(
            action.kind, False, False, stage="unavailable",
            detail="war goal inputs changed", play=play, draft=draft,
            point=point)
    if kind == "wargoal_add_state" and not draft.get("holds_article"):
        if (draft.get("target_state_id") != point["state_id"]
                or draft.get("target_state_name") != point["state_name"]
                or draft.get("target_state_owner_id") != play["target_id"]):
            return _result(
                action.kind, False, False, stage="unavailable",
                detail="non-article state war goal target changed",
                play=play, draft=draft, point=point)
        before = _read_play_goals(b, tag, y, m)
        gate = local(tag, y, m)
        clear = state(
            "m7wda_clear", gate,
            ["GetVariableSystem.Clear('m7wda_committed')"], .02,
        )
        panel = _wargoal_direct_add_panel(gate, play, draft)
        rows = b.run(
            clear + _open_wargoal_body(gate, play), gate,
            delay=1.65, timeout=35,
            panels=_panels(wargoal=panel),
        )
        called = _marker(rows, "m7wda_called")
        after = _read_play_goals(b, tag, y, m)
        fresh = _new_rows_delta(
            before, after, lambda row: row["semantic_fingerprint"])
        goal = next((row for row in fresh if _wargoal_matches(row, point)), None)
        verified = bool(called and goal)
        return _result(
            action.kind, called, verified, before, after,
            stage="effective" if verified else (
                "called-unverified" if called else "not-called"),
            play=play, draft=draft, point=point,
            new_goals=fresh, matching_goal=goal,
            called_flag=called, direct_nonarticle=True,
        )
    menu = _read_wargoal_menu(b, tag, y, m, play, draft)
    if menu["article_type"] != draft["article_type"]:
        return _result(
            action.kind, False, False, stage="unavailable",
            detail="war goal article changed", play=play, draft=draft,
            point=point)
    if kind == "wargoal_add_state":
        matches = [
            row for row in menu["states"]
            if row["id"] == point["state_id"]
            and row["name"] == point["state_name"]
        ]
        if len(matches) != 1:
            return _result(
                action.kind, False, False, stage="unavailable",
                detail="war goal state input is no longer unique",
                play=play, draft=draft, point=point)
    else:
        matches = [
            row for row in menu["goods"]
            if row["key"] == point["goods_key"]
            and row["name"] == point["goods_name"]
        ]
        if len(matches) != 1:
            return _result(
                action.kind, False, False, stage="unavailable",
                detail="war goal goods input is no longer unique",
                play=play, draft=draft, point=point)
        live = _read_wargoal_goods_range(
            b, tag, y, m, play, draft,
            point["goods_key"], point["goods_name"])
        if live is None:
            return _result(
                action.kind, False, False, stage="unavailable",
                detail="war goal goods input changed", play=play,
                draft=draft, point=point)
        point["min_quantity"] = live["min_quantity"]
        point["max_quantity"] = live["max_quantity"]
        point["set_quantity"] = (
            live["flags"]["goods_transfer"]
            or live["max_quantity"] > live["min_quantity"])
        if point["set_quantity"] and not (
                live["min_quantity"] * 1000 <= point["quantity_milli"]
                <= live["max_quantity"] * 1000):
            return _result(
                action.kind, False, False, stage="unavailable",
                detail="war goal quantity outside live input range",
                play=play, draft=draft, point=point)
    before = _read_play_goals(b, tag, y, m)
    gate = local(tag, y, m)
    clear = state(
        "m7wxc_clear",
        gate,
        [
            "GetVariableSystem.Clear('m7wm_menu_opened')",
            "GetVariableSystem.Clear('m7wm_selected')",
            "GetVariableSystem.Clear('m7wm_quantity_set')",
            "GetVariableSystem.Clear('m7wm_copied')",
            "GetVariableSystem.Clear('m7wm_committed')",
        ],
        .02,
    )
    choice = _menu_choice_body(gate, play, draft, execute=True)
    menu = _menu_body(gate, play, draft) + _execute_article_steps(
        gate, play, draft, kind, point)
    rows = b.run(
        clear + _open_wargoal_body(gate, play), gate,
        delay=2.95, timeout=55,
        panels=_panels(wargoal=choice, right_click=menu),
    )
    called = _marker(rows, "m7wm_called")
    after = _read_play_goals(b, tag, y, m)
    fresh = _new_rows_delta(
        before, after, lambda row: row["semantic_fingerprint"])
    goal = next((row for row in fresh if _wargoal_matches(row, point)), None)
    verified = bool(called and goal)
    return _result(
        action.kind, called, verified, before, after,
        stage="effective" if verified else (
            "called-unverified" if called else "not-called"),
        play=play, draft=draft, point=point,
        new_goals=fresh, matching_goal=goal,
        called_flag=called,
    )


# ---------------------------------------------------------------------------
# General diplomatic actions that require one or two state choices.  The
# country-action collection and the action window are both read live.  A
# discovery run opens and closes the same stock window without executing it.
# ---------------------------------------------------------------------------

def _action_identity(row):
    return (
        row["type"], row["first_id"], row["first_tag"],
        row["second_id"], row["second_tag"],
        row.get("can_first"), row.get("can_second"),
        row.get("must_first"), row.get("must_second"),
    )


def _state_action_kind(action):
    if action["must_first"] and action["must_second"]:
        return "foreign_action_two_states"
    if action["must_first"] and not action["must_second"]:
        return "foreign_action_first_state"
    if action["must_second"] and not action["must_first"]:
        return "foreign_action_second_state"
    return None


def _state_action_point(kind, args):
    values = list(map(str, args))
    needed = 14 if kind == "foreign_action_two_states" else 10
    if kind not in (
            "foreign_action_first_state", "foreign_action_second_state",
            "foreign_action_two_states") or len(values) != needed:
        raise ValueError("bad foreign state action")
    (type_key, type_name, first_tag, first_id, second_tag, second_id,
     state_id, state_name, state_owner_id, state_owner_tag) = values[:10]
    point = {
        "kind": kind,
        "type": _atom_arg(type_key, "diplomatic action type"),
        "type_name": _display(type_name),
        "first_tag": _atom_arg(first_tag, "first country tag"),
        "first_id": _int_id(first_id, "first country"),
        "second_tag": _atom_arg(second_tag, "second country tag"),
        "second_id": _int_id(second_id, "second country"),
        "states": {},
    }
    if point["first_id"] == point["second_id"]:
        raise ValueError("state diplomatic action uses the same country twice")
    if kind == "foreign_action_first_state":
        point["states"]["first"] = {
            "id": _int_id(state_id, "first state"),
            "name": _display(state_name),
            "owner_id": _int_id(state_owner_id, "first state owner"),
            "owner_tag": _atom_arg(state_owner_tag, "first state owner tag"),
        }
    elif kind == "foreign_action_second_state":
        point["states"]["second"] = {
            "id": _int_id(state_id, "second state"),
            "name": _display(state_name),
            "owner_id": _int_id(state_owner_id, "second state owner"),
            "owner_tag": _atom_arg(state_owner_tag, "second state owner tag"),
        }
    else:
        point["states"]["first"] = {
            "id": _int_id(state_id, "first state"),
            "name": _display(state_name),
            "owner_id": _int_id(state_owner_id, "first state owner"),
            "owner_tag": _atom_arg(state_owner_tag, "first state owner tag"),
        }
        point["states"]["second"] = {
            "id": _int_id(values[10], "second state"),
            "name": _display(values[11]),
            "owner_id": _int_id(values[12], "second state owner"),
            "owner_tag": _atom_arg(values[13], "second state owner tag"),
        }
    for side, country_id, country_tag in (
            ("first", point["first_id"], point["first_tag"]),
            ("second", point["second_id"], point["second_tag"])):
        expected = point["states"].get(side)
        if expected is not None and (
                expected["owner_id"] != country_id
                or expected["owner_tag"] != country_tag):
            raise ValueError(side + " state is not owned by that action country")
    return point


def _state_action_args(action, states):
    base = [
        action["type"], action["name"],
        action["first_tag"], action["first_id"],
        action["second_tag"], action["second_id"],
    ]
    first = states.get("first")
    second = states.get("second")
    if action["must_first"] and action["must_second"]:
        if first is None or second is None:
            raise ValueError("two-state action is missing a state")
        return base + [
            first["id"], first["name"], first["owner_id"], first["owner_tag"],
            second["id"], second["name"], second["owner_id"], second["owner_tag"],
        ]
    chosen = first if action["must_first"] else second
    if chosen is None:
        raise ValueError("state action is missing a state")
    return base + [
        chosen["id"], chosen["name"], chosen["owner_id"], chosen["owner_tag"],
    ]


def _action_open_body(gate, point, prefix, *, discovery=False):
    a = "DiplomaticAction."
    needed = ["IsValid(" + a
              + "ExecuteAction)", "Not(" + a + "IsActivePact)",
              "Not(" + a + "ViolatesSovereignty)"]
    if "first" in point["states"]:
        needed += [
            a + "GetType.CanSelectFirstState",
            a + "GetType.MustSelectFirstState",
        ]
    if "second" in point["states"]:
        needed += [
            a + "GetType.CanSelectSecondState",
            a + "GetType.MustSelectSecondState",
        ]
    if discovery:
        if not point["states"]:
            raise ValueError("state discovery requires a required state")
        needed += [
            a + "HasIncompleteTargetData",
            _or(
                a + "RequiresConfirmation",
                "ShouldAskConfirmation(" + a + "ExecuteAction)",
            ),
        ]
    guard = and_(
        gate,
        "Country.IsValid",
        _eq_str("Country.GetIDString", point["second_id"]),
        _eq_str("Country.GetTagName", point["second_tag"]),
        a + "GetFirstCountry.IsLocalPlayer",
        _eq_str(a + "GetFirstCountry.GetIDString", point["first_id"]),
        _eq_str(a + "GetFirstCountry.GetTagName", point["first_tag"]),
        _eq_str(a + "GetSecondCountry.GetIDString", point["second_id"]),
        _eq_str(a + "GetSecondCountry.GetTagName", point["second_tag"]),
        _eq_str(a + "GetType.GetKey", point["type"]),
        *needed,
        "Not(GetVariableSystem.Exists('" + prefix + "_armed'))",
    )
    return model(
        "DiplomaticOverviewPanel.GetCountries",
        state(
            prefix + "_country",
            and_(gate, "Country.IsValid",
                 _eq_str("Country.GetIDString", point["second_id"]),
                 _eq_str("Country.GetTagName", point["second_tag"])),
            [],
            .04,
        )
        + model(
            "Country.GetAllGeneralDiploActions",
            state(
                prefix + "_open",
                guard,
                [
                    "GetVariableSystem.Set('" + prefix + "_armed','1')",
                    emit(prefix + "_opened|", atom("1")),
                    "DiplomaticAction.ExecuteWithConfirmation",
                ],
                .14,
            ),
        ),
    )


def _window_action_base_fields():
    a = "DiplomaticAction."
    return [
        a + "GetType.GetKey", a + "GetType.GetNameNoFormatting",
        a + "GetFirstCountry.GetIDString", a + "GetFirstCountry.GetTagName",
        a + "GetSecondCountry.GetIDString", a + "GetSecondCountry.GetTagName",
    ]


def _window_action_guard(gate, point, prefix):
    a = "DiplomaticAction."
    return and_(
        gate,
        "PdxGuiWidget.IsVisible",
        "GetVariableSystem.Exists('" + prefix + "_armed')",
        _eq_str(a + "GetType.GetKey", point["type"]),
        _eq_str(a + "GetFirstCountry.GetIDString", point["first_id"]),
        _eq_str(a + "GetFirstCountry.GetTagName", point["first_tag"]),
        _eq_str(a + "GetSecondCountry.GetIDString", point["second_id"]),
        _eq_str(a + "GetSecondCountry.GetTagName", point["second_tag"]),
        "Not(" + a + "IsActivePact)",
    )


def _window_selected_guard(point, state_name, expected):
    getter = "GetFirstState." if state_name == "first" else "GetSecondState."
    a = "DiplomaticActionWindow." + getter
    return and_(
        a + "IsValid",
        _eq_str(a + "GetIDString", expected["id"]),
        _eq_str(a + "GetCountry.GetIDString", expected["owner_id"]),
        _eq_str(a + "GetCountry.GetTagName", expected["owner_tag"]),
    )


def _state_action_choice_steps(gate, point, prefix, *, execute):
    """Select each required state, then either close or execute once."""
    a = "DiplomaticAction."
    w = "DiplomaticActionWindow."
    base = _window_action_guard(gate, point, prefix)
    body = ""
    order = [side for side in ("first", "second") if side in point["states"]]
    finish = .92
    for index, side in enumerate(order):
        target_delay = .32 + index * .46
        count_delay = target_delay + .14
        pick_delay = count_delay + .08
        target_key = prefix + "_target_" + side
        selected_key = prefix + "_selected_" + side
        country = "DiplomaticAction.Get" + side.capitalize() + "Country"
        can_select = w + "CanSelect" + side.capitalize() + "State"
        body += state(
            prefix + "_choose_" + side,
            and_(base, can_select, "Not(GetVariableSystem.Exists('"
                 + target_key + "'))"),
            [
                "GetVariableSystem.Set('" + target_key + "','1')",
                "GetVariableSystem.Set('" + prefix + "_target_active','1')",
                "DiplomaticActionWindow.SetStateSelectionTarget(" + country + ")",
            ],
            target_delay,
        )
        body += state(
            prefix + "_count_" + side,
            and_(base, "GetVariableSystem.Exists('" + target_key + "')"),
            [emit(prefix + "_count|", "ToString_int32(GetDataModelSize("
                  "DiplomaticActionWindow.AccessPossibleStates))")],
            count_delay,
        )
        state_guard = and_(
            base,
            "GetVariableSystem.Exists('" + target_key + "')",
            "Not(GetVariableSystem.Exists('" + selected_key + "'))",
            _eq_str("State.GetIDString", point["states"][side]["id"]),
            _eq_str("State.GetCountry.GetIDString",
                    point["states"][side]["owner_id"]),
            _eq_str("State.GetCountry.GetTagName",
                    point["states"][side]["owner_tag"]),
        )
        body += model(
            "DiplomaticActionWindow.AccessPossibleStates",
            state(
                prefix + "_pick_" + side,
                state_guard,
                [
                    "GetVariableSystem.Set('" + selected_key + "','1')",
                    emit(prefix + "_picked|", atom(side)),
                    "DiplomaticActionWindow.SelectState(State.Self)",
                    "DiplomaticActionWindow.ClearStateSelectionTarget",
                ],
                pick_delay,
            ),
        )
        finish = max(finish, pick_delay + .18)

    selected_guards = [
        _window_selected_guard(point, side, point["states"][side])
        for side in order
    ]
    selection_complete = and_(
        base,
        *selected_guards,
        "Not(" + w + "HasStateSelectionTarget)",
    )
    fields_expr = _cat(*_window_action_base_fields(), legacy._concat([
        _bit("IsValid(" + w + "ExecuteAction)"),
        _bit(w + "WillCallInObligation"),
        _bit(w + "WillOweObligation"),
        _bit(w + "IsUsingObligation"),
        _bit(w + "HasStateSelectionTarget"),
        _bit(w + "CanSelectFirstState"),
        _bit(w + "CanSelectSecondState"),
    ]))
    body += state(
        prefix + "_draft",
        selection_complete,
        [emit(prefix + "_draft|", fields_expr)],
        finish,
    )
    for side in order:
        state_expr = w + "Get" + side.capitalize() + "State."
        body += state(
            prefix + "_draft_" + side,
            and_(selection_complete, state_expr + "IsValid"),
            [emit(prefix + "_draft_state|", _cat(
                atom(side),
                state_expr + "GetIDString",
                state_expr + "GetNameNoFormatting",
                state_expr + "GetCountry.GetIDString",
                state_expr + "GetCountry.GetTagName",
            ))],
            finish + .02,
        )
    commit_guard = and_(
        selection_complete,
        "IsValid(" + w + "ExecuteAction)",
        "Not(" + w + "WillCallInObligation)",
        "Not(" + w + "WillOweObligation)",
        "Not(" + w + "IsUsingObligation)",
        "Not(GetVariableSystem.Exists('" + prefix + "_committed'))",
    )
    if execute:
        body += state(
            prefix + "_commit",
            commit_guard,
            [
                "GetVariableSystem.Set('" + prefix + "_committed','1')",
                emit(prefix + "_called|", atom("1")),
                "Execute(" + w + "ExecuteAction)",
                w + "ShowMapNotification",
                "PopupManager.HideDiplomaticActionConfirmation",
            ],
            finish + .12,
        )
    close_guard = and_(
        base,
        "Not(GetVariableSystem.Exists('" + prefix + "_closed'))",
        "Not(GetVariableSystem.Exists('" + prefix + "_committed'))",
    )
    body += state(
        prefix + "_close_popup",
        close_guard,
        [
            "GetVariableSystem.Set('" + prefix + "_closed','1')",
            "PopupManager.HideDiplomaticActionConfirmation",
        ],
        finish + .24,
    )
    return body


def _clear_action_vars(gate, prefix):
    return state(
        prefix + "_clear",
        gate,
        [
            "GetVariableSystem.Clear('" + prefix + "_armed')",
            "GetVariableSystem.Clear('" + prefix + "_target_first')",
            "GetVariableSystem.Clear('" + prefix + "_target_second')",
            "GetVariableSystem.Clear('" + prefix + "_selected_first')",
            "GetVariableSystem.Clear('" + prefix + "_selected_second')",
            "GetVariableSystem.Clear('" + prefix + "_target_active')",
            "GetVariableSystem.Clear('" + prefix + "_committed')",
            "GetVariableSystem.Clear('" + prefix + "_closed')",
        ],
        .02,
    )


def _discover_action_states(b, tag, y, m, action, side):
    if (not action.get("incomplete")
            or not (action.get("confirm") or action.get("ask"))
            or not action.get("can_open", True)
            or action.get("active")
            or action.get("violates_sovereignty")):
        return []
    prefix = "m7ds"
    gate = local(tag, y, m)
    point = {
        "type": action["type"], "type_name": action["name"],
        "first_tag": action["first_tag"], "first_id": action["first_id"],
        "second_tag": action["second_tag"], "second_id": action["second_id"],
        "states": {side: {"id": "0", "name": "", "owner_id": "0",
                           "owner_tag": action["first_tag"]}},
    }
    base = _window_action_guard(gate, point, prefix)
    country = "DiplomaticAction.Get" + side.capitalize() + "Country"
    can_select = "DiplomaticActionWindow.CanSelect" + side.capitalize() + "State"
    target_key = prefix + "_target_" + side
    popup = state(
        prefix + "_target",
        and_(
            base, can_select,
            "Not(GetVariableSystem.Exists('" + target_key + "'))",
        ),
        [
            "GetVariableSystem.Set('" + target_key + "','1')",
            emit(prefix + "_targeted|", atom(side)),
            "DiplomaticActionWindow.SetStateSelectionTarget(" + country + ")",
        ],
        .34,
    )
    popup += state(
        prefix + "_count",
        and_(base, "GetVariableSystem.Exists('" + target_key + "')"),
        [emit(prefix + "_count|", "ToString_int32(GetDataModelSize("
              "DiplomaticActionWindow.AccessPossibleStates))")],
        .52,
    )
    popup += model(
        "DiplomaticActionWindow.AccessPossibleStates",
        state(
            prefix + "_state",
            and_(base, "GetVariableSystem.Exists('" + target_key + "')",
                 "State.IsValid",
                 _eq_str("State.GetCountry.GetIDString",
                         action[side + "_id"]),
                 _eq_str("State.GetCountry.GetTagName",
                         action[side + "_tag"])),
            [emit(prefix + "_state|", _cat(
                "State.GetIDString", "State.GetNameNoFormatting",
                "State.GetCountry.GetIDString",
                "State.GetCountry.GetTagName"))],
            .58,
        ),
    )
    popup += state(
        prefix + "_close",
        and_(base, "Not(GetVariableSystem.Exists('" + prefix + "_closed'))"),
        [
            "GetVariableSystem.Set('" + prefix + "_closed','1')",
            "PopupManager.HideDiplomaticActionConfirmation",
        ],
        .90,
    )
    overview = _action_open_body(
        gate, point, prefix, discovery=True)
    rows = b.run(
        context(
            local_country(),
            _clear_action_vars(gate, prefix) + _open_overview(gate)
            + _close_panel(prefix, gate, 1.18),
        ),
        gate,
        delay=1.45,
        timeout=36,
        panels=_panels(overview=overview,
                       action_popup=popup),
    )
    if not _marker(rows, prefix + "_opened"):
        raise ValueError("missing diplomatic action open confirmation")
    if not any(value == side for value in _rows(rows, prefix + "_targeted|")):
        raise ValueError("missing diplomatic action state target read")
    raw = _rows(rows, prefix + "_state|")
    counts = _rows(rows, prefix + "_count|")
    if len(counts) != 1 or _int(counts[0], "state choice count") != len(raw):
        raise ValueError("incomplete possible-state read")
    out = []
    identities = Counter()
    parsed = []
    for value in raw:
        p = value.split("|", 3)
        if len(p) != 4:
            raise ValueError("bad possible-state row")
        row = {
            "id": _int_id(p[0], "possible state"),
            "name": _display(p[1]),
            "owner_id": _int_id(p[2], "possible state owner"),
            "owner_tag": p[3],
        }
        identities[(row["id"], row["owner_id"], row["owner_tag"])] += 1
        parsed.append(row)
    for row in parsed:
        if identities[(row["id"], row["owner_id"], row["owner_tag"])] == 1:
            out.append(row)
    return out


def _parse_action_draft(rows, prefix):
    values = _rows(rows, prefix + "_draft|")
    if not values:
        return None
    if len(values) != 1:
        raise ValueError("duplicate diplomatic action draft row")
    p = values[0].split("|", 6)
    if len(p) != 7 or len(p[6]) != 7 or set(p[6]) - {"0", "1"}:
        raise ValueError("bad diplomatic action draft row")
    flags = _bits(p[6], 7, "diplomatic action draft flags")
    out = {
        "type": _atom_arg(p[0], "draft action type"),
        "name": _display(p[1]),
        "first_id": _int_id(p[2], "draft first country"),
        "first_tag": p[3],
        "second_id": _int_id(p[4], "draft second country"),
        "second_tag": p[5],
        "first_state": None,
        "second_state": None,
        "execute_valid": flags[0],
        "call_obligation": flags[1],
        "owe_obligation": flags[2],
        "using_obligation": flags[3],
        "selecting_state": flags[4],
        "can_first": flags[5],
        "can_second": flags[6],
    }
    seen = set()
    for value in _rows(rows, prefix + "_draft_state|"):
        part = value.split("|", 4)
        if len(part) != 5 or part[0] not in ("first", "second"):
            raise ValueError("bad diplomatic action draft state")
        side = part[0] + "_state"
        if side in seen:
            raise ValueError("duplicate diplomatic action draft state")
        seen.add(side)
        out[side] = {
            "id": _int_id(part[1], "draft state"),
            "name": _display(part[2]),
            "owner_id": _int_id(part[3], "draft state owner"),
            "owner_tag": _atom_arg(part[4], "draft state owner tag"),
        }
    return out


def _action_draft_matches(point, draft):
    if draft is None:
        return False
    if (draft["type"], draft["first_id"], draft["first_tag"],
            draft["second_id"], draft["second_tag"]) != (
            point["type"], point["first_id"], point["first_tag"],
            point["second_id"], point["second_tag"]):
        return False
    if (draft["call_obligation"] or draft["owe_obligation"]
            or draft["using_obligation"] or draft["selecting_state"]
            or not draft["execute_valid"]):
        return False
    actual_sides = {
        side for side in ("first", "second")
        if draft.get(side + "_state") is not None
    }
    if actual_sides != set(point["states"]):
        return False
    for side, expected in point["states"].items():
        actual = draft.get(side + "_state")
        if actual is None or (
                actual["id"], actual["owner_id"], actual["owner_tag"]) != (
                expected["id"], expected["owner_id"], expected["owner_tag"]):
            return False
    return True


def _run_state_action(b, tag, y, m, point, *, execute):
    prefix = "m7sa" if execute else "m7sp"
    gate = local(tag, y, m)
    popup = _state_action_choice_steps(
        gate, point, prefix, execute=execute)
    overview = _action_open_body(gate, point, prefix)
    rows = b.run(
        context(
            local_country(),
            _clear_action_vars(gate, prefix) + _open_overview(gate)
            + _close_panel(prefix, gate, 1.62),
        ),
        gate,
        delay=1.86,
        timeout=52,
        panels=_panels(overview=overview, action_popup=popup),
    )
    called = _marker(rows, prefix + "_called")
    draft = _parse_action_draft(rows, prefix)
    return called, draft


def _find_action_row(rows, point):
    matches = [
        row for row in rows
        if row["type"] == point["type"]
        and row["first_id"] == point["first_id"]
        and row["first_tag"] == point["first_tag"]
        and row["second_id"] == point["second_id"]
        and row["second_tag"] == point["second_tag"]
        and row["scope_country_id"] == point["second_id"]
    ]
    return matches[0] if len(matches) == 1 else None


def _action_row_allows(row, point):
    need_first = "first" in point["states"]
    need_second = "second" in point["states"]
    return bool(
        row is not None
        and row["can_open"] and not row["active"]
        and not row["violates_sovereignty"]
        and (not need_first or (row["can_first"] and row["must_first"]))
        and (not need_second or (row["can_second"] and row["must_second"]))
        and (need_first or not row["must_first"])
        and (need_second or not row["must_second"])
    )


def _proposal_action_matches(row, point, self_id):
    action = row.get("action")
    if action is None:
        return False
    if (row.get("actor_id"), row.get("recipient_id"),
            action.get("type"),
            action.get("first_id"), action.get("second_id")) != (
            self_id, point["second_id"], point["type"],
            point["first_id"], point["second_id"]):
        return False
    for side in point["states"]:
        if action.get(side + "_state_id") != point["states"][side]["id"]:
            return False
    return True


def _state_action_result(b, tag, y, m, action):
    point = _state_action_point(action.kind, action.args)
    world = _read_world(b, tag, y, m, states=True, actions=True)
    row = _find_action_row(world["actions"], point)
    if not _action_row_allows(row, point):
        return _result(
            action.kind, False, False, stage="unavailable",
            draft_read=False, params_verified=False,
            proposal_verified=False, effective=False,
            detail="state diplomatic action is no longer available")
    states_by_id = {row["state_id"]: row for row in world["states"]}
    for expected in point["states"].values():
        state_row = states_by_id.get(expected["id"])
        if (state_row is None
                or state_row["owner_id"] != expected["owner_id"]
                or state_row["owner_tag"] != expected["owner_tag"]):
            return _result(
                action.kind, False, False, stage="unavailable",
                draft_read=False, params_verified=False,
                proposal_verified=False, effective=False,
                detail="state ownership changed before the action")
    before_proposals = _read_proposals(b, tag, y, m)
    _, draft = _run_state_action(b, tag, y, m, point, execute=False)
    draft_read = _action_draft_matches(point, draft)
    if not draft_read:
        return _result(
            action.kind, False, False, before_proposals, before_proposals,
            stage="draft-mismatch" if draft else "unavailable",
            draft_read=draft is not None, params_verified=False,
            proposal_verified=False, effective=False,
            draft=draft)
    called, executed_draft = _run_state_action(
        b, tag, y, m, point, execute=True)
    after_world = _read_world(b, tag, y, m, states=True, actions=True)
    after_proposals = _read_proposals(b, tag, y, m)
    active = _find_action_row(after_world["actions"], point)
    active_effective = bool(active and active["active"])
    owners_before = {row["state_id"]: row["owner_id"] for row in world["states"]}
    owners_after = {row["state_id"]: row["owner_id"] for row in after_world["states"]}
    transferred = []
    complete_sides = set()
    for side, expected in point["states"].items():
        before_owner = owners_before.get(expected["id"])
        after_owner = owners_after.get(expected["id"])
        expected_after = (
            point["second_id"] if side == "first" else point["first_id"])
        complete = bool(
            before_owner == expected["owner_id"]
            and after_owner == expected_after
            and before_owner != after_owner)
        if before_owner != after_owner:
            transferred.append({
                "side": side,
                "state_id": expected["id"],
                "before_owner_id": before_owner,
                "after_owner_id": after_owner,
                "expected_owner_id": expected_after,
                "complete": complete,
            })
        if complete:
            complete_sides.add(side)
    transferred_all = bool(
        point["states"]
        and complete_sides == set(point["states"]))
    old_proposals = Counter(
        _proposal_action_fp(row) for row in before_proposals)
    new_proposals = []
    for proposal in after_proposals:
        fingerprint = _proposal_action_fp(proposal)
        if old_proposals[fingerprint]:
            old_proposals[fingerprint] -= 1
        elif _proposal_action_matches(proposal, point, world["self_id"]):
            new_proposals.append(proposal)
    params_verified = bool(
        called and _action_draft_matches(point, executed_draft))
    proposed = bool(params_verified and new_proposals)
    effective = bool(
        params_verified and (active_effective or transferred_all))
    verified = bool(proposed or effective)
    stage = (
        "effective" if effective
        else "proposed" if proposed
        else "called-unverified" if called
        else "draft-read"
    )
    return _result(
        action.kind, called, verified, before_proposals, after_proposals,
        stage=stage, draft_read=True, params_verified=params_verified,
        proposal_verified=proposed, effective=effective,
        draft=draft, executed_draft=executed_draft,
        new_proposals=new_proposals, active_action=active,
        state_transfers=transferred,
        before_actions=world["actions"], after_actions=after_world["actions"],
    )


# ---------------------------------------------------------------------------
# Inventory, dispatch, and conflict grouping.
# ---------------------------------------------------------------------------

def _wargoal_args(point):
    draft = point["draft"]
    play = point["play"]
    out = [
        play["fingerprint"], play["initiator_id"], play["target_id"],
        play["start"], play["play_key"], play["play"],
        draft["type_key"], draft["name"], draft["draft_name"],
        draft["holder_id"], draft["holder_tag"],
        draft["target_id"] or "-", draft["target_state_id"] or "-",
        draft["article_type"] or "-",
    ]
    if point["kind"] == "wargoal_add_state":
        return out + [point["state_id"], point["state_name"]]
    return out + [
        point["goods_key"], point["goods_name"], point["quantity_milli"],
    ]


def _treaty_args(point):
    target = point["target_tag"]
    base = [
        target, point["target_id"], point["side"], point["type"],
        point["type_name"], point["first_id"], point["second_id"],
    ]
    if point["input"] == "state":
        return base + [point["state_id"], point["state_name"]]
    if point["input"] == "goods":
        return base + [
            point["goods_key"], point["goods_name"], point["quantity_milli"],
        ]
    return base + [point["quantity_milli"]]


def _play_item(row, *, returning=False):
    if returning:
        return {
            "kind": "play_start_return_state",
            "args": [
                row["owner_tag"], row["owner_id"], row["state_id"],
                row["state"], row["subject_tag"], row["subject_id"],
                row["subject_definition"], row["play_key"], row["play"],
            ],
        }
    return {
        "kind": "play_start_state",
        "args": [
            row["owner_tag"], row["owner_id"], row["state_id"],
            row["state"], row["play_key"], row["play"],
        ],
    }


def scan(b, turn, seat):
    y, m = map(int, str(turn.date).split(".")[:2])
    tag = str(seat.tag)
    seen = set(seat.choices)
    # The stock editor must open a separate draft per partner, article and
    # good. Expand only on request; '*' means every live signable partner.
    targets = {x.strip().upper() for x in os.getenv("V3_TREATY_TARGETS", "").split(",") if x.strip()}
    state_actions = os.getenv("V3_STATE_ACTIONS") == "1"
    status = seat.status["m7_diplomacy"] = {"errors": {}, "state_actions": state_actions,
                                          "treaty_targets": sorted(targets)}

    def read(branch, fn):
        try:
            return fn()
        except (ValueError, RuntimeError, TimeoutError) as exc:
            # Bridge.run restores panels on failure. Do not replace a missing
            # report by a successful empty menu, or retry a failing callback.
            status["errors"][branch] = str(exc)
            return None

    world = read("plays", lambda: _read_world(
        b, tag, y, m, states=True, plays=True, returns=True, signable=True))
    if world is not None:
        _scan_plays(world, seat, seen)
        status["signable"] = [row["tag"] for row in world["countries"]
                              if row["signable"] and row["id"] != world["self_id"]]
    goals = read("wargoals", lambda: _wargoal_scan_candidates(b, tag, y, m))
    for point in goals or ():
        _add(seat, point["kind"], *_wargoal_args(point), seen=seen)
    if targets:
        if world is None:
            world = read("partners", lambda: _read_world(b, tag, y, m, signable=True))
        if world is not None:
            read("treaties", lambda: _scan_treaties(b, tag, y, m, world, seat, seen, targets, read))
    if state_actions:
        read("state_actions", lambda: _scan_state_actions(b, tag, y, m, seat, seen))


def _scan_plays(world, seat, seen):
    plays = Counter(
        (row["owner_id"], row["state_id"], row["play_key"])
        for row in world["state_plays"]
    )
    for row in world["state_plays"]:
        key = (row["owner_id"], row["state_id"], row["play_key"])
        if row["owner_id"] != world["self_id"] and plays[key] == 1:
            item = _play_item(row)
            _add(seat, item["kind"], *item["args"], seen=seen)

    returns = Counter(
        (row["owner_id"], row["state_id"], row["subject_id"],
         row["subject_definition"], row["play_key"])
        for row in world["return_plays"]
    )
    for row in world["return_plays"]:
        key = (row["owner_id"], row["state_id"], row["subject_id"],
               row["subject_definition"], row["play_key"])
        if row["owner_id"] != world["self_id"] and returns[key] == 1:
            item = _play_item(row, returning=True)
            _add(seat, item["kind"], *item["args"], seen=seen)


def _scan_treaties(b, tag, y, m, world, seat, seen, targets, read):
    draft_pairs = {
        frozenset((row["first_id"], row["second_id"]))
        for row in _read_treaty_drafts(b, tag, y, m)
    }
    for target in world["countries"]:
        if "*" not in targets and target["tag"] not in targets:
            continue
        if target["id"] == world["self_id"] or not target["signable"]:
            continue
        if frozenset((world["self_id"], target["id"])) in draft_pairs:
            continue
        points = read("treaty:" + target["tag"],
                      lambda: _treaty_candidates(b, tag, y, m, world, target))
        for point in points or ():
            _add(seat, "treaty_send_" + point["input"],
                 *_treaty_args(point), seen=seen)


def _scan_state_actions(b, tag, y, m, seat, seen):
    world = _read_world(b, tag, y, m, actions=True)
    action_counts = Counter(_action_identity(row) for row in world["actions"])
    for action in world["actions"]:
        if (action_counts[_action_identity(action)] != 1
                or action["active"] or action["violates_sovereignty"]
                or not action["can_open"]
                or not action["incomplete"]
                or not (action["confirm"] or action["ask"])):
            continue
        kind = _state_action_kind(action)
        if kind is None:
            continue
        sides = ("first", "second") if kind == "foreign_action_two_states" \
            else ("first" if action["must_first"] else "second",)
        choices = {}
        for side in sides:
            rows = _discover_action_states(
                b, tag, y, m, action, side)
            identities = Counter(
                (row["id"], row["owner_id"], row["owner_tag"]) for row in rows)
            choices[side] = [
                row for row in rows
                if identities[(row["id"], row["owner_id"], row["owner_tag"])] == 1
            ]
        if any(not choices[side] for side in sides):
            continue
        if len(sides) == 1:
            for row in choices[sides[0]]:
                args = _state_action_args(action, {sides[0]: row})
                _add(seat, kind, *args, seen=seen)
        else:
            for first in choices["first"]:
                for second in choices["second"]:
                    args = _state_action_args(
                        action, {"first": first, "second": second})
                    _add(seat, kind, *args, seen=seen)


_EXECUTORS = {
    "play_start_state": lambda b, tag, y, m, action:
        _play_start_result(b, tag, y, m, action.kind, action.args),
    "play_start_return_state": lambda b, tag, y, m, action:
        _play_start_result(b, tag, y, m, action.kind, action.args),
    "wargoal_add_state": _wargoal_execute,
    "wargoal_add_goods": _wargoal_execute,
    "treaty_send_state": _treaty_send_result,
    "treaty_send_goods": _treaty_send_result,
    "treaty_send_money": _treaty_send_result,
    "foreign_action_first_state": _state_action_result,
    "foreign_action_second_state": _state_action_result,
    "foreign_action_two_states": _state_action_result,
}


def execute(b, tag, date, action):
    fn = _EXECUTORS.get(action.kind)
    if fn is None:
        raise ValueError("unknown M7 diplomacy control " + action.kind)
    y, m = map(int, str(date).split(".")[:2])
    return fn(b, tag, y, m, action)


def group(action):
    kind, args = action.kind, action.args
    if kind in ("play_start_state", "play_start_return_state"):
        return ("play_start", str(args[0]))
    if kind in ("wargoal_add_state", "wargoal_add_goods"):
        return ("m7_wargoal", *map(str, args[:14]),
                *map(str, args[14:]))
    if kind in ("treaty_send_state", "treaty_send_goods",
                "treaty_send_money"):
        return ("treaty_send", str(args[0]))
    if kind in ("foreign_action_first_state",
                "foreign_action_second_state",
                "foreign_action_two_states"):
        return ("dip", str(args[0]), str(args[3]), str(args[5]))
    return None
