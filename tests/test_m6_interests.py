import unittest

from bridge.referee import _interest_tiers


class InterestTiersTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(_interest_tiers([]), [])

    def test_deduplicates_and_sorts(self):
        rows = [
            "Europe|1|Interest",
            "Asia|0|None",
            "Europe|1|Interest",
        ]
        self.assertEqual(
            _interest_tiers(rows),
            [
                {"region": "Asia", "active": False, "tier": "None"},
                {"region": "Europe", "active": True, "tier": "Interest"},
            ],
        )

    def test_parses_active_flag(self):
        result = _interest_tiers(
            [
                "西欧|1|霸权支配",
                "华南|0|边缘存在",
            ]
        )
        self.assertIs(result[0]["active"], False)
        self.assertIs(result[1]["active"], True)


if __name__ == "__main__":
    unittest.main()
