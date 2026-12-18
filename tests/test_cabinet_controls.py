"""Offline cabinet coverage for all registered control groups."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest import TestCase

from bridge import controls, m7_diplomacy_controls as m7
from tests.test_m5_controls_product import EXPECTED_FIELDS as M5_FIELDS
from coach.briefing import (
    TOPICS,
    _KINDS,
    _KIND_TOPIC,
    _menu,
    _topic,
    decision_view,
    planning_view,
)
from coach.cabinet import Cabinet, CabinetLookupError, _CONTROL_KINDS, _FIELDS, _KIND_NAMES, _M4_KINDS

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


CONTROL_ARGS = {
    "construction_pause": [],
    "construction_resume": [],
    "queue_move": [1, 111, "up"],
    "queue_index": [1, 111, 3],
    "queue_cancel": [1, 111],
    "auto_expand_on": [111],
    "auto_expand_off": [112],
    "construction_output_pause": [111],
    "construction_output_resume": [112],
    "downsize": [111],
    "subsidy_on": [111],
    "subsidy_off": [112],
    "pm_reset": [111],
    "consumption_tax": ["grain"],
    "research_unlock": ["Production", "Railways"],
    "research_enqueue": ["Production", "Steam Engines"],
    "research_remove": ["Society", "Nationalism"],
    "institution_stop": ["institution_schools"],
    "law_stop": ["law_public_schools"],
    "incorporate_state": [12, "LOWLANDS"],
    "disband_formation": ["army", "201"],
    "deploy_front": ["201", "301", "401"],
    "deploy_preview": ["201", "301", "401"],
    "deploy_status": ["201", "301"],
    "mob_option": ["201", "Infantry", "Mobilization Option"],
    "mob_all": [],
    "demob_all": [],
    "raise_conscripts": ["201"],
    "supply_priority": ["201", "high"],
    "borrow_setting": ["201", "Market"],
    "commander_recruit": ["701", "201", "army"],
    "commander_assign": ["702", "401", "navy"],
    "commander_unassign": ["701"],
    "commander_promote": ["702"],
    "commander_recruit_reserve": ["703"],
    "unit_type_default": ["201", "Infantry", "Line Infantry"],
    "unit_group_upgrade": ["201", "Infantry"],
    "unit_type_upgrade": ["201", "Infantry", "Line Infantry", "regular"],
    "unit_type_disband": ["201", "Infantry", "Line Infantry", "conscript"],
    "recruit_unit": [12, 900, "201", "Line Infantry"],
    "naval_mission_create": ["401", "Patrol"],
    "naval_mission_change": ["401", "Raiding"],
    "naval_mission_stop": ["401"],
    "naval_mission_area": ["401", "North Sea"],
    "ship_queue": ["Frigate"],
    "ship_queue_fleet": ["Frigate", "401"],
    "ship_cancel": [7],
    "ship_move": [7, "up"],
    "shipyard_pause": [],
    "shipyard_resume": [],
    "shipyard_supply_level": ["high"],
    "shipyard_default_fleet": ["401"],
    "ship_template_default": ["Frigate"],
    "ship_flagship": ["401", "HMS Test"],
    "ship_unflagship": ["401", "HMS Test"],
    "ship_repair": ["401", "HMS Test"],
    "ship_decommission": ["401", "HMS Test"],
    "ship_retrofit": ["401", "HMS Test"],
    "ship_cancel_retrofit": ["401", "HMS Test"],
    "fleet_recall": ["401"],
    "fleet_replace_lost": ["401"],
    "game_speed": [3],
    "treaty_accept": ["互惠条约", "fp1"],
    "treaty_decline": ["通商草案", "fp2"],
    "treaty_send": ["FRA", "12", "loc-FRA", "mutual", "trade_privilege", "贸易特权"],
    "play_support_initiator": ["莱茵争端", "FRA", "PRU", "play1"],
    "play_support_target": ["莱茵争端", "FRA", "PRU", "play1"],
    "play_declare_neutral": ["莱茵争端", "FRA", "PRU", "play1"],
    "play_yield": ["莱茵争端", "FRA", "PRU", "play1"],
    "wargoal_primary": ["割让莱茵兰", "play1", "goal1"],
    "foreign_action": ["increase_relations", "FRA", "12", "loc-FRA", "改善关系"],
    "colony_growth_pause": [12, "LOWLANDS"],
    "colony_growth_resume": [13, "YORKSHIRE"],
    "power_bloc_leave": ["大英帝国"],
    "power_bloc_kick": ["FRA", "12", "法国"],
    "power_bloc_principle_upgrade": ["internal_security", "内部安全"],
    "interest_group_stage": ["ig_industrialists"],
    "interest_group_unstage": ["ig_landowners"],
    "interest_group_reset": [],
    "interest_group_commit": [True],
    "character_interact": ["char-1", 0, "promote"],
    "decision_take": ["决议甲", 5, True],
    "journal_button": ["je_test", "按钮甲", "15", 2, False],
    "trade_subsidy": ["grain", "Export", "high"],
    "confirm_popup_yes": ["确认改组政府"],
    "confirm_popup_no": ["确认改组政府"],
    "declare_bankruptcy": [],
    "formation_station": ["1001;1002", "12", "约克"],
    "strategic_objective": ["1001;1002", "12", "约克", True],
    "play_start": ["FRA", 20, "法兰西岛", "夺取国家"],
    "formation_create": ["army", "东欧"],
    "formation_split": ["201", 50],
    "formation_transfer": ["201", "202", 50],
    "naval_invasion": [926, "澳门", "201", "401"],
}
CONTROL_IDS = {
    kind: number for number, (kind, _args) in enumerate(CONTROL_ARGS.items(), 1)
}


def full_packet():
    actions = {}
    for number, (kind, args) in enumerate(CONTROL_ARGS.items(), 1):
        actions[str(number)] = [kind, *args]
    return {
        "seat": "GBR",
        "date": "1836.6.1",
        "own": {
            "events": [],
            "construction_queue": [
                {"position": 1, "index": 0, "project": "iron_mine",
                 "state_id": 12, "building_id": 111, "weeks": 3},
            ],
            "military_controls": {
                "armies": [{"id": "201", "name": "本土军团"}],
                "fleets": [{"id": "401", "name": "皇家舰队"}],
                "fronts": [{"id": "301", "name": "西欧前线"}],
                "officers": {
                    "unassigned_generals": [{"id": "701", "name": "亨利 哈丁"}],
                    "unassigned_admirals": [{"id": "702", "name": "约翰 科尔伯恩"}],
                },
            },
            "operations_controls": {
                "armies": [
                    {"id": "201", "name": "本土军团"},
                    {"id": "202", "name": "远征军团"},
                ],
                "fleets": [{"id": "401", "name": "皇家舰队"}],
                "naval_invasion_targets": [
                    {"state_id": "926", "state_name": "澳门", "country": "POR"},
                ],
            },
            "construction_paused": False,
            "research_queue": [],
            "institution_changes": ["institution_schools"],
            "enacting_law": "law_public_schools",
            "incorporate_candidates": ["LOWLANDS"],
            "government_staged": ["ig_industrialists"],
            "independent_potential": ["ig_landowners"],
            "independent_staged": [],
            "character_interactions": 1,
            "trade_subsidies": [{"goods": "grain", "side": "Export", "active": []}],
            "can_declare_bankruptcy": True,
            "decisions_available": 1,
            "journal_buttons_available": 1,
            "civic_confirmation": {"description": "确认改组政府"},
            "decisions": {"决议甲": {"description": "执行决议", "cost": 1}},
            "journal_details": {
                "je_test": {
                    "title": "测试日志", "instance": "15",
                    "buttons": {"按钮甲": {"description": "测试按钮", "cost": 2}},
                },
            },
            "foreign_controls": {
                "draft_treaties": [],
                "diplomatic_plays": [],
                "war_goals": [],
                "general_diplomatic_actions": [],
                "growing_colonies": [],
                "power_bloc": {"in_bloc": True, "name": "大英帝国"},
            },
        },
        "public": {},
        "actions": actions,
    }


class Coverage(TestCase):
    def test_catalog_covers_every_registered_plugin_kind(self):
        registered = controls.kinds()
        m6 = {"screen_clear", "wargoal_add"}
        self.assertEqual(len(registered), 108 + len(M5_FIELDS) + len(m6) + len(m7.KINDS))
        self.assertEqual(
            set(CONTROL_ARGS) | _M4_KINDS | set(M5_FIELDS) | m6 | set(m7.KINDS),
            registered,
        )
        self.assertTrue(registered <= set(_FIELDS))
        self.assertTrue(registered <= set(_KIND_NAMES))
        self.assertEqual(_CONTROL_KINDS, registered)
        self.assertTrue(registered <= set(_KIND_TOPIC))
        for topic in _KIND_TOPIC.values():
            self.assertIn(topic, TOPICS)

    def test_every_kind_is_discoverable_explained_and_translated(self):
        cabinet = Cabinet(full_packet())
        self.assertEqual(len(cabinet.ids), 94)
        for number, (kind, args) in enumerate(CONTROL_ARGS.items(), 1):
            with self.subTest(kind=kind):
                self.assertEqual([x["id"] for x in cabinet.actions(kind=kind)], [number])
                self.assertEqual([x["id"] for x in cabinet.actions(kind=_KIND_NAMES[kind])],
                                 [number])
                detail = cabinet.explain(number)
                self.assertEqual(detail["params"],
                                 dict(zip(_FIELDS[kind], args)))
                self.assertIn(_KIND_NAMES[kind], detail["text"])
                self.assertNotEqual(detail["text"], " ".join(map(str, [kind, *args])))
                for field, value in zip(_FIELDS[kind], args):
                    self.assertEqual(cabinet.find(kind, **{field: value}), number)
                if not args:
                    self.assertEqual(cabinet.find(kind), number)
                overview = cabinet.explain(kind)
                self.assertEqual(overview["kind_label"], _KIND_NAMES[kind])
                self.assertEqual(overview["ids"], [number])

    def test_topics_partition_all_controls_without_other_fallback(self):
        allowed_other = {"game_speed", "confirm_popup_yes", "confirm_popup_no", "screen_clear"}
        for kind in controls.kinds():
            topic = _KIND_TOPIC[kind]
            if kind in allowed_other:
                self.assertEqual(topic, "other")
            else:
                self.assertNotEqual(topic, "other", kind)
        self.assertEqual(_topic(["trade_subsidy", "grain", "Export", "high"]), "exports")
        self.assertEqual(_topic(["trade_subsidy", "grain", "Import", "high"]), "imports")

        packet = full_packet()
        cabinet = Cabinet(packet)
        for topic in set(_KIND_TOPIC.values()) | {"exports"}:
            expected = {
                int(key) for key, action, actual in _menu(packet)
                if actual == topic
            }
            self.assertEqual({item["id"] for item in cabinet.actions(topic=topic)}, expected)

    def test_country_and_geography_queries_use_atlas_aliases(self):
        cabinet = Cabinet(full_packet())
        self.assertEqual(cabinet.find("foreign_action", country="法国"),
                         CONTROL_IDS["foreign_action"])
        self.assertEqual(cabinet.find("treaty_send", country="法国"),
                         CONTROL_IDS["treaty_send"])
        self.assertEqual(cabinet.find("play_support_target", target="普鲁士"),
                         CONTROL_IDS["play_support_target"])
        self.assertEqual(cabinet.find("incorporate_state", state="苏格兰低地"),
                         CONTROL_IDS["incorporate_state"])
        self.assertEqual(cabinet.find("power_bloc_kick", member_tag="法国"),
                         CONTROL_IDS["power_bloc_kick"])

    def test_no_candidate_or_explain_list_is_truncated(self):
        packet = full_packet()
        base = len(packet["actions"])
        for offset in range(150):
            packet["actions"][str(base + offset + 1)] = ["improve", "FRA"]
        cabinet = Cabinet(packet)
        ids = [item["id"] for item in cabinet.find_all("improve")]
        self.assertEqual(len(ids), 150)
        self.assertEqual(len(cabinet.explain("improve")["ids"]), 150)
        with self.assertRaises(CabinetLookupError) as caught:
            cabinet.find("improve")
        self.assertEqual(len(getattr(caught.exception, "candidates", [])), 150)


class Convenience(TestCase):
    def setUp(self):
        self.cabinet = Cabinet(full_packet())

    def test_domestic_helpers(self):
        c = self.cabinet
        self.assertEqual(c.pause_construction(), 1)
        self.assertEqual(c.resume_construction(), 2)
        self.assertEqual(c.queue_move(1, 111, "up"), 3)
        self.assertEqual(c.queue_index(1, 111, 3), 4)
        self.assertEqual(c.queue_cancel(1, 111), 5)
        self.assertEqual(c.auto_expand(111), 6)
        self.assertEqual(c.auto_expand(112, enabled=False), 7)
        self.assertEqual(c.construction_output(111, enabled=False), 8)
        self.assertEqual(c.construction_output(112), 9)
        self.assertEqual(c.downsize(111), 10)
        self.assertEqual(c.building_subsidy(111), 11)
        self.assertEqual(c.building_subsidy(112, enabled=False), 12)
        self.assertEqual(c.reset_pm(111), 13)
        self.assertEqual(c.consumption_tax("谷物"), 14)
        self.assertEqual(c.unlock_research("生产", "Railways"), 15)
        self.assertEqual(c.enqueue_research("Production", "Steam Engines"), 16)
        self.assertEqual(c.remove_research("Society", "Nationalism"), 17)
        self.assertEqual(c.stop_institution("教育"), 18)
        self.assertEqual(c.stop_law("公立学校"), 19)
        self.assertEqual(c.incorporate_state(state="苏格兰低地"), 20)

    def test_military_helpers(self):
        c = self.cabinet
        self.assertEqual(c.disband_formation("army", 201), 21)
        self.assertEqual(c.formation_create("army", "东欧"),
                         CONTROL_IDS["formation_create"])
        self.assertEqual(c.formation_split(201, 50),
                         CONTROL_IDS["formation_split"])
        self.assertEqual(c.formation_transfer(201, 202, 50),
                         CONTROL_IDS["formation_transfer"])
        self.assertEqual(c.naval_invasion(926, "澳门", 201, 401),
                         CONTROL_IDS["naval_invasion"])
        self.assertEqual(c.find("formation_split", source_id="本土军团"),
                         CONTROL_IDS["formation_split"])
        self.assertEqual(
            c.find("formation_transfer", source_id="本土军团", target_id="远征军团"),
            CONTROL_IDS["formation_transfer"],
        )
        self.assertEqual(
            c.find("naval_invasion", state_name="澳门", army_id="本土军团",
                   fleet_id="皇家舰队"),
            CONTROL_IDS["naval_invasion"],
        )
        self.assertEqual(c.deploy_front(201, 301, 401), 22)
        self.assertEqual(c.deploy_preview(201, 301, 401), 23)
        self.assertEqual(c.deploy_status(201, 301), 24)
        self.assertEqual(c.mobilize_option(201, "Infantry", "Mobilization Option"), 25)
        self.assertEqual(c.mobilize_all(), 26)
        self.assertEqual(c.demobilize_all(), 27)
        self.assertEqual(c.raise_conscripts(201), 28)
        self.assertEqual(c.supply_priority(201, "高"), 29)
        self.assertEqual(c.borrow_setting(201, "Market"), 30)
        self.assertEqual(c.commander_recruit(701, 201, "army"), 31)
        self.assertEqual(c.commander_assign(702, 401, "navy"), 32)
        self.assertEqual(c.commander_unassign(701), 33)
        self.assertEqual(
            c.formation_station("1001;1002", "12", "约克"),
            CONTROL_IDS["formation_station"],
        )
        self.assertEqual(
            c.strategic_objective("1001;1002", "12", "约克", True),
            CONTROL_IDS["strategic_objective"],
        )
        self.assertEqual(c.commander_promote(702), 34)
        self.assertEqual(c.commander_recruit_reserve(703), 35)
        self.assertEqual(c.unit_type_default(201, "Infantry", "Line Infantry"), 36)
        self.assertEqual(c.unit_group_upgrade(201, "Infantry"), 37)
        self.assertEqual(c.unit_type_upgrade(201, "Infantry", "Line Infantry", "regular"), 38)
        self.assertEqual(c.unit_type_disband(201, "Infantry", "Line Infantry", "conscript"), 39)
        self.assertEqual(c.recruit_unit(12, 900, 201, "Line Infantry"), 40)
        self.assertEqual(c.naval_mission_create(401, "Patrol"), 41)
        self.assertEqual(c.naval_mission_change(401, "Raiding"), 42)
        self.assertEqual(c.naval_mission_stop(401), 43)
        self.assertEqual(c.naval_mission_area(401, "北海"), 44)
        self.assertEqual(c.ship_queue("Frigate"), 45)
        self.assertEqual(c.ship_queue("Frigate", fleet_id=401), 46)
        self.assertEqual(c.ship_cancel(7), 47)
        self.assertEqual(c.ship_move(7, "up"), 48)
        self.assertEqual(c.shipyard_pause(), 49)
        self.assertEqual(c.shipyard_resume(), 50)
        self.assertEqual(c.shipyard_supply_level("高"), 51)
        self.assertEqual(c.shipyard_default_fleet(401), 52)
        self.assertEqual(c.ship_template_default("Frigate"), 53)
        self.assertEqual(c.ship_flagship(401, "HMS Test"), 54)
        self.assertEqual(c.ship_unflagship(401, "HMS Test"), 55)
        self.assertEqual(c.ship_repair(401, "HMS Test"), 56)
        self.assertEqual(c.ship_decommission(401, "HMS Test"), 57)
        self.assertEqual(c.ship_retrofit(401, "HMS Test"), 58)
        self.assertEqual(c.ship_cancel_retrofit(401, "HMS Test"), 59)
        self.assertEqual(c.fleet_recall(401), 60)
        self.assertEqual(c.fleet_replace_lost(401), 61)
        self.assertEqual(c.game_speed(3), 62)

    def test_foreign_and_civic_helpers(self):
        c = self.cabinet
        self.assertEqual(c.accept_treaty("互惠条约"), 63)
        self.assertEqual(c.decline_treaty("通商草案"), 64)
        self.assertEqual(c.treaty_send("法国", "trade_privilege"), 65)
        self.assertEqual(c.support_initiator(play="莱茵争端", initiator="FRA", target="PRU"), 66)
        self.assertEqual(c.support_target(play="莱茵争端", initiator="FRA", target="PRU"), 67)
        self.assertEqual(c.declare_neutral(play="莱茵争端", initiator="FRA", target="PRU"), 68)
        self.assertEqual(c.yield_play(play="莱茵争端", initiator="FRA", target="PRU"), 69)
        self.assertEqual(c.wargoal_primary("割让莱茵兰"), 70)
        self.assertEqual(c.foreign_action("increase_relations", "法国"), 71)
        self.assertEqual(c.colony_growth_pause(name="苏格兰低地"), 72)
        self.assertEqual(c.colony_growth_resume(name="约克郡"), 73)
        self.assertEqual(c.power_bloc_leave("大英帝国"), 74)
        self.assertEqual(c.power_bloc_kick("法国"), 75)
        self.assertEqual(c.power_bloc_principle_upgrade("internal_security", "内部安全"), 76)
        self.assertEqual(c.interest_group_stage("实业家"), 77)
        self.assertEqual(c.interest_group_unstage("地主"), 78)
        self.assertEqual(c.interest_group_reset(), 79)
        self.assertEqual(c.interest_group_commit(True), 80)
        self.assertEqual(c.character_interact("char-1", 0, "promote"), 81)
        self.assertEqual(c.decision_take("决议甲"), 82)
        self.assertEqual(c.journal_button("按钮甲"), 83)
        self.assertEqual(c.trade_subsidy("谷物", "出口", "高"), 84)
        self.assertEqual(c.confirm_popup("确认改组政府"), 85)
        self.assertEqual(c.confirm_popup("确认改组政府", accept=False), 86)
        self.assertEqual(c.declare_bankruptcy(), 87)
        self.assertEqual(
            c.play_start("FRA", 20, "法兰西岛", "夺取国家"),
            CONTROL_IDS["play_start"],
        )

    def test_decision_keeps_original_ids(self):
        c = self.cabinet
        picks = [c.queue_move(1, 111, "up"), c.deploy_front(201, 301, 401),
                 c.treaty_send("法国", "trade_privilege")]
        decision = c.decision(picks, line="跨板块执行。")
        self.assertEqual(decision["picks"], [3, 22, 65])
        self.assertEqual(decision["chosen"], [
            c.packet["actions"]["3"], c.packet["actions"]["22"], c.packet["actions"]["65"],
        ])


class Briefing(TestCase):
    def test_all_control_kinds_enter_topic_counts_and_actions_unchanged(self):
        packet = full_packet()
        original = deepcopy(packet)
        view = decision_view(packet, [])
        self.assertEqual(packet, original)
        self.assertEqual(view["brief"]["actions"], packet["actions"])
        self.assertIn("FRA", view["atlas"]["country"])
        self.assertIn("PRU", view["atlas"]["country"])
        self.assertIn("LOWLANDS", view["atlas"]["state"])
        self.assertIn("NORTH_SEA", view["atlas"]["sea"])
        counts = Counter(topic for _, _, topic in _menu(packet))
        self.assertGreater(counts["military"], 30)
        self.assertEqual(counts["exports"], 1)
        plan_view = planning_view(packet, [])
        self.assertEqual(plan_view["topics"]["exports"]["kinds"]["trade_subsidy"], 1)
        self.assertEqual(plan_view["topics"]["military"]["count"], counts["military"])

    def test_control_status_fields_follow_topic_plan(self):
        packet = full_packet()
        full = decision_view(packet, [])["brief"]["own"]
        for field in (
            "construction_queue", "research_queue", "institution_changes",
            "foreign_controls", "military_controls", "trade_subsidies",
            "government_staged", "decisions_available", "civic_confirmation",
        ):
            self.assertIn(field, full)
        plan = {"topics": ["construction", "military", "diplomacy", "politics", "other"],
                "aim": "检查控制面", "constraints": "只查不扩权"}
        own = decision_view(packet, [], plan)["brief"]["own"]
        for field in (
            "construction_queue", "military_controls", "foreign_controls",
            "government_staged", "civic_confirmation",
        ):
            self.assertIn(field, own)
        self.assertNotIn("research_queue", own)

    def test_new_journal_controls_include_button_details_and_confirmation(self):
        view = decision_view(full_packet(), [])["brief"]["own"]
        choices = view["journal_choices"]
        button = next(row for row in choices.values() if row["kind"] == "journal_button")
        decision = next(row for row in choices.values() if row["kind"] == "decision_take")
        self.assertEqual(button["journal"]["title"], "测试日志")
        self.assertEqual(button["description"], "测试按钮")
        self.assertFalse(button["asks"])
        self.assertEqual(decision["description"], "执行决议")
        self.assertTrue(decision["asks"])

    def test_serialisable_views(self):
        packet = full_packet()
        json.dumps(decision_view(packet, []), ensure_ascii=False)
        json.dumps(planning_view(packet, []), ensure_ascii=False)
        self.assertEqual(set(_KINDS) - set(TOPICS), set())
