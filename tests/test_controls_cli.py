"""Exercise controls locally and through both ends of an in-memory SSH pipe."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import v3
from bridge import config, remote
from bridge.journal_desk import read_desk


CONFIRM_TEMPLATE = """type default_confirmation_window = container {
  text = "[ConfirmationWindow.GetDesc]"
  visible = "[ConfirmationWindow.HasRequiredCheckbox]"
  checked = "[ConfirmationWindow.IsRequiredCheckboxChecked]"
  text = "[ConfirmationWindow.GetRequiredCheckboxText]"
  enabled = "[ConfirmationWindow.CanConfirm]"
}
default_confirmation_window = { name = "confirmation_window" }
default_confirmation_window = { name = "special" onclick = "[OriginalCallback]" }
"""


class Controls(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.lock = self.root / "referee.lock"
        self.enterContext(patch.object(config, "ROOT", self.root))
        self.enterContext(patch.object(config, "TAGS", ["A1"]))
        self.load = self.enterContext(patch.object(config, "load"))
        self.version = self.enterContext(patch.object(config, "check_version"))
        self.bridge = self.enterContext(patch("bridge.engine.Bridge"))
        self.model = self.enterContext(patch("bridge.campaign.decide_jobs", side_effect=AssertionError))

    def run_cli(self, args):
        args = args + ["--runtime", str(self.root)]
        with redirect_stdout(StringIO()) as local:
            self.assertEqual(v3.main(args), 0)
        with patch("sys.stdin", StringIO(json.dumps({"argv": args}))), redirect_stdout(StringIO()) as wire, \
                redirect_stderr(StringIO()):
            self.assertEqual(remote.serve(v3.main), 0)
        with patch("bridge.remote.subprocess.Popen") as launch, redirect_stdout(StringIO()) as controller:
            pc = launch.return_value.__enter__.return_value
            pc.stdout = StringIO(wire.getvalue())
            pc.stdin = StringIO()
            pc.wait.return_value = 0
            self.assertEqual(v3.main(["--ssh", "game-host"] + args), 0)
            self.assertEqual(json.loads(pc.stdin.getvalue()), {"argv": args})
        self.assertEqual(controller.getvalue(), local.getvalue())
        self.load.assert_called_with(self.root)
        self.assertFalse(self.lock.exists())
        self.model.assert_not_called()
        return json.loads(local.getvalue())

    def test_continuity_offline_without_version_or_lock(self):
        def diagnose(name):
            self.assertFalse(self.lock.exists())
            return {"ok": False, "save": name, "issues": ["身份变化"]}

        with patch("bridge.campaign.diagnose_save", side_effect=diagnose):
            self.assertEqual(self.run_cli(["continuity"]), diagnose("autosave.v3"))
            self.assertEqual(self.run_cli(["continuity", "--save", "测试 档.v3"]), diagnose("测试 档.v3"))
        self.version.assert_not_called()
        self.bridge.assert_not_called()

    def test_navigation_uses_current_day_under_lock(self):
        def preview(b, tag, day, **opts):
            self.assertTrue(self.lock.is_file())
            return {"tag": tag, "date": day, **opts}

        with patch("bridge.campaign.baseline") as base, \
                patch("bridge.campaign.live_today", return_value={"date": "1836.6.17"}) as today, \
                patch("bridge.navigation.preview", side_effect=preview):
            for args, expected in [([], {}), (["--army", "7"], {"army": "7"}),
                                   (["--army", "7", "--front", "9"], {"army": "7", "front": "9"}),
                                   (["--planner"], {"planner": True}),
                                   (["--fleet", "8", "--sea", "STATE_NORTH_SEA"],
                                    {"fleet": "8", "sea": "STATE_NORTH_SEA"})]:
                data = self.run_cli(["navigation"] + args)
                today.assert_called_with(self.bridge.return_value, base.return_value, "A1")
                self.assertEqual((data["date"], data["tag"]), ("1836.6.17", "A1"))
                self.assertEqual({k: v for k, v in data.items() if k not in ("date", "tag") and v}, expected)
        self.assertEqual(self.version.call_count, 10)

    def test_confirmation_default_and_registered_seat_only(self):
        def preview(b, tag, **opts):
            self.assertTrue(self.lock.is_file())
            return {"seat": tag, **opts}

        with patch("bridge.confirmation.preview", side_effect=preview):
            self.assertEqual(self.run_cli(["confirmation"])["seat"], "A1")
            config.TAGS.append("FRA")
            data = self.run_cli(["confirmation", "--seat", "FRA", "--journal", "je_x",
                                 "--instance", "12", "--index", "0", "--name", "一 二"])
            self.assertEqual(data, dict(seat="FRA", journal="je_x", instance="12", index=0, name="一 二"))
        self.assertEqual(self.version.call_count, 4)
        for args in (["confirmation"], ["navigation", "--seat", "ITA"]):
            with self.assertRaisesRegex(ValueError, "--seat"):
                v3.main(args)
        self.assertEqual(self.version.call_count, 4)

    def test_briefing_fields_feed_confirmation_preview_without_answering(self):
        status = {}
        decisions, journal = read_desk(status, [
            "entry|je_sample|123|示例日志",
            "btn_name|je_sample|2|批准",
            "btn_ask|je_sample|2|批准",
        ])
        self.assertEqual((decisions, journal), ([], []))
        detail = status["journal_details"]["je_sample"]
        button = detail["buttons"]["批准"]
        self.assertEqual(detail["instance"], "123")
        self.assertEqual(button["index"], 2)
        self.assertFalse(button["available"])

        game = self.root / "install" / "game"
        gui = game / "gui"
        gui.mkdir(parents=True)
        (gui / "popups.gui").write_text(CONFIRM_TEMPLATE, "utf8")
        self.enterContext(patch.object(config, "GAME", game))
        self.enterContext(patch("bridge.engine.TAGS", ["A1"]))
        turn = Mock(date="1836.6.1")
        turn.seats.return_value = {"A1": (7, False)}
        self.enterContext(patch("bridge.campaign.baseline", return_value=turn))
        self.enterContext(patch("bridge.confirmation.stamp", return_value="42"))
        prefix = "A1|desk_help|astra_confirm_42|"
        live = ["player|7", "tag|A1", "name|本地国", "day|6月 8, 1836"]
        command = [prefix + "command|后果"]
        window = [prefix + row for row in ("description|后果", "required|1", "checked|0",
                                           "checkbox_text|承诺", "can_confirm|0")]
        self.bridge.return_value.run.side_effect = [live, command, command + window, command] * 2

        data = self.run_cli(["confirmation", "--journal", "je_sample", "--instance", detail["instance"],
                             "--index", str(button["index"]), "--name", "批准"])
        self.assertEqual(data["journal"], dict(key="je_sample", instance="123", index=2, name="批准"))
        self.assertEqual(data["template"], "astra_confirm_42")
        self.assertFalse(data["command_bound"] or data["checked"] or data["can_confirm"])
        calls = self.bridge.return_value.run.call_args_list
        self.assertEqual(len(calls), 8)
        text = "".join(call.args[0] for call in calls)
        for answer in ("AnswerYes", "AnswerNo", "ToggleRequiredCheckbox"):
            self.assertNotIn(answer, text)

    def test_live_mismatch_releases_lock_without_selection(self):
        with patch("bridge.campaign.baseline"), patch("bridge.campaign.live_today", side_effect=ValueError), \
                patch("bridge.navigation.preview") as preview, self.assertRaises(ValueError):
            v3.main(["navigation"])
        self.assertFalse(self.lock.exists())
        preview.assert_not_called()
