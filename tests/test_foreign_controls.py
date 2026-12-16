"""Offline contracts for foreign controls and confirmation-bound execution."""
from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from bridge import foreign_controls as foreign
from bridge.actions import Action
from bridge.referee import Seat


class FakeBridge:
    def __init__(self, respond):
        self.respond = respond
        self.calls = []

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        return self.respond(body, kwargs)


def draft_row(index, flags="11111", name="Same letter"):
    return "|".join([
        str(index), "10", "FRA", "20", "GBR", "1837.1.1", "12",
        "0", "0", "0", flags, name,
    ])


def bloc_rows(flags=None, principle="0"):
    return flags or [
        "fc_bloc_flags|20|1|1|1|Test bloc",
        "fc_bloc_member|30|FRA|France",
        f"fc_bloc_principle|trade|Free Trade|{principle}",
    ]


class TreatyControls(unittest.TestCase):
    def test_diplomacy_asks_local_player_can_sign_with_target(self):
        b = FakeBridge(lambda *_: [])
        turn = type("Turn", (), {"partners": {"FRA": ("10", "STATE_ILE_DE_FRANCE")}})()
        foreign._read_diplomacy(b, turn, "GBR", 1837, 1)
        script = b.calls[0][0]
        self.assertIn(
            "GetMetaPlayer.GetPlayedOrObservedCountry.CanSignTreatyWith("
            "GetStateRegion('STATE_ILE_DE_FRANCE').GetLargestStateOwner.Self)",
            script,
        )
        self.assertNotIn(
            "GetStateRegion('STATE_ILE_DE_FRANCE').GetLargestStateOwner"
            ".CanSignTreatyWith(GetMetaPlayer",
            script,
        )

    def test_treaty_options_bind_inside_stock_draft_panel(self):
        b = FakeBridge(lambda *_: [
            "fc_toption|offer|Military access",
        ])
        with patch.object(foreign, "_treaty_panel", side_effect=lambda widget: {
                "treaty_draft_panel.gui": widget}):
            rows = foreign._read_treaty_options(
                b, "USA", "GBR", 1, "STATE_HOME_COUNTIES", 1837, 1)
        self.assertEqual("Military access", rows[0]["article"])
        injected = b.calls[0][2]["panels"]["treaty_draft_panel.gui"]
        self.assertIn('datacontext = "[TreatyDraft.GetLeftCountry]"', injected)
        self.assertIn('datamodel = "[TreatyDraft.GetPotentialOffers]"', injected)
        self.assertIn("TreatyDraft.CanIncludeArticleType", injected)
        self.assertNotIn("TreatyDraftPanel.GetDraft", injected)

    def test_article_scan_avoids_optional_scope_promotions(self):
        fields = "\n".join(foreign._ARTICLE_FIELDS)
        for unsafe in ("Article.GetState.", "Article.GetLaw.", "Article.GetCompany.",
                       "Article.GetShip.", "Article.GetStrategicRegion.",
                       "Article.GetCountry.", "Article.GetGoods.IsValid"):
            self.assertNotIn(unsafe, fields)
        self.assertNotIn("Article.GetArticleType.GetTooltipTag", fields)
        self.assertIn("Article.GetNameNoFormatting", fields)
        self.assertIn("Article.GetFirstOrSourceCountry.GetIDString", fields)

    def test_identical_letters_have_distinct_live_identity(self):
        rows = [
            "fc_draft_count|2",
            "fc_draft|" + draft_row(0),
            "fc_draft|" + draft_row(1),
        ]
        drafts = foreign._parse_drafts(rows, "GBR", "20")
        self.assertEqual(2, len(drafts))
        self.assertNotEqual(drafts[0]["fingerprint"], drafts[1]["fingerprint"])
        self.assertEqual(drafts[0]["letter_key"], drafts[1]["letter_key"])
        for row in drafts:
            self.assertIn("EqualTo_int32(PdxGuiWidget.GetIndexInDataModel,",
                          foreign._draft_guard(row))

    def test_decline_verifies_one_letter_removed(self):
        before = foreign._parse_drafts([
            "fc_draft_count|2", "fc_draft|" + draft_row(0),
            "fc_draft|" + draft_row(1),
        ], "GBR", "20")
        after = [dict(before[0], index=0)]
        target = before[1]
        b = FakeBridge(lambda *_: [])
        with patch.object(foreign, "_read_drafts", side_effect=[before, after]), \
                patch.object(foreign, "_invoke", return_value=(True, False)):
            result = foreign._treaty_reply(
                b, "GBR", 1837, 1,
                (target["name"], target["fingerprint"]), False)
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])

    def test_send_picks_exact_title_then_executes_directly_when_safe(self):
        b = FakeBridge(lambda *_: [
            "fc_tpick|1", "fc_tsend_direct|1", "fc_tpost|0",
        ])
        with patch.object(foreign, "_treaty_panel", side_effect=lambda widget: {
                "treaty_draft_panel.gui": widget}):
            result = foreign._send_treaty(
                b, "GBR", 1837, 1,
                ("FRA", "10", "Europe", "offer", "Ship transfer", "Ship transfer"))
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        pick_script = b.calls[0][2]["panels"]["treaty_draft_panel.gui"]
        self.assertIn("ArticleType.GetNameNoFormatting,'Ship transfer'", pick_script)
        self.assertIn("TreatyDraft.AddArticle", pick_script)
        self.assertNotIn("Execute(TreatyDraft.AddArticle", pick_script)
        self.assertIn("Not(ShouldAskConfirmation(TreatyDraft.SendProposal))", pick_script)
        self.assertIn("Execute(TreatyDraft.SendProposal)", pick_script)
        self.assertNotIn("TreatyDraftPanel.GetDraft", pick_script)

    def test_send_directly_rejects_stale_option(self):
        b = FakeBridge(lambda *_: [])
        with patch.object(foreign, "_treaty_panel", side_effect=lambda widget: {
                "treaty_draft_panel.gui": widget}):
            result = foreign._send_treaty(
                b, "GBR", 1837, 1,
                ("FRA", "10", "Europe", "mutual", "article", "Old title"))
        self.assertFalse(result["called"])
        self.assertFalse(result["verified"])
        injected = b.calls[0][2]["panels"]["treaty_draft_panel.gui"]
        self.assertIn("InformationPanelBar.ClosePanel", injected)


class ForeignInteractions(unittest.TestCase):
    def test_diplomatic_action_scan_builds_live_id_comparisons(self):
        b = FakeBridge(lambda *_: [])
        turn = type("Turn", (), {"partners": {"FRA": ("10", "Europe")}})()
        foreign._read_diplomacy(b, turn, "GBR", 1837, 1)
        script = b.calls[0][0]
        self.assertIn(
            "EqualTo_string(DiplomaticAction.GetFirstCountry.GetIDString,"
            "GetMetaPlayer.GetPlayedOrObservedCountry.GetIDString)",
            script)
        self.assertIn("Country.GetAvailableGeneralDiploActions", script)
        self.assertNotIn("GetGlobalVariable", script)

    def test_general_action_uses_confirmation_capable_dispatch(self):
        before = {"valid": True, "active": False, "confirm": False, "ask": False}
        b = FakeBridge(lambda *_: [])
        call = {}

        def invoke(bridge, tag, y, m, wrap, guard, command, popup, prefix, **kwargs):
            call.update(command=command, guard=guard, ask_expr=kwargs.get("ask_expr"),
                        wrapped=wrap("ACTION"))
            return True, False

        with patch.object(foreign, "_read_one_action", side_effect=[before, None]), \
                patch.object(foreign, "_invoke", side_effect=invoke):
            result = foreign._general_action(
                b, "GBR", 1837, 1, ("embargo", "FRA", 10, "Europe", "Embargo"))
        self.assertEqual(call["command"], "DiplomaticAction.ExecuteAction")
        self.assertIn("DiplomaticAction.RequiresConfirmation", call["ask_expr"])
        self.assertIn("GetCountryDiplomaticAction", call["wrapped"])
        self.assertTrue(result["verified"])

    def test_play_stances_and_war_goals_do_not_share_conflict_group(self):
        play = ("A", "10", "20", "play-fp")
        stance = foreign.group(Action("play_support_initiator", play))
        goal = foreign.group(Action("wargoal_primary", ("Goal", "play-fp", "goal-fp")))
        self.assertNotEqual(stance, goal)
        self.assertEqual(
            foreign.group(Action("play_support_initiator", play)),
            foreign.group(Action("play_declare_neutral", play)))

    def test_wargoal_identity_includes_list_index(self):
        b = FakeBridge(lambda body, _kw: (
            ["fc_goal|10|20|1837.1.1|0|30|40|claim|Take state"]
            if "fc_goal" in body else []))
        goals = foreign._read_wargoals(b, "GBR", 1837, 1)
        self.assertEqual(1, len(goals))
        self.assertIn("PdxGuiWidget.GetIndexInDataModel", foreign._wargoal_guard(goals[0]))


class ColonyAndBlocControls(unittest.TestCase):
    def test_colony_groups_use_shared_state_ids(self):
        self.assertEqual(
            foreign.group(Action("colony_growth_pause", (77, "Cape"))),
            Action("pause_colony", (77, "STATE_CAPE")).group())
        self.assertEqual(
            foreign.group(Action("colony_growth_resume", (77, "Cape"))),
            Action("resume_colony", (77, "STATE_CAPE")).group())

    def test_seat_blocks_same_colony_target_across_legacy_and_new_controls(self):
        choices = [
            Action("colonize", ("STATE_CAPE", "Cape")),
            Action("pause_colony", (77, "STATE_CAPE")),
            Action("resume_colony", (77, "STATE_CAPE")),
            Action("colony_growth_pause", (77, "Cape")),
            Action("colony_growth_resume", (77, "Cape")),
            Action("colony_growth_pause", (88, "Natal")),
        ]
        seat = Seat("GBR", "1837.1.1", {"events": []}, choices)
        # IDs 1-5 all address STATE_CAPE: legacy expansion, legacy pause/resume,
        # and the new foreign plugin pause/resume must be mutually exclusive.
        for first in range(1, 6):
            for second in range(first + 1, 6):
                with self.assertRaisesRegex(ValueError, "Conflicting choices"):
                    seat.select([first, second])
        self.assertEqual(2, len(seat.select([1, 6])))

    def test_colony_scan_filters_active_colonization_and_reads_bits(self):
        b = FakeBridge(lambda *_: ["fc_colony|77|0|1|Cape"])
        rows = foreign._read_colonies(b, "GBR", "1837.1.2", 0)
        self.assertEqual(rows, [
            {"state_id": 77, "paused": False, "can_toggle": True, "name": "Cape"},
        ])
        self.assertIn("State.IsBeingColonized", b.calls[0][0])
        self.assertNotIn("Not(State.IsBeingColonized)", b.calls[0][0])

    def test_colony_scan_and_block_use_supported_engine_fields(self):
        def respond(body, _kwargs):
            if "fc_bloc_flags" in body:
                return ["fc_bloc_flags|20|0|0|0|-"]
            return []
        b = FakeBridge(respond)
        foreign._read_colonies(b, "GBR", "1837.1.2", 0)
        foreign._read_bloc(b, "GBR", "1837.1.2", 0)
        script = "\n".join(body for body, _, _ in b.calls)
        self.assertNotIn("CharacterInteraction.GetKey", script)
        self.assertNotIn("DiplomaticPlay.GetNameNoFormatting", script)

    def test_colony_pause_rechecks_active_colony_and_verifies_state(self):
        before = [{"state_id": 77, "paused": False, "can_toggle": True, "name": "Cape"}]
        after = [dict(before[0], paused=True)]
        captured = {}

        def invoke(bridge, tag, y, m, wrap, guard, command, popup, prefix, **kwargs):
            captured.update(guard=guard, command=command)
            return True, False

        with patch.object(foreign, "_read_colonies", side_effect=[before, after]), \
                patch.object(foreign, "_invoke", side_effect=invoke):
            result = foreign._colony_toggle(
                FakeBridge(lambda *_: []), "GBR", 1837, 1, (77, "Cape"), False)
        self.assertTrue(result["verified"])
        self.assertEqual(captured["command"], "State.TogglePauseColonization")
        self.assertIn("State.IsBeingColonized", captured["guard"])
        self.assertIn("Not(State.IsColonizationPaused)", captured["guard"])

    def test_bloc_scan_keeps_non_upgradeable_principles_for_readback(self):
        b = FakeBridge(lambda *_: [
            "fc_bloc_flags|20|1|1|1|Test bloc",
            "fc_bloc_member|30|FRA|France",
            "fc_bloc_principle|trade|Free Trade|0",
        ])
        bloc = foreign._read_bloc(b, "GBR", "1837.1.2", 0)
        self.assertEqual(bloc["principles"], [
            {"group": "trade", "name": "Free Trade", "can_upgrade": False},
        ])

    def test_bloc_principle_reports_only_provable_upgrade(self):
        before = {
            "country_id": "20", "in_bloc": True, "valid": True, "can_leave": True,
            "name": "Test bloc", "members": [],
            "principles": [{"group": "trade", "name": "Free Trade", "can_upgrade": True}],
        }
        upgraded = dict(before, principles=[
            {"group": "trade", "name": "Free Trade II", "can_upgrade": False},
        ])
        unchanged = dict(before)
        with patch.object(foreign, "_read_bloc", side_effect=[before, upgraded]), \
                patch.object(foreign, "_invoke", return_value=(True, False)):
            result = foreign._power_bloc_execute(
                FakeBridge(lambda *_: []), "GBR", 1837, 1,
                "power_bloc_principle_upgrade", ("trade", "Free Trade"))
        self.assertTrue(result["verified"])
        with patch.object(foreign, "_read_bloc", side_effect=[before, unchanged]), \
                patch.object(foreign, "_invoke", return_value=(True, False)):
            result = foreign._power_bloc_execute(
                FakeBridge(lambda *_: []), "GBR", 1837, 1,
                "power_bloc_principle_upgrade", ("trade", "Free Trade"))
        self.assertIsNone(result["verified"])


if __name__ == "__main__":
    unittest.main()
