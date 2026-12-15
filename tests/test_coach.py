"""Offline cabinet contract checks using invented model responses only."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from coach import decide, responses
from coach.memory import cabinet_memory

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "1840-03-GBR"
VOTE = {"picks": [42], "line": "本月增设食品厂。", "why": "核对用工。",
        "watch": "关注下月就业。", "strategy": "维持工业投资。"}


def read(file):
    return json.loads((EXAMPLE / file).read_text(encoding="utf-8"))


def past():
    return {"date": "1840.2.1", "own": {"cash": 1000, "tax_level": "medium"},
            "decision": {"seat": "GBR", "date": "1840.2.1", "watch": "建造力",
                         "strategy": "本国历史", "chosen": [["tax", "medium"]]},
            "after": {"tag": "GBR", "date": "1840.3.1", "cash": 1100}}


class Cabinet(TestCase):
    @patch("coach.responses.request")
    def test_month_preserves_original_ids_and_isolation(self, request):
        packet = read("GBR.json")
        packet["public"] = {"FRA": {"rank": 2, "research": "private_project", "cash": -123}}
        packet["own"]["raw_referee"] = "hidden_record"
        history = [past()]
        original = deepcopy((packet, history))
        request.side_effect = [VOTE]
        ballot = decide(packet, history)
        self.assertEqual((packet, history), original)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(ballot["provided_ids"], [309, 42])
        self.assertEqual(ballot["chosen"], [packet["actions"]["42"]])
        self.assertEqual(ballot["seat"], "GBR")
        self.assertEqual(ballot["date"], "1840.3.1")
        self.assertIsNone(ballot["plan"])
        self.assertEqual(ballot["topics"], ["all"])
        turn = request.call_args.args[0]
        self.assertEqual(turn["brief"]["public"], {"FRA": {"rank": 2}})
        self.assertNotIn("hidden_record", str(turn))
        self.assertIn("本国历史", str(turn))
        self.assertEqual(list(turn["brief"]["actions"]), ["309", "42"])

    @patch("coach.responses.request")
    def test_foreign_or_future_data_never_reaches_transport(self, request):
        packet = read("GBR.json")
        for k, field in (("decision", "seat"), ("own", "tag"), ("after", "tag")):
            history = past()
            history[k][field] = "FRA"
            with self.assertRaises(ValueError):
                decide(packet, [history])
        with self.assertRaises(ValueError):
            decide(packet, [past(), past()])
        with self.assertRaises(ValueError):
            decide(dict(packet, date="1840.2.1"), [past()])
        with self.assertRaises(ValueError):
            decide(dict(packet, referee={}))
        with self.assertRaises(ValueError):
            decide(packet, provider="anything")
        request.assert_not_called()

    @patch("coach.responses.request")
    def test_any_country_tag_works_and_long_text_allowed(self, request):
        for tag in ("GBR", "PRU", "FRA", "CHI", "AUS"):
            with self.subTest(tag=tag):
                long_vote = dict(VOTE, picks=[], why="详细分析" * 150, strategy="长期国策" * 150)
                request.side_effect = [long_vote]
                packet = {"seat": tag, "date": "1836.1.1", "own": {}, "actions": {}}
                ballot = decide(packet)
                self.assertEqual(ballot["seat"], tag)
                self.assertGreater(len(ballot["why"]), 320)
                self.assertGreater(len(ballot["strategy"]), 400)

    @patch("coach.responses.request")
    def test_many_picks_and_repeated_build_allowed_while_non_build_duplicates_rejected(self, request):
        packet = {
            "seat": "GBR", "date": "1836.6.1", "own": {},
            "actions": {
                "1": ["build", "construction_sector", "HOME_COUNTIES", 1, 0],
                "2": ["build", "iron_mine", "YORKSHIRE", 2, 100],
                "3": ["tax", "high"],
                "4": ["civil", "low"],
                "5": ["milpay", "low"],
                "6": ["research", "Railways"],
                "7": ["law", "Interventionism"],
                "8": ["promote", "Lord Raglan"],
            },
        }
        many = dict(VOTE, picks=[1, 1, 1, 2, 3, 4, 5, 6, 7, 8])
        request.side_effect = [many]
        ballot = decide(packet)
        self.assertEqual(len(ballot["picks"]), 10)
        self.assertEqual(ballot["picks"].count(1), 3)

        # Duplicate non-build IDs, out-of-range IDs, and bools still fail after 3 retries
        request.side_effect = [dict(VOTE, picks=[999]), dict(VOTE, picks=[True]), dict(VOTE, picks=[3, 3])]
        with self.assertRaises(ValueError):
            decide(packet)
        self.assertEqual(request.call_count, 4)

    @patch("coach.responses.request")
    def test_special_ballots_skip_planning_and_exclude_monthly_orders(self, request):
        for name, mode in (("interrupts/002-GBR", "event_only"), ("letters/001-GBR", "treaty_only")):
            request.reset_mock()
            packet = read(name + "/GBR.json")
            packet["actions"]["2"] = ["tax", "medium"]
            if mode == "event_only":
                packet["actions"]["3"] = ["allow_expiry", packet["actions"]["1"][1]]
            request.side_effect = [dict(VOTE, picks=[]), dict(VOTE, picks=[1])]
            decision = decide(packet, [past()])
            self.assertIsNone(decision["plan"])
            self.assertEqual(decision["topics"], [mode])
            self.assertEqual(decision["provided_ids"], [1])
            self.assertEqual(request.call_count, 2)
            self.assertEqual(request.call_args.args[0]["brief"]["own"], packet["own"])
        packet["own"]["letter"]["seat"] = "FRA"
        with self.assertRaises(ValueError):
            decide(packet)

    @patch("coach.responses.request")
    def test_monthly_event_must_be_answered(self, request):
        packet = read("GBR.json")
        packet["actions"].update({"88": ["event", "agenda.1", 0, "支持"], "89": ["allow_expiry", "agenda.1"]})
        request.side_effect = [VOTE, dict(VOTE, picks=[88])]
        decision = decide(packet)
        self.assertEqual(decision["provided_ids"], [309, 42, 88])
        self.assertEqual(decision["picks"], [88])

    def test_bounded_history(self):
        history = []
        for month in range(1, 13):
            row = past()
            row["date"] = row["decision"]["date"] = f"1839.{month}.1"
            row["after"]["date"] = f"1839.{month+1}.1" if month < 12 else "1840.1.1"
            history.append(row)
        memory, archive = cabinet_memory(dict(read("GBR.json"), date="1840.1.1"), reversed(history))
        self.assertEqual([r["date"] for r in memory], [f"1839.{n}.1" for n in range(7, 13)])
        self.assertEqual([r["date"] for r in archive["benchmarks"]], ["1839.1.1", "1839.7.1"])


FAKE = {"V3_API_URL": "https://example.invalid/v1/responses",
        "V3_API_MODEL": "fixture", "V3_API_KEY": "fictional-fixture-value"}


def response(obj):
    text = json.dumps(obj, ensure_ascii=False)
    envelope = {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": text}]}]}
    return BytesIO(json.dumps(envelope).encode())


def chat_response(obj):
    text = json.dumps(obj, ensure_ascii=False)
    envelope = {"choices": [{"message": {"content": text}}]}
    return BytesIO(json.dumps(envelope).encode())


class Provider(TestCase):
    @patch.dict("os.environ", clear=True)
    @patch("coach.responses.urlopen")
    def test_no_implicit_settings(self, send):
        with self.assertRaisesRegex(RuntimeError, "V3_API_URL"):
            decide(read("GBR.json"))
        send.assert_not_called()

    @patch.dict("os.environ", FAKE, clear=True)
    @patch("coach.responses.urlopen")
    def test_request_shape_does_not_persist_key(self, send):
        send.side_effect = [response(VOTE)]
        decision = decide(read("GBR.json"))
        self.assertNotIn(FAKE["V3_API_KEY"], str(decision))
        req = send.call_args.args[0]
        self.assertEqual(req.full_url, FAKE["V3_API_URL"])
        body = json.loads(req.data)
        self.assertEqual(body["model"], "fixture")
        self.assertFalse(body["store"])
        self.assertNotIn("tools", body)
        self.assertNotIn(FAKE["V3_API_KEY"], str(body))

    @patch.dict("os.environ", {
        "V3_API_URL": "http://192.0.2.10:8080/v1/chat/completions",
        "V3_API_MODEL": "gpt-test",
        "V3_API_KEY": "lan-secret",
    }, clear=True)
    @patch("coach.responses.urlopen")
    def test_lan_http_and_chat_completions_format(self, send):
        send.side_effect = [chat_response(VOTE)]
        decision = decide(read("GBR.json"))
        self.assertEqual(decision["picks"], [42])
        req = send.call_args.args[0]
        self.assertEqual(req.full_url, "http://192.0.2.10:8080/v1/chat/completions")
        body = json.loads(req.data)
        self.assertIn("messages", body)
        self.assertEqual(body["messages"][0]["role"], "system")
        self.assertEqual(body["messages"][1]["role"], "user")

    @patch.dict("os.environ", FAKE, clear=True)
    @patch("coach.responses.urlopen")
    def test_transport_never_includes_credentials_in_error(self, send):
        key = FAKE["V3_API_KEY"]
        for err in (HTTPError(FAKE["V3_API_URL"], 401, key, {}, BytesIO(key.encode())),
                    OSError(key), response({"line": key})):
            send.side_effect = [err]
            with self.assertRaises(RuntimeError) as raised:
                responses.request({}, "fixture")
            self.assertNotIn(key, str(raised.exception))

    @patch.dict("os.environ", FAKE, clear=True)
    @patch("coach.responses.urlopen")
    def test_rejects_bad_scheme_or_embedded_credentials(self, send):
        for url in ("ftp://example.invalid/responses", "https://user:pass@example.invalid/responses",
                    "https://user@example.invalid/responses"):
            with patch.dict("os.environ", {"V3_API_URL": url}), self.assertRaises(RuntimeError):
                responses.request({}, "fixture")
        send.assert_not_called()
