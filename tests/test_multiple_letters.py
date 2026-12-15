"""Synthetic monthly snapshots and paused GUI replies. No game, saves or network."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from bridge import config, letterdesk as mail, treaty_desk as desk, treaty_terms as terms
from bridge.eventdesk import create, read
from bridge.referee import Seat

LIVE = ("GBR", 1836, 6, 2, 1)
FIRST = {"seat": "GBR", "from": 2, "to": 1}
SECOND = {**FIRST, "from": 3}
MIRROR = {**FIRST, "seat": "FRA"}
PRIVATE = {"seat": "FRA", "from": 97, "to": 2}
SNAP = {"date": "6月 5, 1836", "local": "1", "drafts": [FIRST, SECOND, MIRROR, PRIVATE]}
EMPTY = {"total": 0, "bilateral": 0, "articles": []}


def probe(sender=2, count=2, kinds=("defensive_pact",)):
    fields = dict(date=SNAP["date"], drafts=count, local=1, sender=sender, recipient=1,
                  country=f"发件方{sender}", title="协定", days=365, count=len(kinds),
                  cost_milli=15, effects="", immediate="", relations="", **dict.fromkeys(desk._FLAGS, 0))
    for action in desk._ACTION:
        fields.update({action+"_valid": 1, action+"_ask": 0, action+"_desc": "说明"})
    prefix = "GBR|desk_help|treaty_"
    rows = [f"{prefix}{key}|{value}" for key, value in fields.items()]
    for i, kind in enumerate(kinds):
        clause = {"clause": "条款", "clause_effects": "", "from": sender, "to": 1,
                  "special": kind if kind in desk._SPECIAL else "other",
                  **{"is_"+k: int(k == kind) for k in desk._SUPPORTED}}
        rows.extend(f"{prefix}{key}|{i}|{value}" for key, value in clause.items())
    return rows


class MultipleLetters(unittest.TestCase):
    def setUp(self):
        original = config.TAGS[:]
        self.addCleanup(config.TAGS.__setitem__, slice(None), original)
        config.TAGS[:] = ["GBR", "FRA"]
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.seat = Seat("GBR", "1836.6.1", {}, [])
        self.first = self.root / "letters/001-GBR"
        self.bridge = Mock()

    def handle(self, snap=SNAP, notice=FIRST):
        with redirect_stdout(StringIO()):
            return mail.handle_letter(self.bridge, 1836, 6, self.root, self.seat, notice, snap)

    def issue(self):
        self.bridge.run.return_value = probe()
        self.assertFalse(self.handle())
        vote = {"seat": "GBR", "date": "1836.6.5", "picks": [2], "chosen": [["treaty_reply", "decline"]]}
        create(self.first/"GBR.decision.json", vote)
        self.bridge.run.side_effect = [probe(), ["N|0"], probe(), ["GBR|treaty_preview|decline"],
                                       probe(), ["GBR|treaty_dispatch|decline"], ["N|0"]]
        return vote

    def test_separate_sender_tickets_preserve_mirrored_queue_and_reject_old_vote(self):
        vote = self.issue()
        packet = read(self.first/"GBR.json")
        self.assertEqual(packet["own"]["letter"]["sender_id"], 2)
        self.assertNotIn("draft_count", packet["own"]["letter"])
        self.assertNotIn("97", str(packet))
        after = {**SNAP, "drafts": [PRIVATE, SECOND]}
        with patch.object(mail, "census", side_effect=[SNAP, after]):
            self.assertTrue(self.handle())
        result = read(self.first/"receipt.json")
        self.assertTrue(result["other_drafts_preserved"])
        self.assertNotIn("drafts", result)
        self.assertEqual(read(self.first/"observed.json")["drafts"], [PRIVATE, SECOND])
        self.bridge.run.side_effect = [probe(sender=3, count=1)]
        self.assertFalse(self.handle(after, SECOND))
        second = read(self.root/"letters/002-GBR/GBR.json")
        self.assertEqual(second["own"]["letter"]["sender_id"], 3)
        with self.assertRaises(ValueError):
            mail.validate_reply(second, vote)

    def test_other_letter_missing_or_replaced_blocks_receipt_and_retry(self):
        self.issue()
        after = {**SNAP, "drafts": [PRIVATE, {**SECOND, "from": 4}]}
        with patch.object(mail, "census", side_effect=[SNAP, after]), self.assertRaises(RuntimeError):
            self.handle()
        self.assertFalse((self.first/"receipt.json").exists())
        self.assertFalse(read(self.first/"observed.json")["other_drafts_preserved"])
        with self.assertRaisesRegex(RuntimeError, "issued"):
            self.handle()

    def test_changed_inbox_on_resume_never_retargets_ticket(self):
        self.issue()
        with self.assertRaisesRegex(ValueError, "queue.json"):
            self.handle({**SNAP, "drafts": [SECOND, PRIVATE]}, SECOND)
        self.assertFalse((self.first/"issued.json").exists())

    def test_duplicate_direction_stops_before_select_without_losing_either_row(self):
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.handle({**SNAP, "drafts": [FIRST, FIRST, SECOND]})
        self.assertEqual(read(self.first/"queue.json")["drafts"].count(FIRST), 2)
        self.bridge.select.assert_not_called()
        self.bridge.run.assert_not_called()
        self.assertFalse((self.first/"GBR.json").exists())
        with self.assertRaises(ValueError):
            mail.expected_queue([FIRST, {**FIRST, "from": 1, "to": 2}], FIRST)

    def test_save_and_probe_pair_filter(self):
        item = dict(proposal_id=40, treaty_id=50, sender_id=2, recipient="GBR", recipient_id=1,
                    review_only=[], binding_days=365, articles=[{"type": "defensive_pact"}])
        other = dict(item, proposal_id=41, treaty_id=51, sender_id=3)
        box = dict(seat="GBR", recipient_id=1, date="1836.6.5", incoming=[other, item])
        self.assertEqual(desk.select(box, "GBR", 40), item)
        self.assertEqual(desk.read_probe(probe(), *LIVE, box=box)["treaty_id"], 50)
        other.update(sender_id=2)
        with self.assertRaises(ValueError):
            desk.select(box, "GBR", 40)
        with self.assertRaises(ValueError):
            desk.read_probe(probe(), *LIVE, box=box)
        with self.assertRaises(ValueError):
            desk.read_probe(probe()+probe(), *LIVE)

    def test_dropped_article_classification_and_preview_do_not_issue(self):
        old = [row for row in probe() if "treaty_special|" not in row]
        self.assertEqual(desk.read_probe(old, *LIVE)["articles"][0]["type"], "defensive_pact")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            desk.read_probe(old, *LIVE, live=True)
        self.issue()
        self.bridge.run.side_effect = [probe(), ["N|0"], probe(), []]
        with patch.object(mail, "census", return_value=SNAP), self.assertRaisesRegex(RuntimeError, "preview"):
            self.handle()
        self.assertFalse((self.first/"issued.json").exists())

    def test_guards_bind_first_country_meta_player_count_and_flags(self):
        r = desk.read_probe(probe(), *LIVE)
        scripts = [desk.probe_body(*LIVE), terms.goods_body(r)]
        for builder in (desk.command_body, terms.compound_command):
            preview = builder(r, r, "accept", preview=True)
            self.assertNotIn("Execute(Treaty.", preview)
            self.assertIn("treaty_preview", preview)
            dispatch = builder(r, r, "accept")
            self.assertEqual(dispatch.count("Execute(Treaty.AcceptTreatyProposal)"), 1)
            self.assertIn("GetDataModelSize(Country.GetDraftTreaties),'(int32)2'", dispatch)
            self.assertIn("Not(Treaty.IsThreateningHostilities)", dispatch)
            scripts.extend((preview, dispatch))
        for script in scripts:
            self.assertIn("GetMetaPlayer.GetPlayedOrObservedCountry.GetIDString,'1'", script)
            self.assertIn("Treaty.GetFirstCountry.GetIDString,'2'", script)
            self.assertIn("Treaty.GetSecondCountry.GetIDString,'1'", script)
            self.assertIn("GetDataModelSize(Country.GetDraftTreatiesWith(Treaty.GetFirstCountry.Self)),'(int32)1'", script)

    def test_merchandise_and_quantity_cannot_be_substituted_or_omitted(self):
        r = desk.read_probe(probe(kinds=("goods_transfer", "goods_transfer")), *LIVE)
        rows = ["item|0|fine_art|艺术品|10000", "item|1|coffee|咖啡|10000"]
        with patch.object(terms, "GOODS", ["fine_art", "coffee"]):
            with self.assertRaises(ValueError):
                terms.decode(deepcopy(r), rows[:1])
            self.bridge.run.return_value = rows
            r = terms.expand(self.bridge, r)
        command = terms.compound_command(r, r, "accept")
        self.assertIn("Article.GetGoods.GetKey,'fine_art'", command)
        self.assertIn("Article.GetQuantity", command)
        live = ["N|1", "T|2|2", "G|新约|条款|2|1|coffee|10000", "G|新约|条款|2|1|fine_art|10000"]
        self.bridge.run.return_value = live
        self.assertTrue(mail.verify_live(r, EMPTY, mail.in_force(self.bridge, r), "accept"))
        for last in (live[2], live[-1].replace("10000", "10001"), "A|新约|条款|2|1"):
            self.bridge.run.return_value = live[:-1]+[last]
            self.assertFalse(mail.verify_live(r, EMPTY, mail.in_force(self.bridge, r), "accept"))
        self.bridge.run.return_value = live[:-1]
        with self.assertRaises(ValueError):
            mail.in_force(self.bridge, r)

    def test_immediate_effects_are_pending_even_if_continuing_terms_match(self):
        r = desk.read_probe(probe(kinds=("take_on_debt",)), *LIVE)
        self.assertIn("accept", r["choices"])
        self.assertIn("Article.HasType('take_on_debt')", terms.compound_command(r, r, "accept"))
        self.assertEqual(mail.outcome(r, EMPTY, EMPTY, "accept"), "pending_immediate_effects")
        self.assertEqual(mail.outcome(r, EMPTY, EMPTY, "decline"), "matched")
        live = {"total": 1, "bilateral": 1, "articles": [["新约", "条款", "2", "1"]]}
        self.assertFalse(mail.verify_live(r, EMPTY, live, "accept"))
        mixed = desk.read_probe(probe(kinds=("take_on_debt", "defensive_pact")), *LIVE)
        self.assertEqual(mail.outcome(mixed, EMPTY, live, "accept"), "pending_immediate_effects")
        self.assertEqual(mail.outcome(mixed, EMPTY, EMPTY, "accept"), "mismatch")
