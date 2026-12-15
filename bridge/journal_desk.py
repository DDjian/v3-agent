"""Player-visible journal controls and decisions for a single paused local seat."""
from collections import defaultdict
import re

from .engine import and_, atom, model

KEY = "JournalEntry.GetType.GetKey"
INSTANCE = "JournalEntry.GetIDString"
INDEX = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
BUTTON = "ScriptedButton.ExecuteEffect"
DECISION = "Decision.TakeDecision(Country.Self)"
CUSTOM = "JournalEntry.HasCustomWidget('custom_widget_container_buttons')"
# The parent model is the local player's AccessActiveJournalEntries. Shared entries
# can have no country of their own, so GetCountry.IsLocalPlayer would drop them.
STANDARD = and_("JournalEntry.IsActive", "Not(" + CUSTOM + ")")
VISIBLE = and_(STANDARD, "ScriptedButton.IsVisible")
MANUAL = and_(VISIBLE, "Not(ScriptedButton.IsAutocomplete)")
# GUI string literals only. No quotes, whitespace escapes, brackets, pipes or substitutions.
_LABEL = re.compile(r"[A-Za-z0-9_. ·’‑、\u3400-\u9fff，。！？：；—…“”‘《》〈〉「」『』（）【】,!?\-]{1,96}")
_KEY = re.compile(r"[a-zA-Z_][a-zA-Z_0-9]{0,79}")
_ID = re.compile(r"[0-9]{1,12}")


def literal(name):
    if not isinstance(name, str) or not _LABEL.fullmatch(name) or name != name.strip():
        raise ValueError("Unsupported journal or decision label")
    return "'" + name + "'"


def ready(command):
    return and_("IsValid(" + command + ")", "Not(ShouldAskConfirmation(" + command + "))")


def ok_buttons():
    return and_(MANUAL, "ScriptedButton.IsPossible", "Not(ScriptedButton.IsOnCooldown)", ready(BUTTON))


def match_control(kind, args):
    """Use a fresh catalog's internal identity, never an index or a title alone."""
    if kind == "journal":
        key, name, instance, index = args
        if not _KEY.fullmatch(key) or not _ID.fullmatch(instance):
            raise ValueError("Missing journal identity, rescan")
        guard = and_(ok_buttons(), f"EqualTo_string({KEY},{atom(key)})",
                     f"EqualTo_string({INSTANCE},{atom(instance)})")
        field = "ScriptedButton.GetName"
    elif kind == "decision":
        name, index = args
        guard, field = ready(DECISION), "Decision.GetName"
    else:
        raise ValueError("unsupported control")
    if type(index) is not int or not 0 <= index < 1024:
        raise ValueError("Invalid control index")
    return and_(guard, f"EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,'(int32){index}')",
                f"EqualTo_string({field},{literal(name)})")


def desk_rows(record):
    """Every value is terminated separately. Losing a tooltip cannot create a valid action."""
    def row(field, *values, guard="IsInGame"):
        parts = ["'" + field + "|'"]
        for value in values:
            parts.extend((value, "'|'"))
        parts[-1] = "'__AS_END__'"
        return record("desk_help", f"Concatenate{len(parts)}(" + ",".join(parts) + ")", guard)

    entry = row("entry", KEY, INSTANCE, "JournalEntry.GetName")
    entry += row("goal", KEY, "JournalEntry.GetGoalDesc", guard="JournalEntry.HasGoal")
    entry += row("status", KEY, "JournalEntry.GetStatusDesc")
    entry += row("progress", KEY, "JournalEntry.GetProgressDesc", guard="JournalEntry.HasProgressBar")
    entry += row("days", KEY, "ToString_int32(JournalEntry.GetTimeoutDaysLeft)", guard="JournalEntry.CanTimeOut")
    entry += row("custom", KEY, "'yes'", guard=CUSTOM)

    def button(field, value="ScriptedButton.GetName", guard=MANUAL):
        return row("btn_" + field, KEY, INDEX, value, guard=guard)

    controls = button("name")
    controls += button("ready", guard=ok_buttons())
    controls += button("ask", guard=and_(MANUAL, "ShouldAskConfirmation(" + BUTTON + ")"))
    controls += button("reason", "GetDesc(" + BUTTON + ")", and_(MANUAL, "Not(IsValid(" + BUTTON + "))"))
    controls += button("description", "ScriptedButton.GetShortDesc")
    controls += button("effects", "ScriptedButton.GetEffectDesc")
    # Preserve a fractional cost instead of rounding it down to zero.
    controls += button("cost_milli", "ToString_int32(FixedPointToInt(Multiply_CFixedPoint(ScriptedButton.GetCost,'(CFixedPoint)1000')))")
    controls += button("cooldown", "ScriptedButton.GetCooldownDuration", and_(MANUAL, "ScriptedButton.HasCooldown"))
    controls += button("remaining", "ScriptedButton.GetCooldownRemaining", and_(MANUAL, "ScriptedButton.IsOnCooldown"))
    entry += model("JournalEntry.GetScriptedButtons", controls)

    def decision(field, value="Decision.GetName", guard="IsInGame"):
        return row("dec_" + field, INDEX, value, guard=guard)

    decisions = decision("name") + decision("ready", guard=ready(DECISION))
    decisions += decision("ask", guard="ShouldAskConfirmation(" + DECISION + ")")
    decisions += decision("description", "Decision.GetDesc")
    decisions += decision("effects", "Decision.GetEffects(Country.Self)", "IsValid(" + DECISION + ")")
    decisions += decision("reason", "GetDesc(" + DECISION + ")", "Not(IsValid(" + DECISION + "))")
    return model("Country.AccessActiveJournalEntries", entry) + model("Country.GetDecisions", decisions)


def plain(value, limit=200):
    """Strip native tooltip references and debug fragments without dropping the visible words."""
    value = re.sub(r"\x15indent_newline:\d+ ?", " ", value)
    value = value.replace("\x15R X\x15!", "✗ ").replace("\x15G *\x15!", "✓")
    value = value.replace("\x16money!", "£").replace("\x16warning!", "⚠ ")
    value = re.sub(r"\x16[^!\s\x15\x16]{1,100}!(?:\s*)", "", value)
    value = re.sub(r"\x15(?:!|[^\s\x15\x16]+ ?)", "", value)
    value = re.sub(r"\(BUG:[^)]*(?:\)|$)", "", value)
    value = re.sub(r"[\x00-\x1f\x7f]+", " ", value)
    value = " ".join(value.split())
    return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"


def _one(values):
    return values[0] if len(values) == 1 else ""


def _controls(rows, parent=None):
    """Return a label-keyed report and unambiguous private dispatch arguments."""
    report, allowed = {}, []
    by_name = defaultdict(list)
    for pos, fields in rows.items():
        for raw in fields["name"]:
            by_name[plain(raw, 100) or "未识别名称"].append((pos, raw, fields))
    for name, matches in sorted(by_name.items()):
        info = report[name] = {"available": False}
        if len(matches) != 1:
            info["reason"] = "名称重复，无法唯一定位"
            continue
        pos, raw, fields = matches[0]
        if len(fields["name"]) == 1 and re.fullmatch(r"0|[1-9]\d{0,3}", pos) and int(pos) < 1024:
            info["index"] = int(pos)
        for field, limit in (("description", 160), ("effects", 320), ("cooldown", 64), ("remaining", 64)):
            value = plain(_one(fields[field]), limit)
            if value and value != name:
                info[field] = value
        cost = _one(fields["cost_milli"])
        if re.fullmatch(r"-?\d{1,10}", cost):
            info["cost"] = int(cost) / 1000
        if len(fields["name"]) != 1 or not re.fullmatch(r"0|[1-9]\d{0,3}", pos) or int(pos) >= 1024:
            reason = "位置冲突或越界"
        elif fields["ask"]:
            reason = "需要手动确认"
        elif fields["remaining"]:
            reason = "冷却中"
        elif fields["reason"] or fields["ready"] != [raw]:
            reason = plain(_one(fields["reason"]), 260) or "不满足条件或未确认可直接执行"
        elif raw != name or not _LABEL.fullmatch(raw):
            reason = "名称含未支持的格式或符号，无法安全定位"
        else:
            info["available"] = True
            allowed.append((name, int(pos)) if parent is None else (parent[0], name, parent[1], int(pos)))
            continue
        info["reason"] = reason
    return report, allowed


def read_desk(status, lines):
    """Decode already seat-checked rows. Absence of a positive ready row always means no order."""
    entries = defaultdict(lambda: defaultdict(list))
    buttons = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    decisions = defaultdict(lambda: defaultdict(list))
    for line in lines:
        field, _, body = line.partition("|")
        key, sep, value = body.partition("|")
        if not sep:
            continue
        if field.startswith("dec_"):
            decisions[key][field[4:]].append(value)
        elif _KEY.fullmatch(key):
            if field.startswith("btn_"):
                index, sep, text = value.partition("|")
                if sep:
                    buttons[key][index][field[4:]].append(text)
            else:
                entries[key][field].append(value)
    details, journal = {}, []
    for key, fields in sorted(entries.items()):
        if not fields["entry"]:
            continue
        instance, sep, title = _one(fields["entry"]).partition("|")
        if not sep or not _ID.fullmatch(instance):
            details[key] = {"status": "同类型日志重复或缺少实例标识，未开放操作"}
            continue
        entry = details[key] = {"title": plain(title, 100) or key, "instance": instance}
        for field in ("goal", "status", "progress"):
            text = plain(_one(fields[field]))
            if text and text != entry["title"]:
                entry[field] = text
        days = _one(fields["days"])
        if re.fullmatch(r"-?\d{1,8}", days):
            entry["days"] = int(days)
        if fields["custom"]:
            entry["restriction"] = "使用专用界面"
        elif buttons[key]:
            entry["buttons"], offers = _controls(buttons[key], (key, instance))
            journal.extend(offers)
    status["journals"] = list(details)
    status["journal_details"] = details
    status["decisions"], decision = _controls(decisions)
    return decision, journal
