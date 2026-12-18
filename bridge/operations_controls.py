"""Formation operations and naval invasion controls for Victoria 3 1.15.3.

The executors use the game's native create, transfer and invasion popups, then
verify the result from independent reads.  They never rewrite ``engine.PANELS``
at runtime; the required panels are declared in ``bridge.engine``.
"""
from __future__ import annotations

from collections import Counter
import time

from . import config
from .actions import Action, eq
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import MF, S, gate

KINDS = frozenset({
    "formation_create",
    "formation_split",
    "formation_transfer",
    "naval_invasion",
})

PANEL_MILITARY = "panel_military.gui"
MAP_LIST = "map_list_panel.gui"
TRANSFER = "transfer_formation.gui"
INVASION = "invasion_planner.gui"
POPUPS = "popups.gui"

MAP_LIST_ANCHOR = 'name = "default_map_list_panel"'
TRANSFER_ANCHOR = 'name = "transfer_formation_popup"'
INVASION_ANCHOR = 'name = "invasion_planner_popup"'
CONFIRM_ANCHOR = 'name = "confirmation_window"'

CREATE_METHODS = {
    "army": (
        "PanelMilitary.OnClickRecruitArmyFormation",
        "army",
        'onclick = "[PanelMilitary.OnClickRecruitArmyFormation]"',
    ),
    "fleet": (
        "PanelMilitary.OnClickRecruitFleetFormation",
        "navy",
        'onclick = "[PanelMilitary.OnClickRecruitFleetFormation]"',
    ),
}

_CONFIRM_DESC = "astra_op_confirm_desc"
_CONFIRM_ARMED = "astra_op_confirm_armed"


# ---------------------------------------------------------------------------
# Pure parsing and verification helpers
# ---------------------------------------------------------------------------

def _bit(expr):
    return S(expr)


def _rawcat(*parts):
    parts = list(parts)
    if not parts:
        return "''"
    while len(parts) > 1:
        parts = [
            "Concatenate(" + parts[i] + "," + parts[i + 1] + ")"
            if i + 1 < len(parts) else parts[i]
            for i in range(0, len(parts), 2)
        ]
    return parts[0]


def _units(row):
    return int(row.get("units", 0))


def _form_index(snapshot):
    index = {}
    duplicates = set()
    for service in ("army", "fleet"):
        for row in snapshot.get(service, ()):
            value = row.get("id")
            ident = "" if value is None else str(value)
            if not ident:
                continue
            if ident in index:
                duplicates.add(ident)
            else:
                index[ident] = (service, row)
    return index, duplicates


def _find_formation(snapshot, ident):
    ident = str(ident)
    matches = []
    for service in ("army", "fleet"):
        for row in snapshot.get(service, ()):
            if str(row.get("id")) == ident:
                matches.append((service, row))
    return matches[0] if len(matches) == 1 else None


def _total(snapshot, service):
    return sum(_units(row) for row in snapshot.get(service, ()))


def _service_ok(row, service):
    if row.get("service") != service:
        return False
    return (
        row.get("is_army") is (service == "army")
        and row.get("is_fleet") is (service == "fleet")
    )


def _hq_ok(row, hq):
    return bool(row.get("hq_valid")) and str(row.get("hq_name")) == str(hq)


def _same_kind_hq(left, right, service):
    if not (_service_ok(left, service) and _service_ok(right, service)):
        return False
    if any("hq_valid" not in row or "hq_name" not in row for row in (left, right)):
        return False
    for key in ("hq_valid", "hq_name", "hq_land", "hq_naval"):
        if left.get(key) != right.get(key):
            return False
    return True


def _same_fixed(left, right, service):
    return (_same_kind_hq(left, right, service)
            and _units(left) == _units(right))


def _compact(snapshot):
    keys = (
        "id", "name", "service", "hq_valid", "hq_name", "regulars",
        "conscripts", "ships", "units", "empty_shell", "has_mission",
        "mission_type", "num_sea_regions",
    )
    return {
        service: [{key: row.get(key) for key in keys} for row in snapshot.get(service, ())]
        for service in ("army", "fleet")
    }


def _check_create(before, after, service, hq, called):
    before_index, before_duplicates = _form_index(before)
    after_index, after_duplicates = _form_index(after)
    other = "fleet" if service == "army" else "army"
    before_rows = {
        ident: row for ident, (kind, row) in before_index.items() if kind == service
    }
    after_rows = {
        ident: row for ident, (kind, row) in after_index.items() if kind == service
    }
    added = sorted(set(after_rows) - set(before_rows))
    removed = sorted(set(before_rows) - set(after_rows))
    new_row = after_rows[added[0]] if len(added) == 1 else None
    old_same = all(
        ident in after_rows and _same_fixed(row, after_rows[ident], service)
        for ident, row in before_rows.items()
    )
    other_same = all(
        ident in after_index and after_index[ident][0] == other
        and _same_fixed(row, after_index[ident][1], other)
        for ident, (kind, row) in before_index.items() if kind == other
    ) and not any(
        kind == other for ident, (kind, _row) in after_index.items()
        if ident not in before_index
    )
    new_units = _units(new_row) if new_row is not None else None
    unit_accounted = bool(
        new_row is not None
        and new_units >= 0
        and _total(after, service) - _total(before, service) == new_units
    )
    service_ok = bool(new_row is not None and _service_ok(new_row, service))
    hq_ok = bool(new_row is not None and _hq_ok(new_row, hq))
    verified = bool(
        called
        and not before_duplicates
        and not after_duplicates
        and len(added) == 1
        and not removed
        and old_same
        and other_same
        and service_ok
        and hq_ok
        and unit_accounted
    )
    detail = None
    if not called:
        detail = "MapListOption.OnClick did not dispatch"
    elif before_duplicates or after_duplicates:
        detail = "formation IDs are not unique"
    elif len(added) != 1 or removed:
        detail = "expected exactly one added formation and no removals"
    elif not service_ok:
        detail = "new formation has the wrong service"
    elif not hq_ok:
        detail = "new formation HQ did not match the chosen map option"
    elif not old_same or not other_same or not unit_accounted:
        detail = "existing formations or unit totals changed unexpectedly"
    return {
        "verified": verified,
        "detail": detail,
        "added_ids": added,
        "removed_ids": removed,
        "new_formation": new_row,
        "empty_shell": bool(new_row is not None and new_units == 0),
    }


def _check_split(before, after, source_id, called):
    found = _find_formation(before, source_id)
    if found is None:
        return {
            "verified": False,
            "detail": "source formation not found",
            "service": None,
            "added_ids": [],
            "removed_ids": [],
            "source_after": None,
            "new_formation": None,
            "new_formation_not_shell": False,
            "empty_shell": False,
            "total_conserved": False,
        }
    service, source_before = found
    other = "fleet" if service == "army" else "army"
    before_index, before_duplicates = _form_index(before)
    after_index, after_duplicates = _form_index(after)
    before_rows = {
        ident: row for ident, (kind, row) in before_index.items() if kind == service
    }
    after_rows = {
        ident: row for ident, (kind, row) in after_index.items() if kind == service
    }
    added = sorted(set(after_rows) - set(before_rows))
    removed = sorted(set(before_rows) - set(after_rows))
    source_after = after_rows.get(str(source_id))
    new_row = after_rows[added[0]] if len(added) == 1 else None
    other_service_same = (
        all(
            ident in after_index and after_index[ident][0] == other
            and _same_fixed(row, after_index[ident][1], other)
            for ident, (kind, row) in before_index.items() if kind == other
        )
        and not any(
            kind == other for ident, (kind, _row) in after_index.items()
            if ident not in before_index
        )
    )
    source_nonempty = bool(
        source_after is not None
        and 0 < _units(source_after) < _units(source_before)
    )
    new_nonempty = bool(new_row is not None and _units(new_row) > 0)
    other_rows_same = all(
        ident in after_rows and _same_fixed(row, after_rows[ident], service)
        for ident, row in before_rows.items() if ident != str(source_id)
    )
    conserved = _total(after, service) == _total(before, service)
    service_hq_ok = bool(
        source_after is not None
        and _same_kind_hq(source_before, source_after, service)
        and new_row is not None
        and _same_kind_hq(source_before, new_row, service)
    )
    verified = bool(
        called
        and not before_duplicates
        and not after_duplicates
        and len(added) == 1
        and not removed
        and source_nonempty
        and new_nonempty
        and other_rows_same
        and other_service_same
        and conserved
        and service_hq_ok
    )
    detail = None
    if not called:
        detail = "split Confirm callback was not dispatched"
    elif before_duplicates or after_duplicates:
        detail = "formation IDs are not unique"
    elif len(added) != 1 or removed:
        detail = "expected one new formation ID and no removed IDs"
    elif not source_nonempty or not new_nonempty:
        detail = "split did not preserve a non-empty source and non-empty new formation"
    elif not service_hq_ok:
        detail = "new formation service or HQ did not match the source"
    elif not conserved or not other_rows_same or not other_service_same:
        detail = "unit conservation or unrelated formations changed"
    return {
        "verified": verified,
        "detail": detail,
        "service": service,
        "added_ids": added,
        "removed_ids": removed,
        "source_after": source_after,
        "new_formation": new_row,
        "new_formation_not_shell": new_nonempty,
        "empty_shell": bool(new_row is not None and _units(new_row) == 0),
        "total_conserved": conserved,
    }


def _check_transfer(before, after, source_id, target_id, called):
    source_id, target_id = str(source_id), str(target_id)
    src_found = _find_formation(before, source_id)
    dst_found = _find_formation(before, target_id)
    if src_found is None or dst_found is None:
        return {
            "verified": False,
            "detail": "source or target formation not found",
            "service": None,
            "source_after": None,
            "target_after": None,
            "total_conserved": False,
        }
    service, source_before = src_found
    target_service, target_before = dst_found
    if source_id == target_id or service != target_service:
        return {
            "verified": False,
            "detail": "source and target must be distinct formations of one service",
            "service": service,
            "source_after": None,
            "target_after": None,
            "total_conserved": False,
        }
    other = "fleet" if service == "army" else "army"
    before_index, before_duplicates = _form_index(before)
    after_index, after_duplicates = _form_index(after)
    before_rows = {
        ident: row for ident, (kind, row) in before_index.items() if kind == service
    }
    after_rows = {
        ident: row for ident, (kind, row) in after_index.items() if kind == service
    }
    source_after = after_rows.get(source_id)
    target_after = after_rows.get(target_id)
    service_ids_same = set(before_rows) == set(after_rows)
    other_service_same = (
        all(
            ident in after_index and after_index[ident][0] == other
            and _same_fixed(row, after_index[ident][1], other)
            for ident, (kind, row) in before_index.items() if kind == other
        )
        and not any(
            kind == other for ident, (kind, _row) in after_index.items()
            if ident not in before_index
        )
    )
    other_rows_same = all(
        ident in after_rows and _same_fixed(row, after_rows[ident], service)
        for ident, row in before_rows.items() if ident not in (source_id, target_id)
    )
    source_moved = bool(
        source_after is not None
        and 0 < _units(source_after) < _units(source_before)
    )
    target_received = bool(
        target_after is not None and _units(target_after) > _units(target_before)
    )
    conserved = _total(after, service) == _total(before, service)
    service_hq_ok = bool(
        source_after is not None
        and target_after is not None
        and _same_kind_hq(source_before, source_after, service)
        and _same_kind_hq(target_before, target_after, service)
    )
    verified = bool(
        called
        and not before_duplicates
        and not after_duplicates
        and service_ids_same
        and other_service_same
        and other_rows_same
        and source_moved
        and target_received
        and conserved
        and service_hq_ok
    )
    detail = None
    if not called:
        detail = "transfer Confirm callback was not dispatched"
    elif before_duplicates or after_duplicates:
        detail = "formation IDs are not unique"
    elif not service_ids_same:
        detail = "formation IDs changed during transfer"
    elif not source_moved or not target_received:
        detail = "source/target unit counts did not move in the expected direction"
    elif not conserved or not other_rows_same or not other_service_same:
        detail = "unit conservation or unrelated formations changed"
    elif not service_hq_ok:
        detail = "formation service or HQ changed"
    return {
        "verified": verified,
        "detail": detail,
        "service": service,
        "source_after": source_after,
        "target_after": target_after,
        "total_conserved": conserved,
    }


def _invasion_key(row):
    return (
        str(row.get("war")),
        str(row.get("name")),
        str(row.get("invader")),
        str(row.get("invaded")),
        str(row.get("target_state")),
        bool(row.get("ended")),
    )


def _check_invasion(before, after, state_name, army_id, fleet_id, called):
    before_rows = before.get("invasions", ())
    after_rows = after.get("invasions", ())
    before_counts = Counter(_invasion_key(row) for row in before_rows)
    after_counts = Counter(_invasion_key(row) for row in after_rows)
    added_counts = after_counts - before_counts
    removed_counts = before_counts - after_counts
    added_keys = [
        key for key, count in added_counts.items() for _ in range(count)
    ]
    removed_keys = [
        key for key, count in removed_counts.items() for _ in range(count)
    ]
    exact_one = (
        len(after_rows) == len(before_rows) + 1
        and len(added_keys) == 1
        and not removed_keys
    )
    key = added_keys[0] if exact_one else None
    new_invasion = None
    if key is not None and after_counts[key] == 1 and before_counts[key] == 0:
        matches = [row for row in after_rows if _invasion_key(row) == key]
        if len(matches) == 1:
            new_invasion = matches[0]
    relation = None
    matching_objects = []
    army_ids, fleet_ids = [], []
    if new_invasion is not None:
        relation = (
            str(new_invasion.get("war")),
            str(new_invasion.get("name")),
            str(new_invasion.get("target_state")),
        )
        matching_objects = [
            row for row in after_rows
            if (
                str(row.get("war")),
                str(row.get("name")),
                str(row.get("target_state")),
            ) == relation
        ]
        army_ids = [
            str(row.get("id")) for row in after.get("invading_armies", ())
            if (
                str(row.get("war")),
                str(row.get("invasion")),
                str(row.get("target_state")),
            ) == relation
        ]
        fleet_ids = [
            str(row.get("id")) for row in after.get("invading_fleets", ())
            if (
                str(row.get("war")),
                str(row.get("invasion")),
                str(row.get("target_state")),
            ) == relation
        ]
    unique_new = len(matching_objects) == 1
    exact_target = bool(
        new_invasion is not None
        and str(new_invasion.get("target_state")) == str(state_name)
        and not new_invasion.get("ended")
        and new_invasion.get("valid")
        and new_invasion.get("is_naval_invasion")
        and new_invasion.get("on_invader_side")
    )
    exact_formations = (
        army_ids == [str(army_id)] and fleet_ids == [str(fleet_id)]
    )
    verified = bool(
        called and exact_one and unique_new and exact_target and exact_formations
    )
    detail = None
    if not called:
        detail = "InvasionPlannerPopup.StartInvasion was not dispatched"
    elif not exact_one:
        detail = "War.GetInvasions did not add exactly one new object without removals"
    elif not exact_target:
        detail = "new invasion is ended, invalid, not naval, or targets the wrong state"
    elif not unique_new:
        detail = "new invasion identity is not unique"
    elif not exact_formations:
        detail = "GetInvadingArmies/GetInvadingFleets did not exactly match the selected formations"
    return {
        "verified": verified,
        "detail": detail,
        "added_keys": added_keys,
        "removed_keys": removed_keys,
        "new_invasion": new_invasion,
        "matching_objects": matching_objects,
        "army_ids": army_ids,
        "fleet_ids": fleet_ids,
        "preparing": bool(
            new_invasion is not None
            and int(new_invasion.get("prep_days_left", 0)) > 0
            and int(new_invasion.get("progress_milli", 0)) == 0
            and int(new_invasion.get("landing_progress_milli", 0)) == 0
        ),
    }


def _select_target_state(targets, state_id, state_name):
    """Return the one target matching both ID and name, or None if ambiguous."""
    state_id, state_name = str(state_id), str(state_name)
    by_id = [row for row in targets if str(row.get("state_id")) == state_id]
    by_name = [row for row in targets if str(row.get("state_name")) == state_name]
    if len(by_id) != 1 or len(by_name) != 1 or by_id[0] is not by_name[0]:
        return None
    return by_id[0]


def _eligible_invasion_targets(targets, invasion_scan):
    active = {
        str(row.get("target_state"))
        for row in invasion_scan.get("invasions", ())
        if not row.get("ended")
    }
    eligible = [
        row for row in targets if str(row.get("state_name")) not in active
    ]
    blocked = [
        row for row in targets if str(row.get("state_name")) in active
    ]
    return eligible, blocked


# ---------------------------------------------------------------------------
# Result and GUI helpers
# ---------------------------------------------------------------------------

def _result(kind, called, verified, target=None, before=None, after=None, **extra):
    out = {
        "kind": kind,
        "called": bool(called),
        "verified": None if verified is None else bool(verified),
        "target": target,
        "before": before,
        "after": after,
    }
    out.update(extra)
    return out


def _failure(kind, target, before, detail, **extra):
    return _result(
        kind, False, False, target, before, before,
        detail=detail, added=False, **extra,
    )


def _patch(name, anchor, body):
    source = (config.GAME / "gui" / name).read_text("utf-8-sig")
    count = source.count(anchor)
    if count != 1:
        raise RuntimeError(
            "panel anchor not unique: " + name + " x" + str(count)
        )
    return source.replace(anchor, anchor + "\n" + body, 1)


def _ui_flags(b, tag, guard):
    body = state("op_ui", guard, [emit("op_ui|", _rawcat(
        _bit("MapInteractions.HasAnyActiveMapInteraction"), "'|'",
        _bit("MapInteractions.IsActiveMapInteraction('create_formation')"), "'|'",
        _bit("MapInteractions.IsActiveMapInteraction('edit_naval_mission_sea_regions')"), "'|'",
        _bit("MapInteractions.HasSelectionEditNavalMissionInteraction"), "'|'",
        _bit("MapListPanelManager.HasCurrentInteraction"), "'|'",
        _bit("MapListPanelManager.IsVisible"), "'|'",
        _bit("InformationPanelBar.IsPanelOpen('military')"), "'|'",
        "ToString_int32(GetNumSelectedFormations)", "'|'",
        "ToString_int32(GetNumSelectedFleets)",
    ))], .14)
    rows = b.run(context(actor(tag), body), guard=guard, delay=.85, timeout=20)
    hits = [
        str(row)[len("op_ui|"):] for row in rows
        if str(row).startswith("op_ui|")
    ]
    if not hits:
        return {"any_interaction": True, "detail": "ui flag probe returned no rows"}
    values = hits[-1].split("|")
    if len(values) != 9:
        return {
            "any_interaction": True,
            "detail": "ui flag probe malformed",
            "raw": values,
        }
    return {
        "any_interaction": values[0] == "1",
        "create_interaction": values[1] == "1",
        "edit_naval_area": values[2] == "1",
        "selection_edits_naval": values[3] == "1",
        "list_interaction": values[4] == "1",
        "list_visible": values[5] == "1",
        "military_panel_open": values[6] == "1",
        "selected_formations": int(values[7]),
        "selected_fleets": int(values[8]),
    }


def _reset_ui(b, tag, guard):
    reset = state(
        "op_reset_map",
        and_(guard, "MapInteractions.HasAnyActiveMapInteraction"),
        ["MapInteractions.ResetActiveMapInteraction"],
        .15,
    )
    reset += state(
        "op_reset_list",
        and_(guard, "MapListPanelManager.HasCurrentInteraction"),
        ["MapListPanelManager.ResetActiveMapInteraction"],
        .15,
    )
    b.run(context(actor(tag), reset), guard=guard, delay=.85, timeout=18, report=False)
    close = state(
        "op_close_mil",
        and_(guard, "InformationPanelBar.IsPanelOpen('military')"),
        ["InformationPanelBar.ClosePanel"],
        .20,
    )
    b.run(context(actor(tag), close), guard=guard, delay=.75, timeout=18, report=False)


def _formations(b, tag, date):
    """Read every army and fleet with service, HQ, unit counts and mission fields."""
    guard = gate(tag, date)
    prefix = MF
    fields = _rawcat(
        prefix + "GetIDString", "'|'",
        prefix + "GetNameNoFormatting", "'|'",
        S(prefix + "IsArmy"), "'|'",
        S(prefix + "IsFleet"), "'|'",
        S(prefix + "GetCurrentHQ.IsValid"), "'|'",
        "Select_CString(" + prefix + "GetCurrentHQ.IsValid,"
        + prefix + "GetCurrentHQ.GetNameNoFlagNoConcept,'-')", "'|'",
        "Select_CString(" + prefix + "GetCurrentHQ.IsValid,"
        + S(prefix + "GetCurrentHQ.IsNavalHQ") + ",'-')", "'|'",
        "Select_CString(" + prefix + "GetCurrentHQ.IsValid,"
        + S(prefix + "GetCurrentHQ.IsLandHQ") + ",'-')", "'|'",
        "ToString_int32(" + prefix + "GetNumRegulars)", "'|'",
        "ToString_int32(" + prefix + "GetNumConscripts)", "'|'",
        "ToString_int32(" + prefix + "GetNumShips)", "'|'",
        S(prefix + "IsSelected"), "'|'",
        S(prefix + "IsChecked"), "'|'",
        S(prefix + "HasNavalMission"), "'|'",
        "Select_CString(" + prefix + "HasNavalMission,"
        + prefix + "GetNavalMission.GetType.GetNameNoFormatting,'-')", "'|'",
        "Select_CString(" + prefix + "HasNavalMission,ToString_int32("
        + prefix + "GetNavalMission.GetNumSeaRegions),'-')",
    )
    body = model(
        "Country.GetMilitaryFormationsArmy",
        state("op_det_a", guard, [emit("op_det|army|", fields)], .13),
    )
    body += model(
        "Country.GetMilitaryFormationsFleet",
        state("op_det_f", guard, [emit("op_det|fleet|", fields)], .13),
    )
    rows = b.run(context(actor(tag), body), guard=guard, delay=1.0, timeout=24)
    out = {"army": [], "fleet": [], "raw": [str(row) for row in rows]}
    for row in rows:
        text = str(row)
        if not text.startswith("op_det|"):
            continue
        values = text.split("|")
        if len(values) != 18:
            continue
        service = values[1]
        item = {
            "id": values[2],
            "name": values[3],
            "service": service,
            "is_army": values[4] == "1",
            "is_fleet": values[5] == "1",
            "hq_valid": values[6] == "1",
            "hq_name": values[7],
            "hq_naval": values[8] == "1" if values[8] in ("0", "1") else None,
            "hq_land": values[9] == "1" if values[9] in ("0", "1") else None,
            "regulars": int(values[10]),
            "conscripts": int(values[11]),
            "ships": int(values[12]),
            "selected": values[13] == "1",
            "checked": values[14] == "1",
            "has_mission": values[15] == "1",
            "mission_type": None if values[16] == "-" else values[16],
            "num_sea_regions": None if values[17] == "-" else int(values[17]),
        }
        item["units"] = item["ships"] if service == "fleet" else (
            item["regulars"] + item["conscripts"]
        )
        item["empty_shell"] = item["units"] == 0
        (out[service] if service in ("army", "fleet") else out["army"]).append(item)
    return out


# ---------------------------------------------------------------------------
# Formation creation
# ---------------------------------------------------------------------------

def _open_create_interaction(b, tag, guard, service):
    method, tab, anchor = CREATE_METHODS[service]
    opening = state("op_create_open", guard, [
        "InformationPanelBar.ClosePanel",
        "InformationPanelBar.OpenPanelTabDontToggle('military','" + tab + "')",
    ], .18)
    b.run(
        context(actor(tag), opening),
        guard=guard, delay=.85, timeout=22, report=False,
    )
    time.sleep(.15)
    click = state(
        "op_create_click_state",
        and_(guard, "InformationPanel.IsTabSelected('" + tab + "')"),
        [emit("op_create_click|", atom(service)), method],
        .22,
    )
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=.95, timeout=24,
        panels={PANEL_MILITARY: _patch(PANEL_MILITARY, anchor, click)},
    )
    called = any(str(row) == "op_create_click|" + service for row in rows)
    return called, _ui_flags(b, tag, guard)


def _map_options(b, tag, guard):
    body = model(
        "MapListPanel.AccessValidOptions",
        state("op_map_opt", guard, [emit("op_opt|", _rawcat(
            "MapListOption.GetTitle", "'|'",
            _bit("MapListOption.CanClick"), "'|'",
            _bit("MapListOption.IsMapTargetHighlighted"),
        ))], .16),
    )
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=.95, timeout=24,
        panels={MAP_LIST: _patch(MAP_LIST, MAP_LIST_ANCHOR, body)},
    )
    out = []
    for row in rows:
        text = str(row)
        if not text.startswith("op_opt|"):
            continue
        values = text[len("op_opt|"):].rsplit("|", 2)
        if len(values) == 3:
            out.append({
                "title": values[0],
                "can_click": values[1] == "1",
                "highlighted": values[2] == "1",
            })
    return out


def _click_map_option(b, tag, guard, title):
    body = model(
        "MapListPanel.AccessValidOptions",
        state(
            "op_map_pick",
            and_(guard, eq("MapListOption.GetTitle", title), "MapListOption.CanClick"),
            [emit("op_pick|", "MapListOption.GetTitle"), "MapListOption.OnClick"],
            .18,
        ),
    )
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=1.0, timeout=24,
        panels={MAP_LIST: _patch(MAP_LIST, MAP_LIST_ANCHOR, body)},
    )
    return any(str(row) == "op_pick|" + title for row in rows)


def _create_options(b, tag, guard, service):
    called, flags = _open_create_interaction(b, tag, guard, service)
    if not called or not flags.get("create_interaction"):
        return False, flags, []
    return True, flags, _map_options(b, tag, guard)


def _execute_create(b, tag, date, service, hq):
    guard = gate(tag, date)
    before = _formations(b, tag, date)
    target = {"service": service, "hq": hq}
    ui = _ui_flags(b, tag, guard)
    if ui.get("any_interaction") or ui.get("list_interaction"):
        return _failure(
            "formation_create", target, _compact(before),
            "another map interaction is already active", ui_before=ui,
        )
    try:
        opened, flags = _open_create_interaction(b, tag, guard, service)
        if not opened or not flags.get("create_interaction"):
            return _failure(
                "formation_create", target, _compact(before),
                "vanilla create button did not activate the create_formation interaction",
                ui=flags,
            )
        options = _map_options(b, tag, guard)
        matches = [
            option for option in options
            if option["title"] == hq and option["can_click"]
        ]
        if len(matches) != 1:
            return _failure(
                "formation_create", target, _compact(before),
                "requested HQ option is not uniquely clickable",
                options=options, matching=len(matches),
            )
        picked = _click_map_option(b, tag, guard, hq)
        time.sleep(.15)
        after = _formations(b, tag, date)
        checked = _check_create(before, after, service, hq, picked)
        return _result(
            "formation_create", picked, checked["verified"],
            target, _compact(before), _compact(after),
            added_ids=checked["added_ids"],
            removed_ids=checked["removed_ids"],
            new_formation=checked["new_formation"],
            options=options,
            empty_shell=checked["empty_shell"],
            added=bool(checked["verified"]),
            interaction_after_button=flags,
            ui_after=_ui_flags(b, tag, guard),
            detail=checked["detail"],
        )
    finally:
        try:
            _reset_ui(b, tag, guard)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Formation transfer and split
# ---------------------------------------------------------------------------

def _show_transfer(b, tag, guard, service, formation_id):
    source = (
        "Country.GetMilitaryFormationsArmy" if service == "army"
        else "Country.GetMilitaryFormationsFleet"
    )
    body = state(
        "op_tf_open",
        and_(guard, eq(MF + "GetIDString", str(formation_id))),
        [
            emit("op_tf_open|", MF + "GetIDString"),
            "PopupManager.ShowTransferFormation(" + MF + "AccessSelf)",
        ],
        .18,
    )
    rows = b.run(
        context(actor(tag), model(source, body)),
        guard=guard, delay=.90, timeout=22,
    )
    return any(str(row) == "op_tf_open|" + str(formation_id) for row in rows), rows


def _tf_probe_body(guard, stage):
    fields = _rawcat(
        "TransferFormationPopup.GetLeftFormation.GetIDString", "'|'",
        "TransferFormationPopup.GetLeftStagedFormation.GetIDString", "'|'",
        "TransferFormationPopup.GetRightStagedFormation.GetIDString", "'|'",
        S("TransferFormationPopup.HasLeftFormation"), "'|'",
        S("TransferFormationPopup.HasRightFormation"), "'|'",
        S("TransferFormationPopup.HasArmyContext"), "'|'",
        S("TransferFormationPopup.HasFleetContext"), "'|'",
        S("IsValid(TransferFormationPopup.Confirm)"), "'|'",
        S("ShouldAskConfirmation(TransferFormationPopup.Confirm)"), "'|'",
        "ToString_int32(TransferFormationPopup.GetLeftStagedFormation."
        "GetNumCombatUnitsIfTransferred)", "'|'",
        "ToString_int32(TransferFormationPopup.GetRightStagedFormation."
        "GetNumCombatUnitsIfTransferred)", "'|'",
        "ToString_int32(TransferFormationPopup.GetLeftStagedFormation."
        "GetNumShipsIfTransferred)", "'|'",
        "ToString_int32(TransferFormationPopup.GetRightStagedFormation."
        "GetNumShipsIfTransferred)", "'|'",
        S("GetVariableSystem.Exists('transfer_formation_new_formation')"), "'|'",
        "Select_CString(GetVariableSystem.Exists(Concatenate("
        "TransferFormationPopup.GetRightStagedFormation.GetIDString,"
        "'_new_formation')),'1','0')",
    )
    return state(
        "op_tf_probe_" + stage,
        and_(guard, "TransferFormationPopup.HasLeftFormation"),
        [emit("op_tf_" + stage + "|", fields)],
        .16,
    )


def _parse_tf(rows, stage):
    out = {"raw": [str(row) for row in rows]}
    for row in rows:
        text = str(row)
        if not text.startswith("op_tf_" + stage + "|"):
            continue
        values = text.split("|")
        if len(values) != 16:
            continue
        out.update({
            "left_id": values[1],
            "left_stage_id": values[2],
            "right_stage_id": values[3],
            "has_left": values[4] == "1",
            "has_right": values[5] == "1",
            "army_context": values[6] == "1",
            "fleet_context": values[7] == "1",
            "confirm_valid": values[8] == "1",
            "ask_confirm": values[9] == "1",
            "left_combat": int(values[10]),
            "right_combat": int(values[11]),
            "left_ships": int(values[12]),
            "right_ships": int(values[13]),
            "global_new": values[14] == "1",
            "right_new_flag": values[15] == "1",
        })
    return out


def _tf_probe(b, tag, guard, stage):
    body = _tf_probe_body(guard, stage)
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=1.0, timeout=24,
        panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, body)},
    )
    return _parse_tf(rows, stage)


def _tf_move(b, tag, guard, percent, new_mode):
    if new_mode:
        condition = and_(
            guard,
            "TransferFormationPopup.HasLeftFormation",
            "Not(TransferFormationPopup.HasRightFormation)",
            "GetVariableSystem.Exists('transfer_formation_new_formation')",
        )
    else:
        condition = and_(
            guard,
            "TransferFormationPopup.HasLeftFormation",
            "TransferFormationPopup.HasRightFormation",
        )
    body = state("op_tf_move", condition, [
        emit("op_tf_move|", atom(str(percent))),
        "TransferFormationPopup.MovePercentageRight('(int32)" + str(percent) + "')",
    ], .18)
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=.95, timeout=24,
        panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, body)},
    )
    return any(str(row) == "op_tf_move|" + str(percent) for row in rows), rows


def _confirmation_panel(tag, guard):
    bound = and_(
        guard,
        "GetVariableSystem.Exists('" + _CONFIRM_ARMED + "')",
        "EqualTo_string(GetVariableSystem.Get('" + _CONFIRM_ARMED + "'),'yes')",
        "GetVariableSystem.Exists('" + _CONFIRM_DESC + "')",
    )
    match = and_(
        bound,
        "EqualTo_string(ConfirmationWindow.GetDesc,"
        "GetVariableSystem.Get('" + _CONFIRM_DESC + "'))",
    )
    tick = state(
        "op_confirm_tick",
        and_(
            match,
            "ConfirmationWindow.HasRequiredCheckbox",
            "Not(ConfirmationWindow.IsRequiredCheckboxChecked)",
        ),
        ["ConfirmationWindow.ToggleRequiredCheckbox"],
        .10,
    )
    ready = and_(
        match,
        "ConfirmationWindow.CanConfirm",
        "Or(Not(ConfirmationWindow.HasRequiredCheckbox),"
        "ConfirmationWindow.IsRequiredCheckboxChecked)",
    )
    answer = state(
        "op_confirm_yes",
        ready,
        [
            emit("op_confirm_yes|", atom("1")),
            "PopupManager.AnswerYes(ConfirmationWindow.Self)",
        ],
        .30,
    )
    return _patch(POPUPS, CONFIRM_ANCHOR, tick + answer)


def _clear_confirmation_binding(b, tag, guard):
    clear = state("op_confirm_clear", guard, [
        "GetVariableSystem.Clear('" + _CONFIRM_ARMED + "')",
        "GetVariableSystem.Clear('" + _CONFIRM_DESC + "')",
    ], .10)
    b.run(
        context(actor(tag), clear),
        guard=guard, delay=.45, timeout=15, report=False,
    )


def _answer_confirmation(b, tag, guard):
    """Answer only a window whose exact description was bound by this command."""
    try:
        rows = b.run(
            context(actor(tag), ""),
            guard=guard, delay=1.15, timeout=28,
            panels={POPUPS: _confirmation_panel(tag, guard)},
        )
        accepted = any(str(row) == "op_confirm_yes|1" for row in rows)
        return accepted, rows
    finally:
        try:
            _clear_confirmation_binding(b, tag, guard)
        except Exception:
            pass


def _confirmation_set_calls(command):
    return [
        "GetVariableSystem.Set('" + _CONFIRM_DESC + "',GetDesc(" + command + "))",
        "GetVariableSystem.Set('" + _CONFIRM_ARMED + "','yes')",
    ]


def _clear_transfer_flags(b, tag, guard, right_stage):
    calls = ["GetVariableSystem.Clear('transfer_formation_new_formation')"]
    if right_stage:
        calls.append(
            "GetVariableSystem.Clear(" + atom(str(right_stage) + "_new_formation") + ")"
        )
    body = state("op_tf_clear_flags", guard, calls, .12)
    b.run(context(actor(tag), body), guard=guard, delay=.50, timeout=15, report=False)


def _hide_transfer(b, tag, guard, right_stage):
    try:
        calls = [
            "PopupManager.HideTransferFormation",
            "GetVariableSystem.Clear('transfer_formation_new_formation')",
        ]
        if right_stage:
            calls.append(
                "GetVariableSystem.Clear(" + atom(str(right_stage) + "_new_formation") + ")"
            )
        body = state("op_tf_hide", guard, calls, .14)
        b.run(
            context(actor(tag), body),
            guard=guard, delay=.60, timeout=15, report=False,
        )
    except Exception:
        pass


def _confirm_transfer(b, tag, guard, staged, right_stage, left_id):
    info = {}
    command = "TransferFormationPopup.Confirm"
    if not staged.get("ask_confirm"):
        mode = "execute"
        body = state("op_tf_confirm", and_(
            guard,
            "TransferFormationPopup.HasLeftFormation",
            eq("TransferFormationPopup.GetLeftFormation.GetIDString", str(left_id)),
            "IsValid(" + command + ")",
            "Not(ShouldAskConfirmation(" + command + "))",
        ), [
            emit("op_tf_confirm|", atom("execute")),
            "Execute(" + command + ")",
            "PopupManager.HideTransferFormation",
        ], .20)
        rows = b.run(
            context(actor(tag), ""),
            guard=guard, delay=1.05, timeout=24,
            panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, body)},
        )
        info["confirm_rows"] = [str(row) for row in rows]
        called = any(str(row) == "op_tf_confirm|execute" for row in rows)
    else:
        mode = "ask_then_yes"
        ask = state("op_tf_ask", and_(
            guard,
            "TransferFormationPopup.HasLeftFormation",
            eq("TransferFormationPopup.GetLeftFormation.GetIDString", str(left_id)),
            "IsValid(" + command + ")",
            "ShouldAskConfirmation(" + command + ")",
            "Not(StringIsEmpty(GetDesc(" + command + ")))",
        ), [
            *_confirmation_set_calls(command),
            emit("op_tf_ask|", atom("1")),
            "PopupManager.AskConfirmation(" + command + ")",
            "PopupManager.HideTransferFormation",
        ], .20)
        ask_rows = b.run(
            context(actor(tag), ""),
            guard=guard, delay=.90, timeout=22,
            panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, ask)},
        )
        asked = any(str(row) == "op_tf_ask|1" for row in ask_rows)
        info["ask_rows"] = [str(row) for row in ask_rows]
        called = False
        if asked:
            called, conf_rows = _answer_confirmation(b, tag, guard)
            info["confirmation_rows"] = conf_rows
        else:
            try:
                _clear_confirmation_binding(b, tag, guard)
            except Exception:
                pass
    if right_stage:
        try:
            _clear_transfer_flags(b, tag, guard, right_stage)
        except Exception:
            pass
    return called, mode, info


def _execute_split(b, tag, date, formation_id, percent):
    formation_id = str(formation_id)
    guard = gate(tag, date)
    before = _formations(b, tag, date)
    target = {"source_id": formation_id, "percent": percent}
    found = _find_formation(before, formation_id)
    if found is None:
        return _failure(
            "formation_split", target, _compact(before), "formation not found"
        )
    service, source = found
    if _units(source) < 2:
        return _failure(
            "formation_split", target, _compact(before),
            "formation has fewer than two units",
        )
    ui = _ui_flags(b, tag, guard)
    if ui.get("any_interaction") or ui.get("list_interaction"):
        return _failure(
            "formation_split", target, _compact(before),
            "another map interaction is already active", ui_before=ui,
        )
    opened, right_stage = False, None
    try:
        opened, open_rows = _show_transfer(b, tag, guard, service, formation_id)
        if not opened:
            return _failure(
                "formation_split", target, _compact(before),
                "PopupManager.ShowTransferFormation did not dispatch",
                open_rows=[str(row) for row in open_rows],
            )
        initial = _tf_probe(b, tag, guard, "initial")
        right_stage = initial.get("right_stage_id")
        context_ok = (
            initial.get("army_context") if service == "army"
            else initial.get("fleet_context")
        )
        if (
            initial.get("left_id") != formation_id
            or initial.get("has_right")
            or not context_ok
        ):
            return _failure(
                "formation_split", target, _compact(before),
                "transfer popup did not bind the source service/formation",
                initial_popup=initial,
            )
        set_new = state("op_tf_setnew", and_(
            guard,
            "TransferFormationPopup.HasLeftFormation",
            "Not(TransferFormationPopup.HasRightFormation)",
        ), [
            emit(
                "op_tf_setnew|",
                "TransferFormationPopup.GetRightStagedFormation.GetIDString",
            ),
            "TransferFormationPopup.DeselectRightFormation",
            "GetVariableSystem.Set('transfer_formation_new_formation','true')",
            "GetVariableSystem.Set(Concatenate("
            "TransferFormationPopup.GetRightStagedFormation.GetIDString,"
            "'_new_formation'),'true')",
            "RightClickMenuManager.Close",
        ], .18)
        new_rows = b.run(
            context(actor(tag), ""),
            guard=guard, delay=.90, timeout=24,
            panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, set_new)},
        )
        new_selected = _tf_probe(b, tag, guard, "new_selected")
        if (
            not any(str(row).startswith("op_tf_setnew|") for row in new_rows)
            or not new_selected.get("global_new")
            or not new_selected.get("right_new_flag")
            or new_selected.get("has_right")
        ):
            return _failure(
                "formation_split", target, _compact(before),
                "empty-right new formation flags were not set",
                initial_popup=initial,
                new_selected_popup=new_selected,
            )
        moved, move_rows = _tf_move(b, tag, guard, percent, True)
        staged = _tf_probe(b, tag, guard, "staged")
        staged_left = (
            staged.get("left_combat") if service == "army"
            else staged.get("left_ships")
        )
        staged_right = (
            staged.get("right_combat") if service == "army"
            else staged.get("right_ships")
        )
        if (
            not moved
            or not staged.get("confirm_valid")
            or staged_left <= 0
            or staged_right <= 0
            or staged_left + staged_right != _units(source)
        ):
            return _failure(
                "formation_split", target, _compact(before),
                "MovePercentageRight did not stage a valid non-empty split",
                initial_popup=initial,
                staged_popup=staged,
                move_rows=[str(row) for row in move_rows],
            )
        called, mode, confirmation = _confirm_transfer(
            b, tag, guard, staged, right_stage, formation_id
        )
        time.sleep(.25)
        after = _formations(b, tag, date)
        checked = _check_split(before, after, formation_id, called)
        return _result(
            "formation_split", called, checked["verified"],
            target, _compact(before), _compact(after),
            service=checked["service"],
            added_ids=checked["added_ids"],
            removed_ids=checked["removed_ids"],
            source_before=source,
            source_after=checked["source_after"],
            new_formation=checked["new_formation"],
            initial_popup=initial,
            new_selected_popup=new_selected,
            staged_popup=staged,
            confirm_mode=mode,
            confirm_info=confirmation,
            total_conserved=checked["total_conserved"],
            new_formation_not_shell=checked["new_formation_not_shell"],
            empty_shell=checked["empty_shell"],
            added=bool(checked["verified"]),
            detail=checked["detail"],
        )
    except Exception as exc:
        return _failure(
            "formation_split", target, _compact(before),
            f"{type(exc).__name__}: {exc}",
            right_stage=right_stage,
        )
    finally:
        if opened:
            _hide_transfer(b, tag, guard, right_stage)


def _execute_transfer(b, tag, date, source_id, target_id, percent):
    source_id, target_id = str(source_id), str(target_id)
    guard = gate(tag, date)
    before = _formations(b, tag, date)
    target = {
        "source_id": source_id,
        "target_id": target_id,
        "percent": percent,
    }
    src_found = _find_formation(before, source_id)
    dst_found = _find_formation(before, target_id)
    if src_found is None or dst_found is None:
        return _failure(
            "formation_transfer", target, _compact(before),
            "source or target formation not found",
        )
    service, source = src_found
    target_service, destination = dst_found
    if service != target_service:
        return _failure(
            "formation_transfer", target, _compact(before),
            "source and target are different services",
        )
    if _units(source) < 2:
        return _failure(
            "formation_transfer", target, _compact(before),
            "source formation has fewer than two units",
        )
    ui = _ui_flags(b, tag, guard)
    if ui.get("any_interaction") or ui.get("list_interaction"):
        return _failure(
            "formation_transfer", target, _compact(before),
            "another map interaction is already active", ui_before=ui,
        )
    opened, right_stage = False, None
    try:
        opened, open_rows = _show_transfer(b, tag, guard, service, source_id)
        if not opened:
            return _failure(
                "formation_transfer", target, _compact(before),
                "PopupManager.ShowTransferFormation did not dispatch",
                open_rows=[str(row) for row in open_rows],
            )
        initial = _tf_probe(b, tag, guard, "initial")
        right_stage = initial.get("right_stage_id")
        context_ok = (
            initial.get("army_context") if service == "army"
            else initial.get("fleet_context")
        )
        if (
            initial.get("left_id") != source_id
            or initial.get("has_right")
            or not context_ok
        ):
            return _failure(
                "formation_transfer", target, _compact(before),
                "transfer popup did not bind the source service/formation",
                initial_popup=initial,
            )
        right_flag = str(right_stage or "right_side") + "_new_formation"
        source_model = (
            "GetPlayer.GetMilitaryFormationsArmy" if service == "army"
            else "GetPlayer.GetMilitaryFormationsFleet"
        )
        # The nested item is MilitaryFormation; its guards must not reference
        # TransferFormationPopup, which belongs to the surrounding panel context.
        pick = model(source_model, state(
            "op_tf_pick_target",
            and_(guard, eq(MF + "GetIDString", target_id)),
            [
                emit("op_tf_pick_target|", MF + "GetIDString"),
                "TransferFormationPopup.SetSelectedRightFormation("
                "MilitaryFormation.AccessSelf)",
                "GetVariableSystem.Clear('transfer_formation_new_formation')",
                "GetVariableSystem.Clear(" + atom(right_flag) + ")",
            ],
            .18,
        ))
        pick_rows = b.run(
            context(actor(tag), ""),
            guard=guard, delay=.95, timeout=24,
            panels={TRANSFER: _patch(TRANSFER, TRANSFER_ANCHOR, pick)},
        )
        picked_row = any(
            str(row) == "op_tf_pick_target|" + target_id for row in pick_rows
        )
        picked = _tf_probe(b, tag, guard, "picked")
        expected_right_stage = "right_side_" + target_id
        right_units = (
            picked.get("right_combat") if service == "army"
            else picked.get("right_ships")
        )
        if (
            not picked_row
            or not picked.get("has_right")
            or picked.get("right_stage_id") != expected_right_stage
            or picked.get("global_new")
            or right_units != _units(destination)
        ):
            return _failure(
                "formation_transfer", target, _compact(before),
                "SetSelectedRightFormation did not bind the requested target",
                initial_popup=initial,
                picked_popup=picked,
                pick_rows=[str(row) for row in pick_rows],
            )
        moved, move_rows = _tf_move(b, tag, guard, percent, False)
        staged = _tf_probe(b, tag, guard, "staged")
        left_units = (
            staged.get("left_combat") if service == "army"
            else staged.get("left_ships")
        )
        right_units = (
            staged.get("right_combat") if service == "army"
            else staged.get("right_ships")
        )
        total_units = _units(source) + _units(destination)
        if (
            not moved
            or not staged.get("confirm_valid")
            or left_units <= 0
            or right_units <= _units(destination)
            or left_units + right_units != total_units
        ):
            return _failure(
                "formation_transfer", target, _compact(before),
                "MovePercentageRight did not stage a valid transfer",
                picked_popup=picked,
                staged_popup=staged,
                move_rows=[str(row) for row in move_rows],
            )
        called, mode, confirmation = _confirm_transfer(
            b, tag, guard, staged, right_stage, source_id
        )
        time.sleep(.25)
        after = _formations(b, tag, date)
        checked = _check_transfer(
            before, after, source_id, target_id, called
        )
        return _result(
            "formation_transfer", called, checked["verified"],
            target, _compact(before), _compact(after),
            service=checked["service"],
            source_before=source,
            target_before=destination,
            source_after=checked["source_after"],
            target_after=checked["target_after"],
            initial_popup=initial,
            picked_popup=picked,
            staged_popup=staged,
            confirm_mode=mode,
            confirm_info=confirmation,
            total_conserved=checked["total_conserved"],
            added=bool(checked["verified"]),
            detail=checked["detail"],
        )
    except Exception as exc:
        return _failure(
            "formation_transfer", target, _compact(before),
            f"{type(exc).__name__}: {exc}",
            right_stage=right_stage,
        )
    finally:
        if opened:
            _hide_transfer(b, tag, guard, right_stage)


# ---------------------------------------------------------------------------
# Naval invasion
# ---------------------------------------------------------------------------

def _invasion_scan(b, tag, date):
    """Enumerate invasions with target state and exact invading army/fleet models."""
    guard = gate(tag, date)
    war = state("op_iscan_war", guard, [emit("op_iscan|", _rawcat(
        "War.GetNameNoFormatting", "'|'",
        "Invasion.GetName", "'|'",
        "Invasion.GetInvaderCountry.GetNameNoFormatting", "'|'",
        "Invasion.GetInvadedCountry.GetNameNoFormatting", "'|'",
        "Invasion.GetTargetState.GetNameNoFormatting", "'|'",
        "ToString_int32(FixedPointToInt(Multiply_CFixedPoint("
        "Invasion.GetProgress,'(CFixedPoint)1000')))", "'|'",
        "ToString_int32(Invasion.GetPreparationDaysLeftRaw)", "'|'",
        "ToString_int32(FixedPointToInt(Multiply_CFixedPoint("
        "Invasion.GetLandingProgress,'(CFixedPoint)1000')))", "'|'",
        S("Invasion.HasEnded"), "'|'",
        S("Invasion.IsOnInvaderSide(Country.Self)"), "'|'",
        S("Invasion.IsValid"), "'|'",
        S("Invasion.IsNavalInvasion"), "'|'",
        S("Invasion.IsStalledDueToCommanderOrders"), "'|'",
        "ToString_int32(Invasion.GetNumInvadingArmies)", "'|'",
        "ToString_int32(Invasion.GetNumDefendingArmies)",
    ))], .14)
    key = _rawcat(
        "War.GetNameNoFormatting", "'|'",
        "Invasion.GetName", "'|'",
        "Invasion.GetTargetState.GetNameNoFormatting", "'|'",
        MF + "GetIDString", "'|'",
        MF + "GetNameNoFormatting",
    )
    army = model(
        "Invasion.GetInvadingArmies",
        state("op_iscan_army", guard, [emit("op_iscan_army|", key)], .14),
    )
    fleet = model(
        "Invasion.GetInvadingFleets",
        state("op_iscan_fleet", guard, [emit("op_iscan_fleet|", key)], .14),
    )
    body = model(
        "Country.AccessWars",
        model("War.GetInvasions", war + army + fleet),
    )
    rows = b.run(context(actor(tag), body), guard=guard, delay=1.15, timeout=28)
    out = {
        "invasions": [],
        "invading_armies": [],
        "invading_fleets": [],
        "raw": [str(row) for row in rows],
    }
    for row in rows:
        text = str(row)
        values = text.split("|")
        if text.startswith("op_iscan|") and len(values) == 16:
            out["invasions"].append({
                "war": values[1],
                "name": values[2],
                "invader": values[3],
                "invaded": values[4],
                "target_state": values[5],
                "progress_milli": int(values[6]),
                "prep_days_left": int(values[7]),
                "landing_progress_milli": int(values[8]),
                "ended": values[9] == "1",
                "on_invader_side": values[10] == "1",
                "valid": values[11] == "1",
                "is_naval_invasion": values[12] == "1",
                "stalled_commander_orders": values[13] == "1",
                "num_invading_armies": int(values[14]),
                "num_defending_armies": int(values[15]),
            })
        elif text.startswith("op_iscan_army|") and len(values) == 6:
            out["invading_armies"].append({
                "war": values[1],
                "invasion": values[2],
                "target_state": values[3],
                "id": values[4],
                "name": values[5],
            })
        elif text.startswith("op_iscan_fleet|") and len(values) == 6:
            out["invading_fleets"].append({
                "war": values[1],
                "invasion": values[2],
                "target_state": values[3],
                "id": values[4],
                "name": values[5],
            })
    return out


def _target_states(b, tag, date):
    guard = gate(tag, date)
    inner = state(
        "op_inv_target",
        and_(guard, "State.IsValidInvasionTarget"),
        [emit("op_inv_target_row|", _rawcat(
            "State.GetIDString", "'|'",
            "State.GetNameNoFormatting", "'|'",
            "Country.GetTagName",
        ))],
        .14,
    )
    country_states = context(
        "WarParticipant.GetCountry",
        model("Country.AccessStates", inner),
    )
    body = model(
        "Country.AccessWars",
        model("War.AccessAttackers", country_states)
        + model("War.AccessDefenders", country_states),
    )
    rows = b.run(context(actor(tag), body), guard=guard, delay=1.15, timeout=28)
    seen = {}
    for row in rows:
        text = str(row)
        if not text.startswith("op_inv_target_row|"):
            continue
        values = text[len("op_inv_target_row|"):].split("|", 2)
        if len(values) == 3 and values[0] and values[1]:
            seen.setdefault((values[0], values[1]), values[2])
    return [
        {"state_id": state_id, "state_name": name, "country": seen[(state_id, name)]}
        for state_id, name in sorted(
            seen,
            key=lambda item: (
                int(item[0]) if item[0].isdigit() else 10**12,
                item[1],
            ),
        )
    ]


def _state_action_model(guard, state_id, state_name, calls):
    action = state(
        "op_inv_state_action",
        and_(
            guard,
            eq("State.GetIDString", str(state_id)),
            eq("State.GetNameNoFormatting", str(state_name)),
            "State.IsValidInvasionTarget",
        ),
        calls,
        .18,
    )
    country_states = context(
        "WarParticipant.GetCountry",
        model("Country.AccessStates", action),
    )
    return model(
        "Country.AccessWars",
        model("War.AccessAttackers", country_states)
        + model("War.AccessDefenders", country_states),
    )


def _open_invasion_planner(b, tag, guard, state_id, state_name):
    calls = [
        emit("op_inv_open|", _rawcat(
            "State.GetIDString", "'|'",
            "State.GetNameNoFormatting", "'|'",
            "Country.GetTagName",
        )),
        "PopupManager.ShowInvasionPlannerPopup(State.Self)",
    ]
    rows = b.run(
        context(
            actor(tag),
            _state_action_model(guard, state_id, state_name, calls),
        ),
        guard=guard, delay=1.05, timeout=26,
    )
    expected = "op_inv_open|" + str(state_id) + "|" + str(state_name) + "|"
    return any(str(row).startswith(expected) for row in rows), rows


def _inv_probe(b, tag, guard, stage, extra=""):
    fields = _rawcat(
        S("InvasionPlannerPopup.CanNavalInvade"), "'|'",
        S("InvasionPlannerPopup.HasNavalInvasionContext"), "'|'",
        S("InvasionPlannerPopup.CanAddMoreArmies"), "'|'",
        S("InvasionPlannerPopup.HasSelectedNecessaryFormations"), "'|'",
        S("IsValid(InvasionPlannerPopup.StartInvasion)"), "'|'",
        S("ShouldAskConfirmation(InvasionPlannerPopup.StartInvasion)"), "'|'",
        "ToString_int32(GetDataModelSize(InvasionPlannerPopup.GetSelectedFleets))", "'|'",
        "ToString_int32(GetDataModelSize(InvasionPlannerPopup.GetSelectedArmies))", "'|'",
        "ToString_int32(InvasionPlannerPopup.GetSupplyShipPredictionTotal)", "'|'",
        "InvasionPlannerPopup.GetTravelTimeDesc",
    )
    body = state(
        "op_ip_state_" + stage,
        guard,
        [emit("op_ip_" + stage + "|", fields)],
        .15,
    )
    body += model(
        "InvasionPlannerPopup.GetSelectedFleets",
        state(
            "op_ip_sf_" + stage,
            guard,
            [emit("op_ip_sf|", MF + "GetIDString")],
            .12,
        ),
    )
    body += model(
        "InvasionPlannerPopup.GetSelectedArmies",
        state(
            "op_ip_sa_" + stage,
            guard,
            [emit("op_ip_sa|", MF + "GetIDString")],
            .12,
        ),
    )
    body += extra
    rows = b.run(
        context(actor(tag), ""),
        guard=guard, delay=1.0, timeout=26,
        panels={INVASION: _patch(INVASION, INVASION_ANCHOR, body)},
    )
    out = {"selected_fleets": [], "selected_armies": [], "raw": [str(row) for row in rows]}
    for row in rows:
        text = str(row)
        if text.startswith("op_ip_" + stage + "|"):
            values = text.split("|", 10)
            if len(values) == 11:
                out.update({
                    "can_naval_invade": values[1] == "1",
                    "has_naval_context": values[2] == "1",
                    "can_add_more_armies": values[3] == "1",
                    "necessary_formations": values[4] == "1",
                    "start_valid": values[5] == "1",
                    "ask_confirm": values[6] == "1",
                    "selected_fleet_count": int(values[7]),
                    "selected_army_count": int(values[8]),
                    "supply_ship_prediction": int(values[9]),
                    "travel_time": values[10],
                })
        elif text.startswith("op_ip_sf|"):
            out["selected_fleets"].append(text[len("op_ip_sf|"):])
        elif text.startswith("op_ip_sa|"):
            out["selected_armies"].append(text[len("op_ip_sa|"):])
        elif text.startswith("op_ip_srt|"):
            values = text.split("|")
            if len(values) == 5:
                out.setdefault("sorted_fleets", []).append({
                    "id": values[1],
                    "name": values[2],
                    "can_select": values[3] == "1",
                    "selected": values[4] == "1",
                })
    out["selected_fleets"] = sorted(set(out["selected_fleets"]))
    out["selected_armies"] = sorted(set(out["selected_armies"]))
    return out


def _inv_pack(formations, invasions):
    return {"formations": _compact(formations), "invasions": invasions}


def _execute_naval_invasion(b, tag, date, state_id, state_name, army_id, fleet_id):
    state_id, state_name = str(state_id), str(state_name)
    army_id, fleet_id = str(army_id), str(fleet_id)
    guard = gate(tag, date)
    before = _formations(b, tag, date)
    target = {
        "state_id": state_id,
        "state_name": state_name,
        "army_id": army_id,
        "fleet_id": fleet_id,
    }
    army_found = _find_formation(before, army_id)
    fleet_found = _find_formation(before, fleet_id)
    if army_found is None or army_found[0] != "army" or _units(army_found[1]) <= 0:
        return _failure(
            "naval_invasion", target, _inv_pack(before, {"invasions": []}),
            "army formation not found or empty",
        )
    if fleet_found is None or fleet_found[0] != "fleet" or _units(fleet_found[1]) <= 0:
        return _failure(
            "naval_invasion", target, _inv_pack(before, {"invasions": []}),
            "fleet formation not found or empty",
        )
    before_invasions = _invasion_scan(b, tag, date)
    before_pack = _inv_pack(before, before_invasions)
    if any(
        str(row.get("target_state")) == state_name and not row.get("ended")
        for row in before_invasions.get("invasions", ())
    ):
        return _failure(
            "naval_invasion", target, before_pack,
            "an unended invasion already targets this state",
            already_present=True,
        )
    targets = _target_states(b, tag, date)
    selected_state = _select_target_state(targets, state_id, state_name)
    if selected_state is None:
        return _failure(
            "naval_invasion", target, before_pack,
            "state_id and state_name do not identify one unique invasion target",
            target_candidates=targets,
        )
    ui = _ui_flags(b, tag, guard)
    if ui.get("any_interaction") or ui.get("list_interaction"):
        return _failure(
            "naval_invasion", target, before_pack,
            "another map interaction is already active", ui_before=ui,
        )
    opened = False
    try:
        opened, open_rows = _open_invasion_planner(
            b, tag, guard, state_id, state_name
        )
        if not opened:
            return _failure(
                "naval_invasion", target, before_pack,
                "PopupManager.ShowInvasionPlannerPopup did not dispatch for the target",
                open_rows=[str(row) for row in open_rows],
            )
        initial = _inv_probe(b, tag, guard, "initial")
        if not initial.get("can_naval_invade") or not initial.get("has_naval_context"):
            return _failure(
                "naval_invasion", target, before_pack,
                "target state did not expose a naval invasion planner context",
                planner=initial,
            )
        if initial.get("selected_fleets") == [fleet_id]:
            after_fleet = initial
            fleet_rows = []
        elif fleet_id in initial.get("selected_fleets", ()):
            return _failure(
                "naval_invasion", target, before_pack,
                "requested fleet is selected alongside another fleet",
                planner=initial,
            )
        else:
            pick_fleet = model(
                "InvasionPlannerPopup.GetSortedFleets",
                state("op_inv_pick_fleet", and_(
                    guard,
                    "InvasionPlannerPopup.HasNavalInvasionContext",
                    eq(MF + "GetIDString", fleet_id),
                    "InvasionPlannerPopup.CanMilitaryFormationBeSelected("
                    "MilitaryFormation.Self)",
                    "Not(InvasionPlannerPopup.IsMilitaryFormationSelected("
                    "MilitaryFormation.Self))",
                ), [
                    emit("op_inv_pick_fleet|", MF + "GetIDString"),
                    "InvasionPlannerPopup.OnSelectedFleet("
                    "MilitaryFormation.AccessSelf)",
                ], .18),
            )
            appended = _inv_probe(b, tag, guard, "after_fleet", pick_fleet)
            fleet_rows = appended.get("raw", [])
            after_fleet = appended
        if (
            after_fleet.get("selected_fleets") != [fleet_id]
            or after_fleet.get("selected_fleet_count") != 1
        ):
            return _failure(
                "naval_invasion", target, before_pack,
                "OnSelectedFleet did not bind the requested fleet uniquely",
                planner_initial=initial,
                planner_after_fleet=after_fleet,
                pick_fleet_rows=fleet_rows,
            )
        if after_fleet.get("selected_armies") == [army_id]:
            ready = after_fleet
            army_rows = []
        elif army_id in after_fleet.get("selected_armies", ()):
            return _failure(
                "naval_invasion", target, before_pack,
                "requested army is selected alongside another army",
                planner_after_fleet=after_fleet,
            )
        else:
            pick_army = model(
                "AccessPlayer.GetMilitaryFormationsArmy",
                state("op_inv_pick_army", and_(
                    guard,
                    eq(MF + "GetIDString", army_id),
                    "InvasionPlannerPopup.CanMilitaryFormationBeSelected("
                    "MilitaryFormation.Self)",
                    "Not(InvasionPlannerPopup.IsMilitaryFormationSelected("
                    "MilitaryFormation.Self))",
                ), [
                    emit("op_inv_pick_army|", MF + "GetIDString"),
                    "InvasionPlannerPopup.OnSelectedArmy("
                    "MilitaryFormation.AccessSelf)",
                ], .18),
            )
            appended = _inv_probe(b, tag, guard, "ready", pick_army)
            army_rows = appended.get("raw", [])
            ready = appended
        if (
            ready.get("selected_fleets") != [fleet_id]
            or ready.get("selected_armies") != [army_id]
            or ready.get("selected_fleet_count") != 1
            or ready.get("selected_army_count") != 1
            or not ready.get("start_valid")
        ):
            return _failure(
                "naval_invasion", target, before_pack,
                "InvasionPlannerPopup.StartInvasion was not valid after exact selections",
                planner_initial=initial,
                planner_after_fleet=after_fleet,
                planner_ready=ready,
                pick_army_rows=army_rows,
            )
        command = "InvasionPlannerPopup.StartInvasion"
        if not ready.get("ask_confirm"):
            submit = state("op_inv_submit", and_(
                guard,
                "InvasionPlannerPopup.HasNavalInvasionContext",
                "InvasionPlannerPopup.HasSelectedNecessaryFormations",
                "IsValid(" + command + ")",
                "Not(ShouldAskConfirmation(" + command + "))",
            ), [
                emit("op_inv_submit|", atom("1")),
                "Execute(" + command + ")",
                "PopupManager.HideInvasionPlannerPopup",
            ], .20)
            submit_rows = b.run(
                context(actor(tag), ""),
                guard=guard, delay=1.10, timeout=28,
                panels={INVASION: _patch(INVASION, INVASION_ANCHOR, submit)},
            )
            called = any(str(row) == "op_inv_submit|1" for row in submit_rows)
            confirmation = None
        else:
            ask = state("op_inv_ask", and_(
                guard,
                "InvasionPlannerPopup.HasNavalInvasionContext",
                "InvasionPlannerPopup.HasSelectedNecessaryFormations",
                "IsValid(" + command + ")",
                "ShouldAskConfirmation(" + command + ")",
                "Not(StringIsEmpty(GetDesc(" + command + ")))",
            ), [
                *_confirmation_set_calls(command),
                emit("op_inv_ask|", atom("1")),
                "PopupManager.AskConfirmation(" + command + ")",
                "PopupManager.HideInvasionPlannerPopup",
            ], .20)
            submit_rows = b.run(
                context(actor(tag), ""),
                guard=guard, delay=.95, timeout=26,
                panels={INVASION: _patch(INVASION, INVASION_ANCHOR, ask)},
            )
            asked = any(str(row) == "op_inv_ask|1" for row in submit_rows)
            called = False
            confirmation = None
            if asked:
                called, confirmation = _answer_confirmation(b, tag, guard)
            else:
                try:
                    _clear_confirmation_binding(b, tag, guard)
                except Exception:
                    pass
        time.sleep(.45)
        after_formations = _formations(b, tag, date)
        after_invasions = _invasion_scan(b, tag, date)
        after_pack = _inv_pack(after_formations, after_invasions)
        checked = _check_invasion(
            before_invasions, after_invasions,
            state_name, army_id, fleet_id, called,
        )
        return _result(
            "naval_invasion", called, checked["verified"],
            target, before_pack, after_pack,
            planner_initial=initial,
            planner_after_fleet=after_fleet,
            planner_ready=ready,
            pick_fleet_rows=fleet_rows,
            pick_army_rows=army_rows,
            submit_rows=[str(row) for row in submit_rows],
            confirmation_rows=confirmation,
            added_invasions=checked["added_keys"],
            removed_invasions=checked["removed_keys"],
            new_invasion=checked["new_invasion"],
            matching_invading_armies=checked["army_ids"],
            matching_invading_fleets=checked["fleet_ids"],
            paused_not_arrived=checked["preparing"],
            added=bool(checked["verified"]),
            detail=checked["detail"],
        )
    except Exception as exc:
        return _failure(
            "naval_invasion", target, before_pack,
            f"{type(exc).__name__}: {exc}",
        )
    finally:
        if opened:
            try:
                hide = state(
                    "op_inv_hide", guard,
                    ["PopupManager.HideInvasionPlannerPopup"], .14,
                )
                b.run(
                    context(actor(tag), hide),
                    guard=guard, delay=.60, timeout=15, report=False,
                )
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Scan and public dispatch
# ---------------------------------------------------------------------------

def scan(b, turn, seat):
    """Publish every currently offered operations choice and supporting status."""
    date, tag = turn.date, seat.tag
    guard = gate(tag, date)
    snapshot = _formations(b, tag, date)
    status = {
        "create": {"army": [], "fleet": []},
        "naval_invasion_targets": [],
        "existing_invasion_targets": [],
        "armies": [
            {
                "id": row["id"],
                "name": row["name"],
                "hq_valid": row["hq_valid"],
                "hq_name": row["hq_name"],
                "units": row["units"],
                "empty_shell": row["empty_shell"],
            }
            for row in snapshot["army"]
        ],
        "fleets": [
            {
                "id": row["id"],
                "name": row["name"],
                "hq_valid": row["hq_valid"],
                "hq_name": row["hq_name"],
                "units": row["units"],
                "empty_shell": row["empty_shell"],
                "mission_type": row["mission_type"],
                "num_sea_regions": row["num_sea_regions"],
            }
            for row in snapshot["fleet"]
        ],
    }
    seen = set(seat.choices)

    def add(kind, *args):
        args = tuple(str(value) for value in args)
        choice = Action(kind, args)
        if choice in seen:
            return
        seen.add(choice)
        seat.choices.append(choice)

    ui = _ui_flags(b, tag, guard)
    if ui.get("any_interaction") or ui.get("list_interaction"):
        status["create"]["skipped"] = "another map interaction is active"
    else:
        for service in ("army", "fleet"):
            try:
                opened, flags, options = _create_options(
                    b, tag, guard, service
                )
                status["create"][service] = {
                    "opened": opened,
                    "options": options,
                    "flags": flags,
                }
                counts = Counter(option["title"] for option in options)
                for option in options:
                    title = option["title"]
                    if not option["can_click"] or counts[title] != 1:
                        continue
                    try:
                        atom(title)
                    except ValueError:
                        continue
                    add("formation_create", service, title)
            except Exception as exc:
                status["create"][service] = {
                    "error": f"{type(exc).__name__}: {exc}"
                }
            finally:
                try:
                    _reset_ui(b, tag, guard)
                except Exception:
                    pass

    for service in ("army", "fleet"):
        rows = list(snapshot[service])
        for row in rows:
            if row["units"] >= 2:
                add("formation_split", row["id"], 50)
        for source in rows:
            if source["units"] < 2:
                continue
            for target in rows:
                if target["id"] != source["id"]:
                    add(
                        "formation_transfer",
                        source["id"], target["id"], 50,
                    )

    targets = _target_states(b, tag, date)
    invasions = _invasion_scan(b, tag, date)
    eligible, blocked = _eligible_invasion_targets(targets, invasions)
    status["naval_invasion_targets"] = eligible
    status["existing_invasion_targets"] = blocked
    armies = [row for row in snapshot["army"] if row["units"] > 0]
    fleets = [row for row in snapshot["fleet"] if row["units"] > 0]
    for target in eligible:
        for army in armies:
            for fleet in fleets:
                add(
                    "naval_invasion",
                    target["state_id"], target["state_name"],
                    army["id"], fleet["id"],
                )
    status["choice_counts"] = {
        kind: sum(1 for action in seat.choices if action.kind == kind)
        for kind in (
            "formation_create",
            "formation_split",
            "formation_transfer",
            "naval_invasion",
        )
    }
    seat.status["operations_controls"] = status


def _percent(value):
    if type(value) is bool:
        raise ValueError("percent must be between 1 and 99")
    if isinstance(value, float):
        if not value.is_integer():
            raise ValueError("percent must be between 1 and 99")
        number = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text.isdigit():
            raise ValueError("percent must be between 1 and 99")
        number = int(text)
    else:
        number = int(value)
    if not 1 <= number <= 99:
        raise ValueError("percent must be between 1 and 99")
    return number


def execute(b, tag, date, action):
    if action.kind not in KINDS:
        raise ValueError("unknown operations control " + action.kind)
    args = list(action.args)
    if action.kind == "formation_create":
        if len(args) != 2 or args[0] not in CREATE_METHODS:
            raise ValueError("formation_create expects (service, hq)")
        service, hq = str(args[0]), str(args[1])
        if not hq:
            raise ValueError("formation_create hq must not be empty")
        atom(hq)
        return _execute_create(b, tag, date, service, hq)
    if action.kind == "formation_split":
        if len(args) != 2:
            raise ValueError("formation_split expects (source_id, percent)")
        source_id = str(args[0])
        percent = _percent(args[1])
        if not source_id:
            raise ValueError("formation_split source_id must not be empty")
        return _execute_split(b, tag, date, source_id, percent)
    if action.kind == "formation_transfer":
        if len(args) != 3:
            raise ValueError(
                "formation_transfer expects (source_id, target_id, percent)"
            )
        source_id, target_id = str(args[0]), str(args[1])
        percent = _percent(args[2])
        if not source_id or not target_id or source_id == target_id:
            raise ValueError(
                "formation_transfer requires distinct non-empty source and target"
            )
        return _execute_transfer(
            b, tag, date, source_id, target_id, percent
        )
    if len(args) != 4:
        raise ValueError(
            "naval_invasion expects (state_id, state_name, army_id, fleet_id)"
        )
    state_id, state_name, army_id, fleet_id = (str(value) for value in args)
    if not state_id or not state_name or not army_id or not fleet_id:
        raise ValueError("naval_invasion arguments must be non-empty")
    atom(state_name)
    return _execute_naval_invasion(
        b, tag, date, state_id, state_name, army_id, fleet_id
    )


def group(action):
    if action.kind == "formation_create":
        return ("formation_create", *action.args)
    if action.kind in ("formation_split", "formation_transfer"):
        return ("formation", str(action.args[0]))
    if action.kind == "naval_invasion":
        return ("naval_invasion", str(action.args[0]))
    return None
