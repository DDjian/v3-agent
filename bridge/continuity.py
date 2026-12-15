"""Referee-only roster checks. Never infer a transfer of a cabinet or its private notes."""
from __future__ import annotations

import re

from . import config
from .engine import actor, and_, atom
from .intel import _field, _records, _section


def identities(seats):
    """Both archive JSON and Turn.seats() store tag -> [country ID, AI enabled]."""
    if set(seats) != set(config.TAGS):
        raise ValueError("登记席位名单变化，暂停核对")
    ids = {}
    for tag, (cid, enabled) in seats.items():
        if type(cid) is not int or cid < 0 or enabled is not False or cid in ids.values():
            raise ValueError("登记席位 ID 或原生 AI 绑定异常，暂停核对")
        ids[tag] = cid
    return ids


def require_same(expected, actual):
    if identities(expected) != identities(actual):
        raise ValueError("国家 ID 与登记不符，禁止沿用旧票和历史记忆")


def roster_guard(seats):
    """Any registered seat can be local. Every registered object must keep its ID and tag."""
    checks = []
    local = None
    for tag, cid in identities(seats).items():
        c = actor(tag)
        checks.extend((c + ".IsValid", f"EqualTo_string({c}.GetIDString,{atom(str(cid))})",
                       f"EqualTo_string({c}.GetTagName,{atom(tag)})"))
        local = c + ".IsLocalPlayer" if local is None else f"Or({local},{c}.IsLocalPlayer)"
    return and_(*checks, local)


def diagnose(path, seats):
    """Read only identity tables, even when Turn cannot resolve the configured countries."""
    expected = identities(seats)
    data = path.read_bytes()
    if not data.startswith(b"SAV") or b"\nmeta_data={\n" not in data[:100]:
        raise ValueError("需要未压缩的 Victoria 3 文本存档")
    meta = data[:data.index(b"\n}\n")].decode("utf8")
    date = ".".join(_field(meta, "game_date").split(".")[:3])
    issues = []
    if _field(meta, "number_of_players") != "1" or _field(meta, "ironman") != "no":
        issues.append("不是非铁人单人档")
    countries = _section(data, b"country_manager", b"states")
    tags = {}
    for cid, row in _records(countries, r'is_main_tag=yes\n\tdefinition="'):
        if cid in tags:
            issues.append(f"主国家 ID {cid} 重复")
        tags[cid] = _field(row, "definition")
    players = [int(cid) for cid in re.findall(r"(?m)^\tcountry=(\d+)$",
                                             _section(data, b"player_manager", b"sways"))]
    if len(players) != 1:
        issues.append("player_manager 记录缺失或多条，无法唯一确定当前玩家")
    if set(players) - set(expected.values()):
        issues.append("玩家已转至未登记国家")
    table = _section(data, b"ai", b"war_manager")
    ai = {int(cid): enabled == "yes" for cid, enabled in re.findall(
        r"(?m)^\d+=\{\n\tcountry=(\d+)\n\tenabled=(yes|no)\n", table)}
    if not ai or len(ai) != len(re.findall(r"(?m)^\d+=\{\n", table)):
        issues.append("AI 表缺失、重复或无法识别")
    disabled = {cid for cid, enabled in ai.items() if not enabled}
    if disabled != set(expected.values()):
        issues.append("原生 AI 关闭集合变化")
    observations = {}
    for tag, cid in expected.items():
        owners = sorted(i for i, name in tags.items() if name == tag)
        observations[tag] = {"expected_id": cid, "current_tag": tags.get(cid),
                             "ids_for_tag": owners, "ai_enabled": ai.get(cid)}
        if cid not in tags:
            issues.append(f"{tag} 原 ID {cid} 已非主国家或消失，可能并席，归属待核")
        elif tags[cid] != tag:
            issues.append(f"{tag} 原 ID {cid} 改为 {tags[cid]}")
        if owners and owners != [cid]:
            issues.append(f"{tag} 现对应 ID {owners}，与登记不符")

    def reference(cid):
        return {"id": cid, "tag": tags.get(cid)}

    return {"date": date, "seats": observations, "players": [reference(i) for i in players],
            "disabled": [reference(i) for i in sorted(disabled)],
            "ok": not issues, "issues": issues}
