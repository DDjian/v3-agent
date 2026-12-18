import unittest

from bridge import war_controls as wc
from bridge.actions import Action


class Bridge:
    def __init__(self, *batches):
        self.batches = list(batches)
        self.calls = []

    def run(self, body, *, guard=None, **kwargs):
        self.calls.append((body, guard))
        if not self.batches:
            raise AssertionError("unexpected bridge batch")
        return self.batches.pop(0)

    @property
    def code(self):
        return "\n".join(body for body, _guard in self.calls)


class Turn:
    date = "1836.6.1"


class Seat:
    tag = "GBR"

    def __init__(self):
        self.choices = []


WAR = ("Franco-Prussian War", "1836.6.1")


def war_row(active=0, accepting=0, ratify=0, name=WAR[0], start=WAR[1]):
    return "|".join((
        "m5w_w", name, start, str(active), "0", str(accepting), str(ratify),
    ))


def goal_row(name="Cede Elsass-Lothringen", kind="Cede State", pressed=0, side="a"):
    return "|".join(("m5w_g" + side, *WAR, name, kind, str(pressed)))


def available(*markers):
    return ["|".join((marker, *WAR)) for marker in markers]


class WarControlsTest(unittest.TestCase):
    def test_scan_exposes_only_valid_goals_and_native_war_actions(self):
        rows = [
            war_row(active=1, accepting=0, ratify=1),
            goal_row(),
            goal_row("Return State", "Return State", 1, "d"),
            *available("m5w_prop", "m5w_white", "m5w_cap"),
        ]
        seat = Seat()
        b = Bridge(rows)

        wc.scan(b, Turn(), seat)
        self.assertGreaterEqual(b.code.count("War.GetStartDate"), 6)
        self.assertIn("WarGoal.GetNameNoFormatting", b.code)
        self.assertNotIn("WarGoal.GetTargetState.GetIDString", b.code)

        self.assertCountEqual(seat.choices, [
            wc.war_goal_set(*WAR, "attackers", "Cede Elsass-Lothringen",
                            "Cede State", True),
            wc.war_goal_set(*WAR, "defenders", "Return State",
                            "Return State", False),
            wc.war_action(wc.WAR_PROPOSE, *WAR),
            wc.war_action(wc.WAR_WHITE_PEACE, *WAR),
            wc.war_action(wc.WAR_ACCEPT_SET, *WAR, True),
            wc.war_action(wc.WAR_CAPITULATE, *WAR),
        ])
        for fragment in (
            "Country.AccessWars", "War.GetAttackersWarGoals",
            "War.GetDefendersWarGoals", "WarGoal.IsPressedInPotentialPeaceDeal",
            wc._VALID_GOAL, wc._VALID_PROPOSE, wc._VALID_WHITE,
            wc._VALID_CAPITULATE,
        ):
            self.assertIn(fragment, b.code)

    def test_scan_filters_goals_with_dynamic_tooltip_names(self):
        bad = "羞辱\x15tooltippable_name \x15tooltip:abc"
        good = "强制执行贸易特权"
        rows = [
            war_row(),
            goal_row(bad, "羞辱", 0, "a"),
            goal_row(good, "强制执行条约条款", 0, "d"),
        ]
        seat = Seat()

        wc.scan(Bridge(rows), Turn(), seat)

        self.assertEqual(seat.choices, [
            wc.war_goal_set(
                *WAR, "defenders", good, "强制执行条约条款", True,
            ),
        ])

    def test_scan_skips_ambiguous_war_and_goal_identities(self):
        rows = [
            war_row(), war_row(),
            goal_row(),
            *available("m5w_prop"),
        ]
        seat = Seat()

        wc.scan(Bridge(rows), Turn(), seat)

        self.assertEqual(seat.choices, [])

    def test_goal_execute_uses_valid_toggle_and_verifies_independent_read(self):
        action = wc.war_goal_set(
            *WAR, "attackers", "Cede Elsass-Lothringen", "Cede State", True,
        )
        b = Bridge(
            [war_row(), goal_row()],
            ["m5w_xg|1"],
            [war_row(), goal_row(pressed=1)],
        )

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertFalse(result["before"]["goals"][0]["pressed"])
        self.assertTrue(result["after"]["goals"][0]["pressed"])
        execute_code = b.calls[1][0]
        self.assertIn("Country.AccessWars", execute_code)
        self.assertIn("War.GetAttackersWarGoals", execute_code)
        self.assertNotIn("War.GetDefendersWarGoals", execute_code)
        self.assertIn("Execute(WarGoal.ToggleIsPressedInPotentialPeaceDeal", execute_code)
        self.assertIn("IsValid(WarGoal.ToggleIsPressedInPotentialPeaceDeal", execute_code)
        self.assertNotIn("EqualTo_string(War.GetNameNoFormatting", b.calls[2][0])

    def test_goal_execute_is_a_noop_when_already_at_desired_state(self):
        action = wc.war_goal_set(
            *WAR, "attackers", "Cede Elsass-Lothringen", "Cede State", False,
        )
        b = Bridge([war_row(), goal_row()])

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertFalse(result["called"])
        self.assertTrue(result["verified"])
        self.assertEqual(result["reason"], "already_in_desired_state")
        self.assertEqual(len(b.calls), 1)

    def test_acceptance_uses_vanilla_ratify_guard_and_verifies_toggle(self):
        action = wc.war_action(wc.WAR_ACCEPT_SET, *WAR, True)
        b = Bridge(
            [war_row(active=1, accepting=0, ratify=1), goal_row()],
            ["m5w_xw|1"],
            [war_row(active=1, accepting=1, ratify=1), goal_row()],
        )

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertFalse(result["before"]["war"]["accepting"])
        self.assertTrue(result["after"]["war"]["accepting"])
        code = b.calls[1][0]
        self.assertIn("War.HasActivePeaceDeal", code)
        self.assertIn("War.MustRatifyPeaceDeal(GetPlayer.Self)", code)
        self.assertIn("Execute(War.ToggleAcceptPeace", code)
        self.assertNotIn("IsValid(War.ToggleAcceptPeace", code)

    def test_proposal_requires_is_valid_and_active_deal_readback(self):
        action = wc.war_action(wc.WAR_PROPOSE, *WAR)
        b = Bridge(
            [war_row(), goal_row(), *available("m5w_prop")],
            ["m5w_xw|1"],
            [war_row(active=1), goal_row(), *available("m5w_prop")],
        )

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertIn("IsValid(War.ProposePeaceDeal", b.calls[1][0])
        self.assertIn("Execute(War.ProposePeaceDeal", b.calls[1][0])

    def test_white_peace_uses_original_command_and_verifies_goal_selection(self):
        action = wc.war_action(wc.WAR_WHITE_PEACE, *WAR)
        b = Bridge(
            [war_row(), goal_row(pressed=1), *available("m5w_white")],
            ["m5w_xw|1"],
            [war_row(), goal_row(pressed=0), *available("m5w_white")],
        )

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["before"]["goals"][0]["pressed"])
        self.assertFalse(result["after"]["goals"][0]["pressed"])
        self.assertIn("IsValid(War.SetWhitePeace", b.calls[1][0])
        self.assertIn("Execute(War.SetWhitePeace", b.calls[1][0])

    def test_capitulation_without_observed_change_is_not_verified(self):
        action = wc.war_action(wc.WAR_CAPITULATE, *WAR)
        rows = [war_row(), *available("m5w_cap")]
        b = Bridge(rows, ["m5w_xw|1"], rows)

        result = wc.execute(b, "GBR", Turn.date, action)

        self.assertTrue(result["called"])
        self.assertFalse(result["verified"])
        self.assertIn("Execute(War.Capitulate", b.calls[1][0])

    def test_kinds_and_conflict_group_cover_same_war(self):
        actions = [
            wc.war_goal_set(*WAR, "attackers", "Cede State", "Cede State", True),
            wc.war_action(wc.WAR_PROPOSE, *WAR),
            wc.war_action(wc.WAR_WHITE_PEACE, *WAR),
            wc.war_action(wc.WAR_ACCEPT_SET, *WAR, False),
            wc.war_action(wc.WAR_CAPITULATE, *WAR),
        ]

        self.assertTrue(all(action.kind in wc.KINDS for action in actions))
        self.assertTrue(all(
            wc.group(action) == ("war", WAR[0], WAR[1]) for action in actions
        ))
        self.assertIsNone(wc.group(Action("other", ())))


if __name__ == "__main__":
    unittest.main()
