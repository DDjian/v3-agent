"""Country-targeted diplomatic play starts."""

from __future__ import annotations

from collections import defaultdict

from . import foreign_controls
from .actions import Action, local, local_country
from .engine import and_, atom, context, emit, model, state
from .foreign_controls import _bit, _cat, _eq_str, _rows

KINDS = frozenset({"play_start"})

_SCAN = "m5ps_scan"
_ONE = "m5ps_one"
_EXEC = "m5ps_exec"


def play_start(other_tag: str, country_id: int, region: str,
              play_name: str) -> Action:
    return Action("play_start",
                  (str(other_tag), int(country_id), str(region), str(play_name)))


def _command():
    return "DiplomaticPlayType.GetStartCommandCountry(GetPlayer.Self,Country.Self)"


def _body(other, cid, region, prefix, names=None):
    country, verified = foreign_controls._binding(other, cid, region)
    command = _command()
    guard = verified
    if names:
        guard = and_(guard, _eq_str("DiplomaticPlayType.GetName", names))
    text = _cat(
        atom(other), atom(str(cid)), atom(region),
        "DiplomaticPlayType.GetName", _bit("IsValid(" + command + ")"),
    )
    return context(country, model("Country.GetPotentialDiploPlays", state(
        prefix, guard, [emit(prefix + "|", text)], .10)))


def _parse(rows, prefix):
    out = []
    for value in _rows(rows, prefix + "|"):
        left, flag = value.rsplit("|", 1)
        p = left.split("|", 3)
        if len(p) != 4 or flag not in ("0", "1") or not p[3]:
            raise ValueError("bad diplomatic play start candidate")
        out.append((p[0], int(p[1]), p[2], p[3], flag == "1"))
    return out


def scan(b, turn, seat):
    y, m = map(int, turn.date.split(".")[:2])
    gate = local(seat.tag, y, m)
    body = ""
    targets = [(tag, value) for tag, value in sorted(
        foreign_controls._targets(turn).items())
               if tag != seat.tag]
    if not targets:
        return
    for other, (cid, region) in targets:
        body += _body(other, cid, region, _SCAN)
    rows = b.run(context(local_country(), body), gate, delay=1.10, timeout=30)
    grouped = defaultdict(list)
    for other, cid, region, name, valid in _parse(rows, _SCAN):
        grouped[(other, cid, region, name)].append(valid)
    seen = set()
    for (other, cid, region, name), flags in sorted(grouped.items()):
        key = (other, cid, region, name)
        if len(flags) == 1 and flags[0] and key not in seen:
            seen.add(key)
            seat.choices.append(play_start(other, cid, region, name))


def _candidates(b, tag, date, other, cid, region, name):
    y, m = map(int, date.split(".")[:2])
    gate = local(tag, y, m)
    body = _body(other, cid, region, _ONE, name)
    rows = b.run(context(local_country(), body), gate, delay=.80, timeout=18)
    return _parse(rows, _ONE)


def _result(args, called, verified, before, after, rejected=None):
    return {
        "kind": "play_start",
        "args": list(args),
        "called": bool(called),
        "verified": bool(verified),
        "before": before,
        "after": after,
        "rejected": rejected,
    }


def execute(b, tag, date, action):
    other, cid, region, name = action.args
    cid = int(cid)
    args = (other, cid, region, name)
    before = foreign_controls._read_plays(b, tag, *map(int, date.split(".")[:2]))
    found = _candidates(b, tag, date, other, cid, region, name)
    if len(found) > 1:
        return _result(args, False, False, before, before, "ambiguous_name")
    if len(found) != 1 or not found[0][4]:
        return _result(args, False, False, before, before, "unavailable")

    y, m = map(int, date.split(".")[:2])
    gate = local(tag, y, m)
    country, verified = foreign_controls._binding(other, cid, region)
    command = _command()
    guard = and_(
        verified,
        _eq_str("DiplomaticPlayType.GetName", name),
        "IsValid(" + command + ")",
    )
    body = context(country, model("Country.GetPotentialDiploPlays", state(
        _EXEC, guard,
        [emit(_EXEC + "|", atom("1")), "Execute(" + command + ")"],
        .10,
    )))
    rows = b.run(context(local_country(), body), gate, delay=.80, timeout=18)
    called = sum(value == _EXEC + "|1" for value in rows or ()) == 1
    after = foreign_controls._read_plays(b, tag, y, m)
    known = {row["fingerprint"] for row in before}
    fresh = [row for row in after if row["fingerprint"] not in known
             and row["initiator"] == tag and row["target_id"] == str(cid)
             and row["target"] == other]
    return _result(args, called, called and bool(fresh), before, after)


def group(action):
    if action.kind == "play_start":
        return ("play_start", str(action.args[0]))
    return None
