"""M4 controls: decrees, ownership, companies, movements and country formation.

The command and data-model names in this module come from Victoria 3 1.15.3
GUI files.  Scans only publish targets that the game currently accepts.  Every
mutation is followed by a fresh read; a command marker alone is never reported
as a verified change.
"""
from __future__ import annotations

from .actions import Action, local
from .engine import actor, and_, atom, context, emit, model, state


KINDS = frozenset({
    "decree_add", "decree_remove",
    "privatize_on", "privatize_off", "nationalize_building",
    "company_establish", "company_disband",
    "company_charter_grant", "company_charter_revoke",
    "movement_bolster", "movement_suppress",
    "movement_stop_bolster", "movement_stop_suppress",
    "form_country",
})

COMPANIES_PANEL = "companies_panel.gui"
COMPANIES_ITEM_ANCHOR = "type potential_company_item = flowcontainer {"


def _cat(*fields):
    parts = list(fields)
    while len(parts) > 1:
        parts = [
            "Concatenate(" + parts[i] + "," + parts[i + 1] + ")"
            if i + 1 < len(parts) else parts[i]
            for i in range(0, len(parts), 2)
        ]
    return parts[0]


def _bit(expr):
    return "Select_CString(" + expr + ",'1','0')"


# Some models export only a localized name. Match it within this seat and scan.
def _eq(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def _rows(rows, prefix):
    return [row[len(prefix):] for row in rows if row.startswith(prefix)]


def _marker(rows, marker):
    return any(row == marker or row.startswith(marker + "|") for row in rows)


def _result(kind, called, verified, target, before, after, **extra):
    out = {
        "kind": kind,
        "called": bool(called),
        "verified": None if verified is None else bool(verified),
        "target": target,
        "before": before,
        "after": after,
    }
    if not called and "reason" not in extra:
        out["reason"] = "command was not dispatched in the live game state"
    elif called and verified is False and "reason" not in extra:
        out["reason"] = "command was dispatched but live readback did not confirm it"
    out.update(extra)
    return out


def _failure(kind, target, before, reason, **extra):
    return _result(kind, False, False, target, before, before, reason=reason, **extra)


def _milli(expr):
    return (
        "ToString_int32(FixedPointToInt(Multiply_CFixedPoint("
        + expr + ",'(CFixedPoint)1000')))"
    )


def _nat_command(levels):
    if type(levels) is not int or levels <= 0:
        raise ValueError("nationalize levels must be a positive integer")
    return f"Building.NationalizeBuildingLevels('(int32){levels}')"


def _nat_mask_range(start, end):
    if start < 1 or end < start:
        raise ValueError("invalid nationalize scan range")
    return _cat(*(_bit(f"IsValid({_nat_command(n)})")
                  for n in range(start, end + 1)))


def _nat_probe(level):
    if level is None:
        return "'0'"
    return _bit(f"IsValid({_nat_command(level)})")


def _nationalize_max_level(turn, tag):
    seats = getattr(turn, "seats", None)
    if not callable(seats):
        return 0
    seat = seats().get(tag)
    if not seat:
        return 0
    owner = seat[0]
    facilities = getattr(turn, "facilities", None) or {}
    levels = []
    for row in facilities.values():
        if len(row) > 4 and row[0] == owner:
            level = int(row[4])
            if level > 0:
                levels.append(level)
    return max(levels, default=0)


def _safe_charter():
    """Only charters handled by Company.ToggleCharter in company_panel.gui."""
    return "Not(Or(CompanyCharterType.IsTargettingRegions,CompanyCharterType.IsTargettingBuildings))"


def _charter_active():
    return (
        "Or("
        "And(CompanyCharterType.IsTradeCharter,Company.HasAnyTradeCharterActive),"
        "Or(And(CompanyCharterType.IsInvestmentCharter,Company.HasAnyInvestmentCharterActive),"
        "And(CompanyCharterType.IsIndustryCharter,Company.HasAnyIndustryCharterActive)))"
    )


def _companies_panel_patch(item_state):
    """Put one CompanyType probe inside the stock companies-panel item template."""
    from . import config
    if config.GAME is None:
        return None
    path = config.GAME / "gui" / COMPANIES_PANEL
    if not path.is_file():
        return None
    source = path.read_text("utf-8-sig")
    if source.count(COMPANIES_ITEM_ANCHOR) != 1:
        raise RuntimeError("companies panel anchor is not unique")
    probe = "widget = {\n  size = { 1 1 }\n" + item_state + "\n}"
    return source.replace(
        COMPANIES_ITEM_ANCHOR,
        COMPANIES_ITEM_ANCHOR + "\n" + probe,
        1,
    )


def _companies_panel_controls(gate, close_after=1.15):
    opening = state(
        "m4_company_panel_open",
        and_(gate, "Not(InformationPanelBar.IsPanelOpen('companies'))"),
        ["InformationPanelBar.OpenPanel('companies')"],
        .04,
    )
    closing = state(
        "m4_company_panel_close",
        and_(gate, "InformationPanelBar.IsPanelOpen('companies')"),
        ["InformationPanelBar.ClosePanel"],
        close_after,
    )
    return opening, closing


# ---------------------------------------------------------------------------
# live reads
# ---------------------------------------------------------------------------

def _decree_read(b, tag, y, m, state_id=None, decree_key=None):
    gate = local(tag, y, m)
    value_guard = gate
    if state_id is not None:
        value_guard = and_(value_guard, _eq("State.GetIDString", state_id))
    active = model(
        "State.AccessDecrees",
        state(
            "m4_r_dec_active",
            value_guard,
            [emit("m4_r_dec_active|", _cat(
                "State.GetIDString", "'|'", "Decree.GetType.GetNameNoFormatting"))],
            .06,
        ),
    )
    available = model(
        "State.GetPotentialDecrees",
        state(
            "m4_r_dec_available",
            and_(value_guard, "IsValid(DecreeType.GetSetCommand(State.Self))"),
            [emit("m4_r_dec_available|", _cat(
                "State.GetIDString", "'|'", "DecreeType.GetNameNoFormatting"))],
            .06,
        ),
    )
    removable = model(
        "State.AccessDecrees",
        state(
            "m4_r_dec_removable",
            and_(value_guard, "IsValid(Decree.GetRemoveCommand)"),
            [emit("m4_r_dec_removable|", _cat(
                "State.GetIDString", "'|'", "Decree.GetType.GetNameNoFormatting"))],
            .06,
        ),
    )
    body = model("Country.AccessStates", active + available + removable)
    rows = b.run(context(actor(tag), body), gate, delay=.9, timeout=30)
    result = {}
    for value in _rows(rows, "m4_r_dec_active|"):
        sid, key = value.split("|", 1)
        if state_id is None or sid == state_id:
            result.setdefault(sid, {"active": set(), "available": set(), "removable": set()})
            result[sid]["active"].add(key)
    for value in _rows(rows, "m4_r_dec_available|"):
        sid, key = value.split("|", 1)
        if state_id is None or sid == state_id:
            result.setdefault(sid, {"active": set(), "available": set(), "removable": set()})
            result[sid]["available"].add(key)
    for value in _rows(rows, "m4_r_dec_removable|"):
        sid, key = value.split("|", 1)
        if state_id is None or sid == state_id:
            result.setdefault(sid, {"active": set(), "available": set(), "removable": set()})
            result[sid]["removable"].add(key)
    if decree_key is not None:
        target = {"active": False, "available": False, "removable": False}
        for row in result.values():
            target["active"] |= decree_key in row["active"]
            target["available"] |= decree_key in row["available"]
            target["removable"] |= decree_key in row["removable"]
        return target
    return {
        sid: {key: sorted(value) for key, value in row.items()}
        for sid, row in result.items()
    }


def _ownership_read(b, tag, y, m, building_id=None, nationalize_level=None):
    gate = local(tag, y, m)
    if building_id is not None:
        gate = and_(gate, _eq("Building.GetIDString", building_id))
    building = state(
        "m4_r_building",
        gate,
        [emit("m4_r_building|", _cat(
            "Building.GetIDString", "'|'",
            "Building.GetBuildingType.GetKey", "'|'",
            "Building.GetState.GetNameNoFormatting", "'|'",
            f"ToString_int32(Building.GetExpansionLevel)", "'|'",
            _bit("Building.CanBePrivatized"), "'|'",
            _bit("IsValid(Building.TogglePrivatization)"), "'|'",
            "'0'", "'|'", _nat_probe(nationalize_level)))],
        .12,
    )
    owners = model(
        "Building.GetBuildingOwnerships",
        state(
            "m4_r_building_owner",
            gate,
            [emit("m4_r_building_owner|", _cat(
                "Building.GetIDString", "'|'",
                "ToString_int32(BuildingOwnership.GetLevel)", "'|'",
                _bit("BuildingOwnership.IsCountryOwned")))],
            .12,
        ),
    )
    body = model("Country.AccessStates", model("State.AccessBuildings", building + owners))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=1.2, timeout=30)
    private_levels = {}
    for value in _rows(rows, "m4_r_building_owner|"):
        bid, levels, country_owned = value.split("|", 2)
        if building_id is None or bid == building_id:
            private_levels[bid] = private_levels.get(bid, 0) + (
                0 if country_owned == "1" else int(levels)
            )
    out = {}
    for value in _rows(rows, "m4_r_building|"):
        fields = value.split("|")
        if len(fields) not in (7, 8):
            raise ValueError("bad M4 building scan row")
        bid, kind, sid, levels, privatized, can_toggle, mask = fields[:7]
        if building_id is not None and bid != building_id:
            continue
        valid = [i + 1 for i, flag in enumerate(mask) if flag == "1"]
        probe = fields[7] == "1" if len(fields) == 8 else None
        request_valid = None
        if nationalize_level is not None:
            request_valid = (
                nationalize_level <= int(levels)
                and nationalize_level <= private_levels.get(bid, 0)
                and (probe if probe is not None else nationalize_level in valid)
            )
        out[bid] = {
            "building_id": bid,
            "building_type": kind,
            "state_id": sid,
            "levels": int(levels),
            "private_levels": private_levels.get(bid, 0),
            "privatized": privatized == "1",
            "can_privatize_on": privatized == "0" and can_toggle == "1",
            "can_privatize_off": privatized == "1" and can_toggle == "1",
            "nationalize_level_checked": nationalize_level,
            "nationalize_level_valid": request_valid,
        }
    return out.get(building_id) if building_id is not None else out


def _companies_read(b, tag, y, m):
    gate = local(tag, y, m)
    create = "GetPlayer.CreateCompany(CompanyType.Self)"
    slots = state(
        "m4_r_company_slots",
        gate,
        [emit("m4_r_company_slots|", _cat(
            "ToString_int32(GetPlayer.GetNumCompanies)", "'|'",
            "ToString_int32(GetPlayer.GetMaxNumCompanies)"))],
        .08,
    )
    available = state(
        "m4_r_company_available",
        and_(gate, f"IsValid({create})"),
        [emit("m4_r_company_available|", _cat(
            "CompanyType.GetKey", "'|'", "CompanyType.GetNameNoFormatting"))],
        .12,
    )
    companies = context(
        "Company.GetCompanyType",
        state(
            "m4_r_company",
            and_(gate, "Company.GetCountry.IsLocalPlayer"),
            [emit("m4_r_company|", _cat(
                "Company.GetCompanyType.GetKey", "'|'",
                "Company.GetNameNoFormatting", "'|'",
                _bit("IsValid(GetPlayer.RemoveCompany(CompanyType.Self))")))],
            .12,
        ),
    )
    charters = model(
        "GetCompanyCharterTypes",
        state(
            "m4_r_company_charter",
            and_(gate, "Company.GetCountry.IsLocalPlayer", _safe_charter()),
            [emit("m4_r_company_charter|", _cat(
                "Company.GetCompanyType.GetKey", "'|'",
                "CompanyCharterType.GetNameNoFormatting", "'|'",
                "CompanyCharterType.GetNameNoFormatting", "'|'",
                _bit(_charter_active()),
                "'|'",
                _bit("IsValid(Company.ToggleCharter(CompanyCharterType.Self))")))],
            .12,
        ),
    )
    established = slots + model("AccessPlayer.GetCompanies", companies + charters)
    panel = _companies_panel_patch(available)
    if panel is None:
        rows = b.run(
            context(actor(tag), model("CompaniesPanel.GetFilteredCompanyTypes", available)
                    + established),
            gate,
            delay=1.1,
            timeout=30,
        )
    else:
        opening, closing = _companies_panel_controls(gate)
        rows = b.run(
            context(actor(tag), established) + opening + closing,
            gate,
            delay=1.75,
            timeout=30,
            panels={COMPANIES_PANEL: panel},
        )
    slot_rows = _rows(rows, "m4_r_company_slots|")
    slot_info = None
    if slot_rows:
        used, maximum = map(int, slot_rows[-1].split("|", 1))
        slot_info = {"used": used, "max": maximum, "free": maximum - used}
    output = {"slots": slot_info, "available": [], "established": []}
    for value in _rows(rows, "m4_r_company_available|"):
        key, name = value.split("|", 1)
        output["available"].append({"key": key, "name": name})
    by_id = {}
    for value in _rows(rows, "m4_r_company|"):
        key, name, can_disband = value.split("|", 2)
        row = {
            "id": key,
            "key": key,
            "name": name,
            "can_disband": can_disband == "1",
            "charters": [],
        }
        output["established"].append(row)
        by_id[key] = row
    for value in _rows(rows, "m4_r_company_charter|"):
        company_id, key, name, active, toggle_valid = value.split("|", 4)
        row = by_id.get(company_id)
        if row is None:
            continue
        active = active == "1"
        valid = toggle_valid == "1"
        row["charters"].append({
            "key": key,
            "name": name,
            "active": active,
            "can_grant": not active and valid,
            "can_revoke": active and valid,
        })
    output["available"].sort(key=lambda row: (row["key"], row["name"]))
    output["established"].sort(key=lambda row: (row["id"], row["name"]))
    for company in output["established"]:
        company["charters"].sort(key=lambda row: (row["key"], row["name"]))
    return output


def _movements_read(b, tag, y, m):
    gate = local(tag, y, m)
    rows = b.run(
        context(actor(tag), model(
            "Country.AccessPoliticalMovements",
            state(
                "m4_r_movement",
                and_(gate, "PoliticalMovement.GetCountry.IsLocalPlayer"),
                [emit("m4_r_movement|", _cat(
                    "PoliticalMovement.GetNameNoFormatting", "'|'",
                    "PoliticalMovement.GetNameNoFormatting", "'|'",
                    _milli("PoliticalMovement.GetSupport"), "'|'",
                    _milli("PoliticalMovement.GetRadicalism"), "'|'",
                    _bit("PoliticalMovement.IsBolstered"), "'|'",
                    _bit("PoliticalMovement.IsSuppressed"), "'|'",
                    _bit("IsValid(PoliticalMovement.ToggleBolstering)"), "'|'",
                    _bit("IsValid(PoliticalMovement.ToggleSuppression)")))],
                .12,
            ),
        )),
        gate,
        delay=1.0,
        timeout=30,
    )
    output = []
    for value in _rows(rows, "m4_r_movement|"):
        fields = value.split("|")
        if len(fields) != 8:
            raise ValueError("bad M4 movement scan row")
        mid, name, support, radicalism, bolstered, suppressed, bolster_valid, suppress_valid = fields
        bolstered = bolstered == "1"
        suppressed = suppressed == "1"
        bolster_valid = bolster_valid == "1"
        suppress_valid = suppress_valid == "1"
        output.append({
            "id": mid,
            "name": name,
            "support": int(support),
            "radicalism": int(radicalism),
            "supportable": not bolstered and bolster_valid,
            "suppressible": not suppressed and suppress_valid,
            "bolstered": bolstered,
            "suppressed": suppressed,
            "can_stop_bolster": bolstered and bolster_valid,
            "can_stop_suppress": suppressed and suppress_valid,
        })
    output.sort(key=lambda row: (row["id"], row["name"]))
    return output


def _formations_read(b, tag, y, m, formation_id=None):
    gate = local(tag, y, m)
    formation_guard = gate
    if formation_id is not None:
        formation_guard = and_(
            formation_guard,
            _eq("CountryFormation.GetName", formation_id),
        )
    formation_key = "CountryFormation.GetName"
    formation = state(
        "m4_r_formation",
        formation_guard,
        [emit("m4_r_formation|", _cat(
            formation_key, "'|'",
            _bit("IsValid(CountryFormation.FormCountry(GetPlayer))"), "'|'",
            _bit("CountryFormation.IsSupportingAnyCandidate(GetPlayer)"), "'|'",
            _bit("Not(CountryFormation.IsCandidateForFormation(GetPlayer))")))],
        .12,
    )
    candidates = model(
        "CountryFormation.AccessFormationCandidates",
        state(
            "m4_r_formation_candidate",
            and_(gate,
                 "Not(CountryFormation.IsCandidateForFormation(GetPlayer))",
                 "Not(CountryFormation.IsSupportingCandidate(GetPlayer, Country.Self))",
                 "IsValid(CountryFormation.SupportCandidate(GetPlayer, Country.Self))"),
            [emit("m4_r_formation_candidate|", _cat(
                formation_key, "'|'",
                "Country.GetIDString", "'|'",
                "Country.GetNameNoFormatting"))],
            .12,
        )
        + state(
            "m4_r_formation_supported",
            and_(gate,
                 "CountryFormation.IsSupportingCandidate(GetPlayer, Country.Self)"),
            [emit("m4_r_formation_supported|", _cat(
                formation_key, "'|'", "Country.GetIDString"))],
            .12,
        ),
    )
    rows = b.run(
        context(actor(tag), model(
            "AccessPlayer.AccessFormableCountries",
            formation + candidates,
        )),
        gate,
        delay=1.0,
        timeout=30,
    )
    by_id = {}
    for value in _rows(rows, "m4_r_formation|"):
        fid, direct, supported, can_be_candidate = value.split("|", 3)
        if formation_id is not None and fid != formation_id:
            continue
        by_id[fid] = {
            "id": fid,
            "name": fid,
            "available": direct == "1",
            "supported": supported == "1",
            "can_support": False,
            "can_form": direct == "1",
            "is_candidate": can_be_candidate == "1",
            "support_candidates": [],
            "supported_candidate_id": None,
        }
    for value in _rows(rows, "m4_r_formation_candidate|"):
        fid, cid, name = value.split("|", 2)
        if formation_id is not None and fid != formation_id:
            continue
        row = by_id.get(fid)
        if row is None:
            continue
        row["support_candidates"].append({"id": cid, "name": name})
        row["can_support"] = True
        row["available"] = True
    for value in _rows(rows, "m4_r_formation_supported|"):
        fid, cid = value.split("|", 1)
        if formation_id is not None and fid != formation_id:
            continue
        row = by_id.get(fid)
        if row is not None:
            row["supported_candidate_id"] = cid
    for row in by_id.values():
        row["support_candidates"].sort(key=lambda item: (item["id"], item["name"]))
    return by_id.get(formation_id) if formation_id is not None else [
        by_id[key] for key in sorted(by_id)
    ]


# ---------------------------------------------------------------------------
# scan
# ---------------------------------------------------------------------------

def scan(b, turn, seat):
    tag = seat.tag
    y, m = map(int, turn.date.split(".")[:2])
    gate = local(tag, y, m)

    decree = model(
        "Country.AccessStates",
        state(
            "m4_s_state",
            gate,
            [emit("m4_s_state|", _cat(
                "State.GetIDString", "'|'", "State.GetNameNoFormatting"))],
            .08,
        )
        + model(
            "State.AccessDecrees",
            state(
                "m4_s_decree_active",
                gate,
                [emit("m4_s_decree_active|", _cat(
                    "State.GetIDString", "'|'", "Decree.GetType.GetNameNoFormatting", "'|'",
                    _bit("IsValid(Decree.GetRemoveCommand)")))],
                .08,
            ),
        )
        + model(
            "State.GetPotentialDecrees",
            state(
                "m4_s_decree_available",
                gate,
                [emit("m4_s_decree_available|", _cat(
                    "State.GetIDString", "'|'", "DecreeType.GetNameNoFormatting", "'|'",
                    _bit("IsValid(DecreeType.GetSetCommand(State.Self))")))],
                .08,
            ),
        ),
    )

    building = state(
        "m4_s_building",
        gate,
        [emit("m4_s_building|", _cat(
            "Building.GetIDString", "'|'",
            "Building.GetBuildingType.GetKey", "'|'",
            "Building.GetState.GetNameNoFormatting", "'|'",
            "ToString_int32(Building.GetExpansionLevel)", "'|'",
            _bit("Building.CanBePrivatized"), "'|'",
            _bit("IsValid(Building.TogglePrivatization)")))],
        .10,
    )
    nat_chunks = ""
    nat_max = _nationalize_max_level(turn, tag)
    n = 1
    while n <= nat_max:
        end = min(n + 15, nat_max)
        nat_chunks += state(
            f"m4_s_nat_mask_{n}",
            gate,
            [emit("m4_s_nat_mask|", _cat(
                "Building.GetIDString", "'|'", atom(str(n)), "'|'",
                _nat_mask_range(n, end)))],
            .08,
        )
        n = end + 1
    owners = model(
        "Building.GetBuildingOwnerships",
        state(
            "m4_s_building_owner",
            gate,
            [emit("m4_s_building_owner|", _cat(
                "Building.GetIDString", "'|'",
                "ToString_int32(BuildingOwnership.GetLevel)", "'|'",
                _bit("BuildingOwnership.IsCountryOwned")))],
            .10,
        ),
    )
    ownership = model("Country.AccessStates", model(
        "State.AccessBuildings", building + nat_chunks + owners,
    ))

    create = "GetPlayer.CreateCompany(CompanyType.Self)"
    company_slots = state(
        "m4_s_company_slots",
        gate,
        [emit("m4_s_company_slots|", _cat(
            "ToString_int32(GetPlayer.GetNumCompanies)", "'|'",
            "ToString_int32(GetPlayer.GetMaxNumCompanies)"))],
        .08,
    )
    company_available = state(
        "m4_s_company_available",
        and_(gate, f"IsValid({create})"),
        [emit("m4_s_company_available|", _cat(
            "CompanyType.GetKey", "'|'", "CompanyType.GetNameNoFormatting"))],
        .10,
    )
    established = company_slots + model(
        "AccessPlayer.GetCompanies",
        context(
            "Company.GetCompanyType",
            state(
                "m4_s_company",
                and_(gate, "Company.GetCountry.IsLocalPlayer"),
                [emit("m4_s_company|", _cat(
                    "Company.GetCompanyType.GetKey", "'|'",
                    "Company.GetNameNoFormatting", "'|'",
                    _bit("IsValid(GetPlayer.RemoveCompany(CompanyType.Self))")))],
                .10,
            ),
        )
        + model(
            "GetCompanyCharterTypes",
            state(
                "m4_s_charter",
                and_(gate, "Company.GetCountry.IsLocalPlayer", _safe_charter()),
                [emit("m4_s_charter|", _cat(
                    "Company.GetCompanyType.GetKey", "'|'",
                    "CompanyCharterType.GetNameNoFormatting", "'|'",
                    "CompanyCharterType.GetNameNoFormatting", "'|'",
                    _bit(_charter_active()),
                    "'|'",
                    _bit("IsValid(Company.ToggleCharter(CompanyCharterType.Self))")))],
                .10,
            ),
        ),
    )

    movement = model(
        "Country.AccessPoliticalMovements",
        state(
            "m4_s_movement",
            and_(gate, "PoliticalMovement.GetCountry.IsLocalPlayer"),
            [emit("m4_s_movement|", _cat(
                "PoliticalMovement.GetNameNoFormatting", "'|'",
                "PoliticalMovement.GetNameNoFormatting", "'|'",
                _milli("PoliticalMovement.GetSupport"), "'|'",
                _milli("PoliticalMovement.GetRadicalism"), "'|'",
                _bit("PoliticalMovement.IsBolstered"), "'|'",
                _bit("PoliticalMovement.IsSuppressed"), "'|'",
                _bit("IsValid(PoliticalMovement.ToggleBolstering)"), "'|'",
                _bit("IsValid(PoliticalMovement.ToggleSuppression)")))],
            .10,
        ),
    )

    formation_key = "CountryFormation.GetName"
    formation = model(
        "AccessPlayer.AccessFormableCountries",
        state(
            "m4_s_formation",
            gate,
            [emit("m4_s_formation|", _cat(
                formation_key, "'|'",
                _bit("IsValid(CountryFormation.FormCountry(GetPlayer))"), "'|'",
                _bit("CountryFormation.IsSupportingAnyCandidate(GetPlayer)"), "'|'",
                _bit("Not(CountryFormation.IsCandidateForFormation(GetPlayer))")))],
            .10,
        )
        + model(
            "CountryFormation.AccessFormationCandidates",
            state(
                "m4_s_formation_candidate",
                and_(gate,
                     "Not(CountryFormation.IsCandidateForFormation(GetPlayer))",
                     "Not(CountryFormation.IsSupportingCandidate(GetPlayer, Country.Self))",
                     "IsValid(CountryFormation.SupportCandidate(GetPlayer, Country.Self))"),
                [emit("m4_s_formation_candidate|", _cat(
                    formation_key, "'|'", "Country.GetIDString", "'|'",
                    "Country.GetNameNoFormatting"))],
                .10,
            ),
        ),
    )

    panel = _companies_panel_patch(company_available)
    if panel is None:
        company = model("CompaniesPanel.GetFilteredCompanyTypes", company_available)
        rows = b.run(
            context(actor(tag), decree + ownership + company + established
                    + movement + formation),
            gate,
            delay=1.5,
            timeout=45,
        )
    else:
        opening, closing = _companies_panel_controls(gate)
        rows = b.run(
            context(actor(tag), decree + ownership + established + movement + formation)
            + opening + closing,
            gate,
            delay=1.75,
            timeout=45,
            panels={COMPANIES_PANEL: panel},
        )

    state_names = {}
    for value in _rows(rows, "m4_s_state|"):
        sid, name = value.split("|", 1)
        state_names[sid] = name
    decrees = {}
    for sid in state_names:
        decrees[sid] = {
            "state_id": sid,
            "state_name": state_names[sid],
            "active": [],
            "available": [],
            "removable": [],
        }
    state_ids_by_name = {name: sid for sid, name in state_names.items()}
    facility_states = {}
    owner = (getattr(turn, "seats", lambda: {})().get(tag) or (None,))[0]
    for bid, row in (getattr(turn, "facilities", None) or {}).items():
        if len(row) > 3 and row[0] == owner:
            facility_states[str(bid)] = str(row[2])
    for value in _rows(rows, "m4_s_decree_active|"):
        sid, key, removable = value.split("|", 2)
        row = decrees.setdefault(sid, {
            "state_id": sid, "state_name": state_names.get(sid, sid),
            "active": [], "available": [], "removable": [],
        })
        if key not in row["active"]:
            row["active"].append(key)
        if removable == "1" and key not in row["removable"]:
            row["removable"].append(key)
            seat.choices.append(Action("decree_remove", (sid, key)))
    for value in _rows(rows, "m4_s_decree_available|"):
        sid, key, valid = value.split("|", 2)
        if valid != "1":
            continue
        row = decrees.setdefault(sid, {
            "state_id": sid, "state_name": state_names.get(sid, sid),
            "active": [], "available": [], "removable": [],
        })
        if key not in row["available"]:
            row["available"].append(key)
            seat.choices.append(Action("decree_add", (sid, key)))
    for row in decrees.values():
        row["active"].sort()
        row["available"].sort()
        row["removable"].sort()
    seat.status["state_decrees"] = [decrees[key] for key in sorted(decrees)]

    private_levels = {}
    for value in _rows(rows, "m4_s_building_owner|"):
        bid, levels, country_owned = value.split("|", 2)
        private_levels[bid] = private_levels.get(bid, 0) + (
            0 if country_owned == "1" else int(levels)
        )
    buildings = []
    nat_chunks_by_building = {}
    for value in _rows(rows, "m4_s_nat_mask|"):
        bid, start, bits = value.split("|", 2)
        if not start.isdecimal() or not bits or set(bits) - {"0", "1"}:
            raise ValueError("bad M4 nationalization scan row")
        nat_chunks_by_building.setdefault(bid, []).append((int(start), bits))
    for value in _rows(rows, "m4_s_building|"):
        fields = value.split("|")
        if len(fields) != 6:
            raise ValueError("bad M4 building scan row")
        bid, kind, building_state, levels, privatized, can_toggle = fields
        sid = facility_states.get(bid) or state_ids_by_name.get(building_state, building_state)
        real_levels = int(levels)
        private = private_levels.get(bid, 0)
        valid_levels = sorted({
            start + index
            for start, bits in nat_chunks_by_building.get(bid, ())
            for index, flag in enumerate(bits)
            if flag == "1" and start + index <= real_levels
            and start + index <= private
        })
        row = {
            "building_id": bid,
            "building_type": kind,
            "state_id": sid,
            "levels": real_levels,
            "privatized": privatized == "1",
            "can_privatize_on": privatized == "0" and can_toggle == "1",
            "can_privatize_off": privatized == "1" and can_toggle == "1",
            "can_nationalize_levels": max(valid_levels, default=0),
            "_private_levels": private_levels.get(bid, 0),
        }
        buildings.append(row)
        if row["can_privatize_on"]:
            seat.choices.append(Action("privatize_on", (bid,)))
        if row["can_privatize_off"]:
            seat.choices.append(Action("privatize_off", (bid,)))
        for levels_ in valid_levels:
            seat.choices.append(Action("nationalize_building", (bid, levels_)))
    buildings.sort(key=lambda row: (row["building_id"], row["building_type"]))
    seat.status["building_ownership"] = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in buildings
    ]

    slot_rows = _rows(rows, "m4_s_company_slots|")
    slot_info = None
    if slot_rows:
        used, maximum = map(int, slot_rows[-1].split("|", 1))
        slot_info = {"used": used, "max": maximum, "free": maximum - used}
    companies = {"slots": slot_info, "available": [], "established": []}
    for value in _rows(rows, "m4_s_company_available|"):
        key, name = value.split("|", 1)
        companies["available"].append({"key": key, "name": name})
        seat.choices.append(Action("company_establish", (key,)))
    company_by_id = {}
    for value in _rows(rows, "m4_s_company|"):
        key, name, can_disband = value.split("|", 2)
        row = {
            "id": key,
            "key": key,
            "name": name,
            "can_disband": can_disband == "1",
            "charters": [],
        }
        companies["established"].append(row)
        company_by_id[key] = row
        if can_disband == "1":
            seat.choices.append(Action("company_disband", (key,)))
    for value in _rows(rows, "m4_s_charter|"):
        company_id, key, name, active, toggle_valid = value.split("|", 4)
        company = company_by_id.get(company_id)
        if company is None:
            continue
        active = active == "1"
        valid = toggle_valid == "1"
        row = {
            "key": key,
            "name": name,
            "active": active,
            "can_grant": not active and valid,
            "can_revoke": active and valid,
        }
        company["charters"].append(row)
        if row["can_grant"]:
            seat.choices.append(Action("company_charter_grant", (company_id, key)))
        if row["can_revoke"]:
            seat.choices.append(Action("company_charter_revoke", (company_id, key)))
    companies["available"].sort(key=lambda row: (row["key"], row["name"]))
    companies["established"].sort(key=lambda row: (row["id"], row["name"]))
    for company in companies["established"]:
        company["charters"].sort(key=lambda row: (row["key"], row["name"]))
    seat.status["companies"] = companies

    movements = []
    for value in _rows(rows, "m4_s_movement|"):
        fields = value.split("|")
        if len(fields) != 8:
            raise ValueError("bad M4 movement scan row")
        mid, name, support, radicalism, bolstered, suppressed, bolster_valid, suppress_valid = fields
        bolstered = bolstered == "1"
        suppressed = suppressed == "1"
        bolster_valid = bolster_valid == "1"
        suppress_valid = suppress_valid == "1"
        row = {
            "id": mid,
            "name": name,
            "support": int(support),
            "radicalism": int(radicalism),
            "supportable": not bolstered and bolster_valid,
            "suppressible": not suppressed and suppress_valid,
            "bolstered": bolstered,
            "suppressed": suppressed,
        }
        movements.append(row)
        if row["supportable"]:
            seat.choices.append(Action("movement_bolster", (mid,)))
        if row["suppressible"]:
            seat.choices.append(Action("movement_suppress", (mid,)))
        if bolstered and bolster_valid:
            seat.choices.append(Action("movement_stop_bolster", (mid,)))
        if suppressed and suppress_valid:
            seat.choices.append(Action("movement_stop_suppress", (mid,)))
    movements.sort(key=lambda row: (row["id"], row["name"]))
    seat.status["political_movements"] = movements

    formations = {}
    for value in _rows(rows, "m4_s_formation|"):
        fid, direct, supported, can_be_candidate = value.split("|", 3)
        formations[fid] = {
            "id": fid,
            "name": fid,
            "available": direct == "1",
            "supported": supported == "1",
            "can_support": False,
            "support_candidates": [],
            "_can_form": direct == "1",
            "_is_candidate": can_be_candidate == "1",
        }
    for value in _rows(rows, "m4_s_formation_candidate|"):
        fid, cid, name = value.split("|", 2)
        row = formations.get(fid)
        if row is None:
            continue
        row["support_candidates"].append({"id": cid, "name": name})
        row["can_support"] = True
        row["available"] = True
    for row in formations.values():
        row["support_candidates"].sort(key=lambda item: (item["id"], item["name"]))
        direct = row.pop("_can_form")
        row.pop("_is_candidate")
        if direct:
            seat.choices.append(Action("form_country", (row["id"],)))
        for candidate in row["support_candidates"]:
            seat.choices.append(Action(
                "form_country", (row["id"], candidate["id"])))
    seat.status["country_formations"] = [
        formations[key] for key in sorted(formations)
    ]

    if len(seat.choices) != len(set(seat.choices)):
        raise ValueError("Duplicate M4 action in scan")


# ---------------------------------------------------------------------------
# execution
# ---------------------------------------------------------------------------

def _execute_decree(b, tag, y, m, kind, args):
    if len(args) != 2:
        return _failure(kind, list(args), None, "expected state_id and decree_key")
    sid, key = map(str, args)
    target = {"state_id": sid, "decree_key": key}
    before = _decree_read(b, tag, y, m, sid, key)
    add = kind == "decree_add"
    if add:
        command = "DecreeType.GetSetCommand(State.Self)"
        usable = before["available"] and "IsValid(" + command + ")"
        inner = model("State.GetPotentialDecrees", state(
            "m4_x_decree",
            and_(local(tag, y, m), _eq("State.GetIDString", sid),
                 _eq("DecreeType.GetNameNoFormatting", key), usable),
            [emit("m4_x_decree_done|", atom(sid + "|" + key)),
             "Execute(" + command + ")"],
            .10,
        ))
    else:
        command = "Decree.GetRemoveCommand"
        usable = before["removable"] and "IsValid(" + command + ")"
        inner = model("State.AccessDecrees", state(
            "m4_x_decree",
            and_(local(tag, y, m), _eq("State.GetIDString", sid),
                 _eq("Decree.GetType.GetNameNoFormatting", key), usable),
            [emit("m4_x_decree_done|", atom(sid + "|" + key)),
             "Execute(" + command + ")"],
            .10,
        ))
    if not usable:
        return _failure(kind, target, before, "command is not valid in the current state")
    body = model("Country.AccessStates", inner)
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    called = _marker(rows, "m4_x_decree_done|" + sid + "|" + key)
    after = _decree_read(b, tag, y, m, sid, key)
    verified = called and after["active"] == add
    return _result(kind, called, verified, target, before, after)


def _execute_privatize(b, tag, y, m, kind, args):
    if len(args) != 1:
        return _failure(kind, list(args), None, "expected building_id")
    bid = str(args[0])
    target = {"building_id": bid}
    before = _ownership_read(b, tag, y, m, bid)
    if before is None:
        return _failure(kind, target, None, "building not found for current seat")
    desired = kind == "privatize_on"
    allowed = before["can_privatize_on"] if desired else before["can_privatize_off"]
    if not allowed:
        return _failure(kind, target, before, "privatization toggle is not valid")
    guard = and_(
        local(tag, y, m),
        _eq("Building.GetIDString", bid),
        "Building.CanBePrivatized" if not desired else "Not(Building.CanBePrivatized)",
        "IsValid(Building.TogglePrivatization)",
    )
    body = model("Country.AccessStates", model("State.AccessBuildings", state(
        "m4_x_privatize",
        guard,
        [emit("m4_x_privatize_done|", atom(bid)),
         "Execute(Building.TogglePrivatization)"],
        .12,
    )))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    called = _marker(rows, "m4_x_privatize_done|" + bid)
    after = _ownership_read(b, tag, y, m, bid)
    verified = called and after is not None and after["privatized"] == desired
    return _result(kind, called, verified, target, before, after)


def _execute_nationalize(b, tag, y, m, args):
    kind = "nationalize_building"
    if len(args) != 2:
        return _failure(kind, list(args), None, "expected building_id and positive levels")
    bid = str(args[0])
    levels = args[1]
    if type(levels) is not int or levels <= 0:
        return _failure(kind, list(args), None, "levels must be a positive integer")
    target = {"building_id": bid, "levels": levels}
    before = _ownership_read(b, tag, y, m, bid, nationalize_level=levels)
    if before is None:
        return _failure(kind, target, None, "building not found for current seat")
    command = _nat_command(levels)
    guard = and_(
        local(tag, y, m),
        _eq("Building.GetIDString", bid),
        f"IsValid({command})",
    )
    body = model("Country.AccessStates", model("State.AccessBuildings", state(
        "m4_x_nationalize",
        guard,
        [emit("m4_x_nationalize_done|", atom(bid + "|" + str(levels))),
         f"Execute({command})"],
        .12,
    )))
    if not before["nationalize_level_valid"]:
        return _failure(kind, target, before, "nationalization level is not valid")
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    called = _marker(rows, "m4_x_nationalize_done|" + bid + "|" + str(levels))
    after = _ownership_read(b, tag, y, m, bid, nationalize_level=levels)
    verified = called and after is not None and (
        after["private_levels"] == before["private_levels"] - levels
    )
    return _result(kind, called, verified, target, before, after)


def _company_snapshot(companies, company_id):
    for row in companies["established"]:
        if row["id"] == company_id:
            return {
                "present": True,
                "key": row["key"],
                "name": row["name"],
                "charters": {item["key"]: item["active"] for item in row["charters"]},
            }
    return {"present": False}


def _execute_company(b, tag, y, m, kind, args):
    if kind == "company_establish":
        if len(args) != 1:
            return _failure(kind, list(args), None, "expected company_type_key")
        key = str(args[0])
        target = {"company_type_key": key}
        before = _companies_read(b, tag, y, m)
        available = any(row["key"] == key for row in before["available"])
        if not available:
            return _failure(kind, target, before, "company type is not valid to establish")
        command = "GetPlayer.CreateCompany(CompanyType.Self)"
        create_state = state(
            "m4_x_company_create",
            and_(local(tag, y, m), _eq("CompanyType.GetKey", key),
                 f"IsValid({command})"),
            [emit("m4_x_company_done|", atom("create|" + key)),
             f"Execute({command})"],
            .12,
        )
        gate = local(tag, y, m)
        panel = _companies_panel_patch(create_state)
        if panel is None:
            inner = model("CompaniesPanel.GetFilteredCompanyTypes", create_state)
            rows = b.run(context(actor(tag), inner), gate, delay=.8, timeout=24)
        else:
            opening, closing = _companies_panel_controls(gate)
            rows = b.run(
                opening + closing,
                gate,
                delay=1.75,
                timeout=24,
                panels={COMPANIES_PANEL: panel},
            )
        called = _marker(rows, "m4_x_company_done|create|" + key)
        after = _companies_read(b, tag, y, m)
        verified = called and any(
            row["key"] == key for row in after["established"]
        )
        return _result(kind, called, verified, target, before, after)

    if kind == "company_disband":
        if len(args) != 1:
            return _failure(kind, list(args), None, "expected company_id")
        company_id = str(args[0])
        target = {"company_id": company_id}
        before_all = _companies_read(b, tag, y, m)
        before = _company_snapshot(before_all, company_id)
        if not before["present"]:
            return _failure(kind, target, {"present": False}, "company not found for current seat")
        command = "GetPlayer.RemoveCompany(CompanyType.Self)"
        inner = model("AccessPlayer.GetCompanies", context(
            "Company.GetCompanyType",
            state(
                "m4_x_company_remove",
                and_(local(tag, y, m),
                     _eq("CompanyType.GetKey", company_id),
                     f"IsValid({command})"),
                [emit("m4_x_company_done|", atom("remove|" + company_id)),
                 f"Execute({command})"],
                .12,
            ),
        ))
        rows = b.run(context(actor(tag), inner), local(tag, y, m), delay=.8, timeout=24)
        called = _marker(rows, "m4_x_company_done|remove|" + company_id)
        after_all = _companies_read(b, tag, y, m)
        after = _company_snapshot(after_all, company_id)
        verified = called and not after["present"]
        return _result(kind, called, verified, target, before, after)

    if len(args) != 2:
        return _failure(kind, list(args), None, "expected company_id and charter_key")
    company_id, charter_key = map(str, args)
    target = {"company_id": company_id, "charter_key": charter_key}
    before_all = _companies_read(b, tag, y, m)
    before = _company_snapshot(before_all, company_id)
    if not before["present"] or charter_key not in before["charters"]:
        return _failure(kind, target, before, "charter target not found")
    grant = kind == "company_charter_grant"
    active = before["charters"][charter_key]
    if active == grant:
        return _failure(kind, target, before, "charter is already in the requested state")
    state_guard = f"Not({_charter_active()})" if grant else _charter_active()
    command = "Company.ToggleCharter(CompanyCharterType.Self)"
    body = model("AccessPlayer.GetCompanies", model(
        "GetCompanyCharterTypes",
        state(
            "m4_x_charter",
            and_(local(tag, y, m),
                 _eq("Company.GetCompanyType.GetKey", company_id),
                 _eq("CompanyCharterType.GetNameNoFormatting", charter_key),
                 _safe_charter(),
                 state_guard, f"IsValid({command})"),
            [emit("m4_x_company_done|", atom(
                kind + "|" + company_id + "|" + charter_key)),
             f"Execute({command})"],
            .12,
        ),
    ))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    marker = "m4_x_company_done|" + kind + "|" + company_id + "|" + charter_key
    called = _marker(rows, marker)
    after_all = _companies_read(b, tag, y, m)
    after = _company_snapshot(after_all, company_id)
    verified = called and (
        after["present"] and after["charters"].get(charter_key) == grant
    )
    return _result(kind, called, verified, target, before, after)


def _movement_snapshot(movements, movement_id):
    for row in movements:
        if row["id"] == movement_id:
            return {
                "present": True,
                "supportable": row["supportable"],
                "suppressible": row["suppressible"],
                "bolstered": row["bolstered"],
                "suppressed": row["suppressed"],
            }
    return {"present": False}


def _execute_movement(b, tag, y, m, kind, args):
    if len(args) != 1:
        return _failure(kind, list(args), None, "expected movement_id")
    movement_id = str(args[0])
    target = {"movement_id": movement_id}
    before_all = _movements_read(b, tag, y, m)
    before = _movement_snapshot(before_all, movement_id)
    if not before["present"]:
        return _failure(kind, target, before, "movement not found for current seat")
    command = (
        "PoliticalMovement.ToggleSuppression"
        if kind in ("movement_suppress", "movement_stop_suppress")
        else "PoliticalMovement.ToggleBolstering"
    )
    if kind == "movement_bolster":
        needed = "Not(PoliticalMovement.IsBolstered)"
        expected = ("bolstered", True)
    elif kind == "movement_stop_bolster":
        needed = "PoliticalMovement.IsBolstered"
        expected = ("bolstered", False)
    elif kind == "movement_suppress":
        needed = "Not(PoliticalMovement.IsSuppressed)"
        expected = ("suppressed", True)
    else:
        needed = "PoliticalMovement.IsSuppressed"
        expected = ("suppressed", False)
    body = model("Country.AccessPoliticalMovements", state(
        "m4_x_movement",
        and_(local(tag, y, m), _eq("PoliticalMovement.GetNameNoFormatting", movement_id),
             needed, f"IsValid({command})"),
        [emit("m4_x_movement_done|", atom(movement_id + "|" + kind)),
         f"Execute({command})"],
        .12,
    ))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    called = _marker(rows, "m4_x_movement_done|" + movement_id + "|" + kind)
    after_all = _movements_read(b, tag, y, m)
    after = _movement_snapshot(after_all, movement_id)
    verified = called and after["present"] and after[expected[0]] == expected[1]
    return _result(kind, called, verified, target, before, after)


def _formation_snapshot(formations, formation_id):
    if isinstance(formations, list):
        row = next((item for item in formations if item["id"] == formation_id), None)
    else:
        row = formations.get(formation_id)
    if row is None:
        return {"present": False}
    return {
        "present": True,
        "available": row["available"],
        "supported": row["supported"],
        "can_support": row["can_support"],
        "can_form": row["can_form"],
        "support_candidates": list(row["support_candidates"]),
        "supported_candidate_id": row.get("supported_candidate_id"),
    }


def _execute_formation(b, tag, y, m, args):
    kind = "form_country"
    if len(args) not in (1, 2):
        return _failure(
            kind, list(args), None,
            "expected formation_id and optional candidate_id",
        )
    formation_id = str(args[0])
    candidate_id = str(args[1]) if len(args) == 2 else None
    target = {"formation_id": formation_id}
    if candidate_id is not None:
        target["candidate_id"] = candidate_id
    before_all = _formations_read(b, tag, y, m)
    before = _formation_snapshot(before_all, formation_id)
    if not before["present"]:
        return _failure(kind, target, before, "country formation not found")

    if candidate_id is None:
        if not before["can_form"]:
            return _failure(
                kind, target, before,
                "country formation is not directly formable; specify candidate_id",
                candidates=before["support_candidates"],
            )
        command = "CountryFormation.FormCountry(GetPlayer)"
        body = model("AccessPlayer.AccessFormableCountries", state(
            "m4_x_formation",
            and_(local(tag, y, m),
                 _eq("CountryFormation.GetName", formation_id),
                 f"IsValid({command})"),
            [emit("m4_x_formation_done|", atom("form|" + formation_id)),
             f"Execute({command})"],
            .12,
        ))
        rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
        called = _marker(rows, "m4_x_formation_done|form|" + formation_id)
        after_all = _formations_read(b, tag, y, m)
        after = _formation_snapshot(after_all, formation_id)
        verified = called and not after["present"]
        return _result(kind, called, verified, target, before, after)

    candidates = before["support_candidates"]
    if candidate_id not in {item["id"] for item in candidates}:
        return _failure(
            kind, target, before,
            "candidate_id is not a currently valid support target",
            candidates=candidates,
        )
    command = "CountryFormation.SupportCandidate(GetPlayer, Country.Self)"
    candidate_guard = and_(
        local(tag, y, m),
        _eq("CountryFormation.GetName", formation_id),
        _eq("Country.GetIDString", candidate_id),
        "Not(CountryFormation.IsSupportingCandidate(GetPlayer, Country.Self))",
        f"IsValid({command})",
    )
    body = model("AccessPlayer.AccessFormableCountries", model(
        "CountryFormation.AccessFormationCandidates",
        state(
            "m4_x_formation_support",
            candidate_guard,
            [emit("m4_x_formation_done|", atom(
                "support|" + formation_id + "|" + candidate_id)),
             f"Execute({command})"],
            .12,
        ),
    ))
    rows = b.run(context(actor(tag), body), local(tag, y, m), delay=.8, timeout=24)
    marker = "m4_x_formation_done|support|" + formation_id + "|" + candidate_id
    called = _marker(rows, marker)
    after_all = _formations_read(b, tag, y, m)
    after = _formation_snapshot(after_all, formation_id)
    verified = (
        called
        and after["present"]
        and after.get("supported_candidate_id") == candidate_id
    )
    return _result(kind, called, verified, target, before, after,
                   action="support_candidate")


def execute(b, tag, date, action):
    if action.kind not in KINDS:
        raise ValueError("unknown M4 control " + action.kind)
    y, m = map(int, date.split(".")[:2])
    categories = {
        "decree_add": ("decree", "decree_remove"),
        "decree_remove": ("decree", "decree_add"),
        "privatize_on": ("privatize", "privatize_off"),
        "privatize_off": ("privatize", "privatize_on"),
        "nationalize_building": ("nationalize",),
        "company_establish": ("company-establish",),
        "company_disband": ("company-disband",),
        "company_charter_grant": ("company-charter",),
        "company_charter_revoke": ("company-charter",),
        "movement_bolster": ("movement",),
        "movement_suppress": ("movement",),
        "movement_stop_bolster": ("movement",),
        "movement_stop_suppress": ("movement",),
        "form_country": ("country-formation",),
    }
    group_name = categories[action.kind][0]
    if group_name == "decree":
        return _execute_decree(b, tag, y, m, action.kind, action.args)
    if group_name == "privatize":
        return _execute_privatize(b, tag, y, m, action.kind, action.args)
    if group_name == "nationalize":
        return _execute_nationalize(b, tag, y, m, action.args)
    if group_name in ("company-establish", "company-disband", "company-charter"):
        return _execute_company(b, tag, y, m, action.kind, action.args)
    if group_name == "movement":
        return _execute_movement(b, tag, y, m, action.kind, action.args)
    return _execute_formation(b, tag, y, m, action.args)


def group(action):
    kind, args = action.kind, action.args
    if kind in ("decree_add", "decree_remove"):
        return ("decree", args[0], args[1]) if len(args) >= 2 else ("decree",)
    if kind in ("privatize_on", "privatize_off", "nationalize_building"):
        return ("building_ownership", args[0]) if args else ("building_ownership",)
    if kind == "company_establish":
        return ("company_establish", args[0]) if args else ("company_establish",)
    if kind in ("company_disband", "company_charter_grant", "company_charter_revoke"):
        return ("company", args[0]) if args else ("company",)
    if kind.startswith("movement_"):
        return ("movement", args[0]) if args else ("movement",)
    if kind == "form_country":
        return ("country_formation", args[0]) if args else ("country_formation",)
    return None


_executors = {kind: execute for kind in KINDS}
