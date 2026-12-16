"""Offline contract tests for compact atlas and strategy notes on cabinet views."""
from copy import deepcopy
import json
from unittest import TestCase

from coach import atlas, strategy
from coach.briefing import _menu, decision_view


PLAN = {"topics": ["budget", "research"], "aim": "看预算与科研", "constraints": "不增税"}


def packet():
    return {
        "seat": "GBR",
        "date": "1836.2.1",
        "own": {
            "construction": {
                "capacity": 55, "government_use": 24, "private_use": 30, "unused": 0,
                "queue_weeks": 9,
                "one_level": {"pm_iron_frame_buildings": {
                    "added_capacity": 5, "inputs": {"wood": 40, "fabric": 20, "iron": 50, "tools": 10},
                    "full_use_materials_at_market_prices": 4900}},
            },
            "regions": {"YORKSHIRE": [0, 100, 0], "MIDLANDS": [5, 100, 10]},
            "diplomacy": {"upkeep": {"FRA": {"damage": 1}}},
            "industry_signals": {"market_shortages": ["fruit"], "input_shortage_sites": 0},
        },
        "public": {"FRA": {"rank": 2, "cash": -999, "research": "secret"}},
        "actions": {
            "1": ["build", "construction_sector", "YORKSHIRE", 1, -4751],
            "2": ["pm", "rye_farm", "MIDLANDS", 7, "old", "new", {"out_fruit": 7}],
            "3": ["tax", "high"],
            "4": ["research", "分馏"],
        },
    }


def all_topic_packet():
    source = packet()
    source["actions"].update({
        "11": ["tariff", "iron", "ImportTariffsHigh"],
        "12": ["tariff", "iron", "ExportTariffsHigh"],
        "13": ["law", "保障自由"],
        "14": ["mobilize", "1", "本土军团"],
        "15": ["colonize", "STATE_LOWLANDS", "苏格兰低地"],
        "16": ["journal", "j.1", "按钮甲"],
        "17": ["build", "tooling_workshop", "MIDLANDS", 1, 100],
    })
    return source


class AtlasView(TestCase):
    def test_keyed_compact_atlas_uses_only_filtered_brief(self):
        source = packet()
        original = deepcopy(source)
        full = decision_view(source, [])
        self.assertEqual(source, original)
        block = full["atlas"]
        self.assertEqual(set(block), {"country", "state"})
        self.assertEqual(block["country"]["GBR"][0], "大不列颠")
        self.assertIn("FRA", block["country"])
        self.assertIn("YORKSHIRE", block["state"])
        for rows in block.values():
            for value in rows.values():
                self.assertIsInstance(value, list)
                self.assertEqual(len(value), 3)
                self.assertTrue(all(isinstance(part, str) and part for part in value))
        dumped = json.dumps(block, ensure_ascii=False)
        self.assertNotIn("aliases", dumped)
        self.assertNotIn("secret", dumped)
        self.assertNotIn("secret", json.dumps(full, ensure_ascii=False))

        narrow = decision_view(source, [], PLAN)
        self.assertNotIn("state", narrow["atlas"])
        self.assertNotIn("YORKSHIRE", json.dumps(narrow["atlas"]))
        self.assertIn("country", narrow["atlas"])

    def test_action_numbers_and_values_are_unchanged(self):
        source = packet()
        view = decision_view(source, [])
        expected = {key: action for key, action, _ in _menu(source)}
        self.assertEqual(view["brief"]["actions"], expected)
        self.assertEqual(list(view["brief"]["actions"]), list(expected))
        narrow = decision_view(source, [], PLAN)
        for key, action in narrow["brief"]["actions"].items():
            self.assertEqual(source["actions"][key], action)

    def test_compact_atlas_omits_empty_kinds_and_unknown_codes(self):
        glossary = atlas.glossary({"seat": "GBR"})
        row = glossary["country"][0]
        self.assertEqual(strategy.compact_atlas(glossary),
                         {"country": {"GBR": [row["name"], row["modern"], row["context"]]}})
        self.assertEqual(strategy.compact_atlas(atlas.glossary({"seat": "ZZZ"})), {})
        self.assertEqual(strategy.compact_atlas({}), {})
        self.assertEqual(strategy.compact_atlas({"country": [], "state": [], "sea": []}), {})


class Notes(TestCase):
    def test_one_note_per_present_group_not_per_action(self):
        base = packet()
        notes = decision_view(base, [])["strategy_notes"]
        self.assertEqual(set(notes), {"construction", "pm", "budget", "research", "one_level", "shortages"})
        for absent in ("industry", "imports", "exports", "politics", "diplomacy", "military", "colonies", "journal"):
            self.assertNotIn(absent, notes)

        many = packet()
        for n in range(100, 200):
            many["actions"][str(n)] = ["build", "iron_mine", "YORKSHIRE", 0, 0]
        self.assertEqual(decision_view(many, [])["strategy_notes"], notes)

        self.assertEqual(strategy.strategy_notes({}), {})
        self.assertEqual(strategy.strategy_notes({"actions": {}}), {})

    def test_topics_come_from_the_visible_brief_and_direct_entry_still_works(self):
        view = decision_view(packet(), [], PLAN)
        self.assertEqual(set(view["strategy_notes"]), {"budget", "research"})
        self.assertEqual(strategy.strategy_notes(view["brief"]), view["strategy_notes"])
        self.assertEqual(set(strategy.strategy_notes(view["brief"], {"budget"})), {"budget"})

    def test_one_level_explains_names_codes_and_sector_cost(self):
        notes = decision_view(packet(), [])["strategy_notes"]
        text = notes["one_level"]
        self.assertIn("铁框架（pm_iron_frame_buildings）", text)
        self.assertIn("每级 +5 建造力", text)
        self.assertIn("木材（wood） 40", text)
        self.assertIn("布料（fabric） 20", text)
        self.assertIn("4900", text)
        self.assertIn("sector_cost", text)
        self.assertIn("不是利润", text)

        changed = packet()
        changed["own"]["construction"]["one_level"] = {"pm_test": {
            "added_capacity": 9, "inputs": {"coal": 3},
            "full_use_materials_at_market_prices": 7777}}
        text = decision_view(changed, [])["strategy_notes"]["one_level"]
        self.assertIn("每级 +9 建造力", text)
        self.assertIn("煤（coal） 3", text)
        self.assertIn("7777", text)
        self.assertNotIn("4900", text)

        none = packet()
        del none["own"]["construction"]["one_level"]
        self.assertNotIn("one_level", decision_view(none, [])["strategy_notes"])

    def test_one_level_compares_market_orders_with_raw_fields_and_fallback(self):
        source = packet()
        source["own"]["market_orders"] = {
            "wood": [20, 5249.467, 5156.506, 0],
            "fabric": [19, 5750.489, 6019.406, 0],
            "iron": [66, 1331.778, 702.53, 0],
            "tools": [42, 2016.253, 1888.8, 1],
        }
        text = decision_view(source, [])["strategy_notes"]["one_level"]
        self.assertIn("本期 market_orders 对照", text)
        self.assertIn("木材（wood） 单价20、买单5249.467、卖单5156.506", text)
        self.assertIn("买单>卖单 +92.961", text)
        self.assertIn("布料（fabric） 单价19、买单5750.489、卖单6019.406", text)
        self.assertIn("买单<卖单 -268.917", text)
        self.assertIn("短缺标记1（有短缺）", text)

        partial = packet()
        partial["own"]["market_orders"] = {"wood": [20, 5249.467, 5156.506, 0]}
        text = decision_view(partial, [])["strategy_notes"]["one_level"]
        self.assertIn("木材（wood）", text)
        self.assertNotIn("布料（fabric） 单价", text)

        no_book = packet()
        text = decision_view(no_book, [])["strategy_notes"]["one_level"]
        self.assertNotIn("market_orders 对照", text)

        missing = packet()
        missing["own"]["industry_signals"]["market_shortages"] = ["coal"]
        self.assertIn("coal", decision_view(missing, [])["strategy_notes"]["shortages"])

        with_book = packet()
        with_book["own"]["market_orders"] = {"fruit": [52, 1234.412, 584.868, 1]}
        self.assertIn("fruit 单价52、买单1234.412、卖单584.868、短缺标记1",
                      decision_view(with_book, [])["strategy_notes"]["shortages"])

    def test_notes_use_real_fields_and_drop_invented_rules(self):
        notes = decision_view(all_topic_packet(), [])["strategy_notes"]
        self.assertIn("capacity 为总建造力", notes["construction"])
        self.assertNotIn("月建造力", notes["construction"])
        self.assertIn("投入产出和岗位基准变化", notes["pm"])
        self.assertIn("[单价,买单,卖单,短缺标记]", notes["pm"])
        self.assertIn("legislation", notes["politics"])
        self.assertIn("days_left/percent/setback_count", notes["politics"])
        self.assertIn("可能", notes["imports"])
        self.assertIn("供需", notes["imports"])
        self.assertIn("可能", notes["exports"])
        self.assertIn("side_at_front", notes["military"])
        self.assertIn("side_traveling", notes["military"])
        self.assertIn("mobilize", notes["military"])
        self.assertIn("抵达", notes["military"])
        self.assertIn("每周创新点数", notes["research"])

        dumped = json.dumps(notes, ensure_ascii=False)
        for invented in ("短缺品别征", "一次一项", "暂停省成本", "需多周才解锁", "周进度", "月建造力"):
            self.assertNotIn(invented, dumped)

    def test_research_unknown_is_not_reported_as_none(self):
        unknown = packet()
        unknown["own"]["research"] = None
        text = decision_view(unknown, [])["strategy_notes"]["research"]
        self.assertIn("在研未知", text)
        self.assertNotIn("无在研", text)

        known = packet()
        known["own"]["research"] = "分馏"
        self.assertIn("在研 分馏", decision_view(known, [])["strategy_notes"]["research"])

    def test_budget_and_construction_examples_read_this_round(self):
        source = packet()
        source["own"].update({
            "weeklyDiff": 8898, "cash": 1399588, "resources": {"credit": 43344059},
            "budget": {"interest": 0, "investment_pool": 104146, "tax_waste": 0,
                       "uncollected_tax": 0},
            "tax_level": "medium", "salaries": "medium", "mil_salaries": "medium",
        })
        notes = decision_view(source, [])["strategy_notes"]
        self.assertIn("capacity 55", notes["construction"])
        self.assertIn("queue_weeks 9", notes["construction"])
        self.assertIn("预算可持续：本期 weeklyDiff 8898", notes["budget"])
        self.assertIn("resources.credit 43344059", notes["budget"])
        self.assertIn("investment_pool 104146", notes["budget"])

    def test_special_sessions_stay_short_and_monthly_free(self):
        event = {"seat": "GBR", "date": "1836.2.17",
                 "own": {"mode": "event_only", "events": [{"id": "e.1", "title": "事件"}]},
                 "actions": {"1": ["event", "e.1", 0, "同意"]}}
        treaty = {"seat": "GBR", "date": "1836.2.3",
                  "own": {"mode": "treaty_only", "letter": {"sender": "奥斯曼帝国", "title": "通商条约"}},
                  "actions": {"1": ["treaty_reply", "accept"]}}
        for source, key in ((event, "event"), (treaty, "treaty")):
            view = decision_view(source, [])
            self.assertEqual(set(view["strategy_notes"]), {key})
            self.assertLess(len(json.dumps(view["strategy_notes"], ensure_ascii=False)), 250)
            self.assertNotIn("atlas", view)
            for month in ("construction", "pm", "budget", "research"):
                self.assertNotIn(month, view["strategy_notes"])

    def test_country_comes_from_brief_and_empty_view_omits_empty_fields(self):
        other = packet()
        other["seat"] = "FRA"
        other["own"]["regions"] = {"LORRAINE": [1, 100, 0]}
        other["public"] = {}
        other["actions"] = {"1": ["tax", "high"]}
        block = decision_view(other, [])["atlas"]
        self.assertIn("FRA", block["country"])
        self.assertNotIn("GBR", block["country"])
        self.assertIn("LORRAINE", block["state"])
        self.assertNotIn("YORKSHIRE", block["state"])

        blank = {"seat": "ZZZ", "date": "1836.1.1", "own": {}, "actions": {}}
        view = decision_view(blank, [])
        self.assertNotIn("atlas", view)
        self.assertNotIn("strategy_notes", view)
