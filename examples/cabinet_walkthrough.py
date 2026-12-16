#!/usr/bin/env python3
"""Offline walkthrough: seat packet -> names -> strategy hints -> control lookup.

Uses the public sample packet examples/1840-03-GBR/GBR.json (not a live run).
Run from the repository root:

    python -B examples/cabinet_walkthrough.py
    python -B examples/cabinet_walkthrough.py --out preview/cabinet-walkthrough

The ticket written here belongs to the public sample only. Do not copy it into
a real round: run ``python v3.py scan``, rerun the same flow on that round's
``runtime/rounds/<turn>/<TAG>.json`` packet, then let the referee run
``python v3.py play``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from coach import atlas
from coach.briefing import decision_view
from coach.cabinet import Cabinet

DEFAULT_PACKET = ROOT / "examples" / "1840-03-GBR" / "GBR.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, default=DEFAULT_PACKET, help="seat packet JSON")
    parser.add_argument("--out", type=Path, default=ROOT / "preview" / "cabinet-walkthrough")
    args = parser.parse_args()

    packet = json.loads(args.packet.read_text(encoding="utf-8-sig"))
    seat = packet["seat"]
    print(f"packet: seat={seat} date={packet['date']} actions={len(packet['actions'])}")

    # 1. Chinese and English names resolve to the same game code.
    country = atlas.lookup(seat, "country")[0]
    print(f"atlas country {seat}: {country['name']} | {country['modern']}")
    for query in ("LOWLANDS", "苏格兰低地"):
        hit = atlas.lookup(query, "state")[0]
        print(f"atlas {query}: {hit['key']} = {hit['name']} | {hit['modern']}")

    # 2. These two blocks are what decision_view adds to the model brief.
    view = decision_view(packet, [])
    print("brief atlas kinds:", sorted(view.get("atlas", {})))
    notes = view.get("strategy_notes", {})
    print("strategy notes:", sorted(notes))
    for key in ("industry", "construction", "politics"):
        if notes.get(key):
            print(f"strategy {key}: {notes[key]}")
            break

    # 3. Browse the visible menu and resolve one intended action by name.
    cabinet = Cabinet(packet)
    print("summary:", cabinet.summary())
    for topic in ("construction", "military", "diplomacy", "politics", "journal"):
        count = cabinet.summary()["topics"].get(topic, 0)
        if count:
            print(f"topic {topic}: {count} actions")
    for item in cabinet.search("食品厂", kind="build"):
        print("search:", item["id"], item["text"])
    build_id = cabinet.find("build", building="食品厂", state="苏格兰低地")
    detail = cabinet.explain(build_id)
    print("action", build_id, ":", detail["text"])
    profit = detail["params"].get("profit")
    picks = [build_id]  # only the intended item; do not pick the rest of the menu
    cabinet.check(picks)

    # 3b. The four plug-in control groups use the same packet IDs and lookup API.
    # This small packet stays in memory so the walkthrough remains offline.
    showcase = Cabinet({
        "seat": "GBR",
        "date": "1836.6.1",
        "own": {},
        "actions": {
            "1": ["queue_move", 1, 111, "top"],
            "2": ["deploy_front", "201", "301", "401"],
            "3": ["treaty_send", "FRA", "12", "loc-FRA", "mutual",
                  "trade_privilege", "贸易特权"],
            "4": ["confirm_popup_yes", "确认改组政府"],
        },
    })
    controls = [
        ("domestic", showcase.queue_move(1, 111, "top")),
        ("military", showcase.deploy_front("201", "301", "401")),
        ("foreign", showcase.treaty_send("法国", "trade_privilege")),
        ("civic", showcase.confirm_popup("确认改组政府")),
    ]
    for group, action_id in controls:
        detail = showcase.explain(action_id)
        print(f"control {group} #{action_id}: {detail['text']}")

    # 4. The same decision shape coach.decide produces; v3.py play reads these two files.
    decision = cabinet.decision(
        picks,
        line="本月在苏格兰低地续建食品厂。",
        why=(f"该包本期给出的食品厂扩建参考利润为每级 {profit}，是当期合法动作。"
             if profit is not None else "该包本期给出食品厂扩建动作，是当期合法动作。"),
        watch="下月核对该食品厂是否入队开工与利润参考。",
        strategy="先按本期合法动作小步扩建，再按新一期简报复查。",
    )
    orders = {"turn": args.packet.parent.name, "picks": {decision["seat"]: decision["picks"]}}
    assert decision["picks"] == picks == [build_id]
    assert orders["picks"][decision["seat"]] == decision["picks"]

    args.out.mkdir(parents=True, exist_ok=True)
    decision_path = args.out / f"{decision['seat']}.decision.json"
    decision_path.write_text(
        json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.out / "orders.json").write_text(
        json.dumps(orders, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("wrote:", decision_path)
    print("wrote:", args.out / "orders.json")
    print("turn:", orders["turn"], "picks:", orders["picks"])
    print("note: public sample ticket only; do not copy it into a real round.")
    print("real round: python v3.py scan -> rerun this flow on runtime/rounds/<turn>/<TAG>.json -> referee runs python v3.py play")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
