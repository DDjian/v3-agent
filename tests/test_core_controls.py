"""Offline checks for the pluggable control groups and the core director/audit wiring."""
from pathlib import Path
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from bridge import audit, config, controls, director, domestic_controls
from bridge.actions import Action
from bridge.referee import Seat
from bridge.director import load_seats


def setUpModule():
    global _discovery_patch
    _discovery_patch = patch("bridge.controls._module_names",
                             return_value=["bridge.domestic_controls"])
    _discovery_patch.start()


def tearDownModule():
    _discovery_patch.stop()


class FakeBridge:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.bodies = []
        self.selected = []

    def run(self, body, *args, **kwargs):
        self.bodies.append(body)
        if self.replies:
            return self.replies.pop(0)
        return []

    def select(self, tag, y, m):
        self.selected.append((tag, y, m))


def qrow(qnum, idx, project, sid, bid, weeks=2, progress=0, active=1, private=0,
         up=1, down=1, top=1, bottom=1, cancel=1):
    fields = [qnum, idx, "building_" + project, sid, bid, weeks, progress, active, private,
              up, down, top, bottom, cancel]
    return "dc_qitem|" + "|".join(str(x) for x in fields)


def brow(bid, project="textile_mill", level=1, auto=0, can_auto_on=0, can_auto_off=0,
         output_paused=0, can_output_pause=0, can_output_resume=0, downsizeable=0,
         can_downsize=0, ask=0, combat=0, subsidized=0, can_sub_on=0, can_sub_off=0,
         can_pm_reset=0):
    fields = [bid, "building_" + project, level, auto, can_auto_on, can_auto_off,
              output_paused, can_output_pause, can_output_resume, downsizeable,
              can_downsize, ask, combat, subsidized, can_sub_on, can_sub_off, can_pm_reset]
    return "dc_bld|" + "|".join(str(x) for x in fields)


def scan_rows(*, flags="0|1|1|0", queue=None, buildings=None, goods=None,
              research=None, institutions=None, law=None, states=None):
    rows = ["dc_flags|" + flags]
    queue = queue or []
    rows.append("dc_qcount|" + str(len(queue)))
    rows.extend(queue)
    rows.extend(buildings or [])
    rows.extend(goods or [])
    for tree, values in (research or {}).items():
        rows.extend("dc_res|" + tree + "|" + v for v in values)
    rows.extend(institutions or [])
    if law:
        rows.append("dc_law|" + law)
    rows.extend(states or [])
    return rows


class RegistryContractTests(unittest.TestCase):
    def test_missing_group_is_skipped(self):
        with patch("bridge.controls._module_names", return_value=["bridge.domestic_controls"]):
            self.assertIn("construction_pause", controls.kinds())

    def test_import_error_is_not_swallowed(self):
        with patch("bridge.controls._module_names", return_value=["bridge.not_a_real_group"]):
            with self.assertRaises(ImportError):
                controls.kinds()


class DomesticScanTests(unittest.TestCase):
    def setUp(self):
        self.tags = list(config.TAGS)
        config.TAGS[:] = ["GBR"]
        self.addCleanup(config.TAGS.__setitem__, slice(None), self.tags)

    def scan(self, rows):
        seat = Seat("GBR", "1837.1.2", {}, [])
        domestic_controls.scan(FakeBridge(rows), SimpleNamespace(date="1837.1.2"), seat)
        return seat

    def test_kinds_are_registered_and_have_executors(self):
        self.assertEqual(set(domestic_controls.KINDS), set(domestic_controls._executors))
        self.assertTrue(domestic_controls.KINDS <= controls.kinds())
        for kind in domestic_controls.KINDS:
            self.assertTrue(controls.is_custom(kind))

    def test_scan_emits_queue_building_tax_research_law_state_choices(self):
        seat = self.scan(scan_rows(
            queue=[qrow(1, 0, "textile_mill", 116, 111),
                   qrow(2, 1, "construction_sector", 117, 222)],
            buildings=[brow(111, can_auto_on=1, downsizeable=1, can_downsize=1,
                            can_sub_on=1, can_pm_reset=1),
                       brow(222, project="construction_sector", can_output_pause=1)],
            goods=["dc_goods|grain|0|1"],
            research={"Production": ["Steam Engines|0|1|1|0|0",
                                      "Railways|0|0|1|1|2"]},
            institutions=["dc_inst|Police|1|2|1|1"],
            law="Slavery|1|0",
            states=["dc_state|116|Lancashire|0|0|1"],
        ))
        kinds = {(a.kind, a.args) for a in seat.choices}
        self.assertIn(("queue_move", (1, 111, "up")), kinds)
        self.assertIn(("queue_move", (1, 111, "bottom")), kinds)
        self.assertIn(("queue_cancel", (1, 111)), kinds)
        self.assertIn(("queue_index", (1, 111, 1)), kinds)
        self.assertIn(("queue_index", (2, 222, 0)), kinds)
        self.assertIn(("auto_expand_on", (111,)), kinds)
        self.assertIn(("downsize", (111,)), kinds)
        self.assertIn(("subsidy_on", (111,)), kinds)
        self.assertIn(("pm_reset", (111,)), kinds)
        self.assertIn(("construction_output_pause", (222,)), kinds)
        self.assertIn(("consumption_tax", ("grain",)), kinds)
        self.assertIn(("research_unlock", ("Production", "Steam Engines")), kinds)
        self.assertIn(("research_enqueue", ("Production", "Steam Engines")), kinds)
        self.assertIn(("research_enqueue", ("Production", "Railways")), kinds)
        self.assertIn(("research_remove", ("Production", "Railways")), kinds)
        self.assertIn(("institution_stop", ("Police",)), kinds)
        self.assertIn(("law_stop", ("Slavery",)), kinds)
        self.assertIn(("incorporate_state", (116, "Lancashire")), kinds)
        self.assertEqual(seat.status["construction_paused"], False)
        self.assertEqual(len(seat.status["construction_queue"]), 2)
        self.assertEqual(seat.status["enacting_law"], "Slavery")
        self.assertEqual(seat.status["incorporate_candidates"], ["Lancashire"])

    def test_scan_skips_private_queue_and_guards(self):
        seat = self.scan(scan_rows(
            flags="1|1|0|1",
            queue=[qrow(1, 0, "textile_mill", 116, 111, private=1, up=0, down=0, top=0,
                        bottom=0, cancel=0)],
            buildings=[brow(111, auto=1, can_auto_off=1, can_pm_reset=0)],
        ))
        kinds = {a.kind for a in seat.choices}
        self.assertNotIn("queue_move", kinds)
        self.assertNotIn("queue_cancel", kinds)
        self.assertNotIn("pm_reset", kinds)
        self.assertIn("construction_resume", kinds)
        self.assertIn("auto_expand_off", kinds)
        self.assertEqual(seat.status["construction_paused"], True)

    def test_no_duplicate_choices(self):
        seat = self.scan(scan_rows(
            queue=[qrow(1, 0, "textile_mill", 116, 111, up=0, down=0, top=0, bottom=0)],
        ))
        self.assertEqual(len(seat.choices), len(set(seat.choices)))


class DomesticExecuteTests(unittest.TestCase):
    def setUp(self):
        self.tags = list(config.TAGS)
        config.TAGS[:] = ["GBR"]
        self.addCleanup(config.TAGS.__setitem__, slice(None), self.tags)

    @staticmethod
    def queue_read(items):
        rows = ["cq_count|" + str(len(items))]
        for qnum, idx, project, sid, bid in items:
            rows.append(f"cq_item|{qnum}|{idx}|building_{project}|{sid}|{bid}|2|0|0|0")
        return rows

    def test_queue_move_verifies_reordered_queue(self):
        before = self.queue_read([(1, 0, "textile_mill", 116, 111),
                                  (2, 1, "construction_sector", 117, 222)])
        after = self.queue_read([(1, 0, "construction_sector", 117, 222),
                                 (2, 1, "textile_mill", 116, 111)])
        b = FakeBridge(before, ["qm_act|1"], after)
        out = domestic_controls.execute(b, "GBR", "1837.1.2",
                                        Action("queue_move", (1, 111, "down")))
        self.assertTrue(out["called"])
        self.assertTrue(out["verified"])
        self.assertIn("Execute(ConstructionQueueElement.MoveDown)", b.bodies[1])
        self.assertEqual([x["building_id"] for x in out["after"]], [222, 111])

    def test_queue_move_distinguishes_same_building_entries(self):
        def rows(order):
            return ["cq_count|2"] + [
                f"cq_item|{pos}|{pos - 1}|building_iron_mine|116|999|12|{prog}|0|0"
                for pos, prog in order]
        before = rows([(1, 495), (2, 4)])
        after = rows([(1, 4), (2, 495)])
        b = FakeBridge(before, ["qm_act|1"], after)
        out = domestic_controls.execute(b, "GBR", "1837.1.2",
                                        Action("queue_move", (1, 999, "down")))
        self.assertTrue(out["verified"])
        self.assertEqual([x["progress_raw"] for x in out["after"]], [4, 495])

    def test_construction_pause_verifies_true_after_pause(self):
        b = FakeBridge(["cp_pre|0", "cp_act|1", "cp_post|1"])
        out = domestic_controls.execute(b, "GBR", "1837.1.2",
                                        Action("construction_pause", ()))
        self.assertTrue(out["verified"])
        self.assertEqual((out["before"], out["after"]), (False, True))

    def test_queue_move_stale_target_is_not_called(self):
        b = FakeBridge(self.queue_read([(1, 0, "textile_mill", 116, 111)]))
        out = domestic_controls.execute(b, "GBR", "1837.1.2",
                                        Action("queue_move", (9, 111, "up")))
        self.assertFalse(out["called"])
        self.assertFalse(out["verified"])
        self.assertEqual(len(b.bodies), 1)
        self.assertIn("detail", out)

    def test_group_keys_conflict_inside_one_area(self):
        one = Action("queue_move", (1, 111, "up"))
        two = Action("queue_cancel", (1, 111))
        self.assertEqual(one.group(), two.group())
        self.assertEqual(Action("research_unlock", ("Production", "A")).group(),
                         Action("research_remove", ("Production", "B")).group())
        self.assertNotEqual(Action("consumption_tax", ("grain",)).group(),
                            Action("consumption_tax", ("liquor",)).group())
        self.assertEqual(Action("auto_expand_on", (111,)).group(),
                         Action("auto_expand_off", (111,)).group())
        self.assertNotEqual(Action("auto_expand_on", (111,)).group(),
                            Action("auto_expand_on", (222,)).group())


class SeatSelectTests(unittest.TestCase):
    def test_none_group_does_not_conflict(self):
        seat = Seat("GBR", "1836.6.1", {}, [Action("x", ("a",)), Action("x", ("b",))])
        with patch.object(Action, "group", return_value=None):
            self.assertEqual(len(seat.select([1, 2])), 2)

    def test_same_group_still_conflicts(self):
        seat = Seat("GBR", "1836.6.1", {}, [Action("queue_move", (1, 111, "up")),
                                            Action("queue_cancel", (1, 111))])
        with self.assertRaises(ValueError):
            seat.select([1, 2])


class DispatchWiringTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tags = list(config.TAGS)
        config.TAGS[:] = ["GBR"]
        self.addCleanup(config.TAGS.__setitem__, slice(None), self.tags)
        self.p = self.root / "1836.6.1-test"
        self.p.mkdir()
        choice = {"kind": "construction_pause", "args": []}
        (self.p / "referee.json").write_text(json.dumps(
            {"GBR": {"tag": "GBR", "date": "1836.6.1", "status": {}, "choices": [choice]}}),
            encoding="utf8")
        self.turn = SimpleNamespace(date="1836.6.1", partners={})
        self.reply = {"turn": self.p.name, "picks": {"GBR": [1]}}

    def test_custom_choice_skips_compile_and_records_control_receipt(self):
        b = FakeBridge()
        result = {"kind": "construction_pause", "called": True, "verified": True,
                  "before": False, "after": True}
        with patch("bridge.domestic_controls.execute", return_value=result) as execute:
            ledger = director.dispatch_orders(b, self.turn, self.p, self.reply)
        execute.assert_called_once()
        self.assertEqual(ledger, {"GBR": [{"choice": ["construction_pause"],
                                           "called": True, "verified": True}]})
        self.assertEqual(json.loads((self.p / "dispatch.json").read_text()), ledger)
        rows = json.loads((self.p / "GBR.controls.json").read_text())
        self.assertEqual(rows, [{"index": 0, "kind": "construction_pause", "args": [],
                                 "called": True, "verified": True,
                                 "before": False, "after": True}])
        self.assertEqual(b.bodies, [])
        self.assertEqual(b.selected, [("GBR", 1836, 6)])

    def test_read_only_controls_with_receipts_do_not_warn(self):
        from io import StringIO
        choices = [
            {"kind": "deploy_preview", "args": ["1", "2", "3"]},
            {"kind": "deploy_status", "args": ["1", "2"]},
        ]
        (self.p / "referee.json").write_text(json.dumps(
            {"GBR": {"tag": "GBR", "date": "1836.6.1", "status": {}, "choices": choices}}),
            encoding="utf8")
        self.reply = {"turn": self.p.name, "picks": {"GBR": [1, 2]}}
        results = [
            {"kind": "deploy_preview", "called": False, "verified": None, "ready": True},
            {"kind": "deploy_status", "called": False, "verified": None, "verdict": "arrived"},
        ]
        stderr = StringIO()
        with patch.object(director.controls, "is_custom", return_value=True), \
                patch.object(director.controls, "execute", side_effect=results), \
                patch.object(director.sys, "stderr", stderr):
            ledger = director.dispatch_orders(FakeBridge(), self.turn, self.p, self.reply)
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(ledger["GBR"], [
            {"choice": ["deploy_preview", "1", "2", "3"], "called": False, "verified": None},
            {"choice": ["deploy_status", "1", "2"], "called": False, "verified": None},
        ])
        rows = json.loads((self.p / "GBR.controls.json").read_text())
        self.assertTrue(rows[0]["ready"])
        self.assertEqual(rows[1]["verdict"], "arrived")

    def test_failed_read_only_results_still_warn(self):
        from io import StringIO
        choices = [
            {"kind": "deploy_preview", "args": ["1", "2", "3"]},
            {"kind": "deploy_status", "args": ["1", "2"]},
        ]
        (self.p / "referee.json").write_text(json.dumps(
            {"GBR": {"tag": "GBR", "date": "1836.6.1", "status": {}, "choices": choices}}),
            encoding="utf8")
        self.reply = {"turn": self.p.name, "picks": {"GBR": [1, 2]}}
        results = [
            {"kind": "deploy_preview", "called": False, "verified": None, "detail": "denied"},
            {"kind": "deploy_status", "called": False, "verified": None, "verdict": None},
        ]
        stderr = StringIO()
        with patch.object(director.controls, "is_custom", return_value=True), \
                patch.object(director.controls, "execute", side_effect=results), \
                patch.object(director.sys, "stderr", stderr):
            director.dispatch_orders(FakeBridge(), self.turn, self.p, self.reply)
        self.assertIn("deploy_preview", stderr.getvalue())
        self.assertIn("deploy_status", stderr.getvalue())

    def test_command_without_receipt_still_warns(self):
        from io import StringIO
        stderr = StringIO()
        result = {"kind": "construction_pause", "called": False, "verified": None,
                  "ready": True, "verdict": "arrived"}
        with patch.object(director.controls, "execute", return_value=result), \
                patch.object(director.sys, "stderr", stderr):
            director.dispatch_orders(FakeBridge(), self.turn, self.p, self.reply)
        self.assertIn("construction_pause", stderr.getvalue())

    def test_missing_control_receipt_fails_audit(self):
        dispatch = {"GBR": [{"choice": ["construction_pause"], "called": True, "verified": True}]}
        rows = [{"index": 0, "kind": "construction_pause", "args": [], "called": True,
                 "verified": True, "before": False, "after": True}]
        self.assertEqual(audit.control_receipt(rows, 0,
                                               Action("construction_pause", ()), dispatch["GBR"][0])
                         ["verified"], True)
        with self.assertRaises(ValueError):
            audit.control_receipt([], 0, Action("construction_pause", ()), dispatch["GBR"][0])
        bad = dict(rows[0], verified=False)
        with self.assertRaises(ValueError):
            audit.control_receipt([bad], 0, Action("construction_pause", ()), dispatch["GBR"][0])


class AuditControlTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tags = list(config.TAGS)
        config.TAGS[:] = ["GBR"]
        self.addCleanup(config.TAGS.__setitem__, slice(None), self.tags)
        self.p = self.root / "1836.6.1-test"
        self.p.mkdir()

    def _round(self, control_verified=True):
        (self.p / "referee.json").write_text(json.dumps(
            {"GBR": {"tag": "GBR", "date": "1836.6.1", "status": {"events": []},
                     "choices": [{"kind": "construction_pause", "args": []}]}}), encoding="utf8")
        seats = load_seats(self.p)
        (self.p / "GBR.json").write_text(json.dumps(seats["GBR"].packet(), ensure_ascii=False),
                                         encoding="utf8")
        orders = {"turn": self.p.name, "picks": {"GBR": [1]}}
        for name in ("orders.json", "submitted.json"):
            (self.p / name).write_text(json.dumps(orders), encoding="utf8")
        (self.p / "GBR.decision.json").write_text(json.dumps(
            {"seat": "GBR", "date": "1836.6.1", "picks": [1],
             "chosen": [["construction_pause"]]}), encoding="utf8")
        (self.p / "checkpoint.json").write_text(json.dumps(
            {"sha256": "a" * 64, "source_sha256": "b" * 64, "date": "1836.7.1",
             "bytes": 20, "seats": {"GBR": [1, False]}}), encoding="utf8")
        dispatch = {"GBR": [{"choice": ["construction_pause"], "called": True, "verified": True}]}
        (self.p / "dispatch.json").write_text(json.dumps(dispatch), encoding="utf8")
        (self.p / "result.json").write_text(json.dumps(
            {"before": "1836.6.1", "after": "1836.7.1", "dispatch": dispatch}), encoding="utf8")
        (self.p / "GBR.controls.json").write_text(json.dumps(
            [{"index": 0, "kind": "construction_pause", "args": [], "called": True,
              "verified": control_verified, "before": False, "after": True}]), encoding="utf8")
        src = SimpleNamespace(date="1836.6.1", sha="b" * 64, size=10, ids={"GBR": 1}, t=object())
        dst = SimpleNamespace(date="1836.7.1", sha="a" * 64, size=20, ids={"GBR": 1}, t=object())
        return src, dst

    def test_verified_control_receipt_marks_audit_row(self):
        src, dst = self._round()
        compare = Mock(return_value={"field": "construction_pause", "before": None,
                                     "after": None, "status": "review"})
        with patch.object(audit, "verify", lambda *a: None), patch.object(audit, "compare", compare):
            out = audit.audit(self.p, src, dst)
        self.assertEqual(out["counts"], {"verified": 1})
        self.assertEqual(out["receipts"][0]["control"]["verified"], True)
        self.assertEqual(out["receipts"][0]["status"], "verified")

    def test_unverified_control_receipt_stays_review(self):
        src, dst = self._round(control_verified=False)
        # Keep the ledger consistent with the receipt, then audit reports review.
        for name in ("dispatch.json",):
            data = json.loads((self.p / name).read_text())
            data["GBR"][0]["verified"] = False
            (self.p / name).write_text(json.dumps(data), encoding="utf8")
        result = json.loads((self.p / "result.json").read_text())
        result["dispatch"] = json.loads((self.p / "dispatch.json").read_text())
        (self.p / "result.json").write_text(json.dumps(result), encoding="utf8")
        with patch.object(audit, "verify", lambda *a: None), \
                patch.object(audit, "compare", return_value={"field": "x", "before": None,
                                                              "after": None, "status": "review"}):
            out = audit.audit(self.p, src, dst)
        self.assertEqual(out["counts"], {"review": 1})


if __name__ == "__main__":
    unittest.main()
