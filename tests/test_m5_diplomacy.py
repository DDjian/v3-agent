"""Offline contracts for the M5 diplomacy control module."""
from __future__ import annotations

from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch



from bridge import config  # noqa: E402
from bridge import diplomacy_controls as diplomacy  # noqa: E402
from bridge.actions import Action  # noqa: E402


GUI_CONTRACT = {
    "panel": (
        'datacontext = "[PoliticsPanel.AccessReformGovernment]"\n'
        'enabled = "[IsValid(ReformGovernment.Confirm)]"\n'
        'onclick = "[ReformGovernment.Reset]"\n'
    ),
    "types": (
        'onclick = "[ReformGovernment.StageParty(Party.AccessSelf)]"\n'
        'onclick = "[ReformGovernment.UnstageParty(Party.AccessSelf)]"\n'
    ),
}


class FakeBridge:
    def __init__(self, respond):
        self.respond = respond
        self.calls = []

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        return self.respond(body, len(self.calls), kwargs)


def action_row(prefix, active="0"):
    return "|".join([
        prefix, "grant_autonomy", "10", "GBR", "20", "GBR_SUB",
        active + "00", "Grant Autonomy",
    ])


class DiplomacyContract(unittest.TestCase):
    def test_retail_bindings_are_present_once(self):
        self.assertIn(diplomacy.REFORM_MARKER, GUI_CONTRACT["panel"])
        self.assertIn("ReformGovernment.StageParty(Party.AccessSelf)",
                      GUI_CONTRACT["types"])
        self.assertIn("ReformGovernment.UnstageParty(Party.AccessSelf)",
                      GUI_CONTRACT["types"])
        self.assertIn("ReformGovernment.Confirm", GUI_CONTRACT["panel"])
        self.assertIn("ReformGovernment.Reset", GUI_CONTRACT["panel"])

    def test_registry_and_grouping(self):
        self.assertEqual(diplomacy.KINDS, set(diplomacy._executors))
        same = [
            Action("party_stage", ("Whigs",)),
            Action("party_unstage", ("Whigs",)),
        ]
        self.assertEqual(diplomacy.group(same[0]), diplomacy.group(same[1]))
        left = Action("overlord_action", ("grant", "GBR_SUB", 20, "x"))
        right = Action("overlord_action", ("grant", "GBR_SUB", 20, "y"))
        self.assertEqual(diplomacy.group(left), diplomacy.group(right))
        self.assertNotEqual(
            diplomacy.group(left),
            diplomacy.group(Action("subject_action",
                                   ("grant", "GBR_SUB", 20, "x"))))

    def test_party_scan_emits_only_guarded_candidates(self):
        def respond(body, _call, kwargs):
            text = body + "".join(kwargs.get("panels", {}).values())
            if "dc_party_potential" in text:
                return ["dc_party_potential|Whigs"]
            if "dc_party_staged" in text:
                return ["dc_party_staged|Tories"]
            return []

        with tempfile.TemporaryDirectory() as root:
            game = Path(root)
            gui = game / "gui"
            gui.mkdir()
            (gui / diplomacy.REFORM_PANEL).write_text(
                "reform = {\n" + diplomacy.REFORM_MARKER + "\n}\n",
                encoding="utf-8")
            with patch.object(config, "GAME", game):
                seat = SimpleNamespace(tag="GBR", choices=[], status={})
                diplomacy.scan(
                    FakeBridge(respond), SimpleNamespace(date="1836.6.2"), seat)
        self.assertIn(Action("party_stage", ("Whigs",)), seat.choices)
        self.assertIn(Action("party_unstage", ("Tories",)), seat.choices)
        self.assertEqual(seat.status["party_potential"], ["Whigs"])
        self.assertEqual(seat.status["party_staged"], ["Tories"])

    def test_party_action_reuses_shared_reform_session(self):
        call = [0]

        def respond(body, _number, kwargs):
            call[0] += 1
            text = body + "".join(kwargs.get("panels", {}).values())
            if "dc_party_do" in text:
                self.assertIn("ReformGovernment.GetAllStagedParties", text)
                self.assertNotIn("IsValid(ReformGovernment.StageParty", text)
                return ["dc_party_done|party_stage", "dc_party_after|Whigs", "dc_party_observed|1"]
            return ["dc_party_after|Whigs"]

        bridge = FakeBridge(respond)
        with tempfile.TemporaryDirectory() as root:
            game = Path(root)
            gui = game / "gui"
            gui.mkdir()
            (gui / diplomacy.REFORM_PANEL).write_text(
                "reform = {\n" + diplomacy.REFORM_MARKER + "\n}\n",
                encoding="utf-8")
            with patch.object(config, "GAME", game):
                result = diplomacy.execute(
                    bridge, "GBR", "1836.6.2",
                    Action("party_stage", ("Whigs",)))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertTrue(any(
            "cc_ig_reform_mode" in body + "".join(
                kwargs.get("panels", {}).values())
            for body, _guard, kwargs in bridge.calls))
        self.assertTrue(any(
            "ReformGovernment.StageParty(Party.AccessSelf)" in body + "".join(
                kwargs.get("panels", {}).values())
            for body, _guard, kwargs in bridge.calls))

    def test_dependency_scan_and_stale_guard(self):
        self.assertEqual(diplomacy._dependency_fields().count("'|'"), 6)
        def respond(body, _number, _kwargs):
            if ("dc_overlord_action" in body
                    and "dc_dependency_done" not in body):
                return [action_row("dc_overlord_action")]
            return []

        bridge = FakeBridge(respond)
        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        diplomacy._dependency_scan(bridge, "GBR", 1836, 6, seat)
        self.assertIn(
            Action("overlord_action",
                   ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")),
            seat.choices)
        stale = diplomacy.execute(
            FakeBridge(lambda *_args: []), "GBR", "1836.6.2",
            Action("overlord_action",
                   ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")))
        self.assertFalse(stale["called"])
        self.assertEqual(stale["detail"], "dependency action unavailable")

    def test_dependency_action_uses_retail_execute_with_confirmation(self):
        rows = [action_row("dc_overlord_action", "0")]

        def respond(body, number, _kwargs):
            if "dc_dependency_done" in body:
                rows[0] = action_row("dc_overlord_action", "1")
                return ["dc_dependency_done|overlord_action"]
            return list(rows)

        bridge = FakeBridge(respond)
        result = diplomacy.execute(
            bridge, "GBR", "1836.6.2",
            Action("overlord_action",
                   ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        executed = [body for body, _guard, _kwargs in bridge.calls
                    if "dc_dependency_done" in body]
        self.assertEqual(len(executed), 1)
        self.assertIn("DiplomaticAction.ExecuteWithConfirmation", executed[0])


if __name__ == "__main__":
    unittest.main()
