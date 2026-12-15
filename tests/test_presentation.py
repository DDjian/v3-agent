"""Report integrity tests. All inputs live in a temporary copy of the bundled excerpt."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from presentation import main, write_report

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "1840-03-GBR"


class Reports(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = copytree(EXAMPLE, self.base / "rounds" / "fixture")
        self.out = self.base / "reports" / "fixture"

    def report(self):
        return write_report(self.root, self.out).read_text(encoding="utf-8")

    def edit(self, filename, callback):
        path = self.root / filename
        data = json.loads(path.read_text(encoding="utf-8"))
        callback(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    @patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("must stay offline"))
    def test_demo_is_offline_portable_and_explicit_about_provenance(self, _mock):
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["demo", "--out", str(self.out)]), 0)
        body = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertIn("旧三国对局", body)
        self.assertIn("6,065 | 10,961 | +4,896", body)
        self.assertIn("队列 0 → 1，建筑等级 4 → 4", body)
        self.assertIn("沃罗拉-范迪门地战争", body)
        self.assertIn("双边有效条约 1 → 2", body)
        self.assertIn("已出队 · 效果待核", body)
        self.assertIn("限制童工立法新增", body)
        self.assertNotIn(str(self.root), body)
        links = re.findall(r"\]\(([^)]+)\)", body)
        self.assertGreaterEqual(len(links), 15)
        for link in links:
            self.assertTrue(link.startswith("evidence/") and (self.out / link).is_file())

    def test_called_without_audit_does_not_become_success(self):
        (self.root / "save-audit.json").unlink()
        (self.root / "GBR_after.json").unlink()
        body = self.report()
        self.assertIn("已调用 | 效果待核", body)
        self.assertIn("6,065 | 未采集", body)
        self.assertNotIn("已核实", body)
        self.assertIn("已出队 · 效果待核", body)

    def test_conflicting_digest_fails_closed(self):
        self.edit("checkpoint.json", lambda data: data.update(sha256="0" * 64))
        self.assertNotIn("已核实", self.report())

    def test_event_receipt_and_treaty_snapshot_are_independent(self):
        (self.root / "interrupts/002-GBR/receipt.json").unlink()
        self.edit("letters/001-GBR/receipt.json", lambda data: data.update(seat="FRA"))
        body = self.report()
        self.assertIn("出队待核 · 效果待核", body)
        self.assertIn("条约状态待核", body)
        self.assertNotIn("双边有效条约 1 → 2", body)
        self.assertNotIn("限制童工立法新增", body)

    def test_same_day_event_tickets_share_no_effect_and_keep_instance_evidence(self):
        duplicate = "interrupts/004-GBR"
        copytree(self.root / "interrupts/002-GBR", self.root / duplicate)
        self.edit("save-audit.json", lambda data: data["interrupts"].append(
            dict(data["interrupts"][0], ticket="004-GBR")))
        self.edit(duplicate + "/GBR.json", lambda p: p["own"]["events"][0].update(
            location="42", days=92, position=1))
        event = json.loads((self.root / duplicate / "GBR.json").read_text("utf-8"))["own"]["events"][0]
        self.edit(duplicate + "/receipt.json", lambda r: r.update(event=event))
        self.edit("GBR.json", lambda p: p["own"].update(events=[dict(event, separate_review=True)]))
        body = self.report()
        self.assertIn("月初同键待办转专会", body)
        self.assertIn("定位州 42", body)
        self.assertEqual(body.count("已出队 · 同日同键多票"), 2)
        self.assertNotIn("限制童工立法新增", body)
        self.edit(duplicate + "/receipt.json", lambda r: r["event"].update(location="77"))
        self.assertIn("出队待核 · 效果待核", self.report())

    def test_letter_receipt_tracks_siblings_and_unverified_obligations(self):
        path = "letters/001-GBR/"
        self.edit(path + "GBR.json", lambda p: p["own"]["letter"].update(sender_id=5, recipient_id=1))
        self.edit(path + "receipt.json", lambda r: r.update(
            sender_id=5, recipient_id=1, other_drafts_preserved=True, terms_check="pending_immediate_effects"))
        body = self.report()
        self.assertIn("其余草案已保留 · 一次性效果待核 · 持续条款履行待核", body)
        self.edit(path + "receipt.json", lambda r: r.update(terms_check="matched"))
        self.assertIn("有效约条款已比对，履行待核", self.report())
        self.edit(path + "receipt.json", lambda r: r.update(other_drafts_preserved=False, sender_id=8))
        body = self.report()
        self.assertIn("出队待核 · 条约状态待核", body)
        self.assertNotIn("其余草案已保留", body)

    def test_foreign_or_unmatched_audit_cannot_confirm_an_order(self):
        self.edit("save-audit.json", lambda data: data["receipts"][0].update(tag="FRA"))
        self.edit("result.json", lambda data: data["dispatch"]["GBR"][1].update(called=False))
        body = self.report()
        self.assertIn("已调用 | 效果待核", body)
        self.assertIn("未调用 | 效果待核", body)
        self.assertNotIn("队列 0 → 1", body)

    def test_separate_seats_and_safe_display_in_report_cli(self):
        (self.root / "excerpt.json").unlink()
        for filename in ("GBR.json", "GBR.decision.json"):
            duplicate = (self.root / filename).read_text(encoding="utf-8").replace("GBR", "FRA")
            (self.root / filename.replace("GBR", "FRA")).write_text(duplicate, encoding="utf-8")
        self.edit("FRA.decision.json", lambda vote: vote.update(line="<tag> [extra](url) |\n# title"))
        with redirect_stdout(StringIO()):
            self.assertEqual(main(["report", str(self.root), "--out", str(self.out)]), 0)
        body = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertNotIn("<tag>", body)
        self.assertNotIn("[extra](url)", body)
        france, britain = body.split("## 英国 · GBR")
        self.assertIn("## 法国 · FRA", france)
        self.assertIn("待核 | 效果待核", france)
        self.assertIn("队列 0 → 1", britain)

    def test_ambiguous_or_missing_vote_is_not_an_abstention(self):
        self.edit("GBR.decision.json", lambda vote: vote.update(picks=[999]))
        body = self.report()
        self.assertIn("原票与本国菜单不一致", body)
        self.assertNotIn("本月未选月令", body)
        self.assertNotIn("排建苏格兰低地", body)
