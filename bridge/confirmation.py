"""Paused, local confirmation previews. The engine exposes no command ID on a window."""
from __future__ import annotations

import re

from . import campaign, config
from .actions import eq, local
from .engine import actor, and_, atom, context, emit, model, stamp, state
from .journal_desk import BUTTON, INSTANCE, KEY, MANUAL, _ID, _KEY, literal

PANEL = "popups.gui"
DEFAULT = re.compile(r'default_confirmation_window\s*=\s*\{\s*name\s*=\s*"confirmation_window"')
FIELDS = {"description": "GetDesc", "required": "HasRequiredCheckbox",
          "checked": "IsRequiredCheckboxChecked", "checkbox_text": "GetRequiredCheckboxText",
          "can_confirm": "CanConfirm"}
FLAGS = {"required", "checked", "can_confirm"}


def _emit(prefix, field, expr):
    return emit(prefix + field + "|", f"Concatenate({expr},'__AS_END__')")


def _panel(ticket, prefix, guard, custom, *, bind=None, extra=""):
    source = (config.GAME / "gui" / PANEL).read_text("utf-8-sig")
    ordinary = list(DEFAULT.finditer(source))
    if len(ordinary) != 1 or any("ConfirmationWindow." + key not in source for key in FIELDS.values()):
        raise ValueError("原版确认窗模板不匹配")
    calls = []
    for field, suffix in FIELDS.items():
        value = "ConfirmationWindow." + suffix
        if field in FLAGS:
            value = f"Select_CString({value},'1','0')"
        calls.append(_emit(prefix, field, value))
    if bind is not None:
        desc_key, marker_key = bind
        calls.extend([
            "GetVariableSystem.Set(" + atom(desc_key) + ",ConfirmationWindow.GetDesc)",
            "GetVariableSystem.Set(" + atom(marker_key) + ",'armed')",
        ])
    probe = state("read_" + ticket, guard, calls, .18) + extra
    if custom:
        # Only our own command can request this name. Keep all vanilla callbacks intact.
        source += '\ndefault_confirmation_window = {\n name = "' + ticket + '"\n' + probe + '}\n'
    else:
        pos = ordinary[0].end()
        source = source[:pos] + probe + source[pos:]
    return {PANEL: source}


def _journal(tag, journal, instance, index, name, guard, prefix, ticket=None):
    if (not isinstance(journal, str) or not _KEY.fullmatch(journal)
            or not isinstance(instance, str) or not _ID.fullmatch(instance)
            or type(index) is not int or index < 0):
        raise ValueError("日志条目、实例号或按钮下标有误")
    match = and_(guard, MANUAL, eq(KEY, journal), eq(INSTANCE, instance),
                 f"EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,'(int32){index}')",
                 f"EqualTo_string(ScriptedButton.GetName,{literal(name)})",
                 "ScriptedButton.IsPossible", "Not(ScriptedButton.IsOnCooldown)",
                 f"IsValid({BUTTON})", f"ShouldAskConfirmation({BUTTON})")
    calls = [_emit(prefix, "command", f"GetConfirmationDesc({BUTTON})")]
    if ticket:
        calls.append(f"PopupManager.AskConfirmationCustom({BUTTON},{atom(ticket)})")
    button = state("inspect_command", match, calls, .10)
    return context(actor(tag), model("Country.AccessActiveJournalEntries",
                                    model("JournalEntry.GetScriptedButtons", button)))


def _read(rows, prefix, fields, *, duplicate_fields=()):
    values = {}
    expected = set(fields)
    repeatable = set(duplicate_fields)
    for row in rows:
        if not row.startswith(prefix):
            raise ValueError("确认窗票号或席位不符")
        key, _, value = row[len(prefix):].partition("|")
        if key not in expected:
            raise ValueError("确认窗或原命令不唯一")
        if key in FLAGS:
            if value not in ("0", "1"):
                raise ValueError("确认状态不明")
            value = value == "1"
        if key in values:
            if key not in repeatable or values[key] != value:
                raise ValueError("确认窗或原命令不唯一")
            continue
        values[key] = value
    # The checkbox text scope is empty when the native window has no required
    # checkbox, so its log row is absent.  The text is mandatory only when the
    # game says the checkbox is required.
    if (expected - values.keys() == {"checkbox_text"}
            and "required" in values and not values["required"]):
        values["checkbox_text"] = ""
    if values.keys() != expected or not values.get("description", "ok").strip():
        raise ValueError("未读到唯一完整的确认窗或原命令")
    if values.get("required") and not values["checkbox_text"].strip():
        raise ValueError("缺少必勾承诺文本")
    return values


def preview(bridge, tag, *, journal=None, instance=None, index=None, name=None):
    """Observe the ordinary window, or request one custom preview of a local journal button."""
    target = (journal, instance, index, name)
    custom = any(v is not None for v in target)
    if custom and any(v is None for v in target):
        raise ValueError("日志预演需要条目、实例号、按钮下标和名称")
    turn = campaign.baseline()
    live = campaign.live_today(bridge, turn, tag)
    y, m = campaign.ym(turn.date)
    guard = and_(local(tag, y, m), eq("GetPlayer.GetIDString", live["player"]),
                 eq("GetPlayer.GetTagName", tag), eq("TimeKeeper.GetCurrentDate.GetString", live["day"]))
    ticket = "astra_confirm_" + stamp()
    prefix = tag + "|desk_help|" + ticket + "|"
    panels = _panel(ticket, prefix, guard, custom)
    result = {"seat": tag, "country_id": int(live["player"]), "date": live["date"],
              "ticket": ticket, "template": ticket if custom else "confirmation_window",
              "command_bound": False}
    if not custom:
        rows = bridge.run("", guard, .95, panels=panels)
        result.update(_read(rows, prefix, FIELDS.keys(), duplicate_fields=FIELDS))
        return result

    inspect = _journal(tag, *target, guard, prefix)
    before = _read(bridge.run(inspect, guard), prefix, {"command"})["command"]
    if not before.strip():
        raise ValueError("原命令确认说明为空")
    ask = _journal(tag, *target, guard, prefix, ticket)
    rows = bridge.run(ask, guard, 1.15, panels=panels)
    window = _read(rows, prefix, {*FIELDS, "command"}, duplicate_fields=FIELDS)
    after = _read(bridge.run(inspect, guard), prefix, {"command"})["command"]
    if not before == window.pop("command") == window["description"] == after:
        raise ValueError("原命令或确认说明变化，请保持暂停并检查窗口")
    result["journal"] = dict(key=journal, instance=instance, index=index, name=name)
    result.update(window)
    return result
