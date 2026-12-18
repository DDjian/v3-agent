"""Offline contract tests for the 14 M4 cabinet controls."""
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase

from coach import atlas
from coach.briefing import (
    TOPICS,
    _KINDS,
    _KIND_TOPIC,
    _menu,
    decision_view,
    planning_view,
)
from coach.cabinet import (
    Cabinet,
    CabinetLookupError,
    _FIELDS,
    _KIND_NAMES,
    _M4_FIELDS,
    _M4_KINDS,
    _kind_help,
)
from presentation.labels import action_text, label


EXPECTED_FIELDS = {
    "decree_add": ("state_id", "decree_key"),
    "decree_remove": ("state_id", "decree_key"),
    "privatize_on": ("building_id",),
    "privatize_off": ("building_id",),
    "nationalize_building": ("building_id", "levels"),
    "company_establish": ("company_type_key",),
    "company_disband": ("company_id",),
    "company_charter_grant": ("company_id", "charter_key"),
    "company_charter_revoke": ("company_id", "charter_key"),
    "movement_bolster": ("movement_id",),
    "movement_suppress": ("movement_id",),
    "movement_stop_bolster": ("movement_id",),
    "movement_stop_suppress": ("movement_id",),
    "form_country": ("formation_id", "candidate_id"),
}
POLITICS_KINDS = {
    "decree_add", "decree_remove", "movement_bolster", "movement_suppress",
    "movement_stop_bolster", "movement_stop_suppress", "form_country",
}
INDUSTRY_KINDS = set(EXPECTED_FIELDS) - POLITICS_KINDS


def packet():
    return {
        "seat": "GBR",
        "date": "1836.2.1",
        "own": {
            "state_decrees": [
                {
                    "state_id": "s:11",
                    "state_name": "威尔士",
                    "active": ["road_maintenance"],
                    "available": ["encourage_manufacturing"],
                    "removable": ["road_maintenance"],
                },
                {
                    "state_id": "STATE_LOWLANDS",
                    "state_name": "苏格兰低地",
                    "active": [],
                    "available": ["promote_health"],
                    "removable": [],
                },
            ],
            "building_ownership": [
                {
                    "building_id": "b:201",
                    "building_type": "steel_mill",
                    "state_id": "s:11",
                    "levels": 4,
                    "privatized": False,
                    "can_privatize_on": True,
                    "can_privatize_off": False,
                    "can_nationalize_levels": 2,
                },
                {
                    "building_id": "b:202",
                    "building_type": "textile_mill",
                    "state_id": "STATE_LOWLANDS",
                    "levels": 3,
                    "privatized": True,
                    "can_privatize_on": False,
                    "can_privatize_off": True,
                    "can_nationalize_levels": 0,
                },
            ],
            "companies": {
                "available": [
                    {"key": "company_rocket", "name": "火箭公司"},
                    {"key": "company_ship", "name": "航运公司"},
                ],
                "established": [
                    {
                        "id": "c:1",
                        "key": "company_steel",
                        "name": "钢铁公司",
                        "charters": [
                            {
                                "key": "charter_coal", "name": "煤炭特许",
                                "active": False, "can_grant": True, "can_revoke": False,
                            },
                            {
                                "key": "charter_iron", "name": "铁业特许",
                                "active": True, "can_grant": False, "can_revoke": True,
                            },
                        ],
                    },
                ],
            },
            "political_movements": [
                {
                    "id": "m:1", "name": "宪章运动", "support": 42.5,
                    "radicalism": 61.2, "supportable": True, "suppressible": False,
                    "bolstered": False, "suppressed": False,
                },
                {
                    "id": "m:2", "name": "土地改革运动", "support": 18.0,
                    "radicalism": 27.5, "supportable": True, "suppressible": True,
                    "bolstered": False, "suppressed": False,
                },
            ],
            "country_formations": [
                {
                    "id": "f:germany", "name": "德意志统一",
                    "available": True, "supported": False, "can_support": True,
                },
                {
                    "id": "f:italy", "name": "意大利统一",
                    "available": True, "supported": True, "can_support": False,
                },
            ],
        },
        "public": {"FRA": {"rank": 2}},
        "actions": {
            "1": ["decree_add", "s:11", "encourage_manufacturing"],
            "2": ["decree_remove", "STATE_LOWLANDS", "promote_health"],
            "3": ["privatize_on", "b:201"],
            "4": ["privatize_off", "b:202"],
            "5": ["nationalize_building", "b:201", 2],
            "6": ["company_establish", "company_rocket"],
            "7": ["company_disband", "c:1"],
            "8": ["company_charter_grant", "c:1", "charter_coal"],
            "9": ["company_charter_revoke", "c:1", "charter_iron"],
            "10": ["movement_bolster", "m:1"],
            "11": ["movement_suppress", "m:2"],
            "12": ["movement_stop_bolster", "m:1"],
            "13": ["movement_stop_suppress", "m:2"],
            "14": ["form_country", "f:germany"],
        },
    }


class SchemaAndDiscovery(TestCase):
    def setUp(self):
        self.packet = packet()
        self.cabinet = Cabinet(self.packet)

    def test_exact_contract_schema_and_chinese_labels(self):
        self.assertEqual(_M4_FIELDS, EXPECTED_FIELDS)
        self.assertEqual(_M4_KINDS, set(EXPECTED_FIELDS))
        for kind, fields in EXPECTED_FIELDS.items():
            with self.subTest(kind=kind):
                self.assertEqual(_FIELDS[kind], fields)
                self.assertIn(kind, _KIND_NAMES)
                self.assertTrue(_KIND_NAMES[kind].strip())
                self.assertIn(_KIND_NAMES[kind], _kind_help(kind))
                self.assertIn(kind, _kind_help(kind))

    def test_every_action_is_discoverable_explained_and_translated(self):
        actions = self.packet["actions"]
        for key, action in actions.items():
            number = int(key)
            kind, args = action[0], action[1:]
            with self.subTest(kind=kind):
                self.assertEqual(
                    [item["id"] for item in self.cabinet.actions(kind=kind)],
                    [number],
                )
                self.assertEqual(
                    [item["id"] for item in self.cabinet.actions(kind=_KIND_NAMES[kind])],
                    [number],
                )
                detail = self.cabinet.explain(number)
                self.assertEqual(detail["action"], action)
                self.assertEqual(detail["params"], dict(zip(EXPECTED_FIELDS[kind], args)))
                self.assertIn(_KIND_NAMES[kind], detail["text"])
                self.assertNotEqual(detail["text"], " ".join(map(str, action)))
                overview = self.cabinet.explain(kind)
                self.assertEqual(overview["fields"], list(EXPECTED_FIELDS[kind]))
                self.assertEqual(overview["ids"], [number])

    def test_topics_cover_all_m4_kinds_without_other_fallback(self):
        for kind in EXPECTED_FIELDS:
            expected = "politics" if kind in POLITICS_KINDS else "industry"
            with self.subTest(kind=kind):
                self.assertEqual(_KIND_TOPIC[kind], expected)
                self.assertIn(expected, TOPICS)
                self.assertIn(kind, _KINDS[expected].split())
        for topic, kinds in (("politics", POLITICS_KINDS), ("industry", INDUSTRY_KINDS)):
            expected_ids = {
                int(key) for key, action, actual in _menu(self.packet)
                if action[0] in kinds and actual == topic
            }
            self.assertEqual(
                {item["id"] for item in self.cabinet.actions(topic=topic)},
                expected_ids,
            )

    def test_search_uses_structured_status_names_and_raw_ids(self):
        self.assertIn(1, [item["id"] for item in self.cabinet.search("威尔士")])
        self.assertIn(3, [item["id"] for item in self.cabinet.search("钢厂")])
        self.assertIn(6, [item["id"] for item in self.cabinet.search("火箭公司")])
        self.assertIn(8, [item["id"] for item in self.cabinet.search("煤炭特许")])
        self.assertIn(10, [item["id"] for item in self.cabinet.search("宪章运动")])
        self.assertIn(14, [item["id"] for item in self.cabinet.search("德意志统一")])
        self.assertIn(2, [item["id"] for item in self.cabinet.search("promote_health")])
        self.assertIn(8, [item["id"] for item in self.cabinet.search("charter_coal")])

    def test_rendered_text_resolves_entity_names(self):
        self.assertIn("威尔士", self.cabinet.explain(1)["text"])
        self.assertIn("钢厂", self.cabinet.explain(3)["text"])
        self.assertIn("威尔士", self.cabinet.explain(3)["text"])
        self.assertIn("火箭公司", self.cabinet.explain(6)["text"])
        self.assertIn("煤炭特许", self.cabinet.explain(8)["text"])
        self.assertIn("宪章运动", self.cabinet.explain(10)["text"])
        self.assertIn("德意志统一", self.cabinet.explain(14)["text"])


class LookupAndConvenience(TestCase):
    def setUp(self):
        self.packet = packet()
        self.cabinet = Cabinet(self.packet)

    def test_all_fourteen_convenience_methods_return_original_ids(self):
        c = self.cabinet
        self.assertEqual(c.decree_add("s:11", "encourage_manufacturing"), 1)
        self.assertEqual(c.decree_remove("STATE_LOWLANDS", "promote_health"), 2)
        self.assertEqual(c.privatize_on("b:201"), 3)
        self.assertEqual(c.privatize_off("b:202"), 4)
        self.assertEqual(c.nationalize_building("b:201", 2), 5)
        self.assertEqual(c.company_establish("company_rocket"), 6)
        self.assertEqual(c.company_disband("c:1"), 7)
        self.assertEqual(c.company_charter_grant("c:1", "charter_coal"), 8)
        self.assertEqual(c.company_charter_revoke("c:1", "charter_iron"), 9)
        self.assertEqual(c.movement_bolster("m:1"), 10)
        self.assertEqual(c.movement_suppress("m:2"), 11)
        self.assertEqual(c.movement_stop_bolster("m:1"), 12)
        self.assertEqual(c.movement_stop_suppress("m:2"), 13)
        self.assertEqual(c.form_country("f:germany"), 14)

    def test_named_lookup_accepts_status_labels_and_chinese_aliases(self):
        c = self.cabinet
        self.assertEqual(
            c.find("decree_add", state="威尔士", decree="encourage_manufacturing"),
            1,
        )
        self.assertEqual(
            c.find("decree_remove", state_id="苏格兰低地", decree_key="promote_health"),
            2,
        )
        self.assertEqual(c.find("privatize_on", building="钢厂", state="威尔士"), 3)
        self.assertEqual(c.find("privatize_off", 建筑="纺织厂", 州="苏格兰低地"), 4)
        self.assertEqual(c.find("nationalize_building", building_id="b:201", levels=2), 5)
        self.assertEqual(c.find("company_establish", company="火箭公司"), 6)
        self.assertEqual(c.find("company_disband", company="钢铁公司"), 7)
        self.assertEqual(
            c.find("company_charter_grant", company="钢铁公司", charter="煤炭特许"),
            8,
        )
        self.assertEqual(
            c.find("company_charter_revoke", company_id="c:1", charter_key="charter_iron"),
            9,
        )
        self.assertEqual(c.find("movement_bolster", movement="宪章运动"), 10)
        self.assertEqual(c.find("movement_suppress", 运动="土地改革运动"), 11)
        self.assertEqual(c.find("movement_stop_bolster", movement_id="m:1"), 12)
        self.assertEqual(c.find("movement_stop_suppress", movement_id="m:2"), 13)
        self.assertEqual(c.find("form_country", formation="德意志统一"), 14)
        self.assertEqual(c.find("form_country", country="德意志统一"), 14)

    def test_ambiguity_and_missing_values_are_not_guessed(self):
        source = packet()
        source["actions"]["15"] = ["decree_add", "s:11", "promote_health"]
        c = Cabinet(source)
        with self.assertRaises(CabinetLookupError) as caught:
            c.find("decree_add", state="威尔士")
        self.assertEqual([item["id"] for item in caught.exception.candidates], [1, 15])
        with self.assertRaises(CabinetLookupError):
            c.find("decree_add", state="威尔士", decree="不存在")
        with self.assertRaises(ValueError):
            c.find("decree_add", state="威尔士", nope="x")

    def test_form_country_candidate_tickets_keep_names_ids_and_exact_lookup(self):
        source = packet()
        source["own"]["country_formations"][0]["support_candidates"] = [
            {"id": "PRU", "name": "普鲁士"},
            {"id": "AUS", "name": "奥地利"},
        ]
        source["actions"]["15"] = ["form_country", "f:germany", "PRU"]
        source["actions"]["16"] = ["form_country", "f:germany", "AUS"]
        c = Cabinet(source)

        self.assertEqual(c.form_country("f:germany"), 14)
        self.assertEqual(c.form_country("f:germany", "PRU"), 15)
        self.assertEqual(
            c.find("form_country", formation="德意志统一", candidate="普鲁士"),
            15,
        )
        self.assertEqual(c.find("form_country", candidate_id="AUS"), 16)
        detail = c.explain(15)
        self.assertEqual(detail["params"], {
            "formation_id": "f:germany", "candidate_id": "PRU",
        })
        self.assertIn("德意志统一", detail["text"])
        self.assertIn("普鲁士", detail["text"])
        self.assertIn("PRU", detail["text"])

        del source["actions"]["14"]
        without_direct = Cabinet(source)
        with self.assertRaises(CabinetLookupError):
            without_direct.form_country("f:germany")
        view = decision_view(source, [])
        self.assertEqual(view["brief"]["actions"]["15"],
                         ["form_country", "f:germany", "PRU"])
        self.assertEqual(
            view["brief"]["own"]["country_formations"][0]["support_candidates"],
            source["own"]["country_formations"][0]["support_candidates"],
        )
        self.assertIn("candidate_id", view["limits"])

    def test_no_contract_method_mutates_packet_or_action_arrays(self):
        original = deepcopy(self.packet)
        for kind in EXPECTED_FIELDS:
            for item in self.cabinet.actions(kind=kind):
                self.assertEqual(item["action"], original["actions"][str(item["id"])])
        picks = list(range(1, 15))
        decision = self.cabinet.decision(picks)
        self.assertEqual(decision["picks"], picks)
        self.assertEqual(decision["chosen"], [
            original["actions"][str(number)] for number in picks
        ])
        self.assertEqual(self.packet, original)


class BriefingAndAtlas(TestCase):
    def test_full_brief_exposes_exact_status_and_actions(self):
        source = packet()
        original = deepcopy(source)
        view = decision_view(source, [])
        self.assertEqual(source, original)
        self.assertEqual(view["brief"]["actions"], original["actions"])
        for field in (
            "state_decrees", "building_ownership", "companies",
            "political_movements", "country_formations",
        ):
            self.assertEqual(view["brief"]["own"][field], original["own"][field])
        self.assertIn("M4 状态", view["limits"])
        json.dumps(view, ensure_ascii=False)

    def test_topic_filter_selects_m4_status_and_actions_without_rewriting_ids(self):
        source = packet()
        industry = decision_view(
            source, [], {"topics": ["industry", "research"], "aim": "查产业", "constraints": "无"}
        )
        self.assertEqual(
            set(industry["brief"]["actions"]),
            {str(number) for number in range(3, 10)},
        )
        self.assertIn("building_ownership", industry["brief"]["own"])
        self.assertIn("companies", industry["brief"]["own"])
        self.assertNotIn("state_decrees", industry["brief"]["own"])
        self.assertNotIn("political_movements", industry["brief"]["own"])
        self.assertNotIn("country_formations", industry["brief"]["own"])

        politics = decision_view(
            source, [], {"topics": ["politics", "research"], "aim": "查政务", "constraints": "无"}
        )
        self.assertEqual(
            set(politics["brief"]["actions"]),
            {"1", "2", "10", "11", "12", "13", "14"},
        )
        self.assertIn("state_decrees", politics["brief"]["own"])
        self.assertIn("political_movements", politics["brief"]["own"])
        self.assertIn("country_formations", politics["brief"]["own"])
        self.assertNotIn("building_ownership", politics["brief"]["own"])
        self.assertNotIn("companies", politics["brief"]["own"])
        for key, action in politics["brief"]["actions"].items():
            self.assertEqual(action, source["actions"][key])
        json.dumps({"industry": industry, "politics": politics}, ensure_ascii=False)

    def test_planning_counts_match_m4_actions(self):
        view = planning_view(packet(), [])
        self.assertEqual(view["topics"]["industry"]["count"], 7)
        self.assertEqual(view["topics"]["politics"]["count"], 7)
        self.assertEqual(sum(view["topics"]["industry"]["kinds"].values()), 7)
        self.assertEqual(sum(view["topics"]["politics"]["kinds"].values()), 7)
        self.assertEqual(
            set(view["topics"]["industry"]["kinds"]),
            INDUSTRY_KINDS,
        )
        self.assertEqual(
            set(view["topics"]["politics"]["kinds"]),
            POLITICS_KINDS,
        )

    def test_atlas_reads_m4_structured_state_locations_only(self):
        out = atlas.glossary(packet())
        self.assertEqual({row["key"] for row in out["state"]}, {"WALES", "LOWLANDS"})
        self.assertEqual({row["key"] for row in out["country"]}, {"GBR", "FRA"})

        actions_only = {
            "seat": "GBR",
            "own": {},
            "actions": {
                "1": ["decree_add", "STATE_YORKSHIRE", "custom"],
                "2": ["decree_remove", "STATE_LOWLANDS", "custom"],
            },
        }
        self.assertEqual(
            {row["key"] for row in atlas.glossary(actions_only)["state"]},
            {"YORKSHIRE", "LOWLANDS"},
        )

        formations = {
            "seat": "GBR",
            "own": {"country_formations": [
                {"id": "GER", "name": "德意志"},
                {"id": "f:opaque", "name": "未知统一"},
            ]},
            "actions": {"1": ["form_country", "ITA"]},
        }
        self.assertEqual(
            {row["key"] for row in atlas.glossary(formations)["country"]},
            {"GBR", "GER", "ITA"},
        )


class LabelsAndRealPacketSmoke(TestCase):
    def test_presentation_labels_cover_all_m4_kinds(self):
        for key, action in packet()["actions"].items():
            kind = action[0]
            with self.subTest(kind=kind):
                self.assertNotEqual(label(kind), kind)
                text = action_text(action)
                self.assertIn(label(kind), text)
                for arg in action[1:]:
                    self.assertIn(str(arg), text)
        self.assertIn("custom_key", action_text(
            ["decree_add", "STATE_WALES", "custom_key"]
        ))
        formation = action_text(["form_country", "f:germany", "PRU"])
        self.assertIn("f:germany", formation)
        self.assertIn("普鲁士", formation)
        self.assertIn("PRU", formation)

    def test_current_real_packet_remains_compatible_when_supplied(self):
        path = os.environ.get("CABINET_REAL_PACKET")
        if not path:
            return
        source = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        cabinet = Cabinet(source)
        self.assertEqual(cabinet.ids, [int(key) for key, _, _ in _menu(source)])
        for number in cabinet.ids:
            action = source["actions"][str(number)]
            if action[0] in EXPECTED_FIELDS:
                detail = cabinet.explain(number)
                self.assertEqual(detail["kind"], action[0])
                self.assertEqual(detail["args"], action[1:])
