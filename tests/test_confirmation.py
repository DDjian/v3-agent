"""Synthetic panels and marked log rows only."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from bridge import config, confirmation as confirm, engine

TEMPLATE = """type default_confirmation_window = container {
  text = "[ConfirmationWindow.GetDesc]"
  visible = "[ConfirmationWindow.HasRequiredCheckbox]"
  checked = "[ConfirmationWindow.IsRequiredCheckboxChecked]"
  text = "[ConfirmationWindow.GetRequiredCheckboxText]"
  enabled = "[ConfirmationWindow.CanConfirm]"
}
default_confirmation_window = { name = "confirmation_window" }
default_confirmation_window = { name = "special" onclick = "[OriginalCallback]" }
"""
TARGET = dict(journal="je_sample", instance="123", index=2, name="批准")
LIVE = ["player|7", "tag|A1", "name|本地国", "day|6月 8, 1836"]
PREFIX = "A1|desk_help|astra_confirm_42|"
WINDOW = [PREFIX + row for row in ("description|后果", "required|1", "checked|0",
                                    "checkbox_text|承诺", "can_confirm|0")]
CMD = [PREFIX + "command|后果"]


class Confirmation(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        config.configure(root, root / "install", ["A1"])
        self.addCleanup(config.configure, config.DEFAULT_ROOT, root / "install", ["GBR"])
        self.folder = config.GAME / "gui"
        self.folder.mkdir(parents=True)
        (self.folder / confirm.PANEL).write_text(TEMPLATE, "utf8")
        turn = Mock(date="1836.6.1")
        turn.seats.return_value = {"A1": (7, False)}
        self.enterContext(patch("bridge.campaign.baseline", return_value=turn))
        self.enterContext(patch("bridge.confirmation.stamp", return_value="42"))
        self.bridge = Mock()

    def test_observe_ordinary_window_only(self):
        self.bridge.run.side_effect = [LIVE, WINDOW]
        result = confirm.preview(self.bridge, "A1")
        self.assertEqual(result["date"], "1836.6.8")
        self.assertEqual(result["checkbox_text"], "承诺")
        self.assertTrue(result["required"])
        self.assertFalse(result["checked"] or result["can_confirm"] or result["command_bound"])
        panel = self.bridge.run.call_args.kwargs["panels"][confirm.PANEL]
        self.assertIn('name = "confirmation_window"\nstate', panel)
        self.assertIn("OriginalCallback", panel)
        self.assertNotIn("AskConfirmation", panel)

    def test_optional_checkbox_text_is_absent_when_not_required(self):
        rows = [row for row in WINDOW if "|checkbox_text|" not in row]
        rows = [row.replace("required|1", "required|0") for row in rows]
        self.bridge.run.side_effect = [LIVE, rows]
        result = confirm.preview(self.bridge, "A1")
        self.assertFalse(result["required"])
        self.assertEqual(result["checkbox_text"], "")

    def test_panel_can_bind_the_exact_description_inside_the_game(self):
        self.bridge.run.side_effect = [LIVE, WINDOW]
        confirm.preview(self.bridge, "A1")  # ordinary preview never binds
        self.assertNotIn("GetVariableSystem.Set", self.bridge.run.call_args.kwargs["panels"][confirm.PANEL])
        panel = confirm._panel(
            "astra_confirm_7", PREFIX, "GetPlayer.IsValid", False,
            bind=("desc_7", "armed_7"))
        source = panel[confirm.PANEL]
        self.assertIn(
            "GetVariableSystem.Set('desc_7',ConfirmationWindow.GetDesc)", source)
        self.assertIn("GetVariableSystem.Set('armed_7','armed')", source)

    def test_custom_window_rechecks_command_never_answers(self):
        self.bridge.run.side_effect = [LIVE, CMD, CMD + WINDOW, CMD]
        result = confirm.preview(self.bridge, "A1", **TARGET)
        self.assertEqual(result["template"], "astra_confirm_42")
        self.assertFalse(result["command_bound"])
        before, ask, after = self.bridge.run.call_args_list[1:]
        self.assertEqual(before, after)
        code = ask.args[0]
        for value in ("JournalEntry.GetIDString", "je_sample", "ScriptedButton.GetName",
                      "ShouldAskConfirmation(", "GetConfirmationDesc(", "IsValid(ScriptedButton.",
                      "GetPlayer.GetTagName", "GetPlayer.GetIDString", "6月 8, 1836"):
            self.assertIn(value, code)
        self.assertNotIn("Not(ShouldAskConfirmation", code)
        self.assertIn("AskConfirmationCustom(ScriptedButton.ExecuteEffect,'astra_confirm_42')", code)
        panel = ask.kwargs["panels"][confirm.PANEL]
        self.assertIn('name = "astra_confirm_42"', panel)
        for value in ("AnswerYes", "AnswerNo", "ToggleRequiredCheckbox", "Execute(ScriptedButton"):
            self.assertNotIn(value, panel + code)
        self.assertNotIn("AskConfirmationCustom", before.args[0])

    def test_mismatches_block(self):
        for responses in ([LIVE, CMD * 2],
                          [LIVE, CMD, CMD + WINDOW, [PREFIX + "command|变更"]],
                          [LIVE, CMD, CMD + WINDOW[:-1]], [LIVE, [PREFIX + "command|"]]):
            self.bridge.run.side_effect = responses
            with self.assertRaises(ValueError):
                confirm.preview(self.bridge, "A1", **TARGET)
        for bad in (WINDOW + ["Q2|foreign"], WINDOW[1:],
                    [*WINDOW[:3], PREFIX + "checkbox_text|", WINDOW[-1]],
                    [*WINDOW, WINDOW[0].replace("后果", "另一个后果")]):
            self.bridge.run.side_effect = [LIVE, bad]
            with self.assertRaises(ValueError):
                confirm.preview(self.bridge, "A1")
        with self.assertRaises(ValueError):
            confirm.preview(self.bridge, "A1", index=0)
        self.bridge.run.side_effect = [LIVE]
        with self.assertRaises(ValueError):
            confirm.preview(self.bridge, "A1", **{**TARGET, "name": "bad']"})
        self.bridge.run.side_effect = [LIVE]
        with self.assertRaises(ValueError):
            confirm.preview(self.bridge, "Q2")

    def test_panels_restored_after_failed_batch_and_reject_unknown_before_write(self):
        for panel in engine.PANELS:
            (self.folder / panel).write_text("vanilla-" + panel, "utf8")
        engine.setup()
        b = engine.Bridge()
        def fail(*_):
            for panel in engine.PANELS:
                self.assertEqual((config.MOD / "gui" / panel).read_text("utf-8-sig"), "patched")
            raise TimeoutError
        b.wait = fail
        with patch("bridge.engine.time.sleep"), self.assertRaises(TimeoutError):
            b.run("", panels={p: "patched" for p in engine.PANELS})
        for panel in engine.PANELS:
            self.assertEqual((config.MOD / "gui" / panel).read_text("utf-8-sig"), "vanilla-" + panel)
        with patch("bridge.engine.update") as write, self.assertRaises(ValueError):
            b.run("", panels={"popups.gui": "", "../bad.gui": ""})
        write.assert_not_called()

    def test_parking_failure_still_restores_each_panel(self):
        b = engine.Bridge()
        b.wait = Mock()
        b.park = Mock(side_effect=OSError("park"))
        b.identity = "ExpectedRoster"
        b.write = Mock()
        with patch("bridge.engine.time.sleep"), self.assertRaisesRegex(OSError, "park"):
            b.run(engine.state("test", engine.PAUSED, ["test"]), report=False,
                  panels={confirm.PANEL: "patched"})
        self.assertIn("ExpectedRoster", b.write.call_args.args[0].split("duration")[0])
        self.assertEqual((config.MOD / "gui" / confirm.PANEL).read_text("utf-8-sig"), TEMPLATE)

    def test_log_tag_width_and_multiline_framing(self):
        needle = "AS_ROW 1|"
        for tag in ("A1", "GBR", "FRA2"):
            help_row = tag + "|option_help|说明\n第二行"
            desk_row = tag + "|desk_help|说明\n第二行"
            raw = needle + help_row + "__AS_END__\n" + needle + desk_row + "__AS_END__"
            self.assertEqual(engine.extract_rows(raw, needle), [help_row, desk_row.replace("\n", " ")])
            broken = needle + desk_row + "\nQ1|other|private__AS_END__"
            self.assertEqual(engine.extract_rows(broken, needle), [])
            long = needle + tag + "|desk_help|pol_delta|" + "字"*6100 + "__AS_END__"
            self.assertEqual(len(engine.extract_rows(long, needle)[0]), 6000)
