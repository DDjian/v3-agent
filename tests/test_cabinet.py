"""Offline contract tests for coach.cabinet.Cabinet on seat packets."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from bridge.actions import Action
from bridge.campaign import check_vote
from bridge.referee import Seat
from coach.cabinet import Cabinet, CabinetLookupError

ROOT = Path(__file__).resolve().parents[1]
REAL_PACKET = os.environ.get("CABINET_REAL_PACKET")


def packet():
    return {
        "seat": "GBR",
        "date": "1836.2.1",
        "own": {
            "events": [],
            "diplomacy": {"upkeep": {"FRA": {"improve": 300.0, "damage": 200.0}}},
        },
        "public": {"FRA": {"rank": 2}},
        "actions": {
            "7": ["tax", "high"],
            "9": ["civil", "low"],
            "11": ["build", "iron_mine", "WALES", 0, 0],
            "12": ["build", "iron_mine", "YORKSHIRE", 4, 1117],
            "13": ["build", "construction_sector", "LOWLANDS", 1, -4751],
            "14": ["build", "iron_mine", "LOWLANDS", 1, 1023],
            "20": ["pm", "rye_farm", "MIDLANDS", 10, "pm_no_secondary", "pm_apple_orchards", {"out_fruit": 7}],
            "21": ["pm", "rye_farm", "MIDLANDS", 10, "pm_no_secondary", "pm_potatoes", {"out_grain": -10}],
            "22": ["tariff", "iron", "ImportTariffsHigh"],
            "23": ["tariff", "iron", "ImportTariffsLow"],
            "24": ["tariff", "iron", "ExportTariffsHigh"],
            "31": ["improve", "FRA"],
            "32": ["damage", "FRA"],
            "33": ["improve", "AUS"],
            "34": ["research", "分馏"],
            "35": ["law", "保障自由"],
            "36": ["institution", "教育", 2],
            "37": ["promote", "亨利 哈丁"],
            "38": ["assign", "亨利 哈丁", "本土军团"],
            "39": ["reform", 0, 85, 0, 0],
            "40": ["mobilize", "1", "本土军团"],
            "41": ["demobilize", "2", "皇家海军陆战队"],
            "42": ["colonize", "STATE_LOWLANDS", "苏格兰低地"],
            "43": ["pause_colony", "黄金海岸"],
            "44": ["journal", "je_test", "按钮甲"],
            "45": ["decision", "决议甲"],
            "49": ["priority", 3, "iron_mine", "WALES"],
        },
    }


def special_packet(mode, actions, events=None):
    return {
        "seat": "GBR",
        "date": "1836.2.17",
        "own": {
            "mode": mode,
            "as_of": "1836.2.1",
            "events": list(events or []),
            "letter": {"seat": "GBR", "sender": "FRA", "title": "测试来函"},
        },
        "actions": actions,
    }


class Discovery(TestCase):
    def setUp(self):
        self.source = packet()
        self.cabinet = Cabinet(self.source)

    def test_actions_are_discoverable_with_original_id_and_raw_arguments(self):
        out = self.cabinet.actions()
        self.assertEqual([x["id"] for x in out], [int(k) for k in self.source["actions"]])
        item = next(x for x in out if x["id"] == 11)
        self.assertEqual(set(item), {"id", "kind", "args", "action", "text", "topic"})
        self.assertEqual(item["kind"], "build")
        self.assertEqual(item["action"], self.source["actions"]["11"])
        self.assertEqual(item["args"], self.source["actions"]["11"][1:])
        self.assertIn("铁矿", item["text"])
        self.assertIn("威尔士", item["text"])
        for entry in out:
            self.assertTrue(entry["text"].strip(), entry["id"])

    def test_kind_topic_query_and_limit_filters(self):
        self.assertEqual([x["id"] for x in self.cabinet.actions(kind="build")], [11, 12, 13, 14])
        self.assertEqual([x["id"] for x in self.cabinet.actions(kind="建造")], [11, 12, 13, 14])
        construction = {x["id"] for x in self.cabinet.actions(topic="construction")}
        self.assertIn(13, construction)
        self.assertIn(12, construction)
        self.assertIn(20, {x["id"] for x in self.cabinet.actions(topic="pm")})
        self.assertIn(7, {x["id"] for x in self.cabinet.actions(topic="budget")})
        self.assertEqual([x["id"] for x in self.cabinet.search("铁矿")], [11, 12, 14, 49])
        self.assertEqual([x["id"] for x in self.cabinet.search("铁矿", kind="build", limit=2)], [11, 12])
        self.assertEqual(self.cabinet.search("没有这个词"), [])
        self.assertEqual(len(self.cabinet.search("")), len(self.source["actions"]))

    def test_search_reads_text_dynamic_names_and_raw_arguments(self):
        self.assertIn(31, [x["id"] for x in self.cabinet.search("法国")])
        self.assertIn(34, [x["id"] for x in self.cabinet.search("分馏")])
        self.assertIn(22, [x["id"] for x in self.cabinet.search("ImportTariffsHigh")])
        self.assertIn(13, [x["id"] for x in self.cabinet.search("苏格兰低地")])
        self.assertIn(20, [x["id"] for x in self.cabinet.search("pm_apple_orchards")])

    def test_explain_by_id_action_item_and_kind(self):
        by_id = self.cabinet.explain(20)
        self.assertEqual(by_id["kind"], "pm")
        self.assertEqual(by_id["params"]["new"], "pm_apple_orchards")
        self.assertIn("pm_apple_orchards", by_id["text"])
        self.assertEqual(self.cabinet.explain(self.source["actions"]["20"]), by_id)
        self.assertEqual(self.cabinet.explain(self.cabinet.actions(kind="tax")[0]), self.cabinet.explain(7))
        overview = self.cabinet.explain("build")
        self.assertEqual(overview["count"], 4)
        self.assertIn("building", overview["fields"])
        with self.assertRaises(ValueError):
            self.cabinet.explain(999999)

    def test_summary_and_no_packet_mutation(self):
        before = deepcopy(self.source)
        summary = self.cabinet.summary()
        self.assertEqual(summary["total"], len(self.source["actions"]))
        self.assertEqual(summary["kinds"]["build"], 4)
        self.cabinet.search("铁矿")
        self.cabinet.explain(11)
        self.cabinet.decision([11, 11, 7])
        self.assertEqual(self.source, before)

    def test_visible_menu_is_exactly_briefing_menu(self):
        from coach.briefing import _menu

        source = packet()
        source["actions"].update({
            "60": ["event", "evt.1", 0, "同意"],
            "61": ["event", "evt.1", 1, "反对"],
            "62": ["allow_expiry", "evt.1"],
            "63": ["allow_expiry", "evt.2"],
            "64": ["treaty_reply", "accept"],
        })
        cabinet = Cabinet(source)
        self.assertEqual(cabinet.ids, [int(k) for k, _, _ in _menu(source)])
        self.assertIn(60, cabinet.ids)
        self.assertIn(63, cabinet.ids)
        self.assertNotIn(62, cabinet.ids)
        self.assertNotIn(64, cabinet.ids)
        with self.assertRaises(CabinetLookupError):
            cabinet.find("treaty_reply", reply="accept")
        with self.assertRaises(ValueError):
            cabinet.decision([64])


class Lookup(TestCase):
    def setUp(self):
        self.cabinet = Cabinet(packet())

    def test_convenience_calls_and_named_parameters(self):
        self.assertEqual(self.cabinet.build("铁矿", "威尔士"), 11)
        self.assertEqual(self.cabinet.build("铁矿", "约克郡"), 12)
        self.assertEqual(self.cabinet.build("iron_mine", "WALES"), 11)
        self.assertEqual(self.cabinet.find("build", building="铁矿", state="威尔士"), 11)
        self.assertEqual(self.cabinet.find("build", 建筑="铁矿", 州="威尔士"), 11)
        self.assertEqual(self.cabinet.improve("法国"), 31)
        self.assertEqual(self.cabinet.research("分馏"), 34)
        self.assertEqual(self.cabinet.find("law", name="保障自由"), 35)
        self.assertEqual(self.cabinet.find("tax", level="高"), 7)
        self.assertEqual(self.cabinet.find("institution", institution="教育", level=2), 36)
        self.assertEqual(self.cabinet.pm("黑麦农场", "英格兰中部", new="pm_apple_orchards"), 20)
        self.assertEqual(self.cabinet.find("tariff", good="iron", setting="ImportTariffsHigh"), 22)
        self.assertEqual(self.cabinet.find("reform", index=0), 39)
        self.assertEqual(self.cabinet.find("mobilize", army="本土军团"), 40)

    def test_ambiguity_returns_candidates_instead_of_picking_first(self):
        with self.assertRaises(CabinetLookupError) as caught:
            self.cabinet.find("build", building="铁矿")
        self.assertEqual([x["id"] for x in caught.exception.candidates], [11, 12, 14])
        self.assertIn("11", str(caught.exception))
        self.assertEqual([x["id"] for x in self.cabinet.find_all("build", building="铁矿")], [11, 12, 14])
        with self.assertRaises(CabinetLookupError):
            self.cabinet.find("build", building="不存在的矿")

    def test_matching_uses_current_actions_not_a_static_table(self):
        other = Cabinet({"seat": "GBR", "date": "1836.2.1", "own": {},
                         "actions": {"1": ["tax", "high"]}})
        with self.assertRaises(CabinetLookupError):
            other.find("build", building="铁矿")

    def test_required_parameter_missing_is_not_guessed(self):
        with self.assertRaises(CabinetLookupError):
            self.cabinet.find("improve")
        with self.assertRaises(ValueError):
            self.cabinet.find("build", nope="x")

    def test_alias_matching_keeps_every_candidate(self):
        source = packet()
        source["actions"]["15"] = ["build", "iron_mine", "FRENCH_LOW_COUNTRIES", 0, 0]
        cabinet = Cabinet(source)
        found = cabinet.find_all("build", state="低地")
        self.assertEqual([x["id"] for x in found], [13, 14, 15])
        with self.assertRaises(CabinetLookupError) as caught:
            cabinet.find("build", state="低地")
        self.assertEqual([x["id"] for x in caught.exception.candidates], [13, 14, 15])

    def test_geography_aliases_prefer_atlas_over_stale_label_aliases(self):
        source = {"seat": "GBR", "date": "1836.2.1", "own": {},
                  "actions": {"1": ["improve", "CHI"], "2": ["improve", "QNG"],
                              "3": ["improve", "GBR"], "4": ["improve", "FRA"]}}
        cabinet = Cabinet(source)
        self.assertEqual([x["id"] for x in cabinet.find_all("improve", country="大清")], [1])
        self.assertEqual([x["id"] for x in cabinet.find_all("improve", country="QNG")], [2])
        self.assertEqual([x["id"] for x in cabinet.find_all("improve", country="英国")], [3])
        self.assertEqual([x["id"] for x in cabinet.find_all("improve", country="法国")], [4])

    def test_colonize_geographic_key_accepts_state_prefix_and_atlas_alias(self):
        self.assertEqual(self.cabinet.find("colonize", key="STATE_LOWLANDS"), 42)
        self.assertEqual(self.cabinet.find("colonize", key="LOWLANDS"), 42)
        self.assertEqual(self.cabinet.find("colonize", key="苏格兰低地"), 42)
        self.assertEqual(self.cabinet.find("colonize", name="苏格兰低地"), 42)

    def test_state_prefix_is_only_a_state_alias(self):
        self.assertEqual([x["id"] for x in self.cabinet.find_all("build", state="STATE_LOWLANDS")], [13, 14])
        with self.assertRaises(CabinetLookupError):
            self.cabinet.find("improve", country="STATE_FRA")
        with self.assertRaises(CabinetLookupError):
            self.cabinet.find("research", name="STATE_分馏")
        literal = Cabinet({"seat": "GBR", "date": "1836.2.1", "own": {},
                           "actions": {"1": ["research", "STATE_XX"]}})
        with self.assertRaises(CabinetLookupError):
            literal.find_all("research", name="XX")

    def test_play_stance_initiator_and_target_match_by_country(self):
        source = {"seat": "GBR", "date": "1836.2.1",
                  "own": {"diplomacy": {"play_status": {}}},
                  "actions": {"1": ["play_stance", "倾向发起方", "某博弈", "FRA", "PRU",
                                    "紧张", "1836年6月1日", 0]}}
        cabinet = Cabinet(source)
        self.assertEqual(cabinet.find("play_stance", initiator="法国"), 1)
        self.assertEqual(cabinet.find("play_stance", target="普鲁士"), 1)
        self.assertEqual(cabinet.find("play_stance", initiator="FRA", target="PRU"), 1)
        text = cabinet.explain(1)["text"]
        self.assertIn("法国", text)
        self.assertIn("普鲁士", text)
        self.assertIn("开局 1836年6月1日", text)
        self.assertIn("升级数 0", text)
        self.assertNotIn("等级 0", text)

    def test_unknown_code_passes_through_when_it_is_in_actions(self):
        source = {"seat": "GBR", "date": "1836.2.1", "own": {},
                  "actions": {"1": ["build", "mystery_mill", "NOWHERE", 0, 0]}}
        cabinet = Cabinet(source)
        self.assertEqual(cabinet.find("build", building="mystery_mill", state="NOWHERE"), 1)

    def test_duplicate_action_arrays_are_not_resolved_to_the_first(self):
        source = {"seat": "GBR", "date": "1836.2.1", "own": {},
                  "actions": {"1": ["tax", "high"], "2": ["tax", "high"]}}
        cabinet = Cabinet(source)
        with self.assertRaises(CabinetLookupError) as caught:
            cabinet.explain(["tax", "high"])
        self.assertEqual([x["id"] for x in caught.exception.candidates], [1, 2])
        with self.assertRaises(CabinetLookupError):
            cabinet.decision([["tax", "high"]])
        with self.assertRaises(CabinetLookupError):
            cabinet.find("tax", level="高")


class Decisions(TestCase):
    def setUp(self):
        self.cabinet = Cabinet(packet())

    def test_decision_shape_matches_coach_and_referee_fields(self):
        decision = self.cabinet.decision(
            [11, 11, 31], line="本月扩铁矿。", why="利润高。", watch="建造力。", strategy="重工业。")
        self.assertEqual(set(decision), {"seat", "date", "provided_ids", "picks", "chosen",
                                          "line", "why", "watch", "strategy"})
        self.assertEqual(decision["seat"], "GBR")
        self.assertEqual(decision["date"], "1836.2.1")
        self.assertEqual(decision["provided_ids"], [int(k) for k in self.cabinet.packet["actions"]])
        self.assertEqual(decision["picks"], [11, 11, 31])
        self.assertEqual(decision["chosen"], [self.cabinet.packet["actions"]["11"],
                                              self.cabinet.packet["actions"]["11"],
                                              self.cabinet.packet["actions"]["31"]])
        self.assertEqual(decision["line"], "本月扩铁矿。")

    def test_repeated_build_allowed_and_non_build_duplicates_rejected(self):
        okay = self.cabinet.decision([11, 11, 11, 7])
        self.assertEqual(okay["picks"].count(11), 3)
        with self.assertRaises(ValueError):
            self.cabinet.decision([7, 7])
        with self.assertRaises(ValueError):
            self.cabinet.decision([31, 31])

    def test_missing_ids_and_bools_rejected(self):
        for picks in ([999], [True], ["x"]):
            with self.subTest(picks=picks), self.assertRaises((ValueError, TypeError)):
                self.cabinet.decision(picks)

    def test_special_sessions_expose_only_selectable_answers(self):
        event = special_packet("event_only", {
            "1": ["event", "evt.1", 0, "同意"],
            "2": ["event", "evt.1", 1, "反对"],
            "3": ["allow_expiry", "evt.1"],
            "4": ["tax", "high"],
            "5": ["research", "分馏"],
        })
        cabinet = Cabinet(event)
        self.assertEqual([x["id"] for x in cabinet.actions()], [1, 2])
        self.assertEqual(cabinet.decision([1])["chosen"], [["event", "evt.1", 0, "同意"]])
        for picks in ([], [3], [4], [1, 2]):
            with self.subTest(picks=picks), self.assertRaises(ValueError):
                cabinet.decision(picks)
        with self.assertRaises(ValueError):
            Cabinet(special_packet("event_only", {"3": ["allow_expiry", "evt.1"]}))

        treaty = special_packet("treaty_only", {
            "1": ["treaty_reply", "accept"],
            "2": ["treaty_reply", "decline"],
            "3": ["treaty_reply", "maybe"],
            "4": ["tax", "high"],
        })
        cabinet = Cabinet(treaty)
        self.assertEqual([x["id"] for x in cabinet.actions()], [1, 2])
        self.assertEqual(cabinet.decision([2])["picks"], [2])
        for picks in ([], [1, 2], [4]):
            with self.subTest(picks=picks), self.assertRaises(ValueError):
                cabinet.decision(picks)

    def test_due_event_must_be_answered_and_allow_expiry_cannot_skip_options(self):
        source = packet()
        source["own"]["events"] = [{"id": "evt.1", "title": "测试事件", "days": 1, "due": True}]
        source["actions"].update({
            "60": ["event", "evt.1", 0, "同意"],
            "61": ["event", "evt.1", 1, "反对"],
            "62": ["allow_expiry", "evt.1"],
        })
        cabinet = Cabinet(source)
        self.assertNotIn(62, cabinet.ids)
        with self.assertRaises(CabinetLookupError):
            cabinet.find("allow_expiry", event="evt.1")
        with self.assertRaises(ValueError):
            cabinet.decision([7])
        self.assertEqual(cabinet.decision([7, 60])["picks"], [7, 60])
        with self.assertRaises(ValueError):
            cabinet.decision([60, 61])

        optionless = packet()
        optionless["own"]["events"] = [{"id": "evt.2", "title": "无选项", "due": True}]
        optionless["actions"]["70"] = ["allow_expiry", "evt.2"]
        cabinet = Cabinet(optionless)
        self.assertEqual(cabinet.decision([70])["picks"], [70])
        with self.assertRaises(ValueError):
            cabinet.decision([7])

    def test_two_same_named_event_options_keep_both_candidates(self):
        source = packet()
        source["own"]["events"] = [{"id": "evt.1", "title": "同名选项", "due": False}]
        source["actions"].update({
            "60": ["event", "evt.1", 0, "同意"],
            "61": ["event", "evt.1", 1, "同意"],
        })
        cabinet = Cabinet(source)
        self.assertEqual([x["id"] for x in cabinet.find_all("event", title="同意")], [60, 61])
        with self.assertRaises(CabinetLookupError) as caught:
            cabinet.find("event", title="同意")
        self.assertEqual([x["id"] for x in caught.exception.candidates], [60, 61])
        self.assertEqual(cabinet.decision([60])["picks"], [60])
        self.assertEqual(cabinet.decision([61])["picks"], [61])

    def test_same_display_name_countries_are_not_grouped_by_text(self):
        seat = Seat("GBR", "1836.2.1", {"events": []}, [
            Action("improve", ("CHI",)),
            Action("improve", ("QNG",)),
        ])
        source = seat.packet()
        cabinet = Cabinet(source)
        texts = [x["text"] for x in cabinet.actions()]
        self.assertIn("大清", texts[0])
        self.assertIn("大清", texts[1])
        decision = cabinet.decision([1, 2])
        check_vote(source, decision, seat)
        self.assertEqual(decision["picks"], [1, 2])

    def test_hidden_conflict_is_left_to_the_referee(self):
        seat = Seat("GBR", "1836.2.1", {"events": []}, [
            Action("research", ("Production", "甲")),
            Action("research", ("Production", "乙")),
        ])
        source = seat.packet()
        cabinet = Cabinet(source)
        decision = cabinet.decision([1, 2])
        with self.assertRaises(ValueError) as caught:
            check_vote(source, decision, seat)
        self.assertIn("Conflicting", str(caught.exception))

    def test_decision_passes_the_real_referee_for_a_constructed_seat(self):
        seat = Seat("GBR", "1836.2.1", {"events": []}, [
            Action("build", ("iron_mine", 12, "WALES", 0, 0)),
            Action("tax", ("high",)),
            Action("improve", ("FRA", 12, "STATE_WALES", 5)),
        ])
        seat_packet = seat.packet()
        cabinet = Cabinet(seat_packet)
        decision = cabinet.decision([1, 1, 2, 3])
        check_vote(seat_packet, decision, seat)
        self.assertEqual(decision["picks"], [1, 1, 2, 3])
        self.assertEqual(decision["chosen"][0], seat_packet["actions"]["1"])
        with self.assertRaises(ValueError):
            check_vote(seat_packet, {**decision, "seat": "FRA"}, seat)

    def test_wrong_seat_packet_is_rejected_by_existing_packet_check(self):
        source = packet()
        source["own"]["seat"] = "FRA"
        with self.assertRaises(ValueError):
            Cabinet(source)

    def test_all_action_shapes_explain_and_accept_dicts(self):
        for item in self.cabinet.actions():
            explained = self.cabinet.explain(item)
            self.assertEqual(explained["id"], item["id"])
            self.assertTrue(explained["text"])
        decision = self.cabinet.decision([self.cabinet.actions(kind="improve")[0]])
        self.assertEqual(decision["picks"], [31])

    def test_text_keeps_decreasing_institution_and_action_argument_order(self):
        self.assertIn("设为 2", self.cabinet.explain(36)["text"])
        self.assertNotIn("提高", self.cabinet.explain(36)["text"])
        reform = self.cabinet.explain(39)
        self.assertEqual(reform["params"], {"index": 0, "legitimacy": 85, "radicals": 0, "loyalists": 0})
        self.assertIn("方案 0", reform["text"])
        self.assertIn("激进派 0", reform["text"])
        self.assertIn("效忠派 0", reform["text"])
        self.assertIn("本土军团", self.cabinet.explain(40)["text"])
        self.assertIn("本土军团", self.cabinet.explain(38)["text"])


@skipUnless(REAL_PACKET, "set CABINET_REAL_PACKET to run the real packet check")
class RealSample(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = json.loads(Path(REAL_PACKET).read_text(encoding="utf-8-sig"))

    def test_real_sample_visible_menu_lookup_and_decision(self):
        cabinet = Cabinet(self.packet)
        self.assertEqual(len(cabinet.ids), len(cabinet.packet["actions"]))
        for word in ("法国", "苏格兰低地", "兰开夏"):
            self.assertTrue(cabinet.search(word), word)
        build = cabinet.build("建造部门", "苏格兰低地")
        self.assertIn("建造部门", cabinet.explain(build)["text"])
        # The 1839 M2 packet offers rivalry with France, earlier packets offer improve.
        diplomacy = (cabinet.improve("法国") if ["improve", "FRA"] in self.packet["actions"].values()
                     else cabinet.foreign_action("rivalry", "法国"))
        self.assertIn("法国", cabinet.explain(diplomacy)["text"])
        # Real scans can include several pending events with multiple options.
        answers = {}
        for item in cabinet.actions(kind="event"):
            answers.setdefault(item["args"][0], item["id"])
        for event in cabinet.own.get("events", ()):
            if event.get("due") and not event.get("separate_review") and event["id"] not in answers:
                answers[event["id"]] = cabinet.find("allow_expiry", event=event["id"])
        if answers:
            with self.assertRaisesRegex(ValueError, "请逐一处理"):
                cabinet.decision([build, diplomacy])
        decision = cabinet.decision([build, diplomacy, *answers.values()], line="real sample")
        self.assertCountEqual([a[1] for a in decision["chosen"][2:]], answers.keys())
        self.assertEqual(decision["seat"], "GBR")
        referee = Path(REAL_PACKET).with_name("referee.json")
        if referee.exists():
            record = json.loads(referee.read_text(encoding="utf-8"))["GBR"]
            seat = Seat(record["tag"], record["date"], record["status"],
                        [Action(row["kind"], tuple(row["args"])) for row in record["choices"]],
                        record.get("public"))
            check_vote(self.packet, decision, seat)


class CommandLine(TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "coach.cabinet", *args], cwd=ROOT,
                              capture_output=True, text=True, timeout=60)

    def test_search_explain_and_decide(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "GBR.json"
            path.write_text(json.dumps(packet(), ensure_ascii=False), encoding="utf-8")
            out = Path(tmp) / "GBR.decision.json"

            found = self.run_cli(str(path), "search", "铁矿", "--kind", "build", "--limit", "2")
            self.assertEqual(found.returncode, 0, found.stderr)
            self.assertEqual([x["id"] for x in json.loads(found.stdout)], [11, 12])

            shown = self.run_cli(str(path), "explain", "11")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(json.loads(shown.stdout)["id"], 11)

            resolved = self.run_cli(str(path), "build", "铁矿", "威尔士")
            self.assertEqual(resolved.returncode, 0, resolved.stderr)
            self.assertEqual(json.loads(resolved.stdout)["id"], 11)

            found = self.run_cli(str(path), "find", "build", "building=铁矿", "state=威尔士")
            self.assertEqual(json.loads(found.stdout)["id"], 11)

            made = self.run_cli(str(path), "decide", "11", "11", "7",
                                "--line", "测试", "--out", str(out))
            self.assertEqual(made.returncode, 0, made.stderr)
            decision = json.loads(made.stdout)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), decision)
            self.assertEqual(decision["picks"], [11, 11, 7])

            bad = self.run_cli(str(path), "decide", "7", "7")
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("不能重复", bad.stderr)


if __name__ == "__main__":
    import unittest
    unittest.main()
