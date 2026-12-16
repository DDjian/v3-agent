"""Offline contracts for the civic control module."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bridge import civic_controls as civic
from bridge import config
from bridge import controls
from bridge.actions import Action


class FakeBridge:
    def __init__(self, respond):
        self.respond = respond
        self.calls = []

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        return self.respond(body, kwargs)


def subsidy_row(goods, export, import_):
    return "|".join([goods, *map(str, export), *map(str, import_)])


def scan_subsidy_row(goods, export=(0, 0, 0), import_=(0, 0, 0), valid=(1, 1, 1, 1)):
    fields = [goods]
    for active in (export, import_):
        fields.extend(map(str, active))
        fields.extend(map(str, valid[:3]))
        fields.append(str(valid[3]))
    return "|".join(fields)


class CivicScan(unittest.TestCase):
    def test_registry_exposes_civic_and_foreign_groups(self):
        self.assertIn("civic", controls.GROUPS)
        self.assertIn("foreign", controls.GROUPS)
        self.assertTrue(civic.KINDS <= controls.kinds())
        self.assertEqual(civic.KINDS, set(civic._executors))

    def test_scan_preserves_confirmation_candidates_and_all_trade_levels(self):
        rows = [
            "cc_ig_flags|1|1|1",
            "cc_ig_groups|Landowners|0|0",
            "cc_ig_groups|Industrialists|1|0",
            "cc_ig_groups|Party Group|0|1",
            "cc_ig_potential|Industrialists",
            "cc_ig_staged_independent|Industrialists",
            "cc_char|42|Ada|2|Visit|1",
            "cc_decision|Open Fair|3|1|1|0",
            "cc_journal|je_test|91|4|Press|1|1|0",
            "cc_goods|" + scan_subsidy_row("grain"),
            "cc_finance|1|1",
        ]
        b = FakeBridge(lambda body, kw: rows if "cc_ig_flags" in body else [])
        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        with patch.object(civic, "_confirmation_read", return_value=None):
            civic.scan(b, SimpleNamespace(date="1837.1.2"), seat)

        kinds = {action.kind for action in seat.choices}
        self.assertEqual(kinds, {
            "interest_group_stage", "interest_group_unstage",
            "interest_group_reset", "interest_group_commit",
            "character_interact", "decision_take", "journal_button",
            "trade_subsidy", "declare_bankruptcy",
        })
        decision = next(a for a in seat.choices if a.kind == "decision_take")
        journal = next(a for a in seat.choices if a.kind == "journal_button")
        self.assertTrue(decision.args[-1])
        self.assertTrue(journal.args[-1])
        subsidies = [a.args for a in seat.choices if a.kind == "trade_subsidy"]
        self.assertEqual(set(subsidies), {
            ("grain", side, level)
            for side in civic.TRADE_SIDES for level in civic.SUBSIDY_LEVELS
        })
        self.assertNotIn(
            Action("interest_group_stage", ("Party Group",)), seat.choices)

    def test_group_keys_prevent_conflicting_commands_only(self):
        self.assertEqual(
            civic.group(Action("trade_subsidy", ("grain", "Export", "High"))),
            civic.group(Action("trade_subsidy", ("grain", "Export", "None"))))
        self.assertNotEqual(
            civic.group(Action("trade_subsidy", ("grain", "Export", "High"))),
            civic.group(Action("trade_subsidy", ("grain", "Import", "High"))))
        self.assertNotEqual(
            civic.group(Action("trade_subsidy", ("grain", "Export", "High"))),
            civic.group(Action("trade_subsidy", ("iron", "Export", "High"))))


class CivicExecute(unittest.TestCase):
    @contextmanager
    def confirmation_panel(self):
        with tempfile.TemporaryDirectory() as root:
            panel = Path(root) / "gui" / "popups.gui"
            panel.parent.mkdir(parents=True)
            panel.write_text(
                "type default_confirmation_window = container {\n"
                ' text = "[ConfirmationWindow.GetDesc]"\n'
                ' visible = "[ConfirmationWindow.HasRequiredCheckbox]"\n'
                ' checked = "[ConfirmationWindow.IsRequiredCheckboxChecked]"\n'
                ' text = "[ConfirmationWindow.GetRequiredCheckboxText]"\n'
                ' enabled = "[ConfirmationWindow.CanConfirm]"\n'
                "}\n"
                'default_confirmation_window = { name = "confirmation_window" }\n',
                encoding="utf-8")
            with patch.object(config, "GAME", Path(root)):
                yield

    @contextmanager
    def reform_panel(self):
        with tempfile.TemporaryDirectory() as root:
            panel = Path(root) / "gui" / civic.REFORM_PANEL
            panel.parent.mkdir(parents=True)
            panel.write_text(civic.REFORM_MARKER + "\n", encoding="utf-8")
            with patch.object(config, "GAME", Path(root)):
                yield

    @staticmethod
    def invoked(call):
        body, _, kwargs = call
        return body + "\n".join(kwargs.get("panels", {}).values())

    def test_interest_group_execution_iterates_live_groups(self):
        b = FakeBridge(lambda body, kw: (
            ["cc_ig_done|interest_group_unstage"]
            if "cc_ig_done" in body + "\n".join(kw.get("panels", {}).values())
            else []))
        with self.reform_panel():
            result = civic.execute(b, "GBR", "1837.1.2",
                                   Action("interest_group_unstage", ("Industrialists",)))
        execution = next(self.invoked(call) for call in b.calls
                         if "cc_ig_done" in self.invoked(call))
        all_calls = "\n".join(self.invoked(call) for call in b.calls)
        self.assertIn("GetMetaPlayer.GetPlayedOrObservedCountry.GetTagName",
                      execution)
        self.assertIn('datamodel = "[ReformGovernment.GetIndependentStagedInterestGroups]"',
                      execution)
        self.assertIn("ReformGovernment.UnstageInterestGroup(InterestGroup.AccessSelf)",
                      execution)
        self.assertNotIn(
            "Execute(ReformGovernment.UnstageInterestGroup(InterestGroup.AccessSelf))",
            execution)
        self.assertIn("GetVariableSystem.Set('reform_government','yes')",
                      all_calls)
        self.assertIn("GetVariableSystem.Set('cc_ig_reform_mode','owned')",
                      all_calls)
        setup = next(self.invoked(call) for call in b.calls
                     if "cc_ig_mode_open" in self.invoked(call))
        self.assertIn("ReformGovernment.Reset", setup)
        self.assertLess(setup.index("ReformGovernment.Reset"),
                        setup.index("GetVariableSystem.Set('reform_government','yes')"))
        self.assertIn('datacontext = "[PoliticsPanel.AccessReformGovernment]"',
                      setup)
        self.assertNotIn("Execute(ReformGovernment.UnstageInterestGroup",
                         execution)
        self.assertTrue(result["called"])

    def test_interest_commit_only_verifies_after_direct_execution(self):
        def respond(body, kwargs):
            script = body + "\n".join(kwargs.get("panels", {}).values())
            if "cc_ig_done" in script:
                return ["cc_ig_done|interest_group_commit"]
            if "cc_ig_read" in script:
                return ["cc_ig_read|Industrialists"]
            if "cc_gov_read" in script:
                return ["cc_gov_read|Industrialists"]
            return []

        b = FakeBridge(respond)
        with self.reform_panel():
            result = civic.execute(b, "GBR", "1837.1.2",
                                   Action("interest_group_commit", (False,)))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])

        b = FakeBridge(respond)
        with self.reform_panel():
            result = civic.execute(b, "GBR", "1837.1.2",
                                   Action("interest_group_commit", (True,)))
        self.assertTrue(result["called"])
        self.assertIsNone(result["verified"])

    def test_trade_subsidy_binds_goods_direction_and_reads_back(self):
        def respond(body, _kwargs):
            if "cc_trade_before" in body:
                return ["cc_trade_before|" + subsidy_row("grain", [0, 0, 0], [0, 0, 0])]
            if "cc_trade_done" in body:
                return ["cc_trade_done|grain"]
            if "cc_trade_after" in body:
                return ["cc_trade_after|" + subsidy_row("grain", [0, 1, 0], [0, 0, 0])]
            return []

        b = FakeBridge(respond)
        result = civic.execute(b, "GBR", "1837.1.2",
                               Action("trade_subsidy", ("grain", "Export", "High")))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        action_script = next(body for body, _, _ in b.calls if "cc_trade_done" in body)
        self.assertIn("EqualTo_string(Goods.GetKey,'grain')", action_script)
        self.assertIn("Country.SetExportSubventionsHigh(Goods.Self)", action_script)
        self.assertNotIn("Country.SetImportSubventions", action_script)

    def test_character_execute_rechecks_identity_and_interaction(self):
        reads = iter([
            ["cc_char|42|Ada|2|Visit|1"],
            [],
        ])

        def respond(body, _kwargs):
            if "cc_char_done" in body:
                return ["cc_char_done|42|2"]
            return next(reads)

        b = FakeBridge(respond)
        result = civic.execute(b, "GBR", "1837.1.2",
                               Action("character_interact", ("42", 2, "Visit")))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        action_script = next(body for body, _, _ in b.calls if "cc_char_done" in body)
        self.assertIn("EqualTo_string(Character.GetIDString,'42')", action_script)
        self.assertIn(
            "EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,'(int32)2')",
            action_script)
        self.assertNotIn(
            "EqualTo_int32(ToString_int32(PdxGuiWidget.GetIndexInDataModel)",
            action_script)
        self.assertIn("CharacterInteraction.IsCommandValid", action_script)
        self.assertIn("CharacterInteraction.GetName,'Visit'", action_script)
        self.assertIn("CharacterInteraction.ExecuteCommand(Character.Self)",
                      action_script)
        self.assertIn("Character.GetFullNameNoFormatting", b.calls[0][0])

    def test_confirmation_ticks_required_box_and_answers_same_window(self):
        window = {"description": "确认改革政府", "required": True, "checked": False,
                  "checkbox_text": "我明白后果", "can_confirm": False, "ticket": "t"}
        b = FakeBridge(lambda body, _kw: ["cc_confirm_done|confirm_popup_yes"])
        with self.confirmation_panel():
            with patch.object(civic, "_confirmation_read", side_effect=[window, None]):
                result = civic.execute(b, "GBR", "1837.1.2",
                                       Action("confirm_popup_yes", ("确认改革政府",)))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        body, guard, kwargs = b.calls[0]
        script = kwargs["panels"]["popups.gui"]
        self.assertLess(script.index("ToggleRequiredCheckbox"),
                        script.index("PopupManager.AnswerYes(ConfirmationWindow.Self)"))
        self.assertIn(
            "EqualTo_string(ConfirmationWindow.GetDesc,"
            "GetVariableSystem.Get('cc_confirm_desc_t'))", script)
        self.assertIn("GetVariableSystem.HasValue('cc_confirm_armed_t','armed')", script)
        self.assertNotIn("确认改革政府", script)
        self.assertIn("ConfirmationWindow.CanConfirm", script)
        self.assertIn("GetVariableSystem.Clear('cc_confirm_armed_t')", script)
        self.assertIn("GetVariableSystem.Clear('cc_confirm_desc_t')", script)
        self.assertNotIn("ConfirmationWindow.", body)
        self.assertNotIn("ConfirmationWindow.", guard)

    def test_rich_confirmation_text_is_never_embedded_in_gui_script(self):
        raw = "\x15header 确认\x15!\x16divider_end!你确定吗？"
        window = {"description": raw, "required": False, "checked": False,
                  "checkbox_text": "", "can_confirm": True, "ticket": "t"}
        b = FakeBridge(lambda body, _kw: ["cc_confirm_done|confirm_popup_yes"])
        with self.confirmation_panel():
            with patch.object(civic, "_confirmation_read", side_effect=[window, None]):
                result = civic.execute(b, "GBR", "1837.1.2",
                                       Action("confirm_popup_yes", (raw,)))
        self.assertTrue(result["verified"])
        body, guard, kwargs = b.calls[0]
        script = body + guard + "".join(kwargs.get("panels", {}).values())
        self.assertNotIn(raw, script)
        self.assertIn("GetVariableSystem.Get('cc_confirm_desc_t')", script)


    def test_confirmation_refuses_a_changed_window(self):
        fresh = {"description": "另一个不可撤销操作", "required": False, "checked": False,
                 "checkbox_text": "", "can_confirm": True, "ticket": "t"}
        def respond(body, _kwargs):
            self.assertNotIn("PopupManager.Answer", body)
            return []
        b = FakeBridge(respond)
        with patch.object(civic, "_confirmation_read", return_value=fresh):
            result = civic.execute(b, "GBR", "1837.1.2",
                                   Action("confirm_popup_yes", ("确认改革政府",)))
        self.assertFalse(result["called"])
        self.assertFalse(result["verified"])
        self.assertEqual(result["reason"], "confirmation_changed")
        self.assertIn("GetVariableSystem.Clear('cc_confirm_desc_t')", b.calls[0][0])


class CivicEngineApiRegression(unittest.TestCase):
    def test_scan_uses_native_decision_and_character_fields(self):
        b = FakeBridge(lambda body, _kw: [])
        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        with patch.object(civic, "_confirmation_read", return_value=None):
            civic.scan(b, SimpleNamespace(date="1837.1.2"), seat)
        script = "\n".join(body for body, _, _ in b.calls)
        self.assertIn("GetPlayer.IsIgnoringDecision(Decision.Self)", script)
        self.assertNotIn("Decision.IsIgnoringDecision", script)
        self.assertIn("Character.GetFullNameNoFormatting", script)
        self.assertNotIn("CharacterInteraction.GetKey", script)
        self.assertNotIn("GetGlobalVariable", script)


if __name__ == "__main__":
    unittest.main()
