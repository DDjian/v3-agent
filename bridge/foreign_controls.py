"""Live foreign controls: diplomatic actions, treaties, plays, colonies and power blocs.

The referee calls :func:`scan` with a private turn snapshot and the public seat.
Every offered action is anchored to a live object.  ``execute`` replays the
same identity guards and, when the game asks for confirmation, binds the
confirmation window to the still-valid command and its exact description before
answering it.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import re

from . import config
from .actions import Action, local, local_country
from .engine import and_, atom, context, emit, model, state

DRAFTS = "Country.GetDraftTreaties"
PLAYS = "Country.AccessActiveDiplomaticPlays"
INTERACTIONS = "Country.GetAvailableGeneralDiploActions"

KINDS = frozenset({
    "treaty_accept", "treaty_decline", "treaty_send",
    "play_support_initiator", "play_support_target", "play_declare_neutral",
    "play_yield", "wargoal_primary", "foreign_action",
    "colony_growth_pause", "colony_growth_resume",
    "power_bloc_leave", "power_bloc_kick", "power_bloc_principle_upgrade",
})


def _concat(parts):
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return "Concatenate(" + parts[0] + "," + parts[1] + ")"
    middle = len(parts) // 2
    return "Concatenate(" + _concat(parts[:middle]) + "," + _concat(parts[middle:]) + ")"


def _cat(*fields):
    parts = []
    for i, field in enumerate(fields):
        if i:
            parts.append("'|'")
        parts.append(field)
    return _concat(parts)


def _bit(expr):
    return "Select_CString(" + expr + ",'1','0')"


def _eq_str(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def _eq_expr(expr, other):
    return f"EqualTo_string({expr},{other})"


def _eq_int(expr, value):
    return f"EqualTo_int32({expr},'(int32){int(value)}')"


def _rows(rows, prefix):
    return [row[len(prefix):] for row in rows if row.startswith(prefix)]


def _marker(rows, name):
    return sum(1 for row in rows if row == name + "|1") == 1


def _display(value, limit=100):
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value))
    value = " ".join(value.split())
    return value[:limit]


def _fingerprint(*parts):
    raw = "\x1f".join(str(part) for part in parts)
    return hashlib.sha256(raw.encode("utf8")).hexdigest()[:32]


def _result(kind, called, verified, before=None, after=None, **extra):
    out = {"kind": kind, "called": bool(called),
           "verified": None if verified is None else bool(verified),
           "before": before, "after": after}
    out.update(extra)
    return out


def _safe_arg(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if not isinstance(value, str) or "|" in value:
        return False
    try:
        atom(value)
    except ValueError:
        return False
    return True


def _add(seat, kind, *args):
    if not all(_safe_arg(value) for value in args):
        return
    path = tuple(args)
    if not any(a.kind == kind and a.args == path for a in seat.choices):
        seat.choices.append(Action(kind, path))


# ---------------------------------------------------------------------------
# Confirmation: bind a pending command to the still-live object and its text.
# ---------------------------------------------------------------------------

def _confirmation_states(prefix, guard, command):
    marker = atom(prefix + "_armed")
    match = and_(
        guard,
        "IsValid(" + command + ")",
        "EqualTo_string(ConfirmationWindow.GetDesc,"
        "GetConfirmationDesc(" + command + "))",
    )
    acknowledge = state(
        prefix + "_ack",
        and_("GetVariableSystem.HasValue(" + marker + ",'armed')", match,
             "ConfirmationWindow.HasRequiredCheckbox",
             "Not(ConfirmationWindow.IsRequiredCheckboxChecked)"),
        [emit(prefix + "_ack|", atom("1")),
         "ConfirmationWindow.ToggleRequiredCheckbox"],
        .16,
    )
    accept = state(
        prefix + "_yes",
        and_("GetVariableSystem.HasValue(" + marker + ",'armed')", match,
             "ConfirmationWindow.CanConfirm",
             "Or(Not(ConfirmationWindow.HasRequiredCheckbox),"
             "ConfirmationWindow.IsRequiredCheckboxChecked)"),
        ["GetVariableSystem.Clear(" + marker + ")",
         emit(prefix + "_yes|", atom("1")),
         "PopupManager.AnswerYes(ConfirmationWindow.Self)"],
        .32,
    )
    # Do not answer a window that the game still considers unsafe.  Record the
    # block and leave it for the player instead of guessing through AnswerNo.
    blocked = state(
        prefix + "_block",
        and_("GetVariableSystem.HasValue(" + marker + ",'armed')", match,
             "Not(ConfirmationWindow.CanConfirm)",
             "Or(Not(ConfirmationWindow.HasRequiredCheckbox),"
             "ConfirmationWindow.IsRequiredCheckboxChecked)"),
        ["GetVariableSystem.Clear(" + marker + ")",
         emit(prefix + "_blocked|", atom("1"))],
        .60,
    )
    clear = state(
        prefix + "_clear",
        "GetVariableSystem.HasValue(" + marker + ",'armed')",
        ["GetVariableSystem.Clear(" + marker + ")"],
        .95,
    )
    return acknowledge + accept + blocked + clear


def _popup_panels(prefix, bind_widget):
    """Install one inert data-context probe in the stock confirmation window."""
    if config.GAME is None:
        raise ValueError("游戏 GUI 目录未配置，无法绑定确认窗")
    source = (config.GAME / "gui" / "popups.gui").read_text("utf-8-sig")
    marker = re.search(
        r'(?m)^default_confirmation_window\s*=\s*\{(?P<body>\s*\n\s*name\s*=\s*"confirmation_window"[^\n]*\n)',
        source,
    )
    if not marker:
        raise ValueError("原版确认窗模板不匹配")
    injected = marker.group("body") + bind_widget
    source = source[:marker.start("body")] + injected + source[marker.end("body"):]
    return {"popups.gui": source}


def _treaty_panel(bind_widget):
    """Install a probe inside the stock draft panel, whose parent is TreatyDraft."""
    if config.GAME is None:
        raise ValueError("游戏 GUI 目录未配置，无法绑定条约草案面板")
    source = (config.GAME / "gui" / "treaty_draft_panel.gui").read_text("utf-8-sig")
    marker = re.search(
        r'(?m)^\ttype treaty_draft_panel = treaty_fullscreen_block_window\s*\{\s*\n'
        r'\t\tname = "treaty_draft_panel"\s*\n'
        r'\t\tdatacontext = "\[TreatyDraftPanel.GetDraft\]"',
        source,
    )
    if not marker:
        raise ValueError("原版条约草案面板模板不匹配")
    return {
        "treaty_draft_panel.gui":
            source[:marker.end()] + "\n" + bind_widget + source[marker.end():]
    }


def _invoke(b, tag, y, m, wrap, guard, command, popup_widget, prefix, *,
            ask_expr=None, delay=1.45):
    """Execute a command directly or confirm exactly that command in one batch."""
    ask_expr = ask_expr or "ShouldAskConfirmation(" + command + ")"
    direct = state(
        prefix + "_direct",
        and_(guard, "IsValid(" + command + ")", "Not(" + ask_expr + ")"),
        [emit(prefix + "_direct|", atom("1")), "Execute(" + command + ")"],
        .12,
    )
    ask = state(
        prefix + "_ask",
        and_(guard, "IsValid(" + command + ")", ask_expr,
             "Not(GetVariableSystem.Exists(" + atom(prefix + "_armed") + "))"),
        ["GetVariableSystem.Set(" + atom(prefix + "_armed") + ",'armed')",
         emit(prefix + "_ask|", atom("1")),
         "PopupManager.AskConfirmation(" + command + ")"],
        .12,
    )
    panels = _popup_panels(prefix, popup_widget)
    rows = b.run(context(local_country(), wrap(direct + ask)), local(tag, y, m),
                 delay=delay, timeout=max(20, delay * 8), panels=panels)
    called = _marker(rows, prefix + "_direct") or (
        _marker(rows, prefix + "_ask") and _marker(rows, prefix + "_yes")
    )
    return called, _marker(rows, prefix + "_blocked")


# ---------------------------------------------------------------------------
# Treaty scans and actions
# ---------------------------------------------------------------------------

_DRAFT_FIELDS = (
    "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
    "Treaty.GetFirstCountry.GetIDString",
    "Treaty.GetFirstCountry.GetTagName",
    "Treaty.GetSecondCountry.GetIDString",
    "Treaty.GetSecondCountry.GetTagName",
    "Treaty.GetStartDate",
    "ToString_int32(Treaty.GetBindingDays)",
    "ToString_int32(GetDataModelSize(Treaty.GetAllArticles))",
    "ToString_int32(GetDataModelSize(Treaty.GetOffers))",
    "ToString_int32(GetDataModelSize(Treaty.GetDemands))",
    "Concatenate5("
    + _bit("IsValid(Treaty.AcceptTreatyProposal)") + ","
    + _bit("IsValid(Treaty.DeclineTreatyProposal)") + ","
    + _bit("ShouldAskConfirmation(Treaty.AcceptTreatyProposal)") + ","
    + _bit("ShouldAskConfirmation(Treaty.DeclineTreatyProposal)") + ","
    + _bit("Treaty.IsDraft") + ")",
    "Treaty.GetNameNoFormatting",
)

_ARTICLE_FIELDS = (
    "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
    "Article.GetNameNoFormatting",
    "Article.GetFirstOrSourceCountry.GetIDString",
    "Article.GetSecondOrTargetCountry.GetIDString",
    _bit("Article.HasType('goods_transfer')"),
    _bit("Article.HasType('transfer_state')"),
    _bit("Article.HasType('law_commitment')"),
    _bit("Article.HasType('acquire_monopoly_for_company')"),
    _bit("Article.HasType('ship_transfer')"),
    _bit("Article.HasType('take_on_debt')"),
    "ToString_int32(FixedPointToInt(Multiply_CFixedPoint("
    "Article.GetQuantity,'(CFixedPoint)1000')))",
)


def _draft_fp(row):
    return _fingerprint(
        "draft", row["index"], row["raw_name"], row["first_id"], row["second_id"],
        row["start"], row["binding"], row["article_count"],
        row["offer_count"], row["demand_count"],
        tuple(tuple(article) for article in row["articles"]),
    )


def _parse_drafts(rows, tag, self_id):
    values = _rows(rows, "fc_draft|")
    count_rows = _rows(rows, "fc_draft_count|")
    if len(count_rows) != 1 or int(count_rows[0]) != len(values):
        raise ValueError("incomplete draft treaty scan")
    parent_keys = []
    for value in values:
        p = value.split("|", 11)
        if len(p) != 12:
            raise ValueError("bad draft treaty row")
        parent_keys.append((p[1], p[3], p[5], p[6], p[11]))
    key_counts = Counter(parent_keys)
    articles = {}
    for value in _rows(rows, "fc_article|"):
        p = value.split("|", 15)
        if len(p) != 16:
            raise ValueError("bad draft treaty article row")
        key = tuple(p[:5])
        item = (int(p[5]), *p[6:15], int(p[15]))
        articles.setdefault(key, []).append(item)
    drafts = []
    for value in values:
        p = value.split("|", 11)
        if len(p) != 12 or len(p[10]) != 5 or set(p[10]) - {"0", "1"}:
            raise ValueError("bad draft treaty row")
        first, second = p[1], p[3]
        if first == second or self_id not in (first, second):
            raise ValueError("foreign draft treaty row")
        other_is_first = first != self_id
        row = {
            "index": int(p[0]), "first_id": first, "first_tag": p[2],
            "second_id": second, "second_tag": p[4], "start": p[5],
            "binding": int(p[6]), "article_count": int(p[7]),
            "offer_count": int(p[8]), "demand_count": int(p[9]),
            "accept": p[10][0] == "1", "decline": p[10][1] == "1",
            "ask_accept": p[10][2] == "1", "ask_decline": p[10][3] == "1",
            "draft": p[10][4] == "1", "raw_name": p[11],
            "name": _display(p[11]),
            "other_id": first if other_is_first else second,
            "other_tag": p[2] if other_is_first else p[4],
            "self_is_first": not other_is_first,
        }
        key = (row["first_id"], row["second_id"], row["start"],
               str(row["binding"]), row["raw_name"])
        if key_counts[key] == 1:
            row["articles"] = sorted(articles.get(key, []), key=lambda item: item[0])
            if len(row["articles"]) != row["article_count"]:
                raise ValueError("incomplete draft treaty articles")
        else:
            # No engine-side treaty ID is exposed.  Two identically titled
            # proposals cannot be mapped to one article list safely, so keep
            # the same conservative fingerprint and let scan/execute skip both.
            row["articles"] = []
        row["fingerprint"] = _draft_fp(row)
        row["letter_key"] = _fingerprint(
            row["raw_name"], row["first_id"], row["second_id"], row["start"],
            row["binding"], row["article_count"], row["offer_count"],
            row["demand_count"])
        drafts.append(row)
    if set(articles) - {key for key, count in key_counts.items() if count == 1}:
        raise ValueError("article rows without draft treaty")
    return drafts


def _read_drafts(b, tag, y, m):
    gate = local(tag, y, m)
    body = state("fc_draft_head", gate,
                 [emit("fc_draft_self|", "Country.GetIDString"),
                  emit("fc_draft_count|",
                       "ToString_int32(GetDataModelSize(" + DRAFTS + "))")], .06)
    body += model(DRAFTS, state("fc_draft", gate,
                               [emit("fc_draft|", _cat(*_DRAFT_FIELDS))], .12)
                  + model("Treaty.GetAllArticles", state(
                      "fc_article", gate,
                      [emit("fc_article|", _cat(
                          "Treaty.GetFirstCountry.GetIDString",
                          "Treaty.GetSecondCountry.GetIDString",
                          "Treaty.GetStartDate",
                          "ToString_int32(Treaty.GetBindingDays)",
                          "Treaty.GetNameNoFormatting",
                          *_ARTICLE_FIELDS))], .16)))
    rows = b.run(context(local_country(), body), gate, delay=1.05, timeout=20)
    local_rows = _rows(rows, "fc_draft_self|")
    if len(local_rows) != 1:
        raise ValueError("missing draft seat identity")
    return _parse_drafts(rows, tag, local_rows[0])


def _draft_guard(row):
    return and_(
        _eq_int("PdxGuiWidget.GetIndexInDataModel", row["index"]),
        _eq_str("Treaty.GetFirstCountry.GetIDString", row["first_id"]),
        _eq_str("Treaty.GetSecondCountry.GetIDString", row["second_id"]),
        _eq_str("Treaty.GetStartDate", row["start"]),
        _eq_int("Treaty.GetBindingDays", row["binding"]),
        _eq_str("Treaty.GetNameNoFormatting", row["raw_name"]),
        _eq_int("GetDataModelSize(Treaty.GetAllArticles)", row["article_count"]),
        "Treaty.IsDraft",
    )


def _draft_popup(tag, row, prefix, command):
    guard = _draft_guard(row)
    return context(local_country(), model(
        DRAFTS, _confirmation_states(prefix, guard, command)
    ))


def _treaty_reply(b, tag, y, m, args, accept):
    title, fp = str(args[0]), str(args[1])
    kind = "treaty_accept" if accept else "treaty_decline"
    before = _read_drafts(b, tag, y, m)
    matches = [row for row in before if row["fingerprint"] == fp]
    if len(matches) != 1 or matches[0]["name"] != title:
        return _result(kind, False, False, before, before, fingerprint=fp,
                       detail="treaty draft changed")
    row = matches[0]
    letters_before = sum(item["letter_key"] == row["letter_key"] for item in before)
    command = "Treaty.AcceptTreatyProposal" if accept else "Treaty.DeclineTreatyProposal"
    if not row["accept" if accept else "decline"]:
        return _result(kind, False, False, before, before, fingerprint=fp,
                       detail="treaty reply no longer available")
    prefix = "fc_" + ("tac" if accept else "tdc")

    def wrap(inner):
        return model(DRAFTS, inner)

    called, blocked = _invoke(
        b, tag, y, m, wrap, _draft_guard(row), command,
        _draft_popup(tag, row, prefix, command), prefix, delay=1.45,
    )
    after = _read_drafts(b, tag, y, m)
    letters_after = sum(item["letter_key"] == row["letter_key"] for item in after)
    verified = called and letters_after == letters_before - 1
    return _result(kind, called, verified, before, after, fingerprint=fp,
                   title=title, blocked=blocked)


# ---------------------------------------------------------------------------
# Diplomatic plays and war goals
# ---------------------------------------------------------------------------

def _play_fp(initiator_id, target_id, start):
    return _fingerprint("play", initiator_id, target_id, start)


def _read_plays(b, tag, y, m):
    gate = local(tag, y, m)
    p = "DiplomaticPlay."
    flags = "Concatenate8(" + ",".join([
        _bit(p + "IsValid"),
        _bit("IsValid(" + p + "SupportInitiator(GetPlayer))"),
        _bit(p + "CanSupportInitiator(GetPlayer)"),
        _bit("IsValid(" + p + "SupportTarget(GetPlayer))"),
        _bit(p + "CanSupportTarget(GetPlayer)"),
        _bit("IsValid(" + p + "DeclareNeutrality(GetPlayer))"),
        _bit(p + "CanDeclareNeutrality(GetPlayer)"),
        _bit(p + "CanYield(GetPlayer)"),
    ]) + ")"
    text = _cat(
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
        p + "GetInitiator.GetIDString", p + "GetInitiator.GetTagName",
        p + "GetTarget.GetIDString", p + "GetTarget.GetTagName",
        p + "GetStartDate", flags,
        "Select_CString(IsValid(" + p + "Yield(GetPlayer)),'1','0')",
        p + "GetName",
    )
    body = state("fc_play_count", gate,
                 [emit("fc_play_count|",
                       "ToString_int32(GetDataModelSize(" + PLAYS + "))")], .06)
    body += model(PLAYS, state("fc_play", gate,
                               [emit("fc_play|", text)], .12))
    rows = b.run(context(local_country(), body), gate, delay=1.05, timeout=20)
    values = _rows(rows, "fc_play|")
    counts = _rows(rows, "fc_play_count|")
    if len(counts) != 1 or int(counts[0]) != len(values):
        raise ValueError("incomplete diplomatic play scan")
    plays = []
    for value in values:
        p = value.split("|", 8)
        if len(p) != 9 or len(p[6]) != 8 or set(p[6]) - {"0", "1"}:
            raise ValueError("bad diplomatic play row")
        row = {
            "index": int(p[0]), "initiator_id": p[1], "initiator": p[2],
            "target_id": p[3], "target": p[4], "start": p[5],
            "valid": p[6][0] == "1",
            "support_i_valid": p[6][1] == "1",
            "support_i_can": p[6][2] == "1",
            "support_t_valid": p[6][3] == "1",
            "support_t_can": p[6][4] == "1",
            "neutral_valid": p[6][5] == "1",
            "neutral_can": p[6][6] == "1",
            "yield_can": p[6][7] == "1",
            "yield_valid": p[7] == "1", "name": _display(p[8]),
        }
        if row["initiator_id"] == row["target_id"] or not row["valid"]:
            raise ValueError("invalid diplomatic play row")
        row["fingerprint"] = _play_fp(
            row["initiator_id"], row["target_id"], row["start"])
        plays.append(row)
    return plays


def _play_guard(row):
    p = "DiplomaticPlay."
    return and_(
        _eq_str(p + "GetInitiator.GetIDString", row["initiator_id"]),
        _eq_str(p + "GetTarget.GetIDString", row["target_id"]),
        _eq_str(p + "GetStartDate", row["start"]),
        p + "IsValid",
    )


def _play_popup(tag, row, prefix, command):
    return context(local_country(), model(
        PLAYS, _confirmation_states(prefix, _play_guard(row), command)
    ))


def _play_command(b, tag, y, m, args, kind, method, availability):
    title, first, second, fp = str(args[0]), str(args[1]), str(args[2]), str(args[3])
    before = _read_plays(b, tag, y, m)
    matches = [row for row in before if row["fingerprint"] == fp]
    if (len(matches) != 1 or matches[0]["name"] != title
            or matches[0]["initiator"] != first or matches[0]["target"] != second):
        return _result(kind, False, False, before, before, fingerprint=fp,
                       detail="diplomatic play changed")
    row = matches[0]
    if not availability(row):
        return _result(kind, False, False, before, before, fingerprint=fp,
                       detail="diplomatic play action unavailable")
    command = "DiplomaticPlay." + method + "(GetPlayer)"
    prefix = "fc_" + kind.removeprefix("play_")[:5]

    def wrap(inner):
        return model(PLAYS, inner)

    called, blocked = _invoke(
        b, tag, y, m, wrap, _play_guard(row), command,
        _play_popup(tag, row, prefix, command), prefix, delay=1.45,
    )
    after = _read_plays(b, tag, y, m)
    current = [r for r in after if r["fingerprint"] == fp]
    # A successful commitment changes at least one of the exposed availability
    # flags, or ends the play.  A still-identical play was not accepted.
    changed = (not current) or any(
        key in ("support_i_can", "support_t_can", "neutral_can",
                "yield_can", "yield_valid")
        and current[0][key] != row[key]
        for key in ("support_i_can", "support_t_can", "neutral_can",
                    "yield_can", "yield_valid")
    )
    return _result(kind, called, called and changed, before, after,
                   fingerprint=fp, blocked=blocked)


def _read_wargoals(b, tag, y, m):
    gate = local(tag, y, m)
    play = "DiplomaticPlay."
    parent = _cat(
        play + "GetInitiator.GetIDString",
        play + "GetTarget.GetIDString",
        play + "GetStartDate",
    )
    goal = _cat(
        "ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
        "WarGoal.GetHolder.GetIDString",
        "Select_CString(WarGoal.GetTarget.IsValid,WarGoal.GetTarget.GetIDString,'-')",
        "WarGoal.GetType.GetTooltipTag",
        "WarGoal.GetNameNoFormatting",
    )
    def side(source):
        return model(source, state(
            "fc_goal", and_(gate, "IsValid(WarGoal.MakeWarGoalPrimaryDemand(GetPlayer.Self))"),
            [emit("fc_goal|", _cat(parent, goal))], .12))
    body = model(PLAYS, side("DiplomaticPlay.GetInitiatorSecondaryWarGoals")
                 + side("DiplomaticPlay.GetTargetSecondaryWarGoals"))
    rows = b.run(context(local_country(), body), gate, delay=1.15, timeout=20)
    goals = []
    for value in _rows(rows, "fc_goal|"):
        p = value.split("|", 7)
        if len(p) != 8:
            raise ValueError("bad war goal row")
        play_fp = _play_fp(p[0], p[1], p[2])
        row = {
            "play_fingerprint": play_fp, "index": int(p[3]),
            "holder_id": p[4], "target_id": p[5], "type": p[6],
            "raw_name": p[7], "name": _display(p[7]),
        }
        row["fingerprint"] = _fingerprint(
            "wargoal", play_fp, row["index"], row["holder_id"], row["target_id"],
            row["type"], row["name"])
        goals.append(row)
    return goals


def _wargoal_guard(row):
    return and_(
        _eq_int("PdxGuiWidget.GetIndexInDataModel", row["index"]),
        _eq_str("WarGoal.GetHolder.GetIDString", row["holder_id"]),
        _eq_str("WarGoal.GetType.GetTooltipTag", row["type"]),
        _eq_str("WarGoal.GetNameNoFormatting", row["raw_name"]),
    )


def _wargoal_popup(tag, row, play, prefix, command):
    guard = and_(_play_guard(play), _wargoal_guard(row), "IsValid(" + command + ")")
    widget = _confirmation_states(prefix, guard, command)
    return context(local_country(), model(
        PLAYS,
        context("DiplomaticPlay.GetInitiatorSecondaryWarGoals", widget)
        + context("DiplomaticPlay.GetTargetSecondaryWarGoals", widget),
    ))


# ---------------------------------------------------------------------------
# General country-to-country diplomatic actions
# ---------------------------------------------------------------------------

_ACTION_FIELDS = (
    "DiplomaticAction.GetType.GetKey",
    "DiplomaticAction.GetFirstCountry.GetIDString",
    "DiplomaticAction.GetFirstCountry.GetTagName",
    "DiplomaticAction.GetSecondCountry.GetIDString",
    "DiplomaticAction.GetSecondCountry.GetTagName",
    "ToString_int32(FixedPointToInt(Multiply_CFixedPoint(DiplomaticAction.GetMaintenanceCost,'(CFixedPoint)1000')))",
    "Concatenate6("
    + _bit("DiplomaticAction.IsActivePact") + ","
    + _bit("DiplomaticAction.RequiresApproval") + ","
    + _bit("DiplomaticAction.RequiresConfirmation") + ","
    + _bit("ShouldAskConfirmation(DiplomaticAction.ExecuteAction)") + ","
    + _bit("DiplomaticAction.IsHostile") + ","
    + _bit("DiplomaticAction.WillAIAccept") + ")",
    "DiplomaticAction.GetType.GetNameNoFormatting",
)


def _binding(other, cid, region):
    country = f"GetStateRegion({atom(region)}).GetLargestStateOwner"
    guard = and_(
        country + ".IsValid",
        _eq_str(country + ".GetIDString", cid),
        _eq_str(country + ".GetTagName", other),
    )
    return country, guard


def _targets(turn):
    targets = getattr(turn, "partners", {}) or {}
    return {tag: (int(value[0]), str(value[1])) for tag, value in targets.items()}


def _read_diplomacy(b, turn, tag, y, m):
    targets = _targets(turn)
    if not targets:
        return [], []
    gate = local(tag, y, m)
    body = ""
    for other, (cid, region) in sorted(targets.items()):
        if other == tag:
            continue
        country, verified = _binding(other, cid, region)
        body += state(
            "fc_sign", and_(gate, verified,
                            local_country() + ".CanSignTreatyWith(" + country + ".Self)"),
            [emit("fc_sign|", _cat(atom(other), atom(str(cid)), atom(region)))], .06)
        state_guard = and_(
            gate, verified,
            _eq_expr("DiplomaticAction.GetFirstCountry.GetIDString",
                     local_country() + ".GetIDString"),
            _eq_str("DiplomaticAction.GetSecondCountry.GetIDString", cid),
            "IsValid(DiplomaticAction.ExecuteAction)",
            "Not(DiplomaticAction.HasIncompleteTargetData)",
            "Not(DiplomaticAction.GetType.CanSelectAnyState)",
            "Not(DiplomaticAction.ViolatesSovereignty)",
        )
        body += context(country, model(
            INTERACTIONS,
            state("fc_ga", state_guard,
                  [emit("fc_ga|", _cat(atom(other), atom(str(cid)), atom(region),
                                       *_ACTION_FIELDS))], .12)
        ))
    rows = b.run(context(local_country(), body), gate, delay=1.30, timeout=30)
    actions = []
    for value in _rows(rows, "fc_ga|"):
        p = value.split("|", 10)
        if len(p) != 11 or len(p[9]) != 6 or set(p[9]) - {"0", "1"}:
            raise ValueError("bad general diplomatic action row")
        other, cid, region = p[0], p[1], p[2]
        if p[6] != cid or p[7] != other or p[5] != tag:
            raise ValueError("reversed general diplomatic action")
        kind = p[3]
        if kind in ("increase_relations", "damage_relations"):
            continue
        actions.append({
            "other": other, "cid": cid, "region": region, "type": kind,
            "first_id": p[4], "first_tag": p[5],
            "second_id": p[6], "second_tag": p[7],
            "cost_milli": int(p[8]),
            "active": p[9][0] == "1", "approval": p[9][1] == "1",
            "confirm": p[9][2] == "1", "ask": p[9][3] == "1",
            "hostile": p[9][4] == "1", "ai_accept": p[9][5] == "1",
            "name": _display(p[10]),
            "display": _display(p[10]),
        })
    signs = []
    for value in _rows(rows, "fc_sign|"):
        p = value.split("|")
        if len(p) == 3:
            signs.append((p[0], int(p[1]), p[2]))
    return actions, signs


def _action_expr(tag, row):
    country, _ = _binding(row["other"], row["cid"], row["region"])
    return (
        "GetCountryDiplomaticAction(" + atom(row["type"]) + ","
        + local_country() + ".Self," + country + ".Self)"
    )


def _action_guard(tag, row, expr):
    _, target_guard = _binding(row["other"], row["cid"], row["region"])
    return and_(
        target_guard,
        _eq_str(expr + ".GetType.GetKey", row["type"]),
        _eq_str(expr + ".GetFirstCountry.GetTagName", tag),
        _eq_str(expr + ".GetSecondCountry.GetIDString", row["second_id"]),
        "Not(DiplomaticAction.GetType.CanSelectAnyState)",
        "Not(DiplomaticAction.ViolatesSovereignty)",
    )


def _read_one_action(b, tag, row, y, m):
    expr = _action_expr(tag, row)
    guard = _action_guard(tag, row, expr)
    text = _cat(
        _bit("IsValid(DiplomaticAction.ExecuteAction)"),
        _bit("DiplomaticAction.IsActivePact"),
        _bit("DiplomaticAction.RequiresConfirmation"),
        _bit("ShouldAskConfirmation(DiplomaticAction.ExecuteAction)"),
    )
    body = context(expr, state("fc_one", and_(local(tag, y, m), guard),
                               [emit("fc_one|", text)], .10))
    rows = b.run(context(local_country(), body), local(tag, y, m),
                 delay=.70, timeout=15)
    values = _rows(rows, "fc_one|")
    if not values:
        return None
    if len(values) != 1:
        raise ValueError("duplicate general diplomatic action")
    p = values[0].split("|")
    if len(p) != 4 or len(p[0]) != 1:
        raise ValueError("bad general diplomatic action state")
    return {"valid": p[0] == "1", "active": p[1] == "1",
            "confirm": p[2] == "1", "ask": p[3] == "1"}


def _action_popup(tag, row, prefix, command):
    expr = _action_expr(tag, row)
    guard = _action_guard(tag, row, expr)
    return context(expr, _confirmation_states(prefix, guard, command))


# ---------------------------------------------------------------------------
# Colonies and power blocs
# ---------------------------------------------------------------------------

def _read_colonies(b, tag, y, m):
    gate = local(tag, y, m)
    text = _cat(
        "State.GetIDString",
        _bit("State.IsColonizationPaused"),
        _bit("IsValid(State.TogglePauseColonization)"),
        "State.GetNameNoFormatting",
    )
    body = model("Country.AccessStates", state(
        "fc_colony",
        and_(gate, "State.IsBeingColonized"),
        [emit("fc_colony|", text)], .12))
    rows = b.run(context(local_country(), body), gate, delay=.95, timeout=20)
    out = []
    for value in _rows(rows, "fc_colony|"):
        p = value.split("|", 3)
        if len(p) != 4 or p[1] not in ("0", "1") or p[2] not in ("0", "1"):
            raise ValueError("bad growing colony row")
        out.append({"state_id": int(p[0]), "paused": p[1] == "1",
                    "can_toggle": p[2] == "1",
                    "name": _display(p[3])})
    return out


def _read_bloc(b, tag, y, m):
    gate = local(tag, y, m)
    country = local_country()
    flags = state("fc_bloc_flags", gate, [emit("fc_bloc_flags|", _cat(
        country + ".GetIDString",
        _bit(country + ".IsInPowerBloc"),
        _bit(country + ".GetPowerBloc.IsValid"),
        _bit("IsValid(" + country + ".LeavePowerBloc)"),
        "Select_CString(" + country + ".GetPowerBloc.IsValid,"
        + country + ".GetPowerBloc.GetNameNoFormatting,'-')",
    ))], .06)
    member = model(
        "PowerBloc.GetMembers",
        state("fc_bloc_member",
              and_(gate, country + ".IsInPowerBloc",
                   country + ".GetPowerBloc.IsValid",
                   "IsValid(PowerBloc.Kick(Country.Self))",
                   "Not(Country.IsLocalPlayer)"),
              [emit("fc_bloc_member|", _cat(
                  "Country.GetIDString", "Country.GetTagName",
                  "Country.GetNameNoFormatting"))], .12))
    principle = model(
        "PowerBloc.GetPrinciples",
        state("fc_bloc_principle",
              and_(gate, country + ".IsInPowerBloc",
                   country + ".GetPowerBloc.IsValid"),
              [emit("fc_bloc_principle|", _cat(
                  "PowerBlocPrinciple.GetGroup.GetTooltipTag",
                  "PowerBlocPrinciple.GetNameNoFormatting",
                  _bit("IsValid(PowerBlocPrinciple.UpgradeToNextLevel)")))], .12))
    body = flags
    body += context("Country.GetPowerBloc", member + principle)
    rows = b.run(context(local_country(), body), gate, delay=1.05, timeout=20)
    flags_rows = _rows(rows, "fc_bloc_flags|")
    if len(flags_rows) != 1:
        raise ValueError("missing power bloc state")
    p = flags_rows[0].split("|", 4)
    if len(p) != 5:
        raise ValueError("bad power bloc state")
    out = {"country_id": p[0], "in_bloc": p[1] == "1",
           "valid": p[2] == "1", "can_leave": p[3] == "1",
           "name": _display(p[4]), "members": [], "principles": []}
    for value in _rows(rows, "fc_bloc_member|"):
        q = value.split("|", 2)
        if len(q) == 3:
            out["members"].append({"id": q[0], "tag": q[1], "name": _display(q[2])})
    for value in _rows(rows, "fc_bloc_principle|"):
        head, sep, flag = value.rpartition("|")
        group, sep2, name = head.partition("|")
        if sep and sep2 and flag in ("0", "1"):
            out["principles"].append({
                "group": group, "name": _display(name),
                "can_upgrade": flag == "1",
            })
    return out


# ---------------------------------------------------------------------------
# Treaty proposal authors: inspect the actual draft panel and add one free-input
# article, then send it through the stock SendProposal command.
# ---------------------------------------------------------------------------

def _read_treaty_options(b, tag, target, cid, region, y, m):
    gate = local(tag, y, m)
    country, verified = _binding(target, cid, region)
    open_state = state(
        "fc_topen",
        and_(gate, verified,
             local_country() + ".CanSignTreatyWith(" + country + ".Self)"),
        ["InformationPanelBar.OpenTreatyDraftPanelForNewDraft(GetPlayer.Self,"
         + country + ".Self)"], .08)
    pair_guard = "Or(And(" + _eq_expr(
        "TreatyDraft.GetFirstCountry.GetIDString", local_country() + ".GetIDString"
    ) + "," + _eq_str("TreatyDraft.GetSecondCountry.GetIDString", cid) + "),And(" + _eq_str(
        "TreatyDraft.GetFirstCountry.GetIDString", cid
    ) + "," + _eq_expr(
        "TreatyDraft.GetSecondCountry.GetIDString", local_country() + ".GetIDString"
    ) + "))"
    def options(source, side, country_owner):
        return context(country_owner, model(source, state(
            "fc_toption",
            and_(gate, pair_guard,
                 "ArticleType.IsVisible(Country.Self,"
                 "TreatyDraft.GetOtherCountry(Country.Self).Self)",
                 "ArticleType.IsAvailable(Country.Self,"
                 "TreatyDraft.GetOtherCountry(Country.Self).Self)",
                 "Not(ArticleType.RequiresAnyInput)",
                 "TreatyDraft.CanIncludeArticleType(ArticleType.Self,"
                 "Country.Self,TreatyDraft.GetOtherCountry(Country.Self).Self)"),
            [emit("fc_toption|", _cat(atom(side),
                                      "ArticleType.GetNameNoFormatting"))], .12)))
    read = (
        options("TreatyDraft.GetPotentialMutualAgreements", "mutual",
                "TreatyDraft.GetLeftCountry")
        + options("TreatyDraft.GetPotentialOffers", "offer",
                  "TreatyDraft.GetLeftCountry")
        + options("TreatyDraft.GetPotentialDemands", "demand",
                  "TreatyDraft.GetRightCountry")
    )
    close = state("fc_tclose", gate, ["InformationPanelBar.ClosePanel"], 1.15)
    rows = b.run(context(local_country(), open_state + close), gate,
                 delay=1.45, timeout=22, panels=_treaty_panel(read))
    out = []
    for value in _rows(rows, "fc_toption|"):
        p = value.split("|", 1)
        if len(p) != 2 or p[0] not in ("mutual", "offer", "demand"):
            continue
        out.append({"side": p[0], "article": p[1], "name": _display(p[1])})
    return out


def _send_treaty(b, tag, y, m, args):
    target, cid, region, side, article, title = (
        str(args[0]), str(args[1]), str(args[2]), str(args[3]),
        str(args[4]), str(args[5]))
    if side not in ("mutual", "offer", "demand"):
        raise ValueError("unknown treaty side")
    gate = local(tag, y, m)
    country, verified = _binding(target, cid, region)
    open_state = state(
        "fc_tsopen",
        and_(gate, verified,
             local_country() + ".CanSignTreatyWith(" + country + ".Self)"),
        ["InformationPanelBar.OpenTreatyDraftPanelForNewDraft(GetPlayer.Self,"
         + country + ".Self)"], .08)
    source = {
        "mutual": "TreatyDraft.GetPotentialMutualAgreements",
        "offer": "TreatyDraft.GetPotentialOffers",
        "demand": "TreatyDraft.GetPotentialDemands",
    }[side]
    draft_pair = "Or(And(" + _eq_expr(
        "TreatyDraft.GetFirstCountry.GetIDString", local_country() + ".GetIDString"
    ) + "," + _eq_str("TreatyDraft.GetSecondCountry.GetIDString", cid) + "),And(" + _eq_str(
        "TreatyDraft.GetFirstCountry.GetIDString", cid
    ) + "," + _eq_expr(
        "TreatyDraft.GetSecondCountry.GetIDString", local_country() + ".GetIDString"
    ) + "))"
    article_guard = and_(
        gate, draft_pair,
        _eq_str("ArticleType.GetNameNoFormatting", article),
        "ArticleType.IsVisible(Country.Self,TreatyDraft.GetOtherCountry(Country.Self).Self)",
        "ArticleType.IsAvailable(Country.Self,TreatyDraft.GetOtherCountry(Country.Self).Self)",
        "Not(ArticleType.RequiresAnyInput)",
        "TreatyDraft.CanIncludeArticleType(ArticleType.Self,Country.Self,"
        "TreatyDraft.GetOtherCountry(Country.Self).Self)",
    )
    pick = context("TreatyDraft.GetRightCountry" if side == "demand"
                   else "TreatyDraft.GetLeftCountry", model(source, state(
        "fc_tpick", article_guard,
        [emit("fc_tpick|", atom("1")),
         "TreatyDraft.AddArticle(ArticleType.Self,Country.Self,"
         "TreatyDraft.GetOtherCountry(Country.Self).Self)"], .22)))
    prefix = "fc_tsend"
    command = "TreatyDraft.SendProposal"
    base = and_(draft_pair, "TreatyDraft.IsValidDataContext")
    direct = state(
        prefix + "_direct",
        and_(gate, base, "IsValid(" + command + ")",
             "Not(ShouldAskConfirmation(" + command + "))"),
        [emit(prefix + "_direct|", atom("1")), "Execute(" + command + ")"],
        .62,
    )
    ask = state(
        prefix + "_ask",
        and_(gate, base, "IsValid(" + command + ")",
             "ShouldAskConfirmation(" + command + ")"),
        [emit(prefix + "_ask|", atom("1"))],
        .62,
    )
    post = state(
        "fc_tpost",
        gate,
        [emit("fc_tpost|", _bit("IsValid(" + command + ")"))],
        1.05,
    )
    close = state("fc_tsclose", gate, ["InformationPanelBar.ClosePanel"], 1.65)
    rows = b.run(
        context(local_country(), open_state), gate,
        delay=2.0, timeout=30,
        panels=_treaty_panel(pick + direct + ask + post + close),
    )
    picked = _marker(rows, "fc_tpick")
    if not picked:
        return _result("treaty_send", False, False,
                       target=target, cid=int(cid), region=region,
                       side=side, article=article, title=title,
                       detail="treaty option no longer available")
    called = _marker(rows, prefix + "_direct")
    blocked = _marker(rows, prefix + "_ask")
    after = _rows(rows, "fc_tpost|")
    verified_after = not after or after == ["0"]
    return _result("treaty_send", picked and called, picked and called and verified_after,
                   target=target, cid=int(cid), region=region,
                   side=side, article=article, title=title, blocked=blocked)


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------

def scan(b, turn, seat):
    tag = seat.tag
    y, m = map(int, turn.date.split(".")[:2])
    drafts = _read_drafts(b, tag, y, m)
    plays = _read_plays(b, tag, y, m)
    goals = _read_wargoals(b, tag, y, m)
    actions, signable = _read_diplomacy(b, turn, tag, y, m)
    colonies = _read_colonies(b, tag, y, m)
    bloc = _read_bloc(b, tag, y, m)

    draft_counts = Counter(row["fingerprint"] for row in drafts)
    for row in drafts:
        if not row["draft"] or draft_counts[row["fingerprint"]] != 1:
            continue
        if row["accept"]:
            _add(seat, "treaty_accept", row["name"], row["fingerprint"])
        if row["decline"]:
            _add(seat, "treaty_decline", row["name"], row["fingerprint"])

    play_counts = Counter(row["fingerprint"] for row in plays)
    for row in plays:
        if play_counts[row["fingerprint"]] != 1:
            continue
        args = (row["name"], row["initiator"], row["target"], row["fingerprint"])
        if row["support_i_valid"] and row["support_i_can"]:
            _add(seat, "play_support_initiator", *args)
        if row["support_t_valid"] and row["support_t_can"]:
            _add(seat, "play_support_target", *args)
        if row["neutral_valid"] and row["neutral_can"]:
            _add(seat, "play_declare_neutral", *args)
        if row["yield_valid"] and row["yield_can"]:
            _add(seat, "play_yield", *args)

    goal_counts = Counter(row["fingerprint"] for row in goals)
    for row in goals:
        if goal_counts[row["fingerprint"]] == 1:
            _add(seat, "wargoal_primary", row["name"],
                 row["play_fingerprint"], row["fingerprint"])

    seen_actions = set()
    for row in actions:
        key = (row["type"], row["other"], row["cid"])
        if key in seen_actions:
            continue
        seen_actions.add(key)
        _add(seat, "foreign_action", row["type"], row["other"], row["cid"],
             row["region"], row["display"])

    treaty_options = 0
    draft_pairs = {(row["other_id"], row["other_tag"]) for row in drafts if row["draft"]}
    for target, cid, region in signable:
        if (cid, target) in draft_pairs:
            continue
        options = _read_treaty_options(b, tag, target, cid, region, y, m)
        option_counts = Counter((item["side"], item["article"]) for item in options)
        seen_options = set()
        for item in options:
            if option_counts[(item["side"], item["article"])] != 1:
                continue
            key = (target, cid, item["side"], item["article"])
            if key in seen_options:
                continue
            seen_options.add(key)
            treaty_options += 1
            _add(seat, "treaty_send", target, cid, region, item["side"],
                 item["article"], item["name"])

    for row in colonies:
        if row["can_toggle"]:
            kind = "colony_growth_resume" if row["paused"] else "colony_growth_pause"
            _add(seat, kind, row["state_id"], row["name"])

    if bloc["in_bloc"] and bloc["valid"]:
        if bloc["can_leave"]:
            _add(seat, "power_bloc_leave", bloc["name"])
        for member in bloc["members"]:
            _add(seat, "power_bloc_kick", member["tag"], member["id"], member["name"])
        for principle in bloc["principles"]:
            if principle["can_upgrade"]:
                _add(seat, "power_bloc_principle_upgrade", principle["group"],
                     principle["name"])

    seat.status["foreign_controls"] = {
        "draft_treaties": drafts,
        "diplomatic_plays": plays,
        "war_goals": goals,
        "general_diplomatic_actions": actions,
        "growing_colonies": colonies,
        "power_bloc": bloc,
    }


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------

def _colony_toggle(b, tag, y, m, args, resume):
    sid, name = int(args[0]), str(args[1])
    kind = "colony_growth_resume" if resume else "colony_growth_pause"
    before = _read_colonies(b, tag, y, m)
    hit = [row for row in before if row["state_id"] == sid]
    if len(hit) != 1 or hit[0]["name"] != name or not hit[0]["can_toggle"]:
        return _result(kind, False, False, before, before,
                       detail="growing colony changed", state_id=sid)
    row = hit[0]
    desired = not resume
    if row["paused"] == desired:
        return _result(kind, False, False, before, before,
                       detail="colony already in the requested state", state_id=sid)
    gate = local(tag, y, m)
    sguard = _eq_str("State.GetIDString", sid)
    command = "State.TogglePauseColonization"
    wrapper = lambda inner: model("Country.AccessStates", inner)
    guard = and_(sguard, "State.IsBeingColonized",
                 "State.IsColonizationPaused" if resume else "Not(State.IsColonizationPaused)",
                 "IsValid(" + command + ")")
    prefix = "fc_col"
    popup = context(local_country(), model(
        "Country.AccessStates",
        _confirmation_states(prefix, and_(gate, guard), command)
    ))
    called, blocked = _invoke(
        b, tag, y, m, wrapper, guard, command, popup, prefix, delay=1.15)
    after = _read_colonies(b, tag, y, m)
    current = [item for item in after if item["state_id"] == sid]
    verified = called and len(current) == 1 and current[0]["paused"] == desired
    return _result(kind, called, verified, before, after,
                   state_id=sid, blocked=blocked)


def _general_action(b, tag, y, m, args):
    action_type, other, cid, region, title = (
        str(args[0]), str(args[1]), int(args[2]), str(args[3]), str(args[4]))
    row = {"type": action_type, "other": other, "cid": cid, "region": region,
           "display": title, "first_id": local_country() + ".GetIDString", "first_tag": tag,
           "second_id": str(cid), "second_tag": other}
    # Read the exact reconstructed action first so a stale target never opens a
    # confirmation or changes country state.
    expr = _action_expr(tag, row)
    guard = _action_guard(tag, row, expr)
    before = _read_one_action(b, tag, row, y, m)
    if before is None or not before["valid"]:
        return _result("foreign_action", False, False, before, before,
                       detail="diplomatic action unavailable", other=other,
                       action=action_type)
    command = "DiplomaticAction.ExecuteAction"
    prefix = "fc_dga"
    ask_expr = "Or(ShouldAskConfirmation(" + command + "),DiplomaticAction.RequiresConfirmation)"
    called, blocked = _invoke(
        b, tag, y, m, lambda inner: context(expr, inner), guard, command,
        _action_popup(tag, row, prefix, command), prefix,
        ask_expr=ask_expr, delay=1.45,
    )
    after = _read_one_action(b, tag, row, y, m)
    changed = after is None or not after["valid"] or after["active"] != before["active"]
    return _result("foreign_action", called, called and changed, before, after,
                   other=other, action=action_type, blocked=blocked)


def _wargoal_execute(b, tag, y, m, args):
    title, play_fp, fp = str(args[0]), str(args[1]), str(args[2])
    before = _read_wargoals(b, tag, y, m)
    matches = [row for row in before if row["fingerprint"] == fp]
    if len(matches) != 1 or matches[0]["name"] != title or matches[0]["play_fingerprint"] != play_fp:
        return _result("wargoal_primary", False, False, before, before,
                       fingerprint=fp, detail="war goal changed")
    row = matches[0]
    command = "WarGoal.MakeWarGoalPrimaryDemand(GetPlayer.Self)"
    prefix = "fc_wgp"
    plays = _read_plays(b, tag, y, m)
    play = [item for item in plays if item["fingerprint"] == play_fp]
    if len(play) != 1:
        return _result("wargoal_primary", False, False, before, before,
                       fingerprint=fp, detail="diplomatic play changed")
    parent_guard = and_(_play_guard(play[0]), _wargoal_guard(row),
                        "IsValid(" + command + ")")

    def wrap(inner):
        return model(
            PLAYS,
            context("DiplomaticPlay.GetInitiatorSecondaryWarGoals", inner)
            + context("DiplomaticPlay.GetTargetSecondaryWarGoals", inner),
        )

    popup = _wargoal_popup(tag, row, prefix, command)
    called, blocked = _invoke(
        b, tag, y, m, wrap, parent_guard, command, popup, prefix, delay=1.35)
    after = _read_wargoals(b, tag, y, m)
    current = [item for item in after if item["fingerprint"] == fp]
    verified = called and not current
    return _result("wargoal_primary", called, verified, before, after,
                   fingerprint=fp, blocked=blocked)


def _power_bloc_execute(b, tag, y, m, kind, args):
    before = _read_bloc(b, tag, y, m)
    country = local_country()
    if kind == "power_bloc_leave":
        name = str(args[0])
        if not before["in_bloc"] or before["name"] != name:
            return _result(kind, False, False, before, before,
                           detail="power bloc changed")
        command = "Country.LeavePowerBloc"
        guard = and_(country + ".IsInPowerBloc", "IsValid(" + command + ")",
                     _eq_str(country + ".GetPowerBloc.GetNameNoFormatting", name))
        prefix = "fc_bleave"
        popup = context(country, _confirmation_states(prefix, guard, command))
        called, blocked = _invoke(
            b, tag, y, m, lambda inner: inner, guard, command, popup, prefix,
            delay=1.35)
        after = _read_bloc(b, tag, y, m)
        verified = called and not after["in_bloc"]
        return _result(kind, called, verified, before, after, blocked=blocked)

    if kind == "power_bloc_kick":
        member_tag, member_id, member_name = str(args[0]), str(args[1]), str(args[2])
        match = [m for m in before["members"]
                 if m["tag"] == member_tag and m["id"] == member_id and m["name"] == member_name]
        if len(match) != 1:
            return _result(kind, False, False, before, before,
                           detail="power bloc member changed")
        command = "PowerBloc.Kick(Country.Self)"
        guard = and_(
            country + ".GetPowerBloc.IsLeader(" + country + ".Self)",
            _eq_str("Country.GetIDString", member_id),
            _eq_str("Country.GetTagName", member_tag),
            "IsValid(" + command + ")",
        )
        prefix = "fc_bkick"
        wrapper = lambda inner: context(
            country + ".GetPowerBloc", model("PowerBloc.GetMembers", inner))
        popup = context(
            country + ".GetPowerBloc",
            model("PowerBloc.GetMembers",
                  _confirmation_states(prefix, guard, command)),
        )
        called, blocked = _invoke(
            b, tag, y, m, wrapper, guard, command, popup, prefix, delay=1.45)
        after = _read_bloc(b, tag, y, m)
        still = any(m["tag"] == member_tag and m["id"] == member_id
                    for m in after["members"])
        return _result(kind, called, called and not still, before, after,
                       member=member_tag, blocked=blocked)

    group, name = str(args[0]), str(args[1])
    hit = [item for item in before["principles"]
           if item["group"] == group and item["name"] == name
           and item["can_upgrade"]]
    if len(hit) != 1:
        return _result(kind, False, False, before, before,
                       detail="power bloc principle changed")
    command = "PowerBlocPrinciple.UpgradeToNextLevel"
    guard = and_(
        _eq_str("PowerBlocPrinciple.GetGroup.GetTooltipTag", group),
        _eq_str("PowerBlocPrinciple.GetNameNoFormatting", name),
        "IsValid(" + command + ")",
    )
    prefix = "fc_bprinciple"
    wrapper = lambda inner: context(
        country + ".GetPowerBloc", model("PowerBloc.GetPrinciples", inner))
    popup = context(
        country + ".GetPowerBloc",
        model("PowerBloc.GetPrinciples",
              _confirmation_states(prefix, guard, command)),
    )
    called, blocked = _invoke(
        b, tag, y, m, wrapper, guard, command, popup, prefix, delay=1.45)
    after = _read_bloc(b, tag, y, m)
    current = [item for item in after["principles"] if item["group"] == group]
    if not called or not current:
        verified = False
    elif not current[0]["can_upgrade"] or current[0]["name"] != name:
        verified = True
    else:
        verified = None
    return _result(kind, called, verified, before, after,
                   principle=name, blocked=blocked)


def _executors():
    return {
        "treaty_accept": lambda b, tag, y, m, a: _treaty_reply(b, tag, y, m, a, True),
        "treaty_decline": lambda b, tag, y, m, a: _treaty_reply(b, tag, y, m, a, False),
        "treaty_send": lambda b, tag, y, m, a: _send_treaty(b, tag, y, m, a),
        "play_support_initiator": lambda b, tag, y, m, a: _play_command(
            b, tag, y, m, a, "play_support_initiator", "SupportInitiator",
            lambda r: r["support_i_valid"] and r["support_i_can"]),
        "play_support_target": lambda b, tag, y, m, a: _play_command(
            b, tag, y, m, a, "play_support_target", "SupportTarget",
            lambda r: r["support_t_valid"] and r["support_t_can"]),
        "play_declare_neutral": lambda b, tag, y, m, a: _play_command(
            b, tag, y, m, a, "play_declare_neutral", "DeclareNeutrality",
            lambda r: r["neutral_valid"] and r["neutral_can"]),
        "play_yield": lambda b, tag, y, m, a: _play_command(
            b, tag, y, m, a, "play_yield", "Yield",
            lambda r: r["yield_valid"] and r["yield_can"]),
        "wargoal_primary": _wargoal_execute,
        "foreign_action": _general_action,
        "colony_growth_pause": lambda b, tag, y, m, a: _colony_toggle(
            b, tag, y, m, a, False),
        "colony_growth_resume": lambda b, tag, y, m, a: _colony_toggle(
            b, tag, y, m, a, True),
        "power_bloc_leave": lambda b, tag, y, m, a: _power_bloc_execute(
            b, tag, y, m, "power_bloc_leave", a),
        "power_bloc_kick": lambda b, tag, y, m, a: _power_bloc_execute(
            b, tag, y, m, "power_bloc_kick", a),
        "power_bloc_principle_upgrade": lambda b, tag, y, m, a: _power_bloc_execute(
            b, tag, y, m, "power_bloc_principle_upgrade", a),
    }


def execute(b, tag, date, action):
    y, m = map(int, date.split(".")[:2])
    executor = _executors().get(action.kind)
    if executor is None:
        raise ValueError("unknown foreign control " + action.kind)
    return executor(b, tag, y, m, action.args)


def group(action):
    kind, args = action.kind, action.args
    if kind in ("treaty_accept", "treaty_decline"):
        return ("treaty", args[1])
    if kind == "treaty_send":
        return ("treaty_send", args[0])
    if kind.startswith("play_"):
        return ("diplomatic_play_stance", args[3])
    if kind == "wargoal_primary":
        return ("war_goal_primary", args[1])
    if kind == "foreign_action":
        return ("dip", args[1])
    if kind in ("colony_growth_pause", "colony_growth_resume"):
        return ("colony_sid", int(args[0]))
    if kind == "power_bloc_leave":
        return ("power_bloc_leave",)
    if kind == "power_bloc_kick":
        return ("power_bloc_kick", args[1])
    if kind == "power_bloc_principle_upgrade":
        return ("power_bloc_principle", args[0])
    return None
