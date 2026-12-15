"""Offline reports from the referee's round artifacts. Never call a model or load a save."""
from __future__ import annotations

import argparse
from datetime import date
from html import escape
import json
import os
from pathlib import Path
import re
from shutil import copytree
from urllib.parse import quote

from .labels import action_text, label

_BASE = Path(__file__).resolve().parents[1]
_EXAMPLE = _BASE / "examples" / "1840-03-GBR"


def _read(path):
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _text(value):
    # Quotes originate in cabinet replies and localized game text. Never render embedded links.
    plain = " ".join(str(value).split())
    return re.sub(r"([\\`*|\[\]])", r"\\\1", escape(plain, quote=False))


def _number(x):
    return f"{x:,}" if type(x) in (int, float) else "未采集"


def _date(raw):
    return date(*map(int, raw.split(".")))


def _next_month(raw):
    day = _date(raw)
    return f"{day.year + (day.month == 12)}.{day.month % 12 + 1}.1"


def _matching(rows, **expected):
    matches = [row for row in rows if all(row.get(k) == v for k, v in expected.items())]
    return matches[0] if len(matches) == 1 else {}


def _verified_audit(root, before, result, checkpoint):
    """Require matching months and recorded digests. This renders the audit, it does not rerun it."""
    audit = _read(root / "save-audit.json")
    after = _next_month(before)
    digest = checkpoint.get("sha256", "")
    if (checkpoint.get("date") != after or not re.fullmatch("[0-9a-fA-F]{64}", digest)
            or audit.get("sha256") != digest or any(r.get("before") != before or r.get("after") != after
                                                   for r in (audit, result))):
        return {}
    # Recheck old reports too. A single dated effect cannot confirm two same-day votes.
    from bridge.audit import reject_reused_effects
    reject_reused_effects(audit.get("receipts", []) + audit.get("interrupts", []), before)
    return audit


def _is_vote(packet, vote, tag):
    if not vote or not packet or packet.get("seat") != tag or vote.get("seat") != tag:
        return False
    picks = vote.get("picks")
    return (vote.get("date") == packet["date"] and isinstance(picks, list)
            and all(type(i) is int and str(i) in packet["actions"] for i in picks)
            and len([i for i in picks if packet["actions"][str(i)][0] != "build"])
                == len({i for i in picks if packet["actions"][str(i)][0] != "build"})
            and vote.get("chosen") == [packet["actions"][str(i)] for i in picks])


def _effect(row, choice):
    if row.get("reason") == "ambiguous_same_day_ballots":
        return "同日同键多票，效果无法逐件归因"
    if row.get("status") == "already_targeted":
        return "沿用原目标"
    if row.get("status") != "verified":
        return "效果待核"
    if choice[0] == "event" and row.get("field", "").endswith("law_restricted_child_labor.successful_law_focus"):
        return "已核实 · 限制童工立法新增本次支持加成"
    if choice[0] == "build" and row.get("field") == "government_queue_and_levels":
        (q0, n0), (q1, n1) = row["before"], row["after"]
        return f"已核实 · 队列 {q0} → {q1}，建筑等级 {n0} → {n1}"
    if choice[0] == "reform" and row.get("field") == "interest_groups.in_government":
        return "已核实 · 执政团体为" + "、".join(label(group) for group in row["after"])
    return "已核实 · " + row.get("field", "见回执")


def _orders(tag, packet, vote, result, audit):
    if not _is_vote(packet, vote, tag):
        return ["月令缺失，或原票与本国菜单不一致。待核。"]
    if not vote["chosen"]:
        return ["内阁本月未选月令。"]
    rows = ["| 编号 | 内阁决定 | 调用 | 回读 |", "|---:|---|---|---|"]
    dispatch = result.get("dispatch", {}).get(tag, []) if result.get("before") == packet["date"] else []
    for i, choice in zip(vote["picks"], vote["chosen"]):
        called = _matching(dispatch, choice=choice).get("called")
        record = _matching(audit.get("receipts", []), tag=tag, choice=choice, called=True)
        status = "已调用" if called is True else "未调用" if called is False else "待核"
        proof = _effect(record, choice) if called is True else "效果待核"
        if called is True and choice[0] == "event" and record.get("removal", {}).get("status") == "removed":
            proof = "已出队 · " + proof
        rows.append(f"| {i} | {_text(action_text(choice))} | {status} | {_text(proof)} |")
    return rows


def _economy(own, after):
    rows = ["| 指标 | 月初 | 下月初 | 变化 |", "|---|---:|---:|---:|"]
    for key, name in (("weeklyDiff", "每周收支（£）"), ("cash", "国库（£）"),
                      ("jobless", "失业人数"), ("pop", "人口")):
        a, b = own.get(key), after.get(key)
        delta = f"{b-a:+,}" if all(type(v) in (int, float) for v in (a, b)) else "—"
        rows.append(f"| {name} | {_number(a)} | {_number(b)} | {delta} |")
    if "capacity" in own.get("construction", {}):
        c = own["construction"]
        rows.extend(["", f"月初建造力 {_number(c['capacity'])}，官建 {_number(c.get('government_use'))}，"
                         f"私建 {_number(c.get('private_use'))}，闲置 {_number(c.get('unused'))}。"])
    return rows


def _war(own):
    military = own.get("military", {})
    rows = []
    for war in military.get("war_status", []):
        role = _matching(military.get("war_roles", []), name=war["name"])
        side = "，".join(role[k] for k in ("side", "role") if k in role)
        role_text = f"（{side}）" if side else ""
        rows.append(f"{war['name']}{role_text} · 本国支持度 {_number(war.get('support'))}，"
                    f"伤亡 {_number(war.get('casualties'))}。")
    if not rows and military.get("at_war"):
        rows.append("本国处于战争中，未采集分战场数据。")
    for front in military.get("front_status", []):
        rows.append(f"{front['name']} · 本方阵营在场 {_number(front.get('side_at_front'))}，"
                    f"在途 {_number(front.get('side_traveling'))}。本国在场编制 {label(front.get('own_present'))}，"
                    f"目标为这里的本国编制 {label(front.get('own_target'))}。")
    if military.get("at_war") and military.get("front_status") == []:
        rows.append("月初无活动战线。")
    for play in own.get("diplomacy", {}).get("play_status", []):
        status = {True: "已承诺", False: "未承诺"}.get(play.get("committed"), "承诺待核")
        rows.append(f"{play['name']} · 本国{play.get('role', '角色不明')}，{status}。")
    return ["- " + _text(line) for line in rows]


def _letter_proof(letter, receipt, removed, choice):
    same = all(receipt.get(k) == letter.get(k) for k in ("sender", "title", "sender_id", "recipient_id"))
    if not removed or not same:
        return "出队待核 · 条约状态待核"
    parts = ["已出队"]
    a, b = (receipt.get(k, {}).get("bilateral") for k in ("before", "after"))
    counts = type(a) is int and type(b) is int and b - a == receipt.get("in_force_delta")
    parts.append(f"当场回读双边有效条约 {a} → {b} 份" if counts else "条约状态待核")
    if "other_drafts_preserved" in receipt:
        parts.append("其余草案已保留" if receipt["other_drafts_preserved"] is True else "其余草案待核")
    status = receipt.get("terms_check")
    if status == "pending_immediate_effects":
        parts.append("一次性效果待核")
        if counts and b > a:
            parts.append("持续条款履行待核")
    elif status == "matched" and counts:
        parts.append("有效约条款已比对，履行待核" if choice[1] == "accept" else "原约未变")
    elif status:
        parts.append("条款待核")
    return " · ".join(parts)


def _meetings(root, tag, start, audit):
    meetings = []
    for kind in ("letters", "interrupts"):
        for ticket in sorted((root / kind).glob("*-" + tag)):
            if not re.fullmatch(r"\d+-" + tag, ticket.name):
                continue
            packet = _read(ticket / f"{tag}.json")
            vote = _read(ticket / f"{tag}.decision.json")
            receipt = _read(ticket / "receipt.json")
            day = packet.get("date", vote.get("date", start))
            valid = (_is_vote(packet, vote, tag) and len(vote["chosen"]) == 1
                     and packet["own"].get("as_of") == start
                     and _date(start) <= _date(day) < _date(_next_month(start)))
            if not valid:
                meetings.append((_date(start), [f"- {ticket.name} · 缺少可核对的专会原票，待核。"]))
                continue
            choice = vote["chosen"][0]
            removed = (receipt.get("seat") == tag and receipt.get("date") == day
                       and receipt.get("choice") == choice and receipt.get("removed") is True)
            if kind == "interrupts":
                event = _matching(packet["own"].get("events", []), id=choice[1])
                title = action_text(choice, event.get("title"))
                if "position" in event or "event" in receipt:
                    removed = removed and receipt.get("event") == event
                if "location" in event:
                    title += f"（定位州 {event['location']}，余 {event['days']} 天）"
                proof = "已出队" if removed else "出队待核"
                row = _matching(audit.get("interrupts", []), ticket=ticket.name, date=day,
                                tag=tag, choice=choice, receipt_present=True)
                effect = row.get("effect", {}) if row.get("status") == "verified" else row
                proof += " · " + (_effect(effect, choice) if removed else "效果待核")
            else:
                letter = packet["own"].get("letter", {})
                title = f"{letter.get('sender', '来函')}《{letter.get('title', '草案')}》· {action_text(choice)}"
                proof = _letter_proof(letter, receipt, removed, choice)
            meetings.append((_date(day), [f"- **{day}**　{ticket.name} · {_text(title)}", f"  - 内阁原话「{_text(vote.get('line', '未记录'))}」",
                                          f"  - {_text(proof)}"]))
    return [line for _, lines in sorted(meetings, key=lambda v: v[0]) for line in lines]


def _evidence(root, out, tags):
    files = [f for f in ("result.json", "checkpoint.json", "save-audit.json", "referee.json")
             if (root / f).is_file()]
    for tag in tags:
        files += [f for f in (tag + ".json", tag + ".decision.json", tag + "_after.json")
                  if (root / f).is_file()]
        for kind in ("letters", "interrupts"):
            for ticket in sorted((root / kind).glob("*-" + tag)):
                if re.fullmatch(r"\d+-" + tag, ticket.name):
                    files += [f"{kind}/{ticket.name}/{f}" for f in (tag + ".json", tag + ".decision.json", "receipt.json")
                              if (ticket / f).is_file()]
    for f in files:
        # Link inside a project or demo bundle. Never include a machine-specific absolute path.
        if out.is_relative_to(root.parent.parent) or root.is_relative_to(out):
            relative = Path(os.path.relpath(root / f, out)).as_posix()
            yield f"- [`{f}`]({quote(relative)})"
        else:
            yield f"- `{f}`"


def write_report(round_path: Path, output_dir: Path) -> Path:
    """Write one Markdown report, with a section per seat and explicit unknowns."""
    root, out = Path(round_path).resolve(), Path(output_dir).resolve()
    packets = {f.stem: _read(f) for f in sorted(root.glob("*.json")) if re.fullmatch("[A-Z0-9]{2,4}", f.stem)}
    if not packets or any(p.get("seat") != tag for tag, p in packets.items()):
        raise ValueError("缺少可识别的本国简报，或文件名与席位不符")
    starts = {p["date"] for p in packets.values()}
    if len(starts) != 1:
        raise ValueError("席位月份不一致")
    start = starts.pop()
    result, checkpoint = _read(root / "result.json"), _read(root / "checkpoint.json")
    audit = _verified_audit(root, start, result, checkpoint)
    end = _next_month(start)
    lines = [f"# 内阁战报 · {start} → {end}", ""]
    if _read(root / "excerpt.json").get("kind") == "archived-seat-excerpt":
        lines.extend(["> 示例数据取自旧三国对局（英国 1840 年 3 月）。", ""])
    if not audit:
        lines.extend(["> 尚未生成存档审计（如需核验实际效果，可运行 `v3.py verify`）。", ""])
    for tag, packet in packets.items():
        vote = _read(root / f"{tag}.decision.json")
        after = _read(root / f"{tag}_after.json")
        if after.get("tag", after.get("seat")) != tag or after.get("date") != end:
            after = {}
        own = packet["own"]
        lines.extend([f"## {label(tag)} · {tag}", ""])
        if _is_vote(packet, vote, tag):
            lines.extend([f"> {_text(vote.get('line', '原话未记录'))}", "",
                          "**内阁的判断**　" + _text(vote.get("why", "未记录")), ""])
        lines.extend(["### 月令与回读", "", *_orders(tag, packet, vote, result, audit), "",
                      "### 财政与就业", "", *_economy(own, after), ""])
        meetings = [f"- 月初同键待办转专会 · {_text(e['id'])} · 余 {e['days']} 天"
                    for e in own.get("events", []) if e.get("separate_review")]
        meetings.extend(_meetings(root, tag, start, audit))
        lines.extend(["### 事件与来函", "", *(meetings or ["未见本国专会记录。"]), ""])
        war = _war(own)
        if war:
            lines.extend(["### 月初战局与外交博弈", "", *war, ""])
        if _is_vote(packet, vote, tag) and vote.get("watch"):
            lines.extend(["### 下月复核", "", _text(vote["watch"]), ""])
    lines.extend(["## 证据索引", "", "关联回合文件：", "",
                  *_evidence(root, out, packets), ""])
    out.mkdir(parents=True, exist_ok=True)
    path = out / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv=None, *, on_report=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("demo", "report"):
        cmd = commands.add_parser(name)
        if name == "report":
            cmd.add_argument("round", type=Path)
        cmd.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    demo = args.command == "demo"
    out = args.out or _BASE / "runtime" / "reports" / ("demo" if demo else args.round.name)
    if demo and out.resolve().is_relative_to(_EXAMPLE):
        raise ValueError("请选择示例数据目录之外的输出位置")
    root = copytree(_EXAMPLE, out / "evidence", dirs_exist_ok=True) if demo else args.round
    path = write_report(root, out)
    print(path)
    if on_report:
        on_report(path)
    return 0
