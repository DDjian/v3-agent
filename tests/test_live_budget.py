import unittest
from collections import defaultdict

from bridge.actions import BUDGET, LEVELS
from bridge.referee import _live_budget_levels


class LiveBudgetLevelTests(unittest.TestCase):
    def menu(self, current):
        data = defaultdict(list)
        for kind in BUDGET:
            for level, suffix in LEVELS.items():
                if level != current[kind]:
                    data[kind + suffix].append(level)
        return data

    def test_current_level_comes_from_live_menu(self):
        data = self.menu({"tax": "high", "civil": "low", "milpay": "medium"})
        self.assertEqual(_live_budget_levels(data), {
            "tax_level": "high",
            "salaries": "low",
            "mil_salaries": "medium",
        })

    def test_ambiguous_menu_does_not_claim_a_level(self):
        data = self.menu({"tax": "high", "civil": "high", "milpay": "high"})
        data["civilLow"].clear()
        self.assertNotIn("salaries", _live_budget_levels(data))


if __name__ == "__main__":
    unittest.main()
