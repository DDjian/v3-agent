"""Offline contracts for parameter-aware M7 diplomacy controls."""
from __future__ import annotations

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from bridge import controls
from bridge import m7_diplomacy_controls as m7
from bridge.actions import Action
from coach.briefing import _KIND_TOPIC, _topic, decision_view
from coach.cabinet import Cabinet, _FIELDS, _KIND_NAMES
from presentation.labels import action_text, label


class Bridge:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def run(self, script, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append({
            "script": script, "guard": guard, "delay": delay,
            "timeout": timeout, **kwargs,
        })
        if not self.replies:
            return []
        reply = self.replies.pop(0)
        return reply(script) if callable(reply) else list(reply)


def sample_actions():
    play_fp = m7._play_fp("10", "20", "1839.1.1", "dp_conquer_state")
    common = [
        play_fp, "10", "20", "1839.1.1", "dp_conquer_state", "征服地区",
        "claim_state", "夺取州", "夺取州", "10", "GBR", "-", "-",
        "annex_state",
    ]
    return {
        "1": [
            "play_start_state", "FRA", "20", "12", "法兰西岛",
            "dp_conquer_state", "征服地区",
        ],
        "2": [
            "play_start_return_state", "FRA", "20", "12", "法兰西岛",
            "GRE", "21", "gre_revolt", "dp_return_state_to_subject", "归还地区",
        ],
        "3": ["wargoal_add_state", *common, "12", "法兰西岛"],
        "4": ["wargoal_add_goods", *common, "grain", "谷物", "25000"],
        "5": [
            "treaty_send_state", "FRA", "20", "demand", "annex_state",
            "割让州", "10", "20", "12", "法兰西岛",
        ],
        "6": [
            "treaty_send_goods", "FRA", "20", "offer", "goods_transfer",
            "商品转让", "10", "20", "grain", "谷物", "25000",
        ],
        "7": [
            "treaty_send_money", "FRA", "20", "demand", "war_reparations",
            "战争赔款", "10", "20", "25000",
        ],
        "8": [
            "foreign_action_first_state", "da_test", "测试行动",
            "GBR", "10", "FRA", "20", "11", "兰开夏", "10", "GBR",
        ],
        "9": [
            "foreign_action_second_state", "da_test", "测试行动",
            "GBR", "10", "FRA", "20", "12", "法兰西岛", "20", "FRA",
        ],
        "10": [
            "foreign_action_two_states", "da_test", "测试行动",
            "GBR", "10", "FRA", "20",
            "11", "兰开夏", "10", "GBR",
            "12", "法兰西岛", "20", "FRA",
        ],
    }


def play_row(*, target_tag="FRA", target_id="20", start="1839.1.1",
             play_key="dp_conquer_state"):
    return {
        "initiator_id": "10", "initiator": "GBR",
        "target_id": target_id, "target": target_tag,
        "start": start, "play_key": play_key,
        "play": "征服地区", "name": "征服地区",
        "can_add_wargoal": True,
        "fingerprint": m7._play_fp("10", target_id, start, play_key),
    }


def nonarticle_goal_rows(goals):
    start = "1839年1月1日"
    play_key = "dw_586169790,4A8xBq4DAAA="
    rows = []
    for holder_id, holder_tag, target_id, target_tag, state_id in goals:
        ident = "|".join((
            "initiator_primary", holder_id, target_id, start, play_key, "0",
        ))
        rows += [
            "m7g_goal|" + ident + "|" + "|".join((
                holder_id, holder_tag, "征服地区",
                "征服 " + target_tag, "0",
            )),
            "m7g_goal_target|" + ident + "|" + target_id + "|" + target_tag,
            "m7g_goal_target_state|" + ident + "|" + state_id,
            "m7g_count|" + "|".join((
                holder_id, target_id, start, play_key,
                "initiator_primary", "1",
            )),
        ]
    return rows


def confirmation(*, target_tag="FRA", target_id="20", state_id="12",
                 play_key="dp_conquer_state", **overrides):
    out = {
        "self_id": "10", "self_tag": "GBR",
        "play_key": play_key, "play": "征服地区",
        "initiator_id": "10", "initiator": "GBR",
        "target_id": target_id, "target": target_tag,
        "state_id": state_id, "definition": None,
        "valid": True, "force": False, "call_obligation": False,
    }
    out.update(overrides)
    return out


def wargoal_draft_rows(*, slot="0", target=True):
    return [
        "m7wd_count|1",
        "|".join((
            "m7wd_row", slot, "夺取州", "10", "GBR",
            "1" if target else "0", "1",
        )),
        *(
            ["m7wd_target|" + slot + "|20|FRA"] if target else []
        ),
        "m7wd_article_info|" + slot
        + "|1|1|0|0|0|0|0|0|0|0",
        "m7wd_article|" + slot + "|annex_state|吞并州|11000",
    ]


def wargoal_fixture():
    play = play_row()
    scan_draft = {
        "type_key": "claim_state", "name": "夺取州",
        "draft_name": "夺取州", "holder_id": "10", "holder_tag": "GBR",
        "target_id": "20", "target_state_id": None,
        "article_type": "annex_state",
    }
    scan_point = {
        "kind": "wargoal_add_state", "play": play, "draft": scan_draft,
        "state_id": "12", "state_name": "法兰西岛",
    }
    action = Action(
        "wargoal_add_state", tuple(m7._wargoal_args(scan_point)))
    live_draft = {
        "slot": "0", "type_key": "claim_state", "name": "夺取州",
        "raw_name": "夺取州", "holder_id": "10", "holder_tag": "GBR",
        "target_id": "20", "target_tag": "FRA", "target_state_id": None,
        "article_type": "annex_state", "article_name": "吞并州",
        "holds_article": True, "unique": True,
        "flags": {
            "requires_any": True, "state": True, "goods": False,
            "country": False, "region": False, "law": False,
            "ship": False, "text": False, "goods_transfer": False,
            "money_transfer": False, "company": False,
        },
    }
    goal = {
        "play_fp": play["fingerprint"], "holder_id": "10",
        "target_id": "20", "type_key": "claim_state",
        "article_type": "annex_state", "target_state_id": None,
        "state_id": "12", "goods_key": None, "company_fp": None,
        "building_key": None, "quantity_milli": None,
        "flags": "1100000000",
    }
    goal["semantic_fingerprint"] = m7._goal_semantic_fp(goal)
    return action, play, live_draft, goal


def menu_article_row(*, quantity="25000"):
    return "|".join((
        "war_reparations", "战争赔款", "0000000010",
        "0", "100", quantity, "1", "1", "10", "20",
    ))


def treaty_article(*, quantity="25000"):
    return {
        "first_id": "10", "second_id": "20", "type": "war_reparations",
        "state_id": None, "goods_key": None, "company_fp": None,
        "building_key": None, "quantity_milli": int(quantity),
    }


def proposal_row(*, quantity="25000", actor_id="10", recipient_id="20",
                 ambiguous=False):
    return {
        "actor_id": actor_id, "recipient_id": recipient_id,
        "ambiguous": ambiguous,
        "articles": [treaty_article(quantity=quantity)],
    }


def enforced_row(*, quantity="25000"):
    return {
        "ambiguous": False,
        "treaty": {"first_id": "10", "second_id": "20"},
        "articles": [treaty_article(quantity=quantity)],
    }


def draft_row(*, quantity="25000"):
    return {
        "ambiguous": False,
        "treaty": {"first_id": "10", "second_id": "20"},
        "first_id": "10", "second_id": "20", "name": "Treaty",
        "articles": [treaty_article(quantity=quantity)],
    }


def fake_panel(name):
    anchors = {
        m7.OVERVIEW: (
            'widget = { name = "diplomatic_overview_panel"\n}\n'
        ),
        m7.POPUPS: (
            'widget = { name = "diplomatic_action_window"\n}\n'
        ),
        m7.TREATY: (
            'widget = { datacontext = "[TreatyDraftPanel.GetDraft]"\n}\n'
        ),
        m7.RIGHT_CLICK: (
            'right_click_menu = { name = "article_input_right_click_menu_right"\n}\n'
            'right_click_menu = { name = "article_input_right_click_menu_left"\n}\n'
        ),
    }
    return anchors[name]


def treaty_menu_rows(self_id="10", target_id="20"):
    return [
        "m7tm_pair|" + self_id + "|" + target_id,
        "m7tm_count|mutual|0",
        "m7tm_count|offer|1",
        "m7tm_count|demand|0",
        "m7tm_article|offer|goods_transfer|Goods transfer|1|111010000",
    ]


def goods_treaty_info(target_id, goods=None):
    goods = goods or (
        ("grain", "Grain"),
        ("iron", "Iron"),
        ("coal", "Coal"),
        ("wood", "Wood"),
        ("fabric", "Fabric"),
    )
    return {
        "type": "goods_transfer", "name": "Goods transfer",
        "flags": {
            "state": False, "goods": True, "country": False,
            "region": False, "law": False, "ship": False, "text": False,
            "goods_transfer": True, "money_transfer": False,
            "company": False,
        },
        "first_id": "10", "second_id": target_id,
        "min_quantity": 0, "max_quantity": 10,
        "quantity_milli": 1000, "states": [],
        "goods": [{"key": key, "name": name} for key, name in goods],
    }


def goods_treaty_range():
    return {
        "flags": goods_treaty_info("20")["flags"],
        "min_quantity": 0, "max_quantity": 10,
        "quantity_milli": 1000,
    }


def state_action_args():
    return (
        "da_state", "选州行动", "GBR", "10", "FRA", "20",
        "12", "法兰西岛", "20", "FRA",
    )


def matching_state_draft(point):
    return {
        "type": point["type"], "name": point["type_name"],
        "first_id": point["first_id"], "first_tag": point["first_tag"],
        "second_id": point["second_id"], "second_tag": point["second_tag"],
        "first_state": None,
        "second_state": dict(point["states"]["second"]),
        "execute_valid": True, "call_obligation": False,
        "owe_obligation": False, "using_obligation": False,
        "selecting_state": False, "can_first": False, "can_second": True,
    }


def action_row(*, active=False):
    return {
        "scope_country_id": "20", "type": "da_state",
        "name": "选州行动", "first_id": "10", "first_tag": "GBR",
        "second_id": "20", "second_tag": "FRA",
        "can_first": False, "can_second": True,
        "must_first": False, "must_second": True,
        "valid": True, "active": active, "approval": False,
        "confirm": True, "ask": False, "incomplete": True,
        "violates_sovereignty": False, "can_open": True,
    }


def action_world(*, active=False):
    return {
        "self_id": "10", "self_tag": "GBR",
        "actions": [action_row(active=active)],
        "states": [{
            "owner_id": "20", "owner_tag": "FRA",
            "state_id": "12", "state": "法兰西岛",
        }],
    }


def two_state_action_args():
    return (
        "da_swap", "交换州", "GBR", "10", "FRA", "20",
        "11", "伦敦", "10", "GBR",
        "12", "法兰西岛", "20", "FRA",
    )


def two_state_action_row():
    row = action_row()
    row.update({
        "type": "da_swap", "name": "交换州",
        "can_first": True, "can_second": True,
        "must_first": True, "must_second": True,
        "incomplete": True, "confirm": True, "ask": False,
    })
    return row


def two_state_world(states):
    return {
        "self_id": "10", "self_tag": "GBR",
        "actions": [two_state_action_row()],
        "states": states,
    }


def matching_two_state_draft(point):
    draft = matching_state_draft(point)
    draft["first_state"] = dict(point["states"]["first"])
    draft["second_state"] = dict(point["states"]["second"])
    draft["can_first"] = True
    draft["can_second"] = True
    return draft


class RegistrationAndCoaching(TestCase):
    def test_scan_status_reaches_relevant_briefs_even_without_tickets(self):
        status = {"signable": ["NET"], "errors": {"wargoals": "incomplete report"}}
        packet = {"seat": "GBR", "date": "1839.1.1", "public": {}, "actions": {},
                  "own": {"m7_diplomacy": status}}
        for topic in (None, "diplomacy", "military", "budget"):
            with self.subTest(topic=topic):
                plan = ({"topics": [topic, "other"], "aim": "核实无票原因", "constraints": "只读"}
                        if topic else None)
                own = decision_view(packet, [], plan)["brief"]["own"]
                if topic == "budget":
                    self.assertNotIn("m7_diplomacy", own)
                else:
                    self.assertEqual(own.get("m7_diplomacy"), status)

    def test_all_kinds_have_fields_labels_topics_and_cabinet_lookup(self):
        actions = sample_actions()
        self.assertEqual(m7.KINDS, {row[0] for row in actions.values()})
        self.assertTrue(m7.KINDS <= controls.kinds())
        for key, action in actions.items():
            kind = action[0]
            with self.subTest(kind=kind):
                self.assertEqual(len(_FIELDS[kind]), len(action) - 1)
                self.assertNotEqual(_KIND_NAMES[kind], kind)
                self.assertNotEqual(label(kind), kind)
                self.assertIn(_KIND_TOPIC[kind], {"diplomacy", "military"})
                self.assertEqual(_topic(action), _KIND_TOPIC[kind])
                self.assertTrue(action_text(action).startswith(label(kind) + "："))
                self.assertNotEqual(action_text(action), label(kind))

        cabinet = Cabinet({
            "seat": "GBR", "date": "1839.1.1", "own": {}, "public": {},
            "actions": actions,
        })
        self.assertEqual(actions["7"], cabinet.actions(kind="treaty_send_money")[0]["action"])
        self.assertEqual(7, cabinet.find(
            "金额条约", target="FRA", article="战争赔款", quantity="25000"))
        self.assertEqual(3, cabinet.find(
            "选州战争目标", target_id="20", state="法兰西岛"))

    def test_grouping_separates_distinct_targets_and_parameters(self):
        actions = [Action(kind, tuple(args)) for kind, *args in sample_actions().values()]
        self.assertEqual(("play_start", "FRA"), controls.group(actions[0]))
        self.assertNotEqual(controls.group(actions[2]), controls.group(actions[3]))
        self.assertEqual(("treaty_send", "FRA"), controls.group(actions[6]))
        self.assertEqual(("dip", "da_test", "10", "20"),
                         controls.group(actions[8]))
        changed_target = Action(actions[8].kind, (
            actions[8].args[0], actions[8].args[1], "GBR", "10",
            "PRU", "30", *actions[8].args[6:],
        ))
        self.assertNotEqual(controls.group(actions[8]),
                            controls.group(changed_target))


class PanelBindings(TestCase):
    def test_right_click_injection_inherits_stock_article_draft_context(self):
        source = (
            'right_click_menu = {\n'
            '\tname = "article_input_right_click_menu_right"\n'
            '\tblock = {}\n'
            '}\n'
        )
        with patch.object(m7, "_read_panel", return_value=source):
            injected = m7._right_click_panel("INJECTED_MARKER")
        anchor = '\tname = "article_input_right_click_menu_right"\n'
        self.assertEqual(
            component := injected.split(anchor, 1)[1],
            "INJECTED_MARKER\n\tblock = {}\n}\n",
        )
        self.assertNotIn("datacontext", component)

    def test_panel_anchor_must_exist_exactly_once(self):
        anchor = 'right_click_menu = {\n\tname = "article_input_right_click_menu_right"\n'
        with patch.object(m7, "_read_panel", return_value="empty\n"):
            with self.assertRaisesRegex(ValueError, "原版绑定不唯一"):
                m7._right_click_panel("x")
        with patch.object(m7, "_read_panel", return_value=anchor + anchor + "}\n"):
            with self.assertRaisesRegex(ValueError, "原版绑定不唯一"):
                m7._right_click_panel("x")

    def test_proposals_are_read_inside_topfrontend_context(self):
        bridge = Bridge(["m7q_count|0"])
        with patch.object(m7, "_proposal_body", return_value="PROPOSALS"), \
                patch.object(m7, "_topfrontend_panel", return_value="PATCHED"):
            rows = m7._read_proposals(bridge, "GBR", 1839, 1)
        self.assertEqual([], rows)
        call = bridge.calls[0]
        self.assertIn(m7.TOPFRONTEND, call["panels"])
        self.assertEqual("PATCHED", call["panels"][m7.TOPFRONTEND])
        self.assertNotIn("AccessProposals", call["script"])


class WorldInventory(TestCase):
    def states_only_rows(self):
        return [
            "m7w_self|10|GBR|2",
            "m7w_country|10|GBR|Great Britain|1",
            "m7w_country|20|FRA|France|1",
            "m7w_state_head|10|1",
            "m7w_state_head|20|1",
            "m7w_state|10|GBR|11|London",
            "m7w_state|20|FRA|12|Ile de France",
        ]

    def test_world_body_returns_identity_and_states_only_skips_child_counts(self):
        panel = m7._world_body("gate", states=True)
        self.assertTrue(
            panel.lstrip().startswith("state = { name = m7w_self"))
        self.assertIn("DiplomaticOverviewPanel.GetCountries", panel)
        self.assertNotIn("m7w_state_count", panel)
        self.assertNotIn("m7w_state_play", panel)
        self.assertNotIn("m7w_return_play", panel)

        bridge = Bridge(self.states_only_rows())
        with patch.object(m7, "_read_panel", side_effect=fake_panel):
            world = m7._read_world(
                bridge, "GBR", 1839, 1, states=True, signable=True)
        self.assertEqual(("10", "GBR"), (
            world["self_id"], world["self_tag"]))
        self.assertEqual(2, len(world["states"]))
        self.assertIn(
            "name = m7w_self",
            bridge.calls[0]["panels"][m7.OVERVIEW],
        )
        self.assertNotIn("m7w_state_count", bridge.calls[0]["script"])

    def test_world_counts_include_invalid_items_before_filtering(self):
        rows = self.states_only_rows() + [
            "m7w_state_count|10|11|0|0",
            "m7w_state_count|20|12|2|2",
            "m7w_state_play|20|FRA|12|Ile de France|"
            "dp_conquer_state|Conquer|1",
            "m7w_state_play|" + "|" * 6 + "0",
            "m7w_return_play|20|FRA|12|Ile de France|30|GRE|gre_revolt|"
            "Greece|dp_return_state_to_subject|Return|1",
            "m7w_return_play|" + "|" * 10 + "0",
        ]
        bridge = Bridge(rows)
        with patch.object(m7, "_read_panel", side_effect=fake_panel):
            world = m7._read_world(
                bridge, "GBR", 1839, 1,
                states=True, plays=True, returns=True, signable=True)
        self.assertEqual(1, len(world["state_plays"]))
        self.assertEqual(
            "dp_conquer_state", world["state_plays"][0]["play_key"])
        self.assertEqual(1, len(world["return_plays"]))
        self.assertEqual("GRE", world["return_plays"][0]["subject_tag"])
        panel = bridge.calls[0]["panels"][m7.OVERVIEW]
        self.assertIn(
            "Select_CString(And(State.IsValid,IsValid("
            "DiplomaticPlayType.GetStartCommandState",
            panel,
        )
        self.assertIn(
            "State.IsValid,Country.IsValid),"
            "IsValid(GetDiplomaticPlayType('dp_return_state_to_subject')",
            panel,
        )

        incomplete = [
            row for row in rows
            if row != "m7w_state_play|" + "|" * 6 + "0"
        ]
        with patch.object(m7, "_read_panel", side_effect=fake_panel), \
                self.assertRaisesRegex(
                    ValueError, "incomplete state diplomatic play scan"):
            m7._read_world(
                Bridge(incomplete), "GBR", 1839, 1,
                states=True, plays=True, returns=True, signable=True)

    def test_world_missing_identity_or_requested_counts_is_an_error(self):
        without_self = self.states_only_rows()[1:]
        with patch.object(m7, "_read_panel", side_effect=fake_panel), \
                self.assertRaisesRegex(
                    ValueError, "missing local country identity"):
            m7._read_world(
                Bridge(without_self), "GBR", 1839, 1, states=True)

        without_counts = self.states_only_rows()
        with patch.object(m7, "_read_panel", side_effect=fake_panel), \
                self.assertRaisesRegex(
                    ValueError, "state count rows do not cover states"):
            m7._read_world(
                Bridge(without_counts), "GBR", 1839, 1,
                states=True, plays=True)

        with self.assertRaisesRegex(ValueError, "requires states=True"):
            m7._read_world(
                Bridge(), "GBR", 1839, 1, states=False, plays=True)


class PlayControls(TestCase):
    def test_new_matching_play_and_state_goal_verify_after_one_execute(self):
        candidate = {
            "kind": "standard", "owner_id": "20", "owner_tag": "FRA",
            "state_id": "12", "state": "法兰西岛",
            "play_key": "dp_conquer_state", "play_name": "征服地区",
        }
        old = play_row(target_tag="PRU", target_id="30", start="1839.2.1")
        fresh = play_row()
        goal = {
            "play_fp": fresh["fingerprint"], "target_state_id": "12",
            "semantic_fingerprint": "new", "target_id": "20", "holder_id": "10",
            "state_id": None,
        }
        confirm = confirmation()
        bridge = Bridge()
        with patch.object(
                m7, "_run_play_confirmation",
                side_effect=[(False, False, confirm), (True, False, confirm)],
             ) as run, \
                patch.object(m7, "_read_active_plays", side_effect=[
                    [old], [old, fresh]]), \
                patch.object(m7, "_read_play_goals", side_effect=[[], [goal]]):
            result = m7._play_start_result(
                bridge, "GBR", 1839, 1, "play_start_state",
                ("FRA", "20", "12", "法兰西岛",
                 "dp_conquer_state", "征服地区"),
            )
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertEqual("effective", result["stage"])
        self.assertEqual([False, True], [call.kwargs["execute"] for call in run.call_args_list])

    def test_existing_same_play_is_not_a_new_result(self):
        existing = play_row()
        confirm = confirmation()
        with patch.object(
                m7, "_run_play_confirmation",
                side_effect=[(False, False, confirm), (True, False, confirm)]), \
                patch.object(m7, "_read_active_plays", side_effect=[
                    [existing], [existing]]), \
                patch.object(m7, "_read_play_goals", return_value=[]):
            result = m7._play_start_result(
                Bridge(), "GBR", 1839, 1, "play_start_state",
                ("FRA", "20", "12", "法兰西岛",
                 "dp_conquer_state", "征服地区"),
            )
        self.assertTrue(result["called"])
        self.assertFalse(result["verified"])
        self.assertEqual("called-unverified", result["stage"])
        self.assertIsNone(result["new_play"])

    def test_forced_or_obligation_confirmation_and_wrong_target_do_not_execute(self):
        candidate = {
            "kind": "standard", "owner_id": "20", "owner_tag": "FRA",
            "state_id": "12", "state": "法兰西岛",
            "play_key": "dp_conquer_state", "play_name": "征服地区",
        }
        for changed in (
                confirmation(force=True),
                confirmation(call_obligation=True),
                confirmation(target_id="30", target="PRU"),
                confirmation(state_id="99"),
                confirmation(play_key="dp_humiliation")):
            with self.subTest(changed=changed):
                with patch.object(
                        m7, "_run_play_confirmation",
                        return_value=(False, False, changed)) as run, \
                        patch.object(m7, "_read_active_plays") as plays:
                    result = m7._play_start_result(
                        Bridge(), "GBR", 1839, 1, "play_start_state",
                        ("FRA", "20", "12", "法兰西岛",
                         "dp_conquer_state", "征服地区"),
                    )
                self.assertFalse(result["called"])
                self.assertEqual("unavailable", result["stage"])
                run.assert_called_once()
                plays.assert_not_called()

    def test_confirmation_panel_calls_confirm_once_and_requires_safe_flags(self):
        candidate = {
            "kind": "standard", "owner_id": "20", "owner_tag": "FRA",
            "state_id": "12", "state": "法兰西岛",
            "play_key": "dp_conquer_state", "play_name": "征服地区",
        }
        gate = m7.local("GBR", 1839, 1)
        script = m7._play_confirm_panel(candidate, gate, "10", "GBR")
        self.assertEqual(
            1, script.count("Execute(DiplomaticPlayConfirmation.ConfirmAction)"))
        self.assertIn("Not(DiplomaticPlayConfirmation.WillForceDiplomaticPlay)", script)
        self.assertIn("Not(DiplomaticPlayConfirmation.WillCallInObligation)", script)
        self.assertIn("Not(GetVariableSystem.Exists('m7ps_committed'))", script)


class WargoalControls(TestCase):
    def test_same_parties_and_date_with_different_play_types_are_not_interchangeable(self):
        conquer = play_row()
        market = play_row(play_key="dp_open_market")
        self.assertNotEqual(conquer["fingerprint"], market["fingerprint"])
        for build in (m7._open_wargoal_body,
                      lambda g, p: m7._wargoal_select_body(g, p, "征服地区")):
            script = build("gate", conquer)
            self.assertIn("DiplomaticPlay.GetDiplomaticPlayType.GetTooltipTag", script)
            self.assertIn("'dp_conquer_state'", script)
            self.assertNotEqual(script, build("gate", market))

    def test_direct_state_draft_is_bound_without_an_article(self):
        rows = [
            "m7wd_count|1", "m7wd_row|0|征服不来梅|6|PRU|1|0",
            "m7wd_target|0|44|BRE", "m7wd_target_state|0|457|不来梅|44|BRE",
        ]
        draft, = m7._parse_wargoal_drafts(rows, "征服地区")
        self.assertEqual(m7._wargoal_supported(draft), "wargoal_add_state")
        play = play_row(target_tag="BRE", target_id="44")
        point = m7._wargoal_point("wargoal_add_state", (
            *m7._wargoal_common_args(play, draft), "457", "不来梅"))
        self.assertEqual(m7._find_wargoal_draft([draft], point), draft)
        self.assertIsNone(m7._find_wargoal_draft(
            [dict(draft, target_state_id="1043")], point))
        script = m7._wargoal_direct_add_panel("gate", play, draft)
        self.assertLess(script.index("AddWarGoalPanel.AccessShownWarGoals"),
                        script.index("WarGoalDraft.GetTargetState"))

    def test_optional_target_rows_are_complete_and_do_not_use_select_cstring(self):
        parsed = m7._parse_wargoal_drafts(
            wargoal_draft_rows(slot="0", target=True), "claim_state"
        )
        self.assertEqual("20", parsed[0]["target_id"])
        self.assertEqual("FRA", parsed[0]["target_tag"])
        self.assertIsNone(parsed[0]["target_state_id"])
        fields = m7._wargoal_draft_fields()
        self.assertIn("WarGoalDraft.GetTarget.IsValid", fields)
        self.assertNotIn("Select_CString(WarGoalDraft.GetTarget.GetIDString", fields)
        self.assertNotIn("Select_CString(WarGoalDraft.GetTarget.GetTagName", fields)
        with self.assertRaisesRegex(ValueError, "incomplete shown war goal targets"):
            m7._parse_wargoal_drafts([
                row for row in wargoal_draft_rows(slot="0", target=True)
                if not row.startswith("m7wd_target|")
            ], "claim_state")

    def test_absent_and_present_draft_scopes_have_explicit_guards(self):
        play = play_row()
        draft = {
            "type_key": "claim_state", "name": "夺取州", "holder_id": "10",
            "article_type": "annex_state", "target_id": None,
            "target_state_id": None,
        }
        absent = m7._menu_choice_body("gate", play, draft)
        self.assertIn("Not(WarGoalDraft.GetTarget.IsValid)", absent)
        self.assertIn("Not(WarGoalDraft.GetTargetState.IsValid)", absent)
        self.assertNotIn("Select_CString(WarGoalDraft.GetTarget.IsValid", absent)
        draft.update(target_id="20", target_state_id="12")
        present = m7._menu_choice_body("gate", play, draft)
        self.assertIn("WarGoalDraft.GetTarget.IsValid", present)
        self.assertIn("EqualTo_string(WarGoalDraft.GetTarget.GetIDString,'20')", present)

    def test_supported_shapes_are_narrow_and_fixed_point_literals_are_exact(self):
        base = {
            "state": False, "goods": False, "country": False, "region": False,
            "law": False, "ship": False, "text": False,
            "goods_transfer": False, "money_transfer": False, "company": False,
        }
        self.assertEqual(
            "wargoal_add_state", m7._wargoal_supported({"holds_article": True, "flags": {**base, "state": True}}))
        self.assertEqual(
            "wargoal_add_goods",
            m7._wargoal_supported({"holds_article": True, "flags": {
                **base, "goods": True, "goods_transfer": True}}))
        self.assertIsNone(m7._wargoal_supported({"holds_article": True, "flags": {
            **base, "goods": True, "money_transfer": True}}))
        self.assertEqual("(CFixedPoint)12.345", m7._fixed_literal(12345))
        with self.assertRaises(ValueError):
            m7._fixed_literal(-1)

    def test_new_goal_requires_type_and_parameter_delta(self):
        action, play, live_draft, goal = wargoal_fixture()
        captured = {}

        def panels(**parts):
            captured.update(parts)
            return {}

        common = dict(
            return_value=[play],
        )
        with patch.object(m7, "_read_active_plays", **common), \
                patch.object(m7, "_read_wargoal_types", return_value=[
                    {"key": "claim_state", "name": "夺取州"}]), \
                patch.object(m7, "_read_wargoal_drafts", return_value=[live_draft]), \
                patch.object(m7, "_read_wargoal_menu", return_value={
                    "article_type": "annex_state",
                    "states": [{
                        "id": "12", "name": "法兰西岛",
                        "owner_id": "20", "owner_tag": "FRA",
                    }],
                    "goods": [],
                }), \
                patch.object(m7, "_read_play_goals", side_effect=[[], [goal]]), \
                patch.object(m7, "_panels", side_effect=panels):
            bridge = Bridge(["m7wm_called|1"])
            result = m7._wargoal_execute(bridge, "GBR", 1839, 1, action)
        self.assertTrue(result["verified"])
        self.assertEqual("effective", result["stage"])
        script = captured["right_click"] + captured["wargoal"]
        self.assertEqual(
            1, script.count(
                "Execute(WarGoalDraft.GetDiplomaticPlay.AddWarGoal(WarGoalDraft.Self))"
            ))
        self.assertEqual(1, script.count("WarGoalDraft.SetArticleInputsFromDraft"))

    def test_same_named_old_goal_does_not_count_as_new(self):
        action, play, live_draft, goal = wargoal_fixture()
        with patch.object(m7, "_read_active_plays", return_value=[play]), \
                patch.object(m7, "_read_wargoal_types", return_value=[
                    {"key": "claim_state", "name": "夺取州"}]), \
                patch.object(m7, "_read_wargoal_drafts", return_value=[live_draft]), \
                patch.object(m7, "_read_wargoal_menu", return_value={
                    "article_type": "annex_state",
                    "states": [{"id": "12", "name": "法兰西岛"}],
                    "goods": [],
                }), \
                patch.object(m7, "_read_play_goals", side_effect=[
                    [dict(goal)], [dict(goal)]]), \
                patch.object(m7, "_panels", return_value={}):
            result = m7._wargoal_execute(
                Bridge(["m7wm_called|1"]), "GBR", 1839, 1, action)
        self.assertTrue(result["called"])
        self.assertFalse(result["verified"])
        self.assertEqual("called-unverified", result["stage"])
        self.assertEqual([], result["new_goals"])

    def test_goal_fingerprint_includes_state_goods_quantity_and_company(self):
        base = {
            "play_fp": "play", "holder_id": "10", "target_id": "20",
            "type_key": "annex", "article_type": "goods_transfer",
            "target_state_id": None, "state_id": "12",
            "goods_key": "grain", "company_fp": "company:a",
            "building_key": None, "quantity_milli": "25000",
            "flags": "0001000000",
        }
        baseline = m7._goal_semantic_fp(base)
        for field, value in (
                ("state_id", "13"), ("goods_key", "iron"),
                ("quantity_milli", "30000"), ("company_fp", "company:b"),
                ("article_type", "money_transfer")):
            changed = dict(base, **{field: value})
            self.assertNotEqual(baseline, m7._goal_semantic_fp(changed))

    def test_article_inputs_are_guarded_without_empty_datacontexts(self):
        script = m7._goal_collection_body(
            "gate", "initiator_primary",
            "DiplomaticPlay.GetInitiatorPrimaryWarGoals",
        )
        for ctx in (
                "WarGoal.GetArticleDraft",
                "ArticleDraft.GetState",
                "ArticleDraft.GetGoods"):
            self.assertNotIn('datacontext = "[' + ctx + ']"', script)

        state = script.split("name = m7g_goal_state", 1)[1].split(
            "\nstate =", 1)[0]
        state_guard = state.split('trigger_when = "[', 1)[1].split(
            ']"', 1)[0]
        self.assertLess(
            state_guard.index("WarGoal.HoldsArticle"),
            state_guard.index(
                "WarGoal.GetArticleDraft.RequiresInput('state')"),
        )
        self.assertLess(
            state_guard.index(
                "WarGoal.GetArticleDraft.RequiresInput('state')"),
            state_guard.index("WarGoal.GetArticleDraft.GetState.IsValid"),
        )
        self.assertIn(
            "ToString_int32(WarGoal.GetArticleDraft.GetState.GetID)",
            state.split("on_finish =", 1)[1],
        )
        self.assertNotIn("GetState.GetIDString", state)

        goods = script.split("name = m7g_goal_goods", 1)[1].split(
            "\nstate =", 1)[0]
        goods_guard = goods.split('trigger_when = "[', 1)[1].split(
            ']"', 1)[0]
        self.assertLess(
            goods_guard.index("WarGoal.HoldsArticle"),
            goods_guard.index(
                "WarGoal.GetArticleDraft.RequiresInput('goods')"),
        )
        self.assertLess(
            goods_guard.index(
                "WarGoal.GetArticleDraft.RequiresInput('goods')"),
            goods_guard.index("WarGoal.GetArticleDraft.GetGoods.IsValid"),
        )
        self.assertIn(
            "WarGoal.GetArticleDraft.HasType('goods_transfer')",
            goods_guard,
        )
        self.assertIn(
            "WarGoal.GetArticleDraft.GetGoods.GetKey",
            goods.split("on_finish =", 1)[1],
        )

    def test_article_goal_readback_keeps_identity_and_parameters(self):
        ident = "initiator_primary|5|40|1839.1.1|dp_conquer_state|"
        rows = [
            "m7g_count|5|40|1839.1.1|dp_conquer_state|initiator_primary|2",
            "m7g_goal|" + ident + "0|5|FRA|征服地区|夺取州|1",
            "m7g_goal_target|" + ident + "0|40|ANH",
            "m7g_goal_target_state|" + ident + "0|1043",
            "m7g_goal_article|" + ident + "0|annex_state|0|100000",
            "m7g_goal_state|" + ident + "0|1043",
            "m7g_goal|" + ident + "1|5|FRA|商品条款|转让商品|1",
            "m7g_goal_target|" + ident + "1|40|ANH",
            "m7g_goal_article|" + ident + "1|goods_transfer|25000|011000",
            "m7g_goal_goods|" + ident + "1|grain",
        ]
        bridge = Bridge(rows)
        state_goal, goods_goal = m7._read_play_goals(
            bridge, "FRA", 1839, 1)

        self.assertEqual("1043", state_goal["target_state_id"])
        self.assertEqual("annex_state", state_goal["article_type"])
        self.assertEqual(0, state_goal["quantity_milli"])
        self.assertEqual([True, False, False, False, False, False],
                         state_goal["flags"])
        self.assertEqual("1043", state_goal["state_id"])
        self.assertIsNone(state_goal["state_owner_id"])
        self.assertEqual("goods_transfer", goods_goal["article_type"])
        self.assertEqual(25000, goods_goal["quantity_milli"])
        self.assertEqual([False, True, True, False, False, False],
                         goods_goal["flags"])
        self.assertEqual("grain", goods_goal["goods_key"])
        self.assertIsNone(goods_goal["goods"])
        self.assertTrue(all(goal["holds_article"] for goal in (
            state_goal, goods_goal)))
        self.assertNotEqual(state_goal["semantic_fingerprint"],
                            goods_goal["semantic_fingerprint"])
        legacy = rows.copy()
        legacy[5] += "|安哈尔特|40"
        legacy[9] += "|谷物"
        old = m7._read_play_goals(Bridge(legacy), "FRA", 1839, 1)
        for field in ("fingerprint", "semantic_fingerprint"):
            self.assertEqual([state_goal[field], goods_goal[field]],
                             [goal[field] for goal in old])
        for index in (4, 5, 8, 9):
            for invalid in (rows[:index] + rows[index + 1:], rows + [rows[index]]):
                with self.subTest(row=rows[index], count=len(invalid)):
                    with self.assertRaisesRegex(ValueError, "war goal"):
                        m7._read_play_goals(Bridge(invalid), "FRA", 1839, 1)

    def test_play2_nonarticle_goal_replay_keeps_delta_isolated(self):
        before_bridge = Bridge(nonarticle_goal_rows([
            ("5", "FRA", "40", "ANH", "1043"),
            ("6", "PRU", "44", "BRE", "457"),
        ]))
        after_bridge = Bridge(nonarticle_goal_rows([
            ("9", "AUS", "96", "TUR", "17"),
            ("5", "FRA", "40", "ANH", "1043"),
            ("6", "PRU", "44", "BRE", "457"),
        ]))
        before = m7._read_play_goals(before_bridge, "FRA", 1839, 1)
        after = m7._read_play_goals(after_bridge, "FRA", 1839, 1)

        self.assertEqual(
            ["221ca4b3c5d4789140814fb1b4a663fb",
             "3002fbebe5b77520defe140556807018"],
            [goal["fingerprint"] for goal in before],
        )
        added = m7._new_rows_delta(
            before, after, lambda goal: goal["semantic_fingerprint"])
        self.assertEqual(["AUS"], [goal["holder_tag"] for goal in added])
        self.assertEqual("17", added[0]["target_state_id"])
        self.assertTrue(all(goal["article_type"] is None for goal in after))


class TreatyControls(TestCase):
    def test_article_parameter_matching_supports_state_goods_and_money(self):
        state_point = {
            "kind": "treaty_send_state", "type": "annex_state",
            "first_id": "10", "second_id": "20", "state_id": "12",
        }
        state_article = {
            "type": "annex_state", "first_id": "10", "second_id": "20",
            "state_id": "12", "goods_key": None, "quantity_milli": "0",
        }
        self.assertTrue(m7._article_matches_point(state_article, state_point))
        self.assertFalse(m7._article_matches_point(
            dict(state_article, state_id="13"), state_point))

        goods_point = {
            "kind": "treaty_send_goods", "type": "goods_transfer",
            "first_id": "10", "second_id": "20", "goods_key": "grain",
            "quantity_milli": "25000",
        }
        goods_article = {
            "type": "goods_transfer", "first_id": "10", "second_id": "20",
            "goods_key": "grain", "quantity_milli": "25000",
        }
        self.assertTrue(m7._article_matches_point(goods_article, goods_point))
        self.assertFalse(m7._article_matches_point(
            dict(goods_article, quantity_milli="24000"), goods_point))
        self.assertFalse(m7._article_matches_point(
            dict(goods_article, goods_key="iron"), goods_point))

        money_point = {
            "kind": "treaty_send_money", "type": "war_reparations",
            "first_id": "10", "second_id": "20", "quantity_milli": "25000",
        }
        self.assertTrue(m7._article_matches_point(
            treaty_article(), money_point))
        self.assertFalse(m7._article_matches_point(
            treaty_article(quantity="24000"), money_point))

    def test_send_panel_orders_execute_reset_close_and_sets_live_quantity(self):
        gate = m7.local("GBR", 1839, 1)
        point = m7._treaty_send_point(
            "treaty_send_money",
            ("FRA", "20", "demand", "war_reparations", "战争赔款",
             "10", "20", "25000"),
        )
        point.update(min_quantity=0, max_quantity=100)
        script = m7._treaty_send_panel(
            gate, "20", point, self_tag="GBR", quantity_editable=True)
        block = script.split("name = m7ts_send", 1)[1].split("\nstate =", 1)[0]
        calls = (
            "Execute(TreatyDraft.SendProposal)",
            "TreatyDraft.ResetAll",
            "InformationPanelBar.ClosePanel",
        )
        positions = [block.index(value) for value in calls]
        self.assertEqual(sorted(positions), positions)
        self.assertEqual(1, block.count(calls[0]))
        self.assertIn("ArticleDraft.SetQuantity('(CFixedPoint)25.000')", script)
        self.assertIn("Not(ShouldAskConfirmation(TreatyDraft.SendProposal))", script)
        self.assertIn("EqualTo_string(ToString_int32(FixedPointToInt(", script)
        self.assertNotIn("'GetMetaPlayer.GetPlayedOrObservedCountry.GetIDString'", script)
        self.assertNotRegex(script, r"\bConcatenate(?:9|10)\(")

    def test_open_treaty_body_binds_both_country_identifiers(self):
        script = m7._treaty_open_panel("gate", "20", "FRA")
        treaty = "OpenTreatyDraftPanelForNewDraft(GetPlayer.Self,Country.Self)"
        self.assertIn(treaty, script)
        self.assertIn(
            'datamodel = "[DiplomaticOverviewPanel.GetCountries]"', script)
        self.assertIn("EqualTo_string(Country.GetIDString,'20')", script)
        self.assertIn("EqualTo_string(Country.GetTagName,'FRA')", script)

    def test_treaty_candidates_keep_target_identity_and_full_goods_menu(self):
        world = {
            "self_id": "10",
            "countries_by_id": {
                "20": {"id": "20", "tag": "FRA", "signable": True},
            },
        }
        target = {"id": "20", "tag": "FRA"}
        bridge = Bridge(treaty_menu_rows())
        article_calls = []
        range_calls = []

        def read_article(*args):
            article_calls.append(args)
            return goods_treaty_info(args[4])

        def read_range(*args):
            range_calls.append(args)
            return goods_treaty_range()

        with patch.object(m7, "_read_panel", side_effect=fake_panel), \
                patch.object(m7, "_read_treaty_article", side_effect=read_article), \
                patch.object(
                    m7, "_read_treaty_goods_range", side_effect=read_range):
            points = m7._treaty_candidates(
                bridge, "GBR", 1839, 1, world, target)

        goods = {
            point["goods_key"] for point in points
            if point["input"] == "goods"
        }
        self.assertEqual(
            {"grain", "iron", "coal", "wood", "fabric"}, goods)
        self.assertTrue(points)
        for point in points:
            self.assertEqual(("FRA", "20"), (
                point["target_tag"], point["target_id"]))
            args = m7._treaty_args(point)
            self.assertEqual(("FRA", "20"), tuple(args[:2]))
        self.assertTrue(all(call[4:6] == ("20", "FRA") for call in article_calls))
        self.assertTrue(all(call[4:6] == ("20", "FRA") for call in range_calls))
        script = bridge.calls[0]["script"]
        self.assertIn(
            "OpenPanelTabDontToggle('diplomatic_overview','default')", script)
        self.assertNotIn("DiplomaticOverviewPanel.GetCountries", script)
        self.assertIn(
            "OpenTreatyDraftPanelForNewDraft(GetPlayer.Self,Country.Self)",
            bridge.calls[0]["panels"][m7.OVERVIEW],
        )

    def test_stages_separate_draft_proposal_and_force(self):
        action = Action(
            "treaty_send_money",
            ("FRA", "20", "demand", "war_reparations", "战争赔款",
             "10", "20", "25000"),
        )
        world = {
            "self_id": "10",
            "countries_by_id": {
                "20": {"id": "20", "tag": "FRA", "signable": True},
            },
        }
        probe = {
            "type": "war_reparations", "first_id": "10", "second_id": "20",
            "min_quantity": 0, "max_quantity": 100,
            "quantity_milli": "25000", "states": [], "goods": [],
            "flags": {
                "state": False, "goods": False, "country": False,
                "region": False, "law": False, "ship": False, "text": False,
                "goods_transfer": False, "money_transfer": True,
                "company": False,
            },
        }
        ready = ["m7ts_called|1", "m7ts_ready|" + menu_article_row()]

        def run_case(rows, before_proposals=(), after_proposals=(),
                     before_enforced=(), after_enforced=(),
                     before_drafts=(), after_drafts=()):
            bridge = Bridge(rows)
            with patch.object(m7, "_read_world", return_value=world), \
                    patch.object(m7, "_read_proposals", side_effect=[
                        list(before_proposals), list(after_proposals)]), \
                    patch.object(m7, "_read_enforced_treaties", side_effect=[
                        list(before_enforced), list(after_enforced)]), \
                    patch.object(m7, "_read_treaty_drafts", side_effect=[
                        list(before_drafts), list(after_drafts)]), \
                    patch.object(m7, "_read_treaty_article", return_value=probe), \
                    patch.object(m7, "_read_panel", side_effect=fake_panel):
                result = m7._treaty_send_result(
                    bridge, "GBR", 1839, 1, action)
            return result, bridge

        draft_only, draft_bridge = run_case([])
        self.assertEqual("not-called", draft_only["stage"])
        self.assertFalse(draft_only["params_verified"])
        self.assertFalse(draft_only["draft_verified"])
        self.assertFalse(draft_only["called"])
        send_script = draft_bridge.calls[-1]["panels"][m7.TREATY]
        self.assertEqual(
            1, send_script.count("Execute(TreatyDraft.SendProposal)"))
        self.assertIn("m7ts_ready", send_script)

        selected, _ = run_case(ready[1:], after_proposals=[proposal_row()])
        self.assertEqual("draft-read", selected["stage"])
        self.assertTrue(selected["params_verified"])
        self.assertFalse(selected["called"])
        self.assertFalse(selected["proposal_verified"])
        self.assertFalse(selected["verified"])

        called_only, _ = run_case(["m7ts_called|1"])
        self.assertEqual("called-unverified", called_only["stage"])
        self.assertFalse(called_only["proposal_verified"])
        self.assertFalse(called_only["params_verified"])

        old = proposal_row()
        unchanged, _ = run_case(
            ready, before_proposals=[dict(old)], after_proposals=[dict(old)])
        self.assertEqual("called-unverified", unchanged["stage"])
        self.assertFalse(unchanged["verified"])

        proposed, _ = run_case(ready, after_proposals=[proposal_row()])
        self.assertEqual("proposed", proposed["stage"])
        self.assertTrue(proposed["verified"])
        self.assertFalse(proposed["effective"])
        self.assertTrue(proposed["proposal_verified"])

        draft_proposal, _ = run_case(
            ready, after_drafts=[draft_row()])
        self.assertEqual("called-unverified", draft_proposal["stage"])
        self.assertFalse(draft_proposal["verified"])
        self.assertFalse(draft_proposal["proposal_verified"])
        self.assertFalse(draft_proposal["effective"])
        self.assertEqual(1, len(draft_proposal["new_drafts"]))

        wrong_draft, _ = run_case(
            ready, after_drafts=[draft_row(quantity="24000")])
        self.assertEqual("called-unverified", wrong_draft["stage"])
        self.assertFalse(wrong_draft["proposal_verified"])

        wrong_proposal, _ = run_case(
            ready, after_proposals=[proposal_row(quantity="24000")])
        self.assertEqual("called-unverified", wrong_proposal["stage"])
        self.assertFalse(wrong_proposal["proposal_verified"])

        wrong_ready, _ = run_case([
            "m7ts_called|1",
            "m7ts_ready|" + menu_article_row(quantity="24000"),
        ])
        self.assertEqual("called-unverified", wrong_ready["stage"])
        self.assertFalse(wrong_ready["draft_verified"])
        self.assertFalse(wrong_ready["params_verified"])

        in_force, _ = run_case(ready, after_enforced=[enforced_row()])
        self.assertEqual("in_force", in_force["stage"])
        self.assertTrue(in_force["verified"])
        self.assertTrue(in_force["effective"])
        self.assertFalse(in_force["proposal_verified"])

    def test_draft_reader_collects_complete_articles(self):
        rows = [
            "m7td_count|1",
            "m7td_row|0|10|GBR|20|FRA|1839.1.1|5|1|0|2|条约",
            "m7td_article|10|20|1839.1.1|5|条约|2|"
            "0|10|20|战争赔款|战争赔款|25000|000000",
            "m7td_article|10|20|1839.1.1|5|条约|2|"
            "1|10|20|割让州|割让州|0|100000",
            "m7td_article_state|10|20|1839.1.1|5|条约|2|1|12",
        ]
        drafts = m7._read_treaty_drafts(
            Bridge(rows), "GBR", 1839, 1)
        self.assertEqual(1, len(drafts))
        self.assertEqual(("10", "20"), (
            drafts[0]["first_id"], drafts[0]["second_id"]))
        self.assertTrue(drafts[0]["treaty"]["draft"])
        self.assertEqual("战争赔款", drafts[0]["articles"][0]["type"])
        self.assertTrue(m7._article_matches_point(
            drafts[0]["articles"][0],
            {
                "kind": "treaty_send_money", "type": "war_reparations",
                "type_name": "战争赔款", "first_id": "10", "second_id": "20",
                "quantity_milli": "25000",
            },
        ))
        self.assertEqual("12", drafts[0]["articles"][1]["state_id"])

    def test_duplicate_identical_parents_are_marked_ambiguous(self):
        rows = [
            "m7q_count|2",
            "m7q_proposal|0|10|GBR|20|FRA|Peace",
            "m7q_proposal|1|10|GBR|20|FRA|Peace",
            "m7q_treaty|0|10|GBR|20|FRA|1839.1.1|5|1|0|1|Treaty",
            "m7q_treaty|1|10|GBR|20|FRA|1839.1.1|5|1|0|1|Treaty",
            "m7q_article|10|20|Peace|10|20|1839.1.1|5|Treaty|1|"
            "0|10|20|war_repair|Repair|0|000000",
            "m7q_article|10|20|Peace|10|20|1839.1.1|5|Treaty|1|"
            "0|10|20|war_repair|Repair|0|000000",
        ]
        with patch.object(m7, "_proposal_body", return_value=""):
            proposals = m7._read_proposals(
                Bridge(rows), "GBR", 1839, 1)
        self.assertEqual(2, len(proposals))
        self.assertTrue(all(row["ambiguous"] for row in proposals))
        self.assertTrue(all(row["articles"] == [] for row in proposals))

    def test_optional_article_value_is_read_after_validity_guard(self):
        rows = [
            "m7q_count|1",
            "m7q_proposal|0|10|GBR|20|FRA|Peace",
            "m7q_treaty|0|10|GBR|20|FRA|1839.1.1|5|1|0|1|Treaty",
            "m7q_article|10|20|Peace|10|20|1839.1.1|5|Treaty|1|"
            "0|10|20|goods_transfer|Goods|25000|000100",
            "m7q_article_goods|10|20|Peace|10|20|1839.1.1|5|Treaty|1|"
            "0|grain",
        ]
        with patch.object(m7, "_proposal_body", return_value=""):
            proposals = m7._read_proposals(
                Bridge(rows), "GBR", 1839, 1)
        self.assertEqual("grain", proposals[0]["articles"][0]["goods_key"])
        script = m7._article_rows("gate", "prefix", ["parent"] * 9)
        self.assertIn('datacontext = "[Article.GetGoods]"', script)
        self.assertIn("Goods.IsValid", script)
        base = script.split("name = prefix\n", 1)[1].split("\nstate =", 1)[0]
        self.assertNotIn("Article.GetState.GetIDString", base)
        self.assertNotIn("Article.GetGoods.GetKey", base)

    def test_completed_articles_use_verified_type_name_and_inputs(self):
        fields = "\n".join(m7._article_base_fields())
        self.assertIn("Article.GetArticleType.GetNameNoFormatting", fields)
        self.assertNotIn("Article.GetArticleType.GetTooltipTag", fields)
        parsed = m7._parse_article_base(
            "0|10|20|战争赔款|战争赔款|25000|000000",
            "test",
        )
        point = {
            "kind": "treaty_send_money", "type": "war_reparations",
            "type_name": "战争赔款", "first_id": "10", "second_id": "20",
            "quantity_milli": "25000",
        }
        self.assertTrue(m7._article_matches_point(parsed, point))


class StatefulForeignActionControls(TestCase):
    def test_point_requires_ownership_exact_arity_and_distinct_countries(self):
        point = m7._state_action_point(
            "foreign_action_second_state", state_action_args())
        self.assertEqual("12", point["states"]["second"]["id"])
        with self.assertRaises(ValueError):
            m7._state_action_point(
                "foreign_action_second_state", state_action_args() + ("extra",))
        bad_owner = list(state_action_args())
        bad_owner[8] = "10"
        with self.assertRaisesRegex(ValueError, "not owned"):
            m7._state_action_point(
                "foreign_action_second_state", tuple(bad_owner))
        same_country = list(state_action_args())
        same_country[3] = same_country[5]
        with self.assertRaisesRegex(ValueError, "same country"):
            m7._state_action_point(
                "foreign_action_second_state", tuple(same_country))

    def test_window_chain_selects_exact_state_and_executes_once(self):
        point = m7._state_action_point(
            "foreign_action_second_state", state_action_args())
        gate = m7.local("GBR", 1839, 1)
        script = (
            m7._action_open_body(gate, point, "m7t")
            + m7._state_action_choice_steps(gate, point, "m7t", execute=True)
        )
        order = [
            "DiplomaticAction.ExecuteWithConfirmation",
            "DiplomaticActionWindow.SetStateSelectionTarget("
            "DiplomaticAction.GetSecondCountry)",
            "DiplomaticActionWindow.SelectState(State.Self)",
            "DiplomaticActionWindow.ClearStateSelectionTarget",
            "Execute(DiplomaticActionWindow.ExecuteAction)",
        ]
        positions = [script.index(item) for item in order]
        self.assertEqual(sorted(positions), positions)
        self.assertEqual(
            1, script.count("Execute(DiplomaticActionWindow.ExecuteAction)"))
        self.assertIn("Not(GetVariableSystem.Exists('m7t_committed'))", script)
        self.assertIn("DiplomaticActionWindow.GetSecondState.IsValid", script)
        self.assertNotIn("DiplomaticAction.GetSecondState", script)
        self.assertNotIn(
            "Select_CString(DiplomaticActionWindow.GetFirstState", script)
        self.assertNotIn(
            "Select_CString(DiplomaticActionWindow.GetSecondState", script)
        self.assertNotIn(
            "Select_CString(DiplomaticAction.GetFirstState", script)
        self.assertNotIn(
            "Select_CString(DiplomaticAction.GetSecondState", script)

    def test_optional_states_are_separate_guarded_draft_rows(self):
        point = m7._state_action_point(
            "foreign_action_second_state", state_action_args())
        gate = m7.local("GBR", 1839, 1)
        script = m7._state_action_choice_steps(gate, point, "m7t", execute=False)
        self.assertIn(
            "DiplomaticActionWindow.GetSecondState.IsValid", script)
        self.assertNotIn(
            "DiplomaticActionWindow.GetFirstState.GetIDString", script)
        rows = [
            "m7t_draft|da_state|选州行动|10|GBR|20|FRA|1000000",
            "m7t_draft_state|second|12|法兰西岛|20|FRA",
        ]
        parsed = m7._parse_action_draft(rows, "m7t")
        self.assertIsNone(parsed["first_state"])
        self.assertEqual("12", parsed["second_state"]["id"])
        self.assertTrue(m7._action_draft_matches(point, parsed))

    def test_draft_match_rejects_extra_or_stale_state_and_obligations(self):
        point = m7._state_action_point(
            "foreign_action_second_state", state_action_args())
        draft = matching_state_draft(point)
        self.assertTrue(m7._action_draft_matches(point, draft))
        self.assertFalse(m7._action_draft_matches(
            point, {**draft, "selecting_state": True}))
        self.assertFalse(m7._action_draft_matches(
            point, {**draft, "second_state": None}))
        self.assertFalse(m7._action_draft_matches(
            point, {**draft, "first_state": {
                "id": "99", "owner_id": "10", "owner_tag": "GBR"}}))
        self.assertFalse(m7._action_draft_matches(
            point, {**draft, "using_obligation": True}))

    def test_active_pact_or_new_proposal_is_required_for_effect(self):
        action = Action(
            "foreign_action_second_state", state_action_args())
        point = m7._state_action_point(action.kind, action.args)
        draft = matching_state_draft(point)

        def run_case(after_world, before_proposals=(), after_proposals=()):
            with patch.object(m7, "_read_world", side_effect=[
                    action_world(), after_world]), \
                    patch.object(m7, "_read_proposals", side_effect=[
                        list(before_proposals), list(after_proposals)]), \
                    patch.object(m7, "_run_state_action", side_effect=[
                        (False, draft), (True, draft)]) as run:
                result = m7._state_action_result(
                    Bridge(), "GBR", 1839, 1, action)
            return result, run

        active, run = run_case(action_world(active=True))
        self.assertEqual("effective", active["stage"])
        self.assertTrue(active["verified"])
        self.assertEqual([False, True], [
            item.kwargs["execute"] for item in run.call_args_list])

        proposal = {
            "actor_id": "10", "recipient_id": "20", "ambiguous": False,
            "action": {
                "type": "da_state", "first_id": "10", "second_id": "20",
                "first_state_id": None, "second_state_id": "12",
            },
            "articles": [],
        }
        proposed, _ = run_case(
            action_world(), after_proposals=[proposal])
        self.assertEqual("proposed", proposed["stage"])
        self.assertTrue(proposed["verified"])
        self.assertFalse(proposed["effective"])

        unchanged, _ = run_case(
            action_world(),
            before_proposals=[dict(proposal)],
            after_proposals=[dict(proposal)],
        )
        self.assertEqual("called-unverified", unchanged["stage"])
        self.assertFalse(unchanged["verified"])

    def test_two_state_transfer_requires_both_sides_in_the_right_direction(self):
        action = Action(
            "foreign_action_two_states", two_state_action_args())
        point = m7._state_action_point(action.kind, action.args)
        draft = matching_two_state_draft(point)
        before = [
            {
                "owner_id": "10", "owner_tag": "GBR",
                "state_id": "11", "state": "伦敦",
            },
            {
                "owner_id": "20", "owner_tag": "FRA",
                "state_id": "12", "state": "法兰西岛",
            },
        ]
        one_side = [
            {
                "owner_id": "20", "owner_tag": "FRA",
                "state_id": "11", "state": "伦敦",
            },
            {
                "owner_id": "20", "owner_tag": "FRA",
                "state_id": "12", "state": "法兰西岛",
            },
        ]
        both_sides = [
            one_side[0],
            {
                "owner_id": "10", "owner_tag": "GBR",
                "state_id": "12", "state": "法兰西岛",
            },
        ]

        def run_case(after_states):
            with patch.object(m7, "_read_world", side_effect=[
                    two_state_world(before),
                    two_state_world(after_states)]), \
                    patch.object(m7, "_read_proposals", return_value=[]), \
                    patch.object(m7, "_run_state_action", side_effect=[
                        (False, draft), (True, draft)]):
                return m7._state_action_result(
                    Bridge(), "GBR", 1839, 1, action)

        one = run_case(one_side)
        self.assertEqual("called-unverified", one["stage"])
        self.assertFalse(one["effective"])
        self.assertFalse(one["verified"])
        self.assertEqual(["first"], [
            item["side"] for item in one["state_transfers"]])
        self.assertTrue(one["state_transfers"][0]["complete"])

        both = run_case(both_sides)
        self.assertEqual("effective", both["stage"])
        self.assertTrue(both["effective"])
        self.assertTrue(both["verified"])
        self.assertEqual({"first", "second"}, {
            item["side"] for item in both["state_transfers"]})
        self.assertTrue(all(
            item["complete"] for item in both["state_transfers"]))

    def test_single_state_transfer_still_verifies(self):
        action = Action(
            "foreign_action_second_state", state_action_args())
        point = m7._state_action_point(action.kind, action.args)
        draft = matching_state_draft(point)
        after = action_world()
        after["states"][0]["owner_id"] = "10"
        after["states"][0]["owner_tag"] = "GBR"
        with patch.object(m7, "_read_world", side_effect=[
                action_world(), after]), \
                patch.object(m7, "_read_proposals", return_value=[]), \
                patch.object(m7, "_run_state_action", side_effect=[
                    (False, draft), (True, draft)]):
            result = m7._state_action_result(
                Bridge(), "GBR", 1839, 1, action)
        self.assertEqual("effective", result["stage"])
        self.assertTrue(result["effective"])
        self.assertEqual("second", result["state_transfers"][0]["side"])

    def test_discovery_opens_only_missing_required_state_with_confirmation(self):
        action = action_row()
        point = m7._state_action_point(
            "foreign_action_second_state", state_action_args())
        gate = m7.local("GBR", 1839, 1)
        guard = m7._action_open_body(
            gate, point, "m7ds", discovery=True)
        self.assertIn("DiplomaticAction.HasIncompleteTargetData", guard)
        self.assertIn("DiplomaticAction.GetType.MustSelectSecondState", guard)
        self.assertIn(
            "Or(DiplomaticAction.RequiresConfirmation,"
            "ShouldAskConfirmation(DiplomaticAction.ExecuteAction))",
            guard,
        )
        self.assertNotIn(
            "Execute(DiplomaticActionWindow.ExecuteAction)", guard)

        bridge = Bridge([
            "m7ds_opened|1",
            "m7ds_targeted|second",
            "m7ds_count|0",
        ])
        with patch.object(m7, "_read_panel", side_effect=fake_panel):
            rows = m7._discover_action_states(
                bridge, "GBR", 1839, 1, action, "second")
        self.assertEqual([], rows)
        self.assertNotIn("ExecuteWithConfirmation", bridge.calls[0]["script"])
        script = bridge.calls[0]["panels"][m7.OVERVIEW]
        self.assertIn("DiplomaticAction.HasIncompleteTargetData", script)
        self.assertIn("ShouldAskConfirmation(DiplomaticAction.ExecuteAction)", script)
        self.assertNotIn(
            "Execute(DiplomaticActionWindow.ExecuteAction)", script)

        for unsafe in (
                {**action, "incomplete": False},
                {**action, "confirm": False, "ask": False}):
            skipped = Bridge()
            with patch.object(m7, "_read_panel", side_effect=fake_panel):
                self.assertEqual([], m7._discover_action_states(
                    skipped, "GBR", 1839, 1, unsafe, "second"))
            self.assertEqual([], skipped.calls)

    def test_discovery_missing_reads_are_diagnostic_errors(self):
        action = action_row()
        with patch.object(m7, "_read_panel", side_effect=fake_panel):
            with self.assertRaisesRegex(
                    ValueError, "missing diplomatic action open confirmation"):
                m7._discover_action_states(
                    Bridge([]), "GBR", 1839, 1, action, "second")
            with self.assertRaisesRegex(
                    ValueError, "missing diplomatic action state target read"):
                m7._discover_action_states(
                    Bridge(["m7ds_opened|1"]),
                    "GBR", 1839, 1, action, "second")
            with self.assertRaisesRegex(
                    ValueError, "incomplete possible-state read"):
                m7._discover_action_states(
                    Bridge([
                        "m7ds_opened|1",
                        "m7ds_targeted|second",
                        "m7ds_count|1",
                    ]),
                    "GBR", 1839, 1, action, "second",
                )

            rows = m7._discover_action_states(
                Bridge([
                    "m7ds_opened|1",
                    "m7ds_targeted|second",
                    "m7ds_count|1",
                    "m7ds_state|12|法兰西岛|20|FRA",
                ]),
                "GBR", 1839, 1, action, "second",
            )
        self.assertEqual([{
            "id": "12", "name": "法兰西岛",
            "owner_id": "20", "owner_tag": "FRA",
        }], rows)

    def test_draft_mismatch_never_runs_execute_pass(self):
        action = Action(
            "foreign_action_second_state", state_action_args())
        point = m7._state_action_point(action.kind, action.args)
        stale = {**matching_state_draft(point), "execute_valid": False}
        with patch.object(m7, "_read_world", return_value=action_world()), \
                patch.object(m7, "_read_proposals", return_value=[]), \
                patch.object(m7, "_run_state_action",
                             return_value=(False, stale)) as run:
            result = m7._state_action_result(
                Bridge(), "GBR", 1839, 1, action)
        self.assertEqual("draft-mismatch", result["stage"])
        self.assertFalse(result["called"])
        run.assert_called_once()


class DiscoveryWithoutAllowLists(TestCase):
    @patch.dict("os.environ", {"V3_STATE_ACTIONS": "1", "V3_TREATY_TARGETS": "NET"})
    def test_incomplete_action_report_does_not_erase_play_or_other_seat_choices(self):
        previous = Action("formation_create", ("army", "西欧"))
        seat = SimpleNamespace(tag="GBR", choices=[previous], status={})
        world = {
            "self_id": "1", "countries": [
                {"tag": "NET", "id": "30", "signable": True},
                {"tag": "FRA", "id": "5", "signable": True}],
            "state_plays": [{"owner_id": "692", "owner_tag": "SEL", "state_id": "606",
                             "state": "雪兰莪", "play_key": "conquer", "play": "征服地区"}],
            "return_plays": [],
        }
        with patch.object(m7, "_read_world", side_effect=[
                world, RuntimeError("The game did not produce a complete report")]), \
                patch.object(m7, "_wargoal_scan_candidates", return_value=[]), \
                patch.object(m7, "_read_treaty_drafts", return_value=[]), \
                patch.object(m7, "_treaty_candidates", return_value=[]) as menu:
            m7.scan(Bridge(), SimpleNamespace(date="1839.1.1"), seat)
        self.assertEqual(seat.choices[0], previous)
        self.assertEqual(seat.choices[1].kind, "play_start_state")
        status = seat.status["m7_diplomacy"]
        self.assertIn("complete report", status["errors"]["state_actions"])
        self.assertEqual(status["signable"], ["NET", "FRA"])
        menu.assert_called_once()
        self.assertEqual(menu.call_args.args[-1]["tag"], "NET")

    def test_quantity_menu_keeps_interior_values_and_fractional_default(self):
        quantities = m7._quantity_candidates(10, 1226, 306500)
        self.assertEqual(len(quantities), 1218)
        self.assertIn(617000, quantities)
        self.assertIn(306500, quantities)

    @patch.dict("os.environ", {"V3_STATE_ACTIONS": "1"})
    def test_scan_uses_every_live_country_and_action(self):
        countries = [
            {"id": "20", "tag": "FRA", "name": "France", "signable": False},
            {"id": "30", "tag": "ZZZ", "name": "Zed", "signable": False},
            {"id": "40", "tag": "QQQ", "name": "Queue", "signable": False},
        ]
        actions = [
            {
                **action_row(), "scope_country_id": country["id"],
                "second_id": country["id"], "second_tag": country["tag"],
            }
            for country in countries
        ]
        world = {
            "self_id": "10", "self_tag": "GBR", "countries": countries,
            "states": [],
            "state_plays": [
                {
                    "owner_id": country["id"], "owner_tag": country["tag"],
                    "state_id": str(100 + index), "state": "州",
                    "play_key": "dp_conquer_state", "play": "征服地区",
                }
                for index, country in enumerate(countries)
            ],
            "return_plays": [], "actions": actions,
        }

        def discover(_bridge, _tag, _y, _m, action, side):
            self.assertEqual("second", side)
            return [{
                "id": str(200 + int(action["second_id"])),
                "name": "候选州",
                "owner_id": action["second_id"],
                "owner_tag": action["second_tag"],
            }]

        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        with patch.object(m7, "_read_world", return_value=world), \
                patch.object(m7, "_wargoal_scan_candidates", return_value=[]), \
                patch.object(m7, "_read_treaty_drafts", return_value=[]), \
                patch.object(m7, "_treaty_candidates", return_value=[]), \
                patch.object(m7, "_discover_action_states", side_effect=discover):
            m7.scan(
                Bridge(), SimpleNamespace(date="1839.1.1"), seat)
        targets = {
            action.args[0]
            for action in seat.choices
            if action.kind == "play_start_state"
        }
        self.assertEqual({"FRA", "ZZZ", "QQQ"}, targets)
        action_targets = {
            action.args[4]
            for action in seat.choices
            if action.kind == "foreign_action_second_state"
        }
        self.assertEqual({"FRA", "ZZZ", "QQQ"}, action_targets)

    @patch.dict("os.environ", {"V3_TREATY_TARGETS": "*"})
    def test_scan_enumerates_all_signable_treaty_targets_and_goods(self):
        countries = [
            {"id": "10", "tag": "GBR", "name": "Britain", "signable": True},
            {"id": "20", "tag": "FRA", "name": "France", "signable": True},
            {"id": "30", "tag": "ZZZ", "name": "Zed", "signable": True},
            {"id": "40", "tag": "QQQ", "name": "Queue", "signable": True},
        ]
        world = {
            "self_id": "10", "self_tag": "GBR", "countries": countries,
            "states": [], "state_plays": [], "return_plays": [], "actions": [],
        }
        bridge = Bridge(
            treaty_menu_rows("10", "20"),
            treaty_menu_rows("10", "30"),
            treaty_menu_rows("10", "40"),
        )
        article_targets = []
        range_targets = []

        def read_article(*args):
            article_targets.append((args[4], args[5]))
            return goods_treaty_info(args[4])

        def read_range(*args):
            range_targets.append((args[4], args[5]))
            return goods_treaty_range()

        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        with patch.object(m7, "_read_world", return_value=world), \
                patch.object(m7, "_wargoal_scan_candidates", return_value=[]), \
                patch.object(m7, "_read_treaty_drafts", return_value=[]), \
                patch.object(m7, "_read_panel", side_effect=fake_panel), \
                patch.object(m7, "_read_treaty_article", side_effect=read_article), \
                patch.object(
                    m7, "_read_treaty_goods_range", side_effect=read_range):
            m7.scan(
                bridge, SimpleNamespace(date="1839.1.1"), seat)

        choices = [
            action for action in seat.choices
            if action.kind == "treaty_send_goods"
        ]
        self.assertEqual(len(choices), len(set(choices)))
        self.assertEqual(
            {"FRA", "ZZZ", "QQQ"},
            {action.args[0] for action in choices},
        )
        for tag in ("FRA", "ZZZ", "QQQ"):
            self.assertEqual(
                {"grain", "iron", "coal", "wood", "fabric"},
                {action.args[7] for action in choices if action.args[0] == tag},
            )
        self.assertEqual(
            {("20", "FRA"), ("30", "ZZZ"), ("40", "QQQ")},
            set(article_targets),
        )
        self.assertEqual(
            {("20", "FRA"), ("30", "ZZZ"), ("40", "QQQ")},
            set(range_targets),
        )

    def test_add_uses_round_seen_set_without_linear_list_search(self):
        class NoContains(list):
            def __contains__(self, _value):
                raise AssertionError("linear list membership was used")

        seat = SimpleNamespace(choices=NoContains(), status={})
        seen = set()
        m7._add(seat, "test", "one", seen=seen)
        m7._add(seat, "test", "one", seen=seen)
        self.assertEqual(1, len(seat.choices))
        self.assertIn(Action("test", ("one",)), seen)

        plain = SimpleNamespace(choices=[], status={})
        m7._add(plain, "test", "one")
        m7._add(plain, "test", "one")
        self.assertEqual(1, len(plain.choices))
