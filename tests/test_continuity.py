"""Fabricated roster changes, independent of Windows and of a live game."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from bridge import campaign, config, continuity, engine
from bridge.director import dump
from bridge.intel import Turn
from bridge.saves import sha
if __package__:
    from .test_bridge import synthetic
else:
    from test_bridge import synthetic


class Continuity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        config.configure(self.root, self.root / "install", ["A1", "FRA2"], multi=True)
        self.addCleanup(config.configure, config.DEFAULT_ROOT, self.root / "install", ["GBR"])
        self.path = config.PROFILE / "save games/autosave.v3"
        self.path.parent.mkdir(parents=True)
        self.ids = {"A1": [1, False], "FRA2": [2, False]}
        self.current = self.root / "current.json"
        dump(self.current, {"seats": self.ids})
        self.raw = synthetic(tags=("A1", "FRA2", "THR"), disabled=(1, 2), player=2)
        self.path.write_bytes(self.raw)

    def test_registered_rotation_unchanged_or_display_name_only(self):
        result = campaign.diagnose_save()
        self.assertTrue(result["ok"])
        self.assertEqual(result["players"], [{"id": 2, "tag": "FRA2"}])
        self.assertEqual(self.path.read_bytes(), self.raw)
        b = Mock()
        b.run.return_value = ["tag|A1", "player|1", "name|新名", "day|6月 1, 1836"]
        turn = Turn(self.raw)
        self.assertEqual(campaign.check_live(b, turn)["name"], "新名")
        for key in ("astra_a1", "astra_fra2", "GetTagName", "GetIDString", "Or("):
            self.assertIn(key, b.identity)
        b.run.return_value = ["tag|A1", "player|2", "day|6月 1, 1836"]
        with self.assertRaises(ValueError):
            campaign.check_live(b, turn)
        with self.assertRaises(ValueError):
            campaign.diagnose_save("../other.v3")

    def test_tag_reuse_missing_id_and_ai_scope(self):
        raw = synthetic(tags=("IBE", "FRA2", "A1"), disabled=(1, 2, 3), player=3)
        self.path.write_bytes(raw)
        report = campaign.diagnose_save()
        self.assertFalse(report["ok"])
        self.assertEqual(report["seats"]["A1"]["current_tag"], "IBE")
        self.assertEqual(report["seats"]["A1"]["ids_for_tag"], [3])
        self.assertEqual(len(report["disabled"]), 3)
        self.assertIn("原生 AI 关闭集合变化", report["issues"])
        self.path.write_bytes(self.raw.replace(b'1={\n\tis_main_tag=yes', b'1={\n\tis_main_tag=no'))
        report = campaign.diagnose_save()
        self.assertIsNone(report["seats"]["A1"]["current_tag"])
        self.assertIn("可能并席", str(report["issues"]))

    def test_player_manager_multiple_rows_remain_ambiguous(self):
        for cid in (1, 2):
            raw = self.raw.replace(b"player_manager={\n", f"player_manager={{\n3={{\n\tcountry={cid}\n}}\n".encode())
            self.path.write_bytes(raw)
            result = campaign.diagnose_save()
            self.assertFalse(result["ok"])
            self.assertEqual([r["id"] for r in result["players"]], [cid, 2])
            with self.assertRaises(ValueError):
                Turn(raw)

    def test_block_memory_and_ballots_before_vote_on_changed_id(self):
        folder = config.RUNS / "1836.6.1-round"
        folder.mkdir(parents=True)
        archive = self.root / "evidence/1836.6.1.v3"
        archive.parent.mkdir()
        archive.write_bytes(self.raw)
        old = {"A1": [3, False], "FRA2": [2, False]}
        info = {"seats": self.ids, "date": "1836.6.1", "save": self.path.name,
                "sha256": sha(archive), "round": folder.name}
        dump(self.current, info)
        dump(folder / "result.json", {"seats": old})
        with self.assertRaisesRegex(ValueError, "ID"):
            campaign.history("A1")
        dump(folder / "scan.json", {"source_sha256": info["sha256"], "seats": old})
        model = Mock()
        with self.assertRaisesRegex(ValueError, "ID"):
            campaign.decide_round("decide", vote=model)
        model.assert_not_called()
        dump(self.current, {**info, "seats": old})
        with self.assertRaisesRegex(ValueError, "ID"):
            campaign.baseline()

    def test_midmonth_change_distinct_from_queue_pause(self):
        b = engine.Bridge()
        b.identity = continuity.roster_guard(self.ids)
        b.wait = Mock(return_value=.1)
        b.hist.write_text("help astra_seat_42\nhelp astra_42\n", "utf8")
        b.write = Mock()
        b.run = Mock()
        b.halt = Mock()
        with patch("bridge.engine.stamp", return_value="42"), self.assertRaisesRegex(ValueError, "席位"):
            b.advance(1836, 6, watch=lambda flag: "")
        self.assertIn("seat_stop_42", b.write.call_args.args[0])
        b.run.assert_not_called()
