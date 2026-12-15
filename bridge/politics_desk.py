"""Victoria 3 1.15.3. Read the paused local player's politics panels, without selecting a law."""
from collections import Counter, defaultdict
from .engine import and_, atom, context, model
from .journal_desk import plain

_NAME = "GetNameNoFormatting"
_LAW = "Law." + _NAME
_GROUP = "InterestGroup." + _NAME
_INST = "Institution." + _NAME
_SUPPORTED = "Country.AccessLawsWithGovernmentOrMovementSupport"


def _join(*parts):
    if len(parts) == 1:
        return parts[0]
    if len(parts) > 4:
        return _join(_join(*parts[:3]), _join(*parts[3:]))
    return f"Concatenate{2*len(parts)-1}(" + ",'|',".join(parts) + ")"


def _i(expr):
    return "ToString_int32(" + expr + ")"


def _milli(expr):
    return _i(f"FixedPointToInt(Multiply_CFixedPoint({expr},'(CFixedPoint)1000'))")


def _bit(expr):
    return f"Select_CString({expr},'1','0')"


def politics_rows(record):
    """Append to catalogue_body's Country context. record supplies the existing seat/date/pause gate."""
    def row(key, *values, when="IsInGame"):
        return record("pol_" + key, _join(*values), and_("Country.IsLocalPlayer", when))

    def tip(key, name, field, when="IsInGame"):
        # engine.extract_rows retains multiline text only for terminated desk_help rows.
        value = f"Concatenate5('pol_{key}|',{name},'|',{field},'__AS_END__')"
        return record("desk_help", value, and_("Country.IsLocalPlayer", when))

    def size(table):
        return _i("GetDataModelSize(" + table + ")")

    groups = "Country.AccessAllInterestGroups"
    moves = "Country.AccessPoliticalMovements"
    tier = "Country.GetGovernmentLegitimacyLevel."
    body = row("head", "Country.GetIDString", tier + _NAME, _i("Country.GetGovernmentLegitimacy"),
               _milli("Country.GetTotalGovernmentClout"), _bit("Country.IsEnactingLaw"), size(groups), size(moves))
    body += row("election", "Country.GetNextElectionDate", _i("Country.GetDaysUntilElection"), when="Country.HasElections")
    body += row("free_days", _i("Country.GetRemainingDaysForFreeGovernmentReformRaw"),
                when="GreaterThan_int32(Country.GetRemainingDaysForFreeGovernmentReformRaw,'(int32)0')")
    body += tip("tier", "Country.GetIDString", tier + "GetEffects")
    body += tip("bureau", "Country.GetIDString", "Country.GetInstitutionInvestmentBureaucracyCostDesc")
    ig = "InterestGroup."
    own = ig + "GetCountry.IsLocalPlayer"
    group = row("ig", _GROUP, _milli(ig + "GetClout"), _i(ig + "GetApprovalValue"),
                *[_bit(ig + flag) for flag in ("IsInGovernment", "IsMarginal", "IsPowerful", "IsRevolutionary", "HasParty")],
                "ToString_int64(InterestGroup.GetNumRadicals)", when=own)
    group += row("party", _GROUP, ig + "GetParty." + _NAME, when=and_(own, ig + "HasParty"))
    body += model(groups, group)
    mv = "PoliticalMovement."
    body += model(moves, row("movement", mv + _NAME, _milli(mv + "GetSupport"), _milli(mv + "GetRadicalism"),
                             _milli(mv + "GetTargetRadicalism"), _bit(mv + "IsInsurrectionary"),
                             _bit(mv + "IsRevolutionary"), when=mv + "GetCountry.IsLocalPlayer"))

    levels = row("max", _INST, _i("Institution.GetMaxLevel"), when="Institution.GetCountry.IsLocalPlayer")
    for level in range(1, 6):
        arg = f"'(int32){level}'"
        ready = and_("Institution.GetCountry.IsLocalPlayer", f"IsValid(Institution.StartChangingLevelTo({arg}))",
                     f"Not(EqualTo_int32(Institution.GetInvestmentLevel,{arg}))",
                     f"Not(EqualTo_int32(Institution.GetTargetInvestmentLevel,{arg}))")
        levels += tip("level" + str(level), _INST, f"Institution.GetChangeLevelDesc({arg})", ready)
    body += model("Country.AccessInstitutions", levels)

    def effects(guard):
        return (tip("delta", _LAW, "Law.GetLawType.GetDeltaEffectDesc(GetPlayer.Self)", guard)
                + tip("effect", _LAW, "Law.GetTooltipNoRequirements", guard))

    local_law = "Law.GetCountry.IsLocalPlayer"
    valid = "IsValid(Law.StartEnacting)"
    ready = and_(local_law, valid, "Not(Law.IsActive)", "Not(Law.IsBeingEnacted)", "Law.GetActiveGroupLaw.IsValid")
    fields = [_LAW, "Law.GetActiveGroupLaw." + _NAME, _milli("Law.GetPercentPolStrApprove"),
              _milli("Law.GetPercentPolStrDisapprove"), _milli("Law.GetCheckpointSuccessChance"),
              _milli("Law.GetCheckpointStallChance"), _i("Law.GetCheckpointTotalDays"), _i("Law.PredictLegitimacyChangeToEnact")]
    yes, no, affected = "Law.AccessApprovingIGs", "Law.AccessDisapprovingIGs", "Law.GetAffectedMovementsFromStartEnact"
    candidates = row("bill", *fields, size(yes), size(no), size(affected), when=ready) + effects(ready)
    for source, key in ((yes, "for"), (no, "against")):
        candidates += model(source, row(key, _LAW, _GROUP, _i(ig + "GetApprovalValueIfEnacted(Law.GetLawType.Self)"),
            _bit(ig + "WillRadicalizeIfEnacted(Law.GetLawType.Self)"), when=and_(ready, own)))
    candidates += model(affected, row("start", _LAW, mv + _NAME,
        _milli("Law.GetRadicalismEffectOnMovementFromStartEnact(PoliticalMovement.Self)"),
        when=and_(ready, mv + "GetCountry.IsLocalPlayer")))
    blocked = and_(local_law, "Not(Country.IsEnactingLaw)", "Law.IsVisible", "Not(Law.IsActive)", "Not(" + valid + ")")
    candidates += tip("blocked", _LAW, "Law.GetLawType.GetBlockingRequirements(GetPlayer.Self)", blocked)
    body += model(_SUPPORTED, candidates)

    # A bill can lose its supporting coalition while in progress. Read it directly, outside the menu.
    current = and_("Country.IsEnactingLaw", local_law, "Law.IsBeingEnacted", "Law.GetActiveGroupLaw.IsValid")
    now = row("current", *fields, _i("Law.GetEnactmentPhase"), "Law.GetCountry.GetCustom(Law.GetCurrentEnactmentPhaseKey)",
              _i("Law.GetEnactmentSetbackCount"), _i("Country.GetMaxLawEnactmentSetbacks"), when=current)
    for key, expr in (("support", "GetIGsApproveList"), ("opposition", "GetIGsDisapproveList"),
                      ("success", "GetCheckpointSuccessBreakdown"), ("stall", "GetCheckpointStallBreakdown")):
        now += tip(key, _LAW, "Law." + expr, current)
    return body + context("Country.GetLawBeingEnacted", now + effects(current))


def _pct(value):
    return int(value) / 10


def _only(items):
    return items[0] if len(items) == 1 else None


def _legal_names(items):
    for label, n in Counter(items).items():
        try:
            atom(label)
        except ValueError:
            continue
        if n == 1:
            yield label


def politics_report(status, data):
    """Attach only own.politics after referee.seat_for checks row tags and live/save country ID."""
    if not data.get("pol_head"):
        return
    header, = data["pol_head"]
    seat, tier, legitimacy, clout, enacting, n_igs, n_moves = header.split("|")
    if (data["seat"] != [seat] or int(legitimacy) != status["legitimacy"]
            or enacting != str(int(bool(status.get("law"))))):
        raise ValueError("political snapshot does not match seat or current bill")
    tips = defaultdict(list)
    for line in data.get("desk_help", ()):
        if line.startswith("pol_"):
            kind, label, value = line[4:].split("|", 2)
            tips[kind, label].append(value)

    def tip(key, label=seat, cap=150):
        text = _only(tips[key, label])
        return plain(text, cap) if text else None

    def rows(key):
        return (s.split("|") for s in data.get("pol_" + key, ()))

    info = {"legitimacy_tier": tier, "government_clout_pct": _pct(clout)}
    for key, field in (("tier", "tier_effect"), ("bureau", "institution_bureaucracy")):
        if value := tip(key, cap=230):
            info[field] = value
    for day, left in rows("election"):
        info["next_election"] = [day, int(left)]
    if value := _only(data.get("pol_free_days", ())):
        info["free_reform_days"] = int(value)
    parties = defaultdict(list)
    for group, party in rows("party"):
        parties[group].append(party)
    groups, cabinet = {}, set()
    for group, power, approval, gov, marginal, powerful, revolt, affiliated, radicals in rows("ig"):
        if group in groups:
            raise ValueError("ambiguous political group")
        if gov == "1":
            cabinet.add(group)
        flags = "".join(word for bit, word in ((gov, "执政"), (marginal, "边缘"), (powerful, "强大"), (revolt, "革命")) if bit == "1")
        party = _only(parties[group]) if affiliated == "1" else "无党"
        groups[group] = [_pct(power), int(approval), party, flags, int(radicals)]
    if len(groups) != int(n_igs) or cabinet != set(status["government"]):
        raise ValueError("incomplete interest groups or different government")
    info["groups"] = dict(sorted(groups.items(), key=lambda item: -item[1][0]))
    movements = [[name, _pct(support), _pct(active), _pct(target), ("起义" if uprising == "1" else "") +
                  ("革命" if revolt == "1" else "")] for name, support, active, target, uprising, revolt in rows("movement")]
    if len(movements) == int(n_moves):
        info["movements"] = sorted(movements, key=lambda item: (-bool(item[4]), -item[2], -item[1], item[0]))
    info["guide"] = ("集团[权势%,支持度,党,状态,激进派人数]，运动[支持%,活跃%,目标活跃%,状态]。"
                     "立法共3阶段，概率仅指下一检查点。预演按当前内阁和税级，税法收入差额周期未注明，不能直接计入周结余。")
    institutions = {name for name, *_ in status["institutions"]}
    info["institution_max"] = {name: int(level) for name, level in rows("max") if name in institutions}
    levels = {}
    for n in range(1, 6):
        key = "level" + str(n)
        for name in sorted(set(data.get(key, ())) & institutions):
            text = tip(key, name, 135)
            if text:
                levels.setdefault(name, {})[str(n)] = text
    if levels:
        info["institution_level_effects"] = levels

    def preview(name, cap):
        if delta := tip("delta", name, cap):
            return "差值 " + delta
        if effect := tip("effect", name, cap):
            return "法案效果 " + effect
        return None

    if enacting == "1":
        active = _only(list(rows("current")))
        if active:
            name, old, yes, no, success, stall, days, legit, phase, phase_name, strikes, limit = active
            bill = info["in_progress"] = dict(name=name, replaces=old, phase=[int(phase) + 1, phase_name],
                setbacks=[int(strikes), int(limit)], clout_pct_for_against=[_pct(yes), _pct(no)],
                checkpoint_pct_success_stall=[_pct(success), _pct(stall)], checkpoint_interval_days=int(days),
                predicted_legitimacy_delta=int(legit), if_passed=preview(name, 310))
            for key, field in (("support", "for_if_passed"), ("opposition", "against_if_passed"),
                               ("success", "success_factors"), ("stall", "stall_factors")):
                if text := tip(key, name, 250):
                    bill[field] = text
        status["politics"] = info
        return

    names = set(_legal_names(data.get("law", ())))
    forecast = defaultdict(list)
    for key in ("for", "against", "start"):
        for name, *entry in rows(key):
            forecast[name, key].append(entry)
    def side(name, key, expected):
        entries = forecast[name, key]
        if (len(entries) != int(expected) or len({g for g, *_ in entries}) != len(entries)
                or any(g not in groups or radical not in ("0", "1") for g, _, radical in entries)):
            return None
        return " ".join(g + "→" + str(int(value)) + ("⚠" if radical == "1" else "")
                        for g, value, radical in sorted(entries, key=lambda row: (-groups[row[0]][0], row[0])))

    candidates = defaultdict(list)
    for name, *fields in rows("bill"):
        if name in names:
            candidates[name].append(fields)
    bills, start = [], {}
    for name in sorted(names):
        raw = _only(candidates[name])
        if not raw:
            continue
        old, yes, no, success, stall, days, legit, n_for, n_against, n_start = raw
        bills.append([name, old, _pct(yes), _pct(no), _pct(success), _pct(stall), int(days), int(legit),
                      side(name, "for", n_for), side(name, "against", n_against), preview(name, 86)])
        changes = forecast[name, "start"]
        if len(changes) != int(n_start):
            start[name] = None
        elif changes:
            start[name] = [[movement, _pct(value)] for movement, value in sorted(changes)]
    if names:
        info["candidate_columns"] = ("候选,取代,赞成权势%,反对权势%,单次成功%,停滞%,检查点间隔天,预计合法性变化,"
                                     "赞成换法集团→通过后支持度,反对换法集团→通过后支持度,通过后效果。⚠预计激进化，…为节选，空串表示无，null未知。")
        info["candidates"] = sorted(bills, key=lambda b: (-b[4], b[5], b[0]))
        missing = names - {bill[0] for bill in bills}
        if missing:
            info["missing_previews"] = sorted(missing)
    if start:
        info["on_start_movement_activism_delta_pp"] = start
    blocked = {name: text for kind, name in sorted(tips) if kind == "blocked" and name not in names
               and (text := tip(kind, name, 90))}
    if blocked:
        info["blocked_examples"] = dict(list(blocked.items())[:4])
    status["politics"] = info
