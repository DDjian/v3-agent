"""Offline checks for country-targeted diplomatic play starts."""
from types import SimpleNamespace
from unittest import TestCase

from bridge import controls
from bridge import play_controls as pc
from bridge.actions import Action


def active_row(initiator="GBR", target="FRA", target_id="20", name="征服"):
    return "|".join(("fc_play", "0", "10", initiator, target_id, target,
                     "1836.6.1", "10000000", "0", name))


class Bridge:
    def __init__(self, candidates=None, executed=True, after=None):
        self.candidates = candidates or []
        self.executed = executed
        self.after = after or []
        self.scripts = []
        self.reads = 0

    def run(self, script, *_args, **_kwargs):
        self.scripts.append(script)
        if "fc_play_count" in script:
            self.reads += 1
            rows = ["fc_play_count|0"] if self.reads == 1 else [
                "fc_play_count|" + str(len(self.after)), *self.after,
            ]
            return rows
        if "m5ps_one" in script:
            return ["m5ps_one|" + row for row in self.candidates]
        if "m5ps_exec" in script:
            return ["m5ps_exec|1"] if self.executed else []
        return []


class PlayStartTests(TestCase):
    def candidate(self, name="征服", valid=True):
        return f"FRA|20|法兰西岛|{name}|{int(valid)}"

    def test_scan_uses_turn_targets_and_drops_duplicate_names(self):
        bridge = Bridge()
        def scan_run(script, *_args, **_kwargs):
            bridge.scripts.append(script)
            return [
                "m5ps_scan|FRA|20|法兰西岛|征服|1",
                "m5ps_scan|FRA|20|法兰西岛|征服|1",
                "m5ps_scan|PRU|30|勃兰登堡|征服|1",
            ]
        bridge.run = scan_run
        seat = SimpleNamespace(tag="GBR", choices=[])
        pc.scan(bridge, SimpleNamespace(
            date="1836.6.1",
            partners={"GBR": (10, "英格兰"), "FRA": (20, "法兰西岛"),
                      "PRU": (30, "勃兰登堡")},
        ), seat)
        self.assertEqual(seat.choices, [
            Action("play_start", ("PRU", 30, "勃兰登堡", "征服")),
        ])
        self.assertIn("Country.GetPotentialDiploPlays", bridge.scripts[0])

    def test_execute_rechecks_name_executes_and_reads_real_endpoints(self):
        bridge = Bridge([self.candidate()], after=[active_row()])
        action = pc.play_start("FRA", 20, "法兰西岛", "征服")
        result = pc.execute(bridge, "GBR", "1836.6.1", action)
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        execute = next(s for s in bridge.scripts if "m5ps_exec" in s)
        self.assertIn("GetStartCommandCountry(GetPlayer.Self,Country.Self)", execute)
        self.assertIn("DiplomaticPlayType.GetName", execute)
        self.assertIn("Execute(DiplomaticPlayType.GetStartCommandCountry", execute)
        self.assertEqual(result["after"][0]["initiator"], "GBR")
        self.assertEqual(result["after"][0]["target_id"], "20")

    def test_same_name_is_not_executed(self):
        bridge = Bridge([self.candidate(), self.candidate()])
        result = pc.execute(
            bridge, "GBR", "1836.6.1",
            pc.play_start("FRA", 20, "法兰西岛", "征服"),
        )
        self.assertEqual(result["rejected"], "ambiguous_name")
        self.assertFalse(any("Execute(DiplomaticPlayType" in s
                             for s in bridge.scripts))

    def test_registration_group_and_invalid_candidate(self):
        self.assertIn("play_start", controls.kinds())
        action = pc.play_start("FRA", 20, "法兰西岛", "征服")
        self.assertEqual(pc.group(action), ("play_start", "FRA"))
        bridge = Bridge([self.candidate(valid=False)])
        result = pc.execute(bridge, "GBR", "1836.6.1", action)
        self.assertEqual(result["rejected"], "unavailable")
        self.assertFalse(any("Execute(DiplomaticPlayType" in s
                             for s in bridge.scripts))
