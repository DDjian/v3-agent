"""Exercise the CLI and both ends of the pipe without SSH, a game or an API."""
import base64
from contextlib import redirect_stderr, redirect_stdout
import ctypes
from dataclasses import asdict
import io
import json
import os
from pathlib import Path
from subprocess import Popen
import sys
import tempfile
import unittest
from unittest.mock import call, patch

import v3
from bridge import campaign
from bridge.actions import Action
from bridge.director import dump
from bridge.eventdesk import read
from bridge.referee import Seat
from bridge.saves import sha
if __package__:
    from .test_bridge import synthetic
else:
    from test_bridge import synthetic


class Remote(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "测试 目录"
        self.log = self.enterContext(tempfile.TemporaryFile("w+t", encoding="utf-8"))
        self.ssh = self.enterContext(patch("bridge.remote.subprocess.Popen", side_effect=self.worker))
        self.prefix = ["--ssh", "game-host"]

    def worker(self, cmd, **kwargs):
        self.assertEqual(cmd[:4], ["ssh", "-T", "--", "game-host"])
        self.assertFalse(any(k.upper().startswith("V3_API_") for k in kwargs["env"]))
        return Popen([sys.executable, "-B", "-u", "-X", "utf8", v3.__file__, "--ssh-worker"],
                     stderr=self.log, **kwargs)

    def test_local_default_and_remote_demo(self):
        args = ["demo", "--out", str(self.root)]
        with patch.dict(os.environ, V3_REMOTE_DIR="ignored"), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(v3.main(args), 0)
        self.ssh.assert_not_called()
        report = self.root / "report.md"
        self.assertEqual(output.getvalue().strip(), str(report.resolve()))
        with redirect_stdout(io.StringIO()) as body, patch.dict(os.environ, V3_API_KEY="local-only"):
            self.assertEqual(v3.main(self.prefix + args), 0)
        self.ssh.assert_called_once()
        self.assertEqual(body.getvalue(), report.read_text("utf-8"))
        self.log.seek(0)
        self.assertIn(str(report.resolve()), self.log.read())

    def test_forward_paths_without_shell_and_preserve_status(self):
        directory, python = r"D:\游戏 & '$x\代码", r"D:\工具 3\python.exe"
        setup = ["setup", "--runtime", r"C:\运行 目录", "--game", r"E:\游戏 & 3", "--multi", "GBR", "FRA"]
        with patch.dict(os.environ, {}, clear=True), patch("bridge.remote.subprocess.Popen") as launch:
            pc = launch.return_value.__enter__.return_value
            pc.wait.return_value = 255
            pc.stdout = []
            for flags, args, expected in [
                ([], setup, ("v3-agent", "python")),
                (["--remote-dir", directory, "--remote-python", python], ["init", "--save", "档 1.v3"],
                 (directory, python)),
                ([], ["run", "--months", "2"], ("env-dir", "env-python")),
            ]:
                pc.stdin = io.StringIO()
                self.assertEqual(v3.main(self.prefix + flags + args), 255)
                cmd, = launch.call_args.args
                self.assertNotIn("--game", cmd[-1])
                script = base64.b64decode(cmd[-1].split()[-1]).decode("utf-16-le")
                spec = script.split("ConvertFrom-Json '")[1].split("'\n")[0].replace("''", "'")
                self.assertEqual(json.loads(spec), dict(zip(("dir", "python"), expected)))
                self.assertEqual(json.loads(pc.stdin.getvalue()), {"argv": args})
                os.environ.update(V3_REMOTE_DIR="env-dir", V3_REMOTE_PYTHON="env-python")

    def test_start_requires_pc_desktop(self):
        with redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit):
            v3.main(self.prefix + ["start", "--continue"])
        self.assertIn("桌面", error.getvalue())
        for flags in ([], ["--continue"]):
            with patch("bridge.config.start") as start, redirect_stdout(io.StringIO()):
                self.assertEqual(v3.main(["start", "--runtime", str(self.root)] + flags), 0)
                start.assert_called_once_with(self.root, resume=bool(flags))
        self.ssh.assert_not_called()

    def fixture(self):
        tags = ["A1", "FRA2"]
        path = self.root / "rounds" / "1836.6.1-new"
        for folder in ("letters", "interrupts"):
            (path / folder).mkdir(parents=True)
        dump(self.root / "config.json", {"game": str(self.root.parent / "game"), "seats": tags, "multi": True})
        dump(self.root / "tables.json", {"methods": {}, "regions": [], "native": {}, "goods": [],
                                         "catalogue": {"law": {}, "research": {}, "institution": {}}})
        source = self.root / "profile/save games/autosave.v3"
        archive = self.root / "evidence/1836.6.1.v3"
        for file in (source, archive):
            file.parent.mkdir(parents=True)
            file.write_bytes(synthetic(tags=tags, disabled=(1, 2)))
        ids = {"A1": [1, False], "FRA2": [2, False]}
        dump(self.root / "current.json", {"round": path.name, "date": "1836.6.1",
             "seats": ids, "save": source.name, "sha256": sha(archive)})
        dump(path / "scan.json", {"source_sha256": sha(archive)})
        previous = path.parent / "1836.5.1-old"
        previous.mkdir()
        dump(previous / "result.json", {"seats": ids})
        seats = {}
        for tag in tags:
            seat = Seat(tag, "1836.6.1", {"private": tag}, [Action("tax", ("high",))])
            seats[tag] = asdict(seat)
            dump(path / f"{tag}.json", seat.packet())
            dump(previous / f"{tag}.json", {"date": "1836.5.1", "seat": tag, "own": {"private": tag}})
            dump(previous / f"{tag}.decision.json", {"seat": tag})
            dump(previous / f"{tag}_after.json", {"tag": tag})
        dump(path / "referee.json", seats)
        return path

    def test_decide_and_both_tickets_are_private_then_report(self):
        path = self.fixture()

        def decide(packet, history, *, provider):
            tag = packet["seat"]
            self.assertEqual(provider, "responses")
            self.assertEqual(packet["own"]["private"], tag)
            self.assertEqual(history, [{"date": "1836.5.1", "own": {"private": tag},
                                        "decision": {"seat": tag}, "after": {"tag": tag}}])
            return {"seat": tag, "date": packet["date"], "provided_ids": [1],
                    "picks": [1], "chosen": [packet["actions"]["1"]]}

        runtime = ["--runtime", str(self.root)]
        with patch("coach.decide", side_effect=decide) as model:
            self.assertEqual(v3.main(self.prefix + ["decide"] + runtime), 0)
            self.assertEqual(read(path / "orders.json")["picks"], {"A1": [1], "FRA2": [1]})
            for folder, mode, action in [("interrupts", "event", Action("event", ("ev.1", 0, "同意"))),
                                         ("letters", "treaty", Action("treaty_reply", ("decline",)))]:
                item = path / folder / "001-A1"
                item.mkdir()
                seat = Seat("A1", "1836.6.4", {"private": "A1", "mode": mode + "_only"}, [action])
                dump(item / "A1.json", seat.packet())
                if mode == "event":
                    dump(item / "referee.json", {"A1": asdict(seat)})
                self.assertEqual(v3.main(self.prefix + [mode] + runtime), 0)
                self.assertEqual(read(item / "A1.decision.json")["chosen"], [action.description()])
                dump(item / "receipt.json", {})
            self.assertEqual(model.call_count, 4)
        with redirect_stdout(io.StringIO()) as body:
            self.assertEqual(v3.main(self.prefix + ["report", str(path), "--out", str(self.root / "战报")]), 0)
        for tag in ("A1", "FRA2"):
            self.assertIn(" · " + tag, body.getvalue())

    def test_failed_model_and_wrong_votes_release_pc_lock_without_orders(self):
        path = self.fixture()
        argv = self.prefix + ["decide", "--runtime", str(self.root)]
        with patch("coach.decide", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                v3.main(argv)
        self.assertFalse((self.root / "referee.lock").exists())
        with patch("coach.decide", return_value={"seat": "wrong", "date": "1836.6.1"}):
            self.assertEqual(v3.main(argv), 1)
        self.assertFalse((self.root / "referee.lock").exists())
        self.assertFalse((path / "orders.json").exists())
        self.assertFalse(list(path.glob("*.decision.json")))

    def test_run_keeps_same_voter_at_every_pause(self):
        vote = object()
        pending = [self.root / folder / "001-A1" for folder in ("interrupts", "letters")]
        with patch.object(campaign, "current", return_value={"round": "test"}), \
                patch.object(campaign, "active", return_value=self.root), \
                patch.object(campaign, "ticket", side_effect=pending), \
                patch.object(campaign, "play", side_effect=[False, False, True]), \
                patch.object(campaign, "decide_round") as decide:
            campaign.run_months(None, vote=vote)
        self.assertEqual(decide.call_args_list, [call(mode, vote=vote) for mode in ("decide", "event", "treaty")])


class WindowsLock(unittest.TestCase):
    def test_handle_liveness_never_sends_kill(self):
        with patch.object(os, "name", "nt"), patch("os.kill") as kill, \
                patch.object(ctypes, "WinDLL", create=True) as lib, \
                patch.object(ctypes, "get_last_error", create=True) as error:
            kernel = lib.return_value
            kernel.OpenProcess.return_value = 2**36 + 1
            kernel.WaitForSingleObject.side_effect = [258, 0]
            self.assertTrue(v3._pid_alive(123))
            self.assertFalse(v3._pid_alive(123))
            self.assertEqual(kernel.CloseHandle.call_count, 2)
            kernel.OpenProcess.return_value = None
            error.side_effect = [87, 5]
            self.assertFalse(v3._pid_alive(123))
            self.assertTrue(v3._pid_alive(123))
            kill.assert_not_called()
