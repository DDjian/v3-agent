"""Regression coverage for the M7.5 diplomacy and treaty controls."""
from __future__ import annotations

from unittest import TestCase
from unittest.mock import patch

from bridge import m7_diplomacy_controls as m7
from bridge.actions import Action


class Bridge:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = []

    def run(self, script, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append({
            "script": script,
            "guard": guard,
            "delay": delay,
            "timeout": timeout,
            **kwargs,
        })
        return list(self.rows)


def action_choice_args():
    return (
        "da_test", "测试行动", "GBR", "10", "FRA", "20",
        "12", "法兰西岛", "20", "FRA",
    )


def action_world_rows(*, heads=(1, 1), skips=1, action_count=1):
    rows = [
        "m7w_self|10|GBR|2",
        "m7w_country|10|GBR|Great Britain|1",
        "m7w_country|20|FRA|France|1",
        "m7w_action_head|10|" + str(heads[0]),
        "m7w_action_head|20|" + str(heads[1]),
    ]
    rows += ["m7w_action_skip|10"] * skips
    rows += [
        "m7w_action|20|da_test|测试行动|10|GBR|20|FRA|110010000001"
    ] * action_count
    return rows


def goods_point(*, side="offer"):
    point = m7._treaty_send_point(
        "treaty_send_goods",
        ("FRA", "20", side, "goods_transfer", "商品转让",
         "10", "20", "wood", "木材", "25000"),
    )
    point.update(min_quantity=0, max_quantity=100)
    return point


def goods_article():
    return {
        "flags": {
            "state": False, "goods": True, "country": False,
            "region": False, "law": False, "ship": False,
            "text": False, "goods_transfer": True,
            "money_transfer": False, "company": False,
        },
        "type": "goods_transfer",
        "name": "商品转让",
        "min_quantity": 0,
        "max_quantity": 100,
        "quantity_milli": 20000,
        "complete": True,
        "possible": True,
        "first_id": "10",
        "second_id": "20",
        "state_id": None,
        "goods_key": "wood",
        "goods": [{"key": "wood", "name": "木材"}],
        "states": [],
    }


def goods_ready_row(*, quantity="25000", first="10", second="20"):
    return (
        "m7ts_ready|goods_transfer|商品转让|0100000100|"
        "0|0|" + quantity + "|0|0|" + first + "|" + second
    )


def proposal_row(*, goods_key="wood", actor="10", recipient="20",
                 articles=None):
    if articles is None:
        articles = [{
            "type": "goods_transfer",
            "first_id": "10",
            "second_id": "20",
            "state_id": None,
            "goods_key": goods_key,
            "company_fp": None,
            "building_key": None,
            "quantity_milli": 25000,
        }]
    return {
        "actor_id": actor,
        "recipient_id": recipient,
        "ambiguous": False,
        "treaty": {"first_id": "10", "second_id": "20"},
        "articles": articles,
    }


class WorldActionBindings(TestCase):
    def test_execute_action_is_valid_and_void_callback_only_opens(self):
        world = m7._world_body("GATE", actions=True)
        self.assertIn("IsValid(DiplomaticAction.ExecuteAction)", world)
        self.assertNotIn(
            "IsValid(DiplomaticAction.ExecuteWithConfirmation)", world)

        point = m7._state_action_point(
            "foreign_action_second_state", action_choice_args())
        gate = m7.local("GBR", 1839, 1)
        opened = m7._action_open_body(gate, point, "m75")
        self.assertIn("IsValid(DiplomaticAction.ExecuteAction)", opened)
        self.assertIn(
            'on_finish = "[DiplomaticAction.ExecuteWithConfirmation]"',
            opened,
        )
        self.assertNotIn(
            "IsValid(DiplomaticAction.ExecuteWithConfirmation)", opened)

        executed = m7._state_action_choice_steps(
            gate, point, "m75", execute=True)
        self.assertEqual(
            1,
            executed.count(
                "Execute(DiplomaticActionWindow.ExecuteAction)"),
        )

    def test_action_rows_guard_target_scopes_and_skip_rows_are_safe(self):
        world = m7._world_body("GATE", actions=True)
        action = world.split("name = m7w_action\n", 1)[1].split(
            "\nstate =", 1)[0]
        skipped = world.split("name = m7w_action_skip\n", 1)[1].split(
            "\nstate =", 1)[0]
        self.assertIn(
            "DiplomaticAction.GetFirstCountry.IsValid", action)
        self.assertIn(
            "DiplomaticAction.GetSecondCountry.IsValid", action)
        skipped_emit = skipped.split("on_finish =", 1)[1]
        self.assertIn("Country.GetIDString", skipped_emit)
        self.assertNotIn("DiplomaticAction.", skipped_emit)


class WorldActionCounts(TestCase):
    def read(self, rows):
        source = 'widget = { name = "diplomatic_overview_panel"\n}\n'
        with patch.object(m7, "_read_panel", return_value=source):
            return m7._read_world(
                Bridge(rows), "GBR", 1839, 1, actions=True)

    def test_scan_counts_actions_and_skips_for_every_country(self):
        world = self.read(action_world_rows())
        self.assertEqual(1, len(world["actions"]))
        self.assertTrue(world["actions"][0]["valid"])
        self.assertTrue(world["actions"][0]["can_open"])

    def test_scan_rejects_missing_extra_or_zero_rows(self):
        cases = {
            "missing": action_world_rows(heads=(2, 1)),
            "extra": action_world_rows(heads=(1, 1), skips=2),
            "zero": action_world_rows(heads=(1, 1), skips=0),
        }
        for label, rows in cases.items():
            with self.subTest(label=label), self.assertRaisesRegex(
                    ValueError, "incomplete general diplomatic action scan"):
                self.read(rows)


class TreatyStockBindings(TestCase):
    def test_right_click_reader_is_injected_into_both_input_menus(self):
        source = (
            'right_click_menu = {\n'
            '\tname = "article_input_right_click_menu_left"\n'
            '\tblock = {}\n'
            '}\n'
            'right_click_menu = {\n'
            '\tname = "article_input_right_click_menu_right"\n'
            '\tblock = {}\n'
            '}\n'
        )
        with patch.object(m7, "_read_panel", return_value=source):
            injected = m7._right_click_panel(
                "M75_MARKER", both_menus=True)
            default = m7._right_click_panel("WAR_GOAL_MARKER")
        self.assertEqual(2, injected.count("M75_MARKER"))
        self.assertIn(
            '\tname = "article_input_right_click_menu_left"\nM75_MARKER\n',
            injected,
        )
        self.assertIn(
            '\tname = "article_input_right_click_menu_right"\nM75_MARKER\n',
            injected,
        )
        self.assertEqual(1, default.count("WAR_GOAL_MARKER"))
        self.assertNotIn(
            '\tname = "article_input_right_click_menu_left"\n'
            'WAR_GOAL_MARKER\n',
            default,
        )

    def test_parameterized_treaties_open_the_stock_input_menu(self):
        gate = m7.local("GBR", 1839, 1)
        for side, menu_name in (
                ("offer", "article_input_right_click_menu_right"),
                ("demand", "article_input_right_click_menu_left"),
                ("mutual", "article_input_right_click_menu_left")):
            with self.subTest(side=side):
                main, menu = m7._treaty_send_parts(
                    gate, "20", goods_point(side=side),
                    self_tag="GBR", quantity_editable=True)
                combined = main + menu
                self.assertNotIn("CanIncludeArticleType", combined)
                self.assertNotIn("TreatyDraft.AddArticle(", combined)
                self.assertIn(
                    "RightClickMenuManager.ToggleArticleTypeInput("
                    "TreatyDraft.Self,ArticleType.Self,Country.Self,"
                    "PdxGuiWidget.AccessSelf," + repr(menu_name) + ")",
                    main,
                )
                self.assertIn(
                    "TreatyDraft.CanIncludeArticleDraft(ArticleDraft.Self)",
                    menu,
                )
                self.assertIn(
                    "TreatyDraft.AddArticleDraft(ArticleDraft.Self)", menu)
                self.assertEqual(
                    1, main.count("Execute(TreatyDraft.SendProposal)"))

    def test_goods_input_precedes_range_reads_and_complete_draft_add(self):
        gate = m7.local("GBR", 1839, 1)
        _main, menu = m7._treaty_send_parts(
            gate, "20", goods_point(), self_tag="GBR",
            quantity_editable=True)
        selected = menu.index("ArticleDraft.SetGood(Goods.Self)")
        goods_checked = menu.index("ArticleDraft.HasInputValue('goods')")
        goods_valid = menu.index("Goods.IsValid")
        quantity_set = menu.index("ArticleDraft.SetQuantity(")
        for quantity_expr in (
                "ArticleDraft.GetQuantity",
                "ArticleDraft.GetMinValidQuantity",
                "ArticleDraft.GetMaxValidQuantity"):
            self.assertGreater(
                menu.index(quantity_expr), max(selected, goods_checked,
                                               goods_valid, quantity_set))

        added = menu.split("name = m7ts_add_article", 1)[1].split(
            "\nstate =", 1)[0]
        guard = added.split("duration =", 1)[0]
        for condition in (
                "ArticleDraft.HasAllRequiredInputsSet",
                "ArticleDraft.IsPossible",
                "TreatyDraft.CanIncludeArticleDraft(ArticleDraft.Self)",
                "ArticleDraft.GetQuantity",
                "Goods.IsValid"):
            self.assertIn(condition, guard)
        self.assertIn("TreatyDraft.AddArticleDraft(ArticleDraft.Self)", added)

        self.assertIn(
            "GetDataModelSize(TreatyDraft.GetSelectedOffers)",
            _main.split("name = m7ts_send", 1)[1],
        )
        self.assertIn("ArticleDraft.GetGoods", _main)
        self.assertIn("ArticleDraft.GetFirstOrSource.GetIDString", _main)
        self.assertNotIn("Article.Get", _main)

    def test_goods_discovery_guards_quantity_away_from_unselected_goods(self):
        gate = m7.local("GBR", 1839, 1)
        pair = m7._treaty_target_pair_guard("20", "GBR")
        menu = m7._treaty_discovery_menu_panel(
            gate, pair, "offer", "goods_transfer")
        range_state = menu.split("name = m7tp_range", 1)[1].split(
            "\nstate =", 1)[0]
        self.assertIn(
            "Not(ArticleDraft.RequiresInput('goods'))", range_state)
        self.assertIn("ArticleDraft.GetQuantity", range_state)

    def test_parser_keeps_goods_quantity_unread_until_set_good(self):
        goods = m7._parse_treaty_article_panel([
            "m7tp_menu_target|1",
            "m7tp_shape|goods_transfer|商品转让|0100000100|10|20",
            "m7tp_goods_count|1",
            "m7tp_goods|wood|木材",
        ])
        self.assertEqual("goods_transfer", goods["type"])
        self.assertEqual([{"key": "wood", "name": "木材"}], goods["goods"])
        self.assertEqual(0, goods["quantity_milli"])

        with self.assertRaisesRegex(
                ValueError, "missing parameterized treaty quantity range"):
            m7._parse_treaty_article_panel([
                "m7tp_menu_target|1",
                "m7tp_shape|war_reparations|战争赔款|"
                "0000000010|10|20",
            ])

    def test_candidates_ignore_the_no_input_can_include_flag(self):
        rows = [
            "m7tm_pair|10|20",
            "m7tm_count|mutual|0",
            "m7tm_count|offer|1",
            "m7tm_count|demand|0",
            # visible=1, available=1, can_include=0, requires_any=1
            "m7tm_article|offer|annex_state|割让州|1|110100000",
        ]
        info = {
            "type": "annex_state",
            "name": "割让州",
            "flags": {
                "state": True, "goods": False, "country": False,
                "region": False, "law": False, "ship": False,
                "text": False, "goods_transfer": False,
                "money_transfer": False, "company": False,
            },
            "min_quantity": 0,
            "max_quantity": 0,
            "quantity_milli": 0,
            "first_id": "10",
            "second_id": "20",
            "states": [{
                "id": "12", "name": "法兰西岛",
                "owner_id": "20", "owner_tag": "FRA",
            }],
            "goods": [],
        }
        world = {"self_id": "10"}
        target = {"id": "20", "tag": "FRA"}
        with patch.object(m7, "_panels", return_value={}), \
                patch.object(m7, "_read_treaty_article",
                             return_value=info) as read_article:
            points = m7._treaty_candidates(
                Bridge(rows), "GBR", 1839, 1, world, target)
        self.assertEqual(1, len(points))
        self.assertEqual("12", points[0]["state_id"])
        read_article.assert_called_once()

        unavailable = rows[:]
        unavailable[-1] = (
            "m7tm_article|offer|annex_state|割让州|1|100100000")
        with patch.object(m7, "_panels", return_value={}), \
                patch.object(m7, "_read_treaty_article") as read_article:
            self.assertEqual([], m7._treaty_candidates(
                Bridge(unavailable), "GBR", 1839, 1, world, target))
        read_article.assert_not_called()


class TreatyResultVerification(TestCase):
    def run_case(self, rows, *, before_proposals=(),
                 after_proposals=()):
        action = Action(
            "treaty_send_goods",
            ("FRA", "20", "offer", "goods_transfer", "商品转让",
             "10", "20", "wood", "木材", "25000"),
        )
        world = {
            "self_id": "10",
            "countries_by_id": {
                "20": {"id": "20", "tag": "FRA", "signable": True},
            },
        }
        with patch.object(m7, "_read_world", return_value=world), \
                patch.object(
                    m7, "_read_treaty_article",
                    return_value=goods_article()), \
                patch.object(
                    m7, "_read_treaty_goods_range",
                    return_value=goods_article()), \
                patch.object(m7, "_read_proposals", side_effect=[
                    list(before_proposals), list(after_proposals)]), \
                patch.object(
                    m7, "_read_enforced_treaties", return_value=[]), \
                patch.object(
                    m7, "_read_treaty_drafts", return_value=[]), \
                patch.object(m7, "_panels", return_value={}), \
                patch.object(
                    m7, "_right_click_panel", return_value="MENU_PANEL"):
            return m7._treaty_send_result(
                Bridge(rows), "GBR", 1839, 1, action)

    def selected_rows(self, *, called=True):
        rows = [
            "m7ts_count|1",
            goods_ready_row(),
            "m7ts_ready_goods|wood",
        ]
        if called:
            rows.append("m7ts_called|1")
        return rows

    def test_candidate_markers_are_not_a_selected_article(self):
        result = self.run_case(
            [
                "m7ts_called|1",
                "m7ts_picked|goods",
                "m7ts_quantity|1",
                "m7ts_input_ready|goods",
                "m7ts_input|goods-transfer-candidate",
            ],
            after_proposals=[proposal_row()],
        )
        self.assertEqual("called-unverified", result["stage"])
        self.assertFalse(result["params_verified"])
        self.assertFalse(result["draft_verified"])
        self.assertFalse(result["proposal_verified"])
        self.assertFalse(result["verified"])

    def test_selected_article_and_fresh_exact_proposal_are_required(self):
        selected = self.run_case(
            self.selected_rows(called=False),
            after_proposals=[proposal_row()],
        )
        self.assertEqual("draft-read", selected["stage"])
        self.assertTrue(selected["params_verified"])
        self.assertTrue(selected["draft_verified"])
        self.assertFalse(selected["verified"])

        unchanged = self.run_case(
            self.selected_rows(),
            before_proposals=[proposal_row()],
            after_proposals=[proposal_row()],
        )
        self.assertEqual("called-unverified", unchanged["stage"])
        self.assertFalse(unchanged["proposal_verified"])
        self.assertFalse(unchanged["verified"])

        proposed = self.run_case(
            self.selected_rows(),
            after_proposals=[proposal_row()],
        )
        self.assertEqual("proposed", proposed["stage"])
        self.assertTrue(proposed["params_verified"])
        self.assertTrue(proposed["proposal_verified"])
        self.assertTrue(proposed["verified"])
        self.assertFalse(proposed["effective"])

    def test_wrong_or_multi_article_proposals_do_not_verify(self):
        wrong_goods = self.run_case(
            self.selected_rows(),
            after_proposals=[proposal_row(goods_key="iron")],
        )
        self.assertEqual("called-unverified", wrong_goods["stage"])
        self.assertFalse(wrong_goods["verified"])

        extra = proposal_row()["articles"][0]
        multi = self.run_case(
            self.selected_rows(),
            after_proposals=[proposal_row(articles=[
                proposal_row()["articles"][0],
                {**extra, "goods_key": "iron"},
            ])],
        )
        self.assertEqual("called-unverified", multi["stage"])
        self.assertFalse(multi["proposal_verified"])
        self.assertFalse(multi["verified"])

    def test_incomplete_selected_draft_count_is_rejected(self):
        with self.assertRaisesRegex(
                ValueError, "incomplete selected draft read"):
            self.run_case([
                "m7ts_count|1",
                goods_ready_row(),
                goods_ready_row(),
                "m7ts_ready_goods|wood",
            ])
