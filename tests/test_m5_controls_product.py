"""Offline product contracts for the ten newly registered M5 controls."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bridge import controls
from coach.briefing import (
    TOPICS,
    _KINDS,
    _KIND_TOPIC,
    _menu,
    decision_view,
    planning_view,
)
from coach.cabinet import Cabinet, _FIELDS, _KIND_NAMES
from presentation.labels import action_text, label


EXPECTED_FIELDS = {
    "commander_order": ("character_id", "order_name"),
    "party_stage": ("party_name",),
    "party_unstage": ("party_name",),
    "overlord_action": ("action_type", "other_tag", "other_country_id", "title"),
    "subject_action": ("action_type", "other_tag", "other_country_id", "title"),
    "war_goal_set": (
        "war_name", "war_start", "side", "goal_name", "goal_type", "desired",
    ),
    "war_propose": ("war_name", "war_start"),
    "war_white_peace": ("war_name", "war_start"),
    "war_accept_set": ("war_name", "war_start", "desired"),
    "war_capitulate": ("war_name", "war_start"),
}

EXPECTED_TOPICS = {
    "commander_order": "military",
    "party_stage": "politics",
    "party_unstage": "politics",
    "overlord_action": "diplomacy",
    "subject_action": "diplomacy",
    "war_goal_set": "military",
    "war_propose": "military",
    "war_white_peace": "military",
    "war_accept_set": "military",
    "war_capitulate": "military",
}


def packet():
    actions = {
        "1": ["commander_order", "701", "Advance"],
        "2": ["party_stage", "Whigs"],
        "3": ["party_unstage", "Tories"],
        "4": ["overlord_action", "grant_autonomy", "GBR_SUB", 20, "Grant Autonomy"],
        "5": ["subject_action", "support_independence", "GBR", 10, "Support Independence"],
        "6": [
            "war_goal_set", "Franco-Prussian War", "1836.6.1", "attackers",
            "Cede Elsass-Lothringen", "Cede State", True,
        ],
        "7": ["war_propose", "Franco-Prussian War", "1836.6.1"],
        "8": ["war_white_peace", "Franco-Prussian War", "1836.6.1"],
        "9": ["war_accept_set", "Franco-Prussian War", "1836.6.1", True],
        "10": ["war_capitulate", "Franco-Prussian War", "1836.6.1"],
    }
    return {
        "seat": "GBR",
        "date": "1836.6.1",
        "own": {
            "military_controls": {
                "officers": {
                    "generals": [{"id": "701", "name": "亨利 哈丁"}],
                    "admirals": [],
                },
            },
            "party_potential": ["Whigs"],
            "party_staged": ["Tories"],
            "overlord_actions": 1,
            "subject_actions": 1,
        },
        "public": {},
        "actions": actions,
    }


class RegistrationAndBriefing(unittest.TestCase):
    def test_registered_kinds_have_fields_labels_and_topics(self):
        self.assertTrue(set(EXPECTED_FIELDS) <= controls.kinds())
        for kind, fields in EXPECTED_FIELDS.items():
            with self.subTest(kind=kind):
                self.assertEqual(_FIELDS[kind], fields)
                self.assertNotEqual(_KIND_NAMES[kind], kind)
                self.assertNotEqual(label(kind), kind)
                self.assertEqual(_KIND_TOPIC[kind], EXPECTED_TOPICS[kind])
                self.assertIn(kind, _KINDS[EXPECTED_TOPICS[kind]].split())

        source = packet()
        planning = planning_view(source, ())
        expected_counts = {}
        for topic in EXPECTED_TOPICS.values():
            expected_counts[topic] = expected_counts.get(topic, 0) + 1
        for topic, count in expected_counts.items():
            self.assertEqual(planning["topics"][topic]["count"], count)
            self.assertIn(topic, TOPICS)

    def test_decision_brief_exposes_status_and_filters_by_topic(self):
        source = packet()
        view = decision_view(source, ())
        own = view["brief"]["own"]
        self.assertEqual(own["party_potential"], ["Whigs"])
        self.assertEqual(own["party_staged"], ["Tories"])
        self.assertEqual(own["overlord_actions"], 1)
        self.assertEqual(own["subject_actions"], 1)

        plan = {
            "topics": ["politics", "diplomacy"],
            "aim": "核对组阁与外交控制",
            "constraints": "仅使用本期可用动作",
        }
        filtered = decision_view(source, (), plan)
        self.assertEqual(
            {action[0] for action in filtered["brief"]["actions"].values()},
            {"party_stage", "party_unstage", "overlord_action", "subject_action"},
        )


class CabinetAndBallot(unittest.TestCase):
    def setUp(self):
        self.source = packet()
        self.cabinet = Cabinet(self.source)

    def test_every_kind_is_searchable_explained_and_balloted(self):
        for number, raw in enumerate(self.source["actions"].values(), 1):
            kind, *args = raw
            with self.subTest(kind=kind):
                self.assertEqual([row["id"] for row in self.cabinet.actions(kind=kind)],
                                 [number])
                detail = self.cabinet.explain(number)
                self.assertEqual(detail["params"], dict(zip(EXPECTED_FIELDS[kind], args)))
                self.assertIn(_KIND_NAMES[kind], detail["text"])
                self.assertNotEqual(detail["text"], " ".join(map(str, [kind, *args])))
                for field, value in zip(EXPECTED_FIELDS[kind], args):
                    self.assertEqual(
                        self.cabinet.find(kind, **{field: value}), number,
                    )
                ballot = action_text([kind, *args])
                self.assertIn(label(kind), ballot)
                self.assertIn(_KIND_NAMES[kind], ballot)

    def test_human_parameter_aliases_and_convenience_methods(self):
        c = self.cabinet
        self.assertEqual(c.find("party_stage", party="Whigs"), 2)
        self.assertEqual(c.find("commander_order", commander="亨利 哈丁",
                                order="推进"), 1)
        self.assertEqual(c.find("overlord_action", country="GBR_SUB",
                                action="grant_autonomy", id=20), 4)
        self.assertEqual(c.find("war_goal_set", war="Franco-Prussian War",
                                start="1836.6.1", goal="Cede Elsass-Lothringen",
                                checked=True), 6)

        self.assertEqual(c.commander_order("701", "Advance"), 1)
        self.assertEqual(c.party_stage("Whigs"), 2)
        self.assertEqual(c.party_unstage("Tories"), 3)
        self.assertEqual(
            c.overlord_action("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy"), 4,
        )
        self.assertEqual(
            c.subject_action(
                "support_independence", "GBR", 10, "Support Independence",
            ),
            5,
        )
        self.assertEqual(
            c.war_goal_set(
                "Franco-Prussian War", "1836.6.1", "attackers",
                "Cede Elsass-Lothringen", "Cede State", True,
            ),
            6,
        )
        self.assertEqual(c.war_propose("Franco-Prussian War", "1836.6.1"), 7)
        self.assertEqual(c.war_white_peace("Franco-Prussian War", "1836.6.1"), 8)
        self.assertEqual(
            c.war_accept_set("Franco-Prussian War", "1836.6.1", True), 9,
        )
        self.assertEqual(c.war_capitulate("Franco-Prussian War", "1836.6.1"), 10)

    def test_ballots_keep_boolean_targets_distinct(self):
        goal = [
            "war_goal_set", "Franco-Prussian War", "1836.6.1", "attackers",
            "Cede Elsass-Lothringen", "Cede State", False,
        ]
        self.assertIn("撤销", action_text(goal))
        self.assertIn(
            "拒绝",
            action_text(["war_accept_set", "Franco-Prussian War", "1836.6.1", False]),
        )

    def test_m2_real_packet_remains_compatible_when_supplied(self):
        path = os.environ.get("CABINET_REAL_PACKET")
        if not path:
            return
        source = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        cabinet = Cabinet(source)
        self.assertEqual(cabinet.ids, [int(key) for key, _, _ in _menu(source)])
        for number in cabinet.ids:
            self.assertEqual(cabinet.explain(number)["id"], number)


if __name__ == "__main__":
    unittest.main()
