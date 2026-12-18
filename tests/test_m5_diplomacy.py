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


def action_row(prefix, *, active="0", approval="0",
               action_type="grant_autonomy",
               first_id="10", first="GBR",
               other_id="20", other="GBR_SUB",
               title="Grant Autonomy"):
    return "|".join([
        prefix, action_type, first_id, first, other_id, other,
        active + "10" + approval, title,
    ])


def probe_row(*, active="0", valid="0", approval="1", reason="",
              action_type="grant_autonomy",
              first_id="10", first="GBR",
              second_id="20", second="GBR_SUB"):
    return "|".join([
        "dc_dependency_probe", action_type, first_id, first,
        second_id, second, valid + active + approval, reason,
    ])


def dependency_bridge(kind, before_rows, before_probe, after_rows, after_probe,
                      executed=None):
    phase = [False]

    def respond(body, _number, _kwargs):
        if "dc_dependency_done" in body:
            if executed is not None:
                executed.append(body)
            phase[0] = True
            return ["dc_dependency_done|" + kind]
        if "GetCountryDiplomaticAction" in body:
            return [after_probe if phase[0] else before_probe]
        return list(after_rows if phase[0] else before_rows)

    return FakeBridge(respond)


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
        parsed = diplomacy._dependency_rows(
            [action_row("dc_overlord_action", approval="1")],
            "dc_overlord_action",
        )
        self.assertTrue(parsed[0]["approval"])

        def respond(body, _number, _kwargs):
            if ("dc_overlord_action" in body
                    and "dc_dependency_done" not in body):
                return [action_row("dc_overlord_action", approval="1")]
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

    def test_dependency_action_executes_and_verifies_exact_pact_change(self):
        executed = []
        bridge = dependency_bridge(
            "overlord_action",
            [action_row("dc_overlord_action")],
            probe_row(active="0", valid="1", approval="0"),
            [],
            probe_row(active="1", valid="0", approval="0"),
            executed,
        )
        result = diplomacy.execute(
            bridge, "GBR", "1836.6.2",
            Action("overlord_action",
                   ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["dispatched"])
        self.assertFalse(result["approval_pending"])
        self.assertEqual(len(executed), 1)
        self.assertIn("Execute(DiplomaticAction.ExecuteAction)", executed[0])
        self.assertNotIn("ExecuteWithConfirmation", executed[0])
        self.assertIn("DiplomaticAction.GetFirstCountry.GetIDString", executed[0])
        self.assertIn("DiplomaticAction.GetSecondCountry.GetTagName", executed[0])
        probes = [body for body, _guard, _kwargs in bridge.calls
                  if "GetCountryDiplomaticAction" in body]
        self.assertEqual(len(probes), 2)
        self.assertIn("GetCountryDiplomaticAction('grant_autonomy',GetPlayer.Self,Country.Self)",
                      probes[0])

    def test_dependency_menu_disappearance_and_approval_alone_are_not_success(self):
        for after_reason in ("", "无法执行此行动"):
            with self.subTest(after_reason=after_reason):
                bridge = dependency_bridge(
                    "overlord_action",
                    [action_row("dc_overlord_action", approval="1")],
                    probe_row(active="0", valid="1", approval="1"),
                    [],
                    probe_row(active="0", valid="0", approval="1",
                              reason=after_reason),
                )
                result = diplomacy.execute(
                    bridge, "GBR", "1836.6.2",
                    Action("overlord_action",
                           ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")))
                self.assertTrue(result["called"])
                self.assertFalse(result["verified"])
                self.assertFalse(result["dispatched"])
                self.assertFalse(result["approval_pending"])

    def test_dependency_wrong_object_readback_is_not_verified(self):
        wrong_rows = [
            {"action_type": "other_action"},
            {"first_id": "11"},
            {"first": "FRA"},
            {"second_id": "21"},
            {"second": "OTHER"},
        ]
        for wrong in wrong_rows:
            with self.subTest(wrong=wrong):
                bridge = dependency_bridge(
                    "overlord_action",
                    [action_row("dc_overlord_action")],
                    probe_row(active="0", valid="1", approval="0"),
                    [],
                    probe_row(active="1", valid="0", approval="0", **wrong),
                )
                result = diplomacy.execute(
                    bridge, "GBR", "1836.6.2",
                    Action("overlord_action",
                           ("grant_autonomy", "GBR_SUB", 20, "Grant Autonomy")))
                self.assertTrue(result["called"])
                self.assertFalse(result["verified"])
                self.assertFalse(result["dispatched"])
                self.assertFalse(result["approval_pending"])

    def test_subject_waiting_response_reason_is_pending(self):
        bridge = dependency_bridge(
            "subject_action",
            [action_row(
                "dc_subject_action", approval="1",
                action_type="da_request_support_regime",
                first_id="219", first="BIC", other_id="1", other="GBR",
                title="请求支持政权",
            )],
            probe_row(
                active="0", valid="1", approval="1",
                action_type="da_request_support_regime",
                first_id="219", first="BIC", second_id="1", second="GBR",
            ),
            [],
            probe_row(
                active="0", valid="0", approval="1",
                reason="\x16red_cross!我们的提议正等待回应",
                action_type="da_request_support_regime",
                first_id="219", first="BIC", second_id="1", second="GBR",
            ),
        )
        result = diplomacy.execute(
            bridge, "BIC", "1839.1.1",
            Action("subject_action",
                   ("da_request_support_regime", "GBR", 1, "请求支持政权")))
        self.assertTrue(result["called"])
        self.assertIsNone(result["verified"])
        self.assertTrue(result["dispatched"])
        self.assertTrue(result["approval_pending"])
        probes = [body for body, _guard, _kwargs in bridge.calls
                  if "GetCountryDiplomaticAction" in body]
        self.assertTrue(probes)
        self.assertTrue(all("AccessPlayer.AccessOverlord" in body for body in probes))
        self.assertIn(
            "GetCountryDiplomaticAction('da_request_support_regime',GetPlayer.Self,Country.Self)",
            probes[0],
        )


if __name__ == "__main__":
    unittest.main()
