"""Local diplomatic menu. Keep country IDs, regions and live quotes inside the referee."""
from collections import Counter
import re

from .engine import TAGS, actor, and_, atom, context

PUBLIC_TAGS = tuple("GBR FRA PRU AUS RUS USA SPA BEL NET POR BAV HAN SAX DEN SAR SIC EGY TUR CHI JAP BRZ SWE SWI WUR BAD MEX PER GRE PAP KOR".split())
DIRECT = {"improve": "increase_relations", "damage": "damage_relations"}
KINDS = {*DIRECT, *("stop_" + k for k in DIRECT)}
COST = "DiplomaticAction.GetMaintenanceCost"
BALANCE = "GetPlayer.GetPowerDelta('influence')"


def milli(expr):
    return f"FixedPointToInt(Multiply_CFixedPoint({expr},'(CFixedPoint)1000'))"


def _eq(expr, value):
    return f"EqualTo_string({expr},{atom(str(value))})"


def resolve(tag, other, cid, region):
    """The capital is a locator only. Fail closed for splits, annexations and tag switches."""
    if (tag not in TAGS or other == tag or (other not in PUBLIC_TAGS and not re.fullmatch(r"[A-Z0-9]{2,4}", str(other))) or
            type(cid) is not int or not 0 <= cid < 2**32 - 1 or
            not re.fullmatch(r"STATE_[A-Z0-9_]{1,64}", region)):
        raise ValueError("invalid diplomatic partner")
    country = f"GetStateRegion({atom(region)}).GetLargestStateOwner"
    return country, and_(country + ".IsValid", _eq(country + ".GetIDString", cid),
                         _eq(country + ".GetTagName", other))


def binding(tag, other, cid, region, base):
    if cid is None and region is None and other != tag:
        country = actor(other)
        verified = and_(country + ".IsValid", _eq(country + ".GetTagName", other))
        identity = f"EqualTo_string(DiplomaticAction.GetSecondCountry.GetIDString,{country}.GetIDString)"
    else:
        country, verified = resolve(tag, other, cid, region)
        identity = _eq("DiplomaticAction.GetSecondCountry.GetIDString", cid)
    key = DIRECT[base]
    action = f"GetCountryDiplomaticAction({atom(key)},{actor(tag)}.Self,{country}.Self)"
    guard = and_(verified, "DiplomaticAction.GetFirstCountry.IsLocalPlayer",
                 _eq("DiplomaticAction.GetFirstCountry.GetTagName", tag),
                 identity, _eq("DiplomaticAction.GetSecondCountry.GetTagName", other),
                 _eq("DiplomaticAction.GetType.GetKey", key),
                 "IsValid(DiplomaticAction.ExecuteAction)",
                 "Not(DiplomaticAction.RequiresApproval)",
                 "Not(DiplomaticAction.RequiresConfirmation)",
                 "Not(ShouldAskConfirmation(DiplomaticAction.ExecuteAction))")
    return action, guard


def partner_rows(tag, targets, record, *, diagnose=False):
    code = record("dip_budget", f"ToString_int32({milli(BALANCE)})")
    if not isinstance(targets, dict):
        targets = dict.fromkeys(targets, (None, None))
    for other, (cid, region) in sorted(targets.items()):
        if other == tag:
            continue
        if diagnose:
            country, verified = resolve(tag, other, cid, region)
            code += record("partner", f"Concatenate3({country}.GetTagName,'|',{country}.GetIDString)", verified)
        for base in DIRECT:
            action, guard = binding(tag, other, cid, region, base)
            kind = f"Select_CString(DiplomaticAction.IsActivePact,'stop_{base}','{base}')"
            line = (f"Concatenate7({kind},'|',DiplomaticAction.GetSecondCountry.GetTagName,'|',"
                    f"DiplomaticAction.GetSecondCountry.GetIDString,'|',ToString_int32({milli(COST)}))")
            code += context(action, record("diplomacy", line, guard))
    return code


def submit(tag, kind, args, issue):
    other, cid, region, cost = args
    if kind not in KINDS or type(cid) is not int or type(cost) is not int or not 0 <= cost < 2**31:
        raise ValueError("invalid diplomatic quote")
    action, guard = binding(tag, other, cid, region, kind.removeprefix("stop_"))
    stopping = kind.startswith("stop_")
    pact = "DiplomaticAction.IsActivePact"
    guard = and_(guard, pact if stopping else f"Not({pact})",
                 f"EqualTo_int32({milli(COST)},'(int32){cost}')")
    return context(action, issue(None, guard, "DiplomaticAction.ExecuteWithConfirmation"))


def offers(tag, targets, data, status, add):
    """Join emitted IDs to this save, never to a model-provided country or text label."""
    budget, = map(int, data["dip_budget"])
    status["resources"]["influence"] = budget / 1000
    upkeep = {}
    parsed = []
    for row in data["diplomacy"]:
        kind, other, cid, cost = row.split("|")
        if (kind not in KINDS or other == tag or other not in targets or
                cid != str(targets[other][0]) or not re.fullmatch(r"[0-9]{1,10}", cost) or int(cost) >= 2**31):
            raise ValueError("unverified diplomatic quote")
        parsed.append((kind, other, int(cost)))
    pairs = Counter((kind.removeprefix("stop_"), other) for kind, other, _ in parsed)
    if any(count != 1 for count in pairs.values()):
        raise ValueError("ambiguous diplomatic quote")
    for kind, other, cost in sorted(parsed):
        add(kind, other, *targets[other], cost)
        upkeep.setdefault(other, {})[kind] = cost / 1000
    status["diplomacy"]["upkeep"] = upkeep
    status["diplomacy"]["upkeep_note"] = "单位为影响力（每周维持费参考，允许先停后开或短期赤字）。"


def check_budget(actions, status):
    return
