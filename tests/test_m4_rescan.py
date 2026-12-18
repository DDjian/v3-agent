"""Director rescan after a duplicated read-only catalogue."""
import unittest
from unittest.mock import patch

from bridge import director


class Turn:
    date = "1836.6.1"
    partners = {}

    def seats(self):
        return {"GBR": (1, False)}


class Bridge:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def select(self, tag, year, month):
        self.calls.append(("select", tag, year, month))

    def run(self, *args, **kwargs):
        self.calls.append(("run", args, kwargs))
        return self.replies.pop(0)


class DirectorRescan(unittest.TestCase):
    def collect(self, rows, *more):
        bridge = Bridge(rows, *more)
        seat = object()
        turn = Turn()
        with patch.object(director, "TAGS", ("GBR",)), \
                patch.object(director, "verify"), \
                patch.object(director, "catalogue_body", return_value="catalogue|"), \
                patch.object(director, "pending", return_value="pending|"), \
                patch.object(director, "local", return_value="local|"), \
                patch.object(director, "event_panel", return_value={"eventwindow.gui": "panel"}), \
                patch.object(director.controls, "scan"), \
                patch.object(director.time, "sleep") as sleep, \
                patch.object(director, "seat_for", return_value=seat) as verify:
            result = director.collect(bridge, turn)
        return bridge, verify, sleep, result, seat, turn

    def test_matching_duplicate_seat_rereads_the_whole_catalogue(self):
        repeated = [
            "GBR|seat|1", "GBR|seat|1", "GBR|leg|50", "GBR|leg|50",
            "GBR|rank|1", "GBR|rank|1", "GBR|tax|",
        ]
        clean = ["GBR|seat|1", "GBR|leg|50", "GBR|rank|1", "GBR|tax|"]
        bridge, verify, sleep, result, seat, turn = self.collect(repeated, clean)
        runs = [call for call in bridge.calls if call[0] == "run"]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[0][1][0], "catalogue|pending|")
        sleep.assert_called_once_with(.75)
        verify.assert_called_once_with(turn, "GBR", clean)
        self.assertIs(result["GBR"], seat)

    def test_mixed_feed_is_sent_to_referee_without_retry(self):
        mixed = ["GBR|seat|1", "GBR|seat|1", "FRA|leg|50"]
        _, verify, sleep, _, _, turn = self.collect(mixed)
        sleep.assert_not_called()
        verify.assert_called_once_with(turn, "GBR", mixed)

    def test_different_seat_is_rejected_without_rescan(self):
        wrong = ["GBR|seat|1", "GBR|seat|2", "GBR|leg|50", "GBR|rank|1"]
        bridge = Bridge(wrong)
        turn = Turn()
        with patch.object(director, "TAGS", ("GBR",)), \
                patch.object(director, "verify"), \
                patch.object(director, "catalogue_body", return_value="catalogue|"), \
                patch.object(director, "pending", return_value="pending|"), \
                patch.object(director, "local", return_value="local|"), \
                patch.object(director, "event_panel", return_value={}), \
                patch.object(director.controls, "scan"), \
                patch.object(director.time, "sleep") as sleep, \
                patch.object(director, "seat_for", side_effect=ValueError("Unexpected game seat")) as verify:
            with self.assertRaisesRegex(ValueError, "Unexpected game seat"):
                director.collect(bridge, turn)
        self.assertEqual([call for call in bridge.calls if call[0] == "run"], [
            ("run", ("catalogue|pending|", "local|"), {
                "delay": 1.44, "timeout": 14, "panels": {},
            }),
        ])
        verify.assert_called_once_with(turn, "GBR", wrong)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
