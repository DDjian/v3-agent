"""Victoria 3 1.15.3. Read one paused local cabinet's plays, wars and own army routes."""
import re

from .engine import model


INDEX = "ToString_int32(PdxGuiWidget.GetIndexInDataModel)"
ROLES = ("CommittedParticipant", "UndecidedParticipant", "Initiator", "Target",
         "InitiatorBacker", "TargetBacker", "InitiatorLeaning", "TargetLeaning")


def _bits(*tests):
    parts = [f"Select_CString({test},'1','0')" for test in tests]
    return f"Concatenate{len(parts)}(" + ",".join(parts) + ")"


def _roles(play):
    return _bits(*(play + "Is" + s + "(GetPlayer.Self)" for s in ROLES))


def front_rows(record):
    """Append inside the current local Country context. record supplies the seat and date guard."""
    from .staff import columns
    def row(key, *fields, when="IsInGame"):
        return record("fd_" + key, columns(*fields), when)
    def size(source):
        return "ToString_int32(GetDataModelSize(" + source + "))"
    plays, wars, armies = "Country.AccessActiveDiplomaticPlays", "Country.AccessWars", "Country.GetMilitaryFormationsArmy"
    body = row("counts", "Country.GetIDString", size(plays), size(wars), size(armies))
    p = "DiplomaticPlay."
    item = row("play", INDEX, p+"GetName", p+"GetInitiator.GetNameNoFormatting", p+"GetTarget.GetNameNoFormatting")
    item += row("phase", INDEX, p+"GetStartDate", p+"GetPhaseName", "ToString_int32("+p+"GetEscalation)")
    flags = _bits(p+"IsOnTheFence(GetPlayer.Self)", p+"HasEscalatedIntoWar", p+"IsInvolved(GetPlayer.Self)")
    item += row("role", INDEX, p+"GetInitiator.GetIDString", p+"GetTarget.GetIDString",
                "Concatenate("+_roles(p)+","+flags+")")
    body += model(plays, item)

    p = "War.GetDiplomaticPlay."
    war = row("war_id", INDEX, "War.GetNameNoFormatting", "War.GetStartDate",
              _bits(*("War.Is"+s+"(GetPlayer.Self)" for s in ("Participant", "Attacker", "Defender", "WarLeader"))))
    war += row("war_role", INDEX, p+"GetInitiator.GetIDString", p+"GetTarget.GetIDString", _roles(p))
    war += row("war_sides", INDEX, p+"GetInitiator.GetNameNoFormatting", p+"GetTarget.GetNameNoFormatting",
               size("War.AccessFronts"))
    # The index inside War.AccessFronts belongs to the child model. Carry the directed parent pair.
    front = row("line", p+"GetInitiator.GetIDString", p+"GetTarget.GetIDString",
                "ToString_uint32(Front.GetID)", "Front.GetNameNoFormatting")
    body += model(wars, war + model("War.AccessFronts", front))

    a = "MilitaryFormation."
    aid = a+"GetIDString"
    army = row("army", aid, a+"GetNameNoFormatting", _bits(a+"IsTraveling", a+"IsAwaitingTransport", a+"IsBeingTransported"))
    army += row("travel", aid, "ToString_int32("+a+"GetTravelDaysLeft)", when=a+"IsTraveling")
    for pos in ("Current", "Target"):
        h, f = a+"Get"+pos+"HQ.", a+"Get"+pos+"Front."
        army += row(pos+"HQ", aid, h+"GetName", when=h+"IsValid")
        army += row(pos+"Front", aid, "ToString_uint32("+f+"GetID)", f+"GetNameNoFormatting", when=f+"IsValid")
    return body + model(armies, army)


def _id(value):
    if not re.fullmatch(r"0|[1-9][0-9]{0,9}", value) or int(value) >= 0xffffffff:
        raise ValueError("bad live object ID")
    return value


def _flags(value, count):
    if len(value) != count or set(value) - {"0", "1"}:
        raise ValueError("incomplete live status")
    return tuple(c == "1" for c in value)


def _role(seat, first, second, mask):
    committed, undecided, initiator, target, back_i, back_t, lean_i, lean_t = _flags(mask, 8)
    if (_id(first) == _id(second) or (initiator, target) != (seat == first, seat == second)
            or (committed and undecided) or (initiator or back_i or lean_i) and (target or back_t or lean_t)):
        raise ValueError("reversed or inconsistent participation")
    role = next((s for ok, s in ((initiator,"发起国"), (target,"目标国"), (back_i,"支持发起方"),
                                (back_t,"支持目标方"), (lean_i,"倾向发起方"), (lean_t,"倾向目标方")) if ok), None)
    return role, committed, undecided


def front_report(status, data, army, clean):
    """Use after staff_report. The referee already checked every row's seat and the save ID."""
    def table(key, length, expected=None):
        entries = {}
        for raw in data.get("fd_"+key, ()):
            idx, *values = raw.split("|")
            if _id(idx) in entries or len(values) != length or not all(values):
                raise ValueError("duplicate or incomplete row " + key)
            entries[idx] = values
        if expected is not None and entries.keys() != expected:
            raise ValueError("missing or stale row " + key)
        return entries

    seat, = data["seat"]
    header, = data["fd_counts"]
    who, nplays, nwars, narmies = header.split("|")
    if _id(who) != seat or len(army) != int(narmies):
        raise ValueError("wrong local seat or army list")
    def slots(size):
        return {str(i) for i in range(int(size))}
    names = table("play", 3, slots(nplays))
    phases = table("phase", 3, names.keys())
    roles = table("role", 3, names.keys())
    plays = []
    for idx in sorted(names, key=int):
        name, source, destination = map(clean, names[idx])
        start, phase, escalation = phases[idx]
        first, second, bits = roles[idx]
        role, committed, undecided = _role(seat, first, second, bits[:8])
        fence, escalated, involved = _flags(bits[8:], 3)
        if not role:
            role = "观望" if fence else "未决定" if undecided else "仅涉及" if involved else "未表态"
        plays.append(dict(name=name, initiator=source, target=destination, start=clean(start), phase=clean(phase),
                          escalation=int(escalation), role=role, committed=committed, undecided=undecided,
                          war_started=escalated))
    war_ids = table("war_id", 3, slots(nwars))
    sides = table("war_sides", 3, war_ids.keys())
    war_roles = table("war_role", 3, war_ids.keys())
    lines, counts, wars = {}, {}, {}
    for idx in sorted(war_ids, key=int):
        name, start, flags = war_ids[idx]
        participant, attacker, defender, leader = _flags(flags, 4)
        first, second, mask = war_roles[idx]
        role, _, _ = _role(seat, first, second, mask)
        source, destination, count = sides[idx]
        key = first, second
        if key in wars or not participant or attacker == defender:
            raise ValueError("ambiguous war or side")
        counts[key] = int(count)
        wars[key] = dict(name=clean(name), start=clean(start), initiator=clean(source), target=clean(destination),
                         role=role, side="进攻方" if attacker else "防守方", leader=leader, fronts=[])
    for raw in sorted(data.get("fd_line", ())):
        first, second, fid, name = raw.split("|")
        key = first, second
        if key not in wars or _id(fid) in lines:
            raise ValueError("stale or reversed front")
        lines[fid] = dict(name=clean(name), own_present=[], own_target=[])
        wars[key]["fronts"].append(lines[fid])
    if any(len(wars[k]["fronts"]) != n for k, n in counts.items()):
        raise ValueError("incomplete front list")

    forces = table("army", 2, army.keys())
    travel = table("travel", 1)
    places = {}
    for pos in ("Current", "Target"):
        hq, fronts = table(pos+"HQ", 1), table(pos+"Front", 2)
        if (hq.keys() | fronts.keys()) - forces.keys():
            raise ValueError("foreign or stale formation")
        places[pos] = {k: clean(v[0]) for k, v in hq.items()}
        for aid, (fid, label) in fronts.items():
            if fid not in lines or lines[fid]["name"] != clean(label):
                raise ValueError("stale formation front")
            lines[fid]["own_present" if pos == "Current" else "own_target"].append(clean(army[aid]))
            places[pos][aid] = clean(label)
    routes = []
    for aid in sorted(forces, key=int):
        name, flags = forces[aid]
        moving, waiting, transported = _flags(flags, 3)
        if clean(army[aid]) != clean(name) or moving != (aid in travel):
            raise ValueError("stale army or missing travel time")
        routes.append(dict(name=clean(name), current=places["Current"].get(aid), target=places["Target"].get(aid),
                           traveling=moving, waiting_transport=waiting, transported=transported,
                           days_left=int(travel[aid][0]) if moving else None))
    if travel.keys() - forces.keys():
        raise ValueError("foreign or stale travel row")
    status["diplomacy"]["play_status"] = plays
    status["military"].update(war_roles=list(wars.values()), routes=routes)
