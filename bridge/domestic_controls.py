"""Domestic group controls: construction queue, buildings, taxes, research and law.

Every choice is built from a live scan of the current seat; nothing is keyed to a
particular country or a particular test scenario. `execute` repeats the target
identity in its guard and reports a read-back before/after pair.
"""
from __future__ import annotations

from .actions import Action, local
from .engine import actor, and_, atom, context, emit, model, state

TECH = ("Production", "Society", "Military")
QUEUE = "ConstructionQueueElement"
QUEUE_SRC = "Country.AccessGovernmentConstructionQueue"

KINDS = frozenset({
    "queue_move", "queue_index", "queue_cancel",
    "construction_pause", "construction_resume",
    "construction_output_pause", "construction_output_resume",
    "auto_expand_on", "auto_expand_off",
    "downsize", "pm_reset",
    "subsidy_on", "subsidy_off",
    "consumption_tax",
    "research_unlock", "research_enqueue", "research_remove",
    "institution_stop", "law_stop", "incorporate_state",
})


def _concat(parts):
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return "Concatenate(" + parts[0] + "," + parts[1] + ")"
    mid = len(parts) // 2
    return "Concatenate(" + _concat(parts[:mid]) + "," + _concat(parts[mid:]) + ")"


def cat(*fields):
    parts = []
    for i, field in enumerate(fields):
        if i:
            parts.append("'|'")
        parts.append(field)
    return _concat(parts)


def bit(expr):
    return "Select_CString(" + expr + ",'1','0')"


def _eq_str(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def _eq_int(expr, value):
    return f"EqualTo_int32({expr},'(int32){int(value)}')"


def _rows(rows, prefix):
    out = []
    for row in rows:
        if row.startswith(prefix):
            out.append(row[len(prefix):])
    return out


# ----------------------------------------------------------------------------
# scanning
# ----------------------------------------------------------------------------

_QUEUE_SCAN = cat(
    f"ToString_int32({QUEUE}.GetQueueNumber)",
    f"ToString_int32({QUEUE}.GetIndex)",
    f"{QUEUE}.GetBuilding.GetBuildingType.GetKey",
    "State.GetIDString",
    f"{QUEUE}.GetBuilding.GetIDString",
    f"ToString_int32({QUEUE}.GetWeeksLeft)",
    f"ToString_int32(FixedPointToInt(Multiply_CFixedPoint({QUEUE}.CalcPercentComplete,'(CFixedPoint)1000')))",
    bit(f"{QUEUE}.IsCurrentlyUnderConstruction"),
    bit(f"{QUEUE}.IsPrivatelyFundedConstruction"),
    bit(f"IsValid({QUEUE}.MoveUp)"),
    bit(f"IsValid({QUEUE}.MoveDown)"),
    bit(f"IsValid({QUEUE}.MoveToTop)"),
    bit(f"IsValid({QUEUE}.MoveToBottom)"),
    bit(f"IsValid({QUEUE}.CancelConstruction)"),
)

_BUILDING_SCAN = cat(
    "Building.GetIDString",
    "Building.GetBuildingType.GetKey",
    "ToString_int32(Building.GetExpansionLevel)",
    bit("Building.IsAutoExpanding"),
    bit("IsValid(Building.ToggleAutoExpandOn)"),
    bit("IsValid(Building.ToggleAutoExpandOff)"),
    bit("Building.IsConstructionOutputPaused"),
    bit("IsValid(Building.PauseConstructionOutput)"),
    bit("IsValid(Building.ResumeConstructionOutput)"),
    bit("Building.IsDownsizeable"),
    bit("IsValid(Building.Downsize)"),
    bit("ShouldAskConfirmation(Building.Downsize)"),
    bit("Building.GeneratesCombatUnits"),
    bit("Building.IsSubsidized"),
    bit("IsValid(Building.ToggleSubsidiesOn)"),
    bit("IsValid(Building.ToggleSubsidiesOff)"),
    bit("IsValid(Building.ResetProductionMethodsToStandard)"),
)

_GOODS_SCAN = cat("Goods.GetKey", bit("Goods.IsTaxed(Country.Self)"),
                  bit("IsValid(Goods.ToggleTaxation(Country.Self))"))

_RESEARCH_SCAN = cat(
    "Technology.GetNameNoFormatting",
    bit("Technology.HasResearchedTech(Country.Self)"),
    bit("IsValid(Technology.ResearchWithUnlocks(Country.Self))"),
    bit("IsValid(Technology.AddToQueueWithUnlocks(Country.Self))"),
    bit("IsValid(Technology.RemoveFromQueue(Country.Self))"),
    "ToString_int32(Technology.GetResearchQueuePosition(Country.Self))",
)

_INSTITUTION_SCAN = cat(
    "Institution.GetNameNoFormatting",
    "ToString_int32(Institution.GetInvestmentLevel)",
    "ToString_int32(Institution.GetTargetInvestmentLevel)",
    bit("Institution.IsChangingLevel"),
    bit("IsValid(Institution.StopSizeChange)"),
)

_STATE_SCAN = cat(
    "State.GetIDString",
    "State.GetNameNoFormatting",
    bit("State.IsIncorporated"),
    bit("State.IsIncorporating"),
    bit("IsValid(State.IncorporateState)"),
)


def scan(b, turn, seat):
    tag = seat.tag
    y, m = map(int, turn.date.split(".")[:2])
    gate = local(tag, y, m)

    body = state("dc_flags", gate, [emit("dc_flags|", cat(
        bit("Country.IsConstructionPaused"), bit("Country.HasConstructionQueued"),
        bit("IsValid(Country.PauseConstruction)"), bit("IsValid(Country.ResumeConstruction)")))], .08)
    body += state("dc_qcount", gate, [
        emit("dc_qcount|", f"ToString_int32(GetDataModelSize({QUEUE_SRC}))")], .08)
    body += model(QUEUE_SRC, context(QUEUE + ".GetState",
        state("dc_qitem", gate, [emit("dc_qitem|", _QUEUE_SCAN)], .10)))
    body += model("Country.AccessStates", model("State.AccessBuildings",
        state("dc_bld", and_(gate, "Building.IsActive", "Building.GetOwner.IsLocalPlayer"),
              [emit("dc_bld|", _BUILDING_SCAN)], .10)))
    body += context(actor(tag), context("Country.GetCapital.GetMarket",
        model("Market.GetGoodsSortedByBalance",
              state("dc_goods", gate, [emit("dc_goods|", _GOODS_SCAN)], .10))))
    for typ in TECH:
        body += model("Country.AccessResearchableTechnologies" + typ,
                      state("dc_res" + typ, gate, [emit("dc_res|" + typ + "|", _RESEARCH_SCAN)], .10))
    body += model("Country.AccessInstitutions",
                  state("dc_inst", gate, [emit("dc_inst|", _INSTITUTION_SCAN)], .10))
    body += context("Country.GetLawBeingEnacted", state("dc_law", and_(gate, "Law.IsBeingEnacted"),
        [emit("dc_law|", cat("Law.GetNameNoFormatting",
                             bit("IsValid(Law.StopEnacting)"),
                             bit("ShouldAskConfirmation(Law.StopEnacting)")))], .10))
    body += model("Country.AccessStates",
                  state("dc_state", gate, [emit("dc_state|", _STATE_SCAN)], .10))

    rows = b.run(context(actor(tag), body), gate, delay=1.2, timeout=30)
    data = {}
    for row in rows:
        key, _, value = row.partition("|")
        data.setdefault(key, []).append(value)

    def add(kind, *args):
        seat.choices.append(Action(kind, tuple(args)))

    flags = data.get("dc_flags", [])
    paused = has_queue = can_pause = can_resume = False
    if len(flags) == 1:
        parts = flags[0].split("|")
        if len(parts) == 4:
            paused, has_queue, can_pause, can_resume = (p == "1" for p in parts)
    if has_queue and not paused and can_pause:
        add("construction_pause")
    if paused and can_resume:
        add("construction_resume")

    queue = []
    for value in data.get("dc_qitem", []):
        q = value.split("|")
        if len(q) != 14:
            raise ValueError("bad construction queue row")
        queue.append(dict(position=int(q[0]), index=int(q[1]), project=q[2].removeprefix("building_"),
                          state_id=int(q[3]), building_id=int(q[4]), weeks=int(q[5]),
                          progress_raw=int(q[6]), active=q[7] == "1", private=q[8] == "1",
                          can_up=q[9] == "1", can_down=q[10] == "1", can_top=q[11] == "1",
                          can_bottom=q[12] == "1", can_cancel=q[13] == "1"))
    count_raw = data.get("dc_qcount", [])
    if len(count_raw) != 1 or int(count_raw[0]) != len(queue):
        raise ValueError("incomplete construction queue scan")
    queue.sort(key=lambda row: row["position"])
    for i, item in enumerate(queue):
        if item["private"]:
            continue
        if item["can_up"]:
            add("queue_move", item["position"], item["building_id"], "up")
        if item["can_down"]:
            add("queue_move", item["position"], item["building_id"], "down")
        if item["can_top"]:
            add("queue_move", item["position"], item["building_id"], "top")
        if item["can_bottom"]:
            add("queue_move", item["position"], item["building_id"], "bottom")
        if item["can_cancel"]:
            add("queue_cancel", item["position"], item["building_id"])
        if len(queue) > 1:
            for j, other in enumerate(queue):
                if j == i or other["index"] == item["index"]:
                    continue
                if (j < i and item["can_up"]) or (j > i and item["can_down"]):
                    add("queue_index", item["position"], item["building_id"], other["index"])

    buildings = []
    for value in data.get("dc_bld", []):
        p = value.split("|")
        if len(p) != 17:
            raise ValueError("bad building control row")
        row = dict(building_id=int(p[0]), project=p[1].removeprefix("building_"), level=int(p[2]),
                   auto=p[3] == "1", can_auto_on=p[4] == "1", can_auto_off=p[5] == "1",
                   output_paused=p[6] == "1", can_output_pause=p[7] == "1",
                   can_output_resume=p[8] == "1", downsizeable=p[9] == "1",
                   can_downsize=p[10] == "1", downsize_ask=p[11] == "1", combat=p[12] == "1",
                   subsidized=p[13] == "1", can_sub_on=p[14] == "1", can_sub_off=p[15] == "1",
                   can_pm_reset=p[16] == "1")
        buildings.append(row)
        bid = row["building_id"]
        if not row["auto"] and row["can_auto_on"]:
            add("auto_expand_on", bid)
        if row["auto"] and row["can_auto_off"]:
            add("auto_expand_off", bid)
        if row["project"] == "construction_sector":
            if not row["output_paused"] and row["can_output_pause"]:
                add("construction_output_pause", bid)
            if row["output_paused"] and row["can_output_resume"]:
                add("construction_output_resume", bid)
        if row["downsizeable"] and row["can_downsize"] and not row["downsize_ask"] and not row["combat"]:
            add("downsize", bid)
        if not row["subsidized"] and row["can_sub_on"]:
            add("subsidy_on", bid)
        if row["subsidized"] and row["can_sub_off"]:
            add("subsidy_off", bid)
        if row["can_pm_reset"]:
            add("pm_reset", bid)

    for value in data.get("dc_goods", []):
        p = value.split("|")
        if len(p) == 3 and p[2] == "1":
            add("consumption_tax", p[0])

    research = []
    for value in data.get("dc_res", []):
        p = value.split("|")
        if len(p) != 7:
            raise ValueError("bad research row")
        typ, name, done, unlock, queue_add, remove, pos = p
        pos = int(pos)
        research.append(dict(name=name, category=typ, researched=done == "1", position=pos))
        if done == "0" and unlock == "1":
            add("research_unlock", typ, name)
        if queue_add == "1":
            add("research_enqueue", typ, name)
        if remove == "1":
            add("research_remove", typ, name)

    for value in data.get("dc_inst", []):
        p = value.split("|")
        if len(p) == 5 and p[3] == "1" and p[4] == "1":
            add("institution_stop", p[0])

    for value in data.get("dc_law", []):
        p = value.split("|")
        if len(p) == 3 and p[1] == "1" and p[2] != "1":
            add("law_stop", p[0])

    for value in data.get("dc_state", []):
        p = value.split("|")
        if len(p) == 5 and p[2] == "0" and p[3] == "0" and p[4] == "1":
            add("incorporate_state", int(p[0]), p[1])

    seat.status["construction_paused"] = paused
    seat.status["construction_queue"] = [
        {k: v for k, v in row.items() if k not in ("can_up", "can_down", "can_top", "can_bottom", "can_cancel")}
        for row in queue]
    seat.status["research_queue"] = [r for r in research if r["position"] > 0]
    seat.status["institution_changes"] = [
        p[0] for value in data.get("dc_inst", []) for p in [value.split("|")]
        if len(p) == 5 and p[3] == "1"]
    seat.status["enacting_law"] = (data.get("dc_law", [None])[0].split("|")[0]
                                   if data.get("dc_law") else None)
    seat.status["incorporate_candidates"] = [
        p[1] for value in data.get("dc_state", []) for p in [value.split("|")]
        if len(p) == 5 and p[2] == "0" and p[3] == "0" and p[4] == "1"]


# ----------------------------------------------------------------------------
# execution helpers
# ----------------------------------------------------------------------------

def _result(kind, called, verified, before=None, after=None, **extra):
    out = {"kind": kind, "called": bool(called),
           "verified": None if verified is None else bool(verified),
           "before": before, "after": after}
    out.update(extra)
    return out


def _parse_queue(rows, prefix):
    count = [r.split("|", 1)[1] for r in rows if r.startswith(prefix + "_count|")]
    items = [r.split("|", 1)[1] for r in rows if r.startswith(prefix + "_item|")]
    out = []
    for value in items:
        p = value.split("|")
        out.append({"position": int(p[0]), "index": int(p[1]), "project": p[2].removeprefix("building_"),
                    "state_id": int(p[3]), "building_id": int(p[4]), "weeks": int(p[5]),
                    "progress_raw": int(p[6]), "active": p[7] == "1", "private": p[8] == "1"})
    return out


def _queue_read(b, tag, y, m):
    gate = local(tag, y, m)
    text = cat(f"ToString_int32({QUEUE}.GetQueueNumber)", f"ToString_int32({QUEUE}.GetIndex)",
               f"{QUEUE}.GetBuilding.GetBuildingType.GetKey", "State.GetIDString",
               f"{QUEUE}.GetBuilding.GetIDString", f"ToString_int32({QUEUE}.GetWeeksLeft)",
               f"ToString_int32(FixedPointToInt(Multiply_CFixedPoint({QUEUE}.CalcPercentComplete,'(CFixedPoint)1000')))",
               bit(f"{QUEUE}.IsCurrentlyUnderConstruction"),
               bit(f"{QUEUE}.IsPrivatelyFundedConstruction"))
    body = state("cq_count", gate, [emit("cq_count|", f"ToString_int32(GetDataModelSize({QUEUE_SRC}))")], .05)
    body += model(QUEUE_SRC, context(QUEUE + ".GetState",
                   state("cq_item", gate, [emit("cq_item|", text)], .08)))
    rows = b.run(context(actor(tag), body), gate, delay=.70, timeout=14)
    return sorted(_parse_queue(rows, "cq"), key=lambda x: x["position"])


def _queue_key(items):
    return [(x["project"], x["state_id"], x["building_id"], x["progress_raw"]) for x in items]


def _queue_position(items, qnum, bid):
    hits = [i for i, x in enumerate(items) if x["position"] == qnum and x["building_id"] == bid]
    return hits[0] if len(hits) == 1 else None


def _marker(rows, name):
    return sum(1 for r in rows if r == name + "|1") == 1


_executors = {}


def _register(*kinds):
    def deco(fn):
        for kind in kinds:
            _executors[kind] = fn
        return fn
    return deco


# ---------------------------------------------------------------- queue ops
@_register("queue_move")
def _queue_move(b, tag, y, m, args):
    qnum, bid, move = int(args[0]), int(args[1]), str(args[2])
    methods = {"up": "MoveUp", "down": "MoveDown", "top": "MoveToTop", "bottom": "MoveToBottom"}
    if move not in methods:
        raise ValueError("unknown queue move")
    before = _queue_read(b, tag, y, m)
    hit = _queue_position(before, qnum, bid)
    if hit is None:
        return _result("queue_move", False, False, before, before, detail="queue target changed")
    cmd = QUEUE + "." + methods[move]
    guard = and_(local(tag, y, m), f"Not({QUEUE}.IsPrivatelyFundedConstruction)",
                 _eq_int(QUEUE + ".GetQueueNumber", qnum),
                 _eq_str(QUEUE + ".GetBuilding.GetIDString", bid), f"IsValid({cmd})")
    body = model(QUEUE_SRC, context(QUEUE + ".GetState",
                 state("qm_act", guard, [emit("qm_act|", atom("1")), f"Execute({cmd})"], .10)))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.70, timeout=14)
    called = _marker(rows, "qm_act")
    after = _queue_read(b, tag, y, m)
    expected = _queue_key(before)
    item = expected.pop(hit)
    targets = {"up": hit - 1, "down": hit + 1, "top": 0, "bottom": len(expected)}[move]
    expected.insert(targets, item)
    verified = called and _queue_key(after) == expected
    return _result("queue_move", called, verified, before, after, move=move, position=qnum, building_id=bid)


@_register("queue_index")
def _queue_index(b, tag, y, m, args):
    qnum, bid, target = int(args[0]), int(args[1]), int(args[2])
    before = _queue_read(b, tag, y, m)
    hit = _queue_position(before, qnum, bid)
    if hit is None:
        return _result("queue_index", False, False, before, before, detail="queue target changed")
    cmd = f"{QUEUE}.MoveToIndex('(int32){target}')"
    guard = and_(local(tag, y, m), f"Not({QUEUE}.IsPrivatelyFundedConstruction)",
                 _eq_int(QUEUE + ".GetQueueNumber", qnum),
                 _eq_str(QUEUE + ".GetBuilding.GetIDString", bid), f"IsValid({cmd})")
    body = model(QUEUE_SRC, context(QUEUE + ".GetState",
                 state("qi_act", guard, [emit("qi_act|", atom("1")), f"Execute({cmd})"], .10)))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.70, timeout=14)
    called = _marker(rows, "qi_act")
    after = _queue_read(b, tag, y, m)
    order = _queue_key(before)
    item = order.pop(hit)
    order.insert(target, item)
    verified = called and _queue_key(after) == order
    return _result("queue_index", called, verified, before, after, target=target)


@_register("queue_cancel")
def _queue_cancel(b, tag, y, m, args):
    qnum, bid = int(args[0]), int(args[1])
    before = _queue_read(b, tag, y, m)
    hit = _queue_position(before, qnum, bid)
    if hit is None:
        return _result("queue_cancel", False, False, before, before, detail="queue target changed")
    cmd = QUEUE + ".CancelConstruction"
    guard = and_(local(tag, y, m), f"Not({QUEUE}.IsPrivatelyFundedConstruction)",
                 _eq_int(QUEUE + ".GetQueueNumber", qnum),
                 _eq_str(QUEUE + ".GetBuilding.GetIDString", bid), f"IsValid({cmd})")
    body = model(QUEUE_SRC, context(QUEUE + ".GetState",
                 state("qc_act", guard, [emit("qc_act|", atom("1")), f"Execute({cmd})"], .10)))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.70, timeout=14)
    called = _marker(rows, "qc_act")
    after = _queue_read(b, tag, y, m)
    expected = _queue_key(before)
    expected.pop(hit)
    verified = called and _queue_key(after) == expected
    return _result("queue_cancel", called, verified, before, after)


# ------------------------------------------------------------ national pause
def _construction_run(b, tag, y, m, pause):
    gate = local(tag, y, m)
    before_expr = bit("Country.IsConstructionPaused")
    pre = state("cp_pre", gate, [emit("cp_pre|", before_expr)], .05)
    if pause:
        guard = and_(gate, "Not(Country.IsConstructionPaused)", "Country.HasConstructionQueued",
                     "IsValid(Country.PauseConstruction)")
        cmd = "Country.PauseConstruction"
    else:
        guard = and_(gate, "Country.IsConstructionPaused", "IsValid(Country.ResumeConstruction)")
        cmd = "Country.ResumeConstruction"
    act = state("cp_act", guard, [emit("cp_act|", atom("1")), f"Execute({cmd})"], .15)
    post = state("cp_post", gate, [emit("cp_post|", before_expr)], .50)
    rows = b.run(context(actor(tag), pre + act + post), gate, delay=.70, timeout=14)
    pre_val = _rows(rows, "cp_pre|")
    post_val = _rows(rows, "cp_post|")
    before = pre_val[0] == "1" if len(pre_val) == 1 else None
    after = post_val[0] == "1" if len(post_val) == 1 else None
    called = _marker(rows, "cp_act")
    verified = called and after == pause
    return _result("construction_pause" if pause else "construction_resume", called, verified, before, after)


_executors["construction_pause"] = lambda b, tag, y, m, args: _construction_run(b, tag, y, m, True)
_executors["construction_resume"] = lambda b, tag, y, m, args: _construction_run(b, tag, y, m, False)


def _building_ctx(inner):
    return model("Country.AccessStates", model("State.AccessBuildings", inner))


def _building_flag(b, tag, y, m, bid, read_expr, cmd, precondition, target):
    gate = local(tag, y, m)
    bguard = _eq_str("Building.GetIDString", bid)
    pre = state("bf_pre", and_(gate, bguard), [emit("bf_pre|", read_expr)], .05)
    act = state("bf_act", and_(gate, bguard, precondition, f"IsValid({cmd})"),
                [emit("bf_act|", atom("1")), f"Execute({cmd})"], .15)
    post = state("bf_post", and_(gate, bguard), [emit("bf_post|", read_expr)], .50)
    rows = b.run(context(actor(tag), _building_ctx(pre + act + post)), gate, delay=.70, timeout=14)
    a = _rows(rows, "bf_pre|")
    z = _rows(rows, "bf_post|")
    before = a[0] == "1" if len(a) == 1 else None
    after = z[0] == "1" if len(z) == 1 else None
    called = _marker(rows, "bf_act")
    return called, (called and after == target), before, after


@_register("auto_expand_on")
def _auto_expand_on(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsAutoExpanding"), "Building.ToggleAutoExpandOn",
        "Not(Building.IsAutoExpanding)", True)
    return _result("auto_expand_on", called, ok, before, after, building_id=bid)


@_register("auto_expand_off")
def _auto_expand_off(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsAutoExpanding"), "Building.ToggleAutoExpandOff",
        "Building.IsAutoExpanding", False)
    return _result("auto_expand_off", called, ok, before, after, building_id=bid)


@_register("construction_output_pause")
def _construction_output_pause(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsConstructionOutputPaused"),
        "Building.PauseConstructionOutput", "Not(Building.IsConstructionOutputPaused)", True)
    return _result("construction_output_pause", called, ok, before, after, building_id=bid)


@_register("construction_output_resume")
def _construction_output_resume(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsConstructionOutputPaused"),
        "Building.ResumeConstructionOutput", "Building.IsConstructionOutputPaused", False)
    return _result("construction_output_resume", called, ok, before, after, building_id=bid)


@_register("subsidy_on")
def _subsidy_on(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsSubsidized"), "Building.ToggleSubsidiesOn",
        "Not(Building.IsSubsidized)", True)
    return _result("subsidy_on", called, ok, before, after, building_id=bid)


@_register("subsidy_off")
def _subsidy_off(b, tag, y, m, args):
    bid = int(args[0])
    called, ok, before, after = _building_flag(
        b, tag, y, m, bid, bit("Building.IsSubsidized"), "Building.ToggleSubsidiesOff",
        "Building.IsSubsidized", False)
    return _result("subsidy_off", called, ok, before, after, building_id=bid)


@_register("downsize")
def _downsize(b, tag, y, m, args):
    bid = int(args[0])
    gate = local(tag, y, m)
    bguard = _eq_str("Building.GetIDString", bid)
    pre = state("ds_pre", and_(gate, bguard), [emit("ds_pre|", "ToString_int32(Building.GetExpansionLevel)")], .05)
    guard = and_(gate, bguard, "Building.IsDownsizeable", "IsValid(Building.Downsize)",
                 "Not(ShouldAskConfirmation(Building.Downsize))", "Not(Building.GeneratesCombatUnits)")
    act = state("ds_act", guard, [emit("ds_act|", atom("1")), "Execute(Building.Downsize)"], .15)
    post = state("ds_post", and_(gate, bguard), [emit("ds_post|", "ToString_int32(Building.GetExpansionLevel)")], .50)
    rows = b.run(context(actor(tag), _building_ctx(pre + act + post)), gate, delay=.70, timeout=14)
    a = _rows(rows, "ds_pre|")
    z = _rows(rows, "ds_post|")
    before = int(a[0]) if len(a) == 1 and a[0].lstrip("-").isdigit() else None
    after = int(z[0]) if len(z) == 1 and z[0].lstrip("-").isdigit() else None
    called = _marker(rows, "ds_act")
    verified = called and before is not None and after == before - 1
    return _result("downsize", called, verified, before, after, building_id=bid)


@_register("pm_reset")
def _pm_reset(b, tag, y, m, args):
    bid = int(args[0])
    gate = local(tag, y, m)
    bguard = _eq_str("Building.GetIDString", bid)
    pm = "Building.AccessProductionMethod(ProductionMethodGroup.Self).GetKey"
    pre = model("Building.AccessProductionMethodGroups",
                model("ProductionMethodGroup.AccessBuildingProductionMethods(Building.Self)",
                      state("pr_pre", and_(gate, bguard), [emit("pr_pre|", pm)], .05)))
    act = state("pr_act", and_(gate, bguard, "IsValid(Building.ResetProductionMethodsToStandard)"),
                [emit("pr_act|", atom("1")), "Execute(Building.ResetProductionMethodsToStandard)"], .15)
    post = model("Building.AccessProductionMethodGroups",
                 model("ProductionMethodGroup.AccessBuildingProductionMethods(Building.Self)",
                       state("pr_post", and_(gate, bguard), [emit("pr_post|", pm)], .50)))
    body = _building_ctx(pre) + _building_ctx(act) + _building_ctx(post)
    rows = b.run(context(actor(tag), body), gate, delay=.70, timeout=14)
    before = sorted(_rows(rows, "pr_pre|"))
    after = sorted(_rows(rows, "pr_post|"))
    called = _marker(rows, "pr_act")
    verified = called and bool(before) and before != after
    return _result("pm_reset", called, verified, before, after, building_id=bid)


@_register("consumption_tax")
def _consumption_tax(b, tag, y, m, args):
    good = str(args[0])
    gate = local(tag, y, m)
    gguard = _eq_str("Goods.GetKey", good)
    pre = state("ct_pre", and_(gate, gguard), [emit("ct_pre|", bit("Goods.IsTaxed(Country.Self)"))], .05)
    act = state("ct_act", and_(gate, gguard, "IsValid(Goods.ToggleTaxation(Country.Self))"),
                [emit("ct_act|", atom("1")), "Execute(Goods.ToggleTaxation(Country.Self))"], .15)
    post = state("ct_post", and_(gate, gguard), [emit("ct_post|", bit("Goods.IsTaxed(Country.Self)"))], .50)
    body = context(actor(tag), context("Country.GetCapital.GetMarket",
        model("Market.GetGoodsSortedByBalance", pre + act + post)))
    rows = b.run(body, gate, delay=.70, timeout=14)
    a = _rows(rows, "ct_pre|")
    z = _rows(rows, "ct_post|")
    before = a[0] == "1" if len(a) == 1 else None
    after = z[0] == "1" if len(z) == 1 else None
    called = _marker(rows, "ct_act")
    verified = called and before is not None and after == (not before)
    return _result("consumption_tax", called, verified, before, after, good=good)


def _research_run(b, tag, y, m, kind, args):
    typ, name = str(args[0]), str(args[1])
    if typ not in TECH:
        raise ValueError("unknown technology tree")
    gate = local(tag, y, m)
    nguard = _eq_str("Technology.GetNameNoFormatting", name)
    cmd = {"research_unlock": "Technology.ResearchWithUnlocks(Country.Self)",
           "research_enqueue": "Technology.AddToQueueWithUnlocks(Country.Self)",
           "research_remove": "Technology.RemoveFromQueue(Country.Self)"}[kind]
    pre_expr = cat(bit("Technology.IsResearching(Country.Self)"),
                   "ToString_int32(Technology.GetResearchQueuePosition(Country.Self))")
    pre = state("rs_pre", and_(gate, nguard), [emit("rs_pre|", pre_expr)], .05)
    act = state("rs_act", and_(gate, nguard, f"IsValid({cmd})"),
                [emit("rs_act|", atom("1")), f"Execute({cmd})"], .15)
    post = state("rs_post", and_(gate, nguard), [emit("rs_post|", pre_expr)], .50)
    body = model("Country.AccessResearchableTechnologies" + typ, pre + act + post)
    body += state("rs_cur", gate, [emit("rs_cur|",
        "Country.GetCurrentlyResearchedTechnology.GetNameNoFormatting")], .60)
    rows = b.run(context(actor(tag), body), gate, delay=.70, timeout=14)

    def parse(prefix):
        values = _rows(rows, prefix)
        if len(values) != 1:
            return None
        p = values[0].split("|")
        return {"researching": p[0] == "1", "position": int(p[1])}

    before, after = parse("rs_pre|"), parse("rs_post|")
    called = _marker(rows, "rs_act")
    verified = None
    if called:
        if kind == "research_unlock":
            current = _rows(rows, "rs_cur|")
            verified = (len(current) == 1 and current[0] == name) or bool(
                after and (after["researching"] or after["position"] > 0))
        elif after is not None and kind == "research_enqueue":
            verified = after["position"] > 0
        elif after is not None:
            verified = (not after["researching"]) and after["position"] <= 0
    return _result(kind, called, verified, before, after, category=typ, technology=name)


for _research_kind in ("research_unlock", "research_enqueue", "research_remove"):
    _executors[_research_kind] = (
        lambda kind: lambda b, tag, y, m, args: _research_run(b, tag, y, m, kind, args)
    )(_research_kind)


@_register("institution_stop")
def _institution_stop(b, tag, y, m, args):
    name = str(args[0])
    gate = local(tag, y, m)
    nguard = _eq_str("Institution.GetNameNoFormatting", name)
    pre = state("is_pre", and_(gate, nguard), [emit("is_pre|", bit("Institution.IsChangingLevel"))], .05)
    act = state("is_act", and_(gate, nguard, "Institution.IsChangingLevel",
                               "IsValid(Institution.StopSizeChange)"),
                [emit("is_act|", atom("1")), "Execute(Institution.StopSizeChange)"], .15)
    post = state("is_post", and_(gate, nguard), [emit("is_post|", bit("Institution.IsChangingLevel"))], .50)
    body = model("Country.AccessInstitutions", pre + act + post)
    rows = b.run(context(actor(tag), body), gate, delay=.70, timeout=14)
    a, z = _rows(rows, "is_pre|"), _rows(rows, "is_post|")
    before = a[0] == "1" if len(a) == 1 else None
    after = z[0] == "1" if len(z) == 1 else None
    called = _marker(rows, "is_act")
    verified = called and before is True and after is False
    return _result("institution_stop", called, verified, before, after, institution=name)


@_register("law_stop")
def _law_stop(b, tag, y, m, args):
    name = str(args[0])
    gate = local(tag, y, m)
    nguard = _eq_str("Law.GetNameNoFormatting", name)
    pre = state("ls_pre", and_(gate, "Country.IsEnactingLaw"),
                [emit("ls_pre|", bit("Country.IsEnactingLaw"))], .05)
    act = context("Country.GetLawBeingEnacted", state("ls_act",
                and_(gate, "Law.IsBeingEnacted", nguard,
                     "IsValid(Law.StopEnacting)", "Not(ShouldAskConfirmation(Law.StopEnacting))"),
                [emit("ls_act|", atom("1")), "Execute(Law.StopEnacting)"], .15))
    post = state("ls_post", gate, [emit("ls_post|", bit("Country.IsEnactingLaw"))], .50)
    rows = b.run(context(actor(tag), pre + act + post), gate, delay=.70, timeout=14)
    a, z = _rows(rows, "ls_pre|"), _rows(rows, "ls_post|")
    before = a[0] == "1" if len(a) == 1 else None
    after = z[0] == "1" if len(z) == 1 else None
    called = _marker(rows, "ls_act")
    return _result("law_stop", called, called and after is False, before, after, law=name)


@_register("incorporate_state")
def _incorporate_state(b, tag, y, m, args):
    sid = int(args[0])
    gate = local(tag, y, m)
    sguard = _eq_str("State.GetIDString", sid)
    read = cat(bit("State.IsIncorporated"), bit("State.IsIncorporating"))
    pre = state("ic_pre", and_(gate, sguard), [emit("ic_pre|", read)], .05)
    act = state("ic_act", and_(gate, sguard, "IsValid(State.IncorporateState)"),
                [emit("ic_act|", atom("1")), "Execute(State.IncorporateState)"], .15)
    post = state("ic_post", and_(gate, sguard), [emit("ic_post|", read)], .50)
    body = model("Country.AccessStates", pre + act + post)
    rows = b.run(context(actor(tag), body), gate, delay=.70, timeout=14)
    a, z = _rows(rows, "ic_pre|"), _rows(rows, "ic_post|")
    before = a[0].split("|") if len(a) == 1 else None
    after = z[0].split("|") if len(z) == 1 else None
    called = _marker(rows, "ic_act")
    verified = called and after is not None and (after[0] == "1" or after[1] == "1")
    return _result("incorporate_state", called, verified, before, after, state_id=sid)


def execute(b, tag, date, action):
    y, m = map(int, date.split(".")[:2])
    fn = _executors.get(action.kind)
    if fn is None:
        raise ValueError("unknown domestic control " + action.kind)
    return fn(b, tag, y, m, action.args)


def group(action):
    kind, args = action.kind, action.args
    if kind in ("queue_move", "queue_index", "queue_cancel"):
        return ("queue",)
    if kind in ("construction_pause", "construction_resume"):
        return ("construction_pause",)
    if kind in ("construction_output_pause", "construction_output_resume"):
        return ("construction_output", args[0])
    if kind in ("auto_expand_on", "auto_expand_off"):
        return ("auto_expand", args[0])
    if kind == "downsize":
        return ("downsize", args[0])
    if kind == "pm_reset":
        return ("pm_reset", args[0])
    if kind in ("subsidy_on", "subsidy_off"):
        return ("subsidy", args[0])
    if kind == "consumption_tax":
        return ("consumption_tax", args[0])
    if kind in ("research_unlock", "research_enqueue", "research_remove"):
        return ("research",)
    if kind == "institution_stop":
        return ("institution", args[0])
    if kind == "law_stop":
        return ("law",)
    if kind == "incorporate_state":
        return ("incorporate_state", args[0])
    return None
