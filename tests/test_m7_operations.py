"""Offline product tests for M7 formation operations and naval invasions."""
from __future__ import annotations

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from bridge import controls, engine
from bridge import military_controls
from bridge import operations_controls as ops
from bridge.actions import Action
from coach.briefing import _KIND_TOPIC, _KINDS, decision_view
from coach.cabinet import Cabinet
from presentation.labels import action_text


def formation(ident, service="army", units=10, hq="东欧", name=None):
    if service == "army":
        regulars, conscripts, ships = units, 0, 0
        default_name = f"陆军 {ident}"
    else:
        regulars, conscripts, ships = 0, 0, units
        default_name = f"舰队 {ident}"
    return {
        "id": str(ident),
        "name": name or default_name,
        "service": service,
        "is_army": service == "army",
        "is_fleet": service == "fleet",
        "hq_valid": True,
        "hq_name": hq,
        "hq_naval": service == "fleet",
        "hq_land": service == "army",
        "regulars": regulars,
        "conscripts": conscripts,
        "ships": ships,
        "units": units,
        "empty_shell": units == 0,
        "selected": False,
        "checked": False,
        "has_mission": False,
        "mission_type": None,
        "num_sea_regions": None,
    }


def snapshot(armies=(), fleets=()):
    return {"army": list(armies), "fleet": list(fleets)}


def invasion(name="澳门行动", target="澳门", ended=False, **extra):
    row = {
        "war": "中葡战争",
        "name": name,
        "invader": "GBR",
        "invaded": "POR",
        "target_state": target,
        "progress_milli": 0,
        "prep_days_left": 14,
        "landing_progress_milli": 0,
        "ended": ended,
        "on_invader_side": True,
        "valid": True,
        "is_naval_invasion": True,
        "stalled_commander_orders": False,
        "num_invading_armies": 1,
        "num_defending_armies": 0,
    }
    row.update(extra)
    return row


def invasion_pack(new, armies=("201",), fleets=("401",), include_existing=True):
    before = invasion(name="旧登陆", target="澳门")
    rows = [before, new] if include_existing else [new]
    return {
        "invasions": rows,
        "invading_armies": [
            {
                "war": new["war"],
                "invasion": new["name"],
                "target_state": new["target_state"],
                "id": ident,
                "name": f"陆军 {ident}",
            }
            for ident in armies
        ],
        "invading_fleets": [
            {
                "war": new["war"],
                "invasion": new["name"],
                "target_state": new["target_state"],
                "id": ident,
                "name": f"舰队 {ident}",
            }
            for ident in fleets
        ],
    }


class RegistryTest(TestCase):
    def test_independent_group_and_required_panels(self):
        expected = {
            "formation_create", "formation_split",
            "formation_transfer", "naval_invasion",
        }
        self.assertEqual(ops.KINDS, expected)
        self.assertIn("operations", controls.GROUPS)
        self.assertTrue(expected <= controls.kinds())
        for panel in (
            "panel_military.gui", "map_list_panel.gui", "transfer_formation.gui",
            "invasion_planner.gui", "map_markers.gui", "popups.gui",
        ):
            self.assertIn(panel, engine.PANELS)
        seen = set()
        for module in controls.modules():
            overlap = seen & set(module.KINDS)
            self.assertFalse(overlap, (module.__name__, overlap))
            seen.update(module.KINDS)
        self.assertEqual(len(military_controls.KINDS), 42)
        self.assertFalse(expected & military_controls.KINDS)
        self.assertFalse(hasattr(ops, "_op_ensure_panels"))

    def test_argument_validation_and_percent_bounds(self):
        self.assertEqual(ops._percent("50"), 50)
        self.assertEqual(ops._percent(50.0), 50)
        for bad in (True, False, 0, 100, -1, 50.5, "0", "100", "50%", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ops._percent(bad)
        invalid = [
            Action("formation_create", ("navy", "东欧")),
            Action("formation_create", ("army", "")),
            Action("formation_create", ("army", "bad[hq]")),
            Action("formation_split", ("201", True)),
            Action("formation_transfer", ("201", "201", 50)),
            Action("naval_invasion", ("926", "", "201", "401")),
        ]
        bridge = Mock()
        for action in invalid:
            with self.subTest(action=action), self.assertRaises(ValueError):
                ops.execute(bridge, "GBR", "1839.1.1", action)
        bridge.run.assert_not_called()

    def test_group_keys_match_conflicting_operations(self):
        create = ops.group(Action("formation_create", ("army", "东欧")))
        self.assertNotEqual(create, ops.group(Action("formation_create", ("army", "西欧"))))
        self.assertNotEqual(create, ops.group(Action("formation_create", ("fleet", "东欧"))))
        split = ops.group(Action("formation_split", ("201", 50)))
        self.assertEqual(
            split, ops.group(Action("formation_transfer", ("201", "202", 25))))
        self.assertNotEqual(
            split, ops.group(Action("formation_transfer", ("202", "201", 25))))
        self.assertEqual(
            ops.group(Action("naval_invasion", ("926", "澳门", "201", "401"))),
            ops.group(Action("naval_invasion", ("926", "澳门", "202", "402"))),
        )


class VerificationTest(TestCase):
    def test_create_accepts_real_empty_shell_but_checks_service_hq_and_invariants(self):
        before = snapshot([formation("201", units=10)], [formation("401", "fleet", 5)])
        created = formation("202", units=0, hq="东欧")
        after = snapshot([formation("201", units=10), created],
                         [formation("401", "fleet", 5)])
        result = ops._check_create(before, after, "army", "东欧", True)
        self.assertTrue(result["verified"])
        self.assertTrue(result["empty_shell"])
        self.assertEqual(result["added_ids"], ["202"])
        wrong_hq = snapshot(
            [formation("201", units=10), formation("202", units=0, hq="西欧")],
            [formation("401", "fleet", 5)],
        )
        self.assertFalse(
            ops._check_create(before, wrong_hq, "army", "东欧", True)["verified"])
        wrong_service = snapshot(
            [formation("201", units=10),
             formation("202", "fleet", units=0, hq="东欧")],
            [formation("401", "fleet", 5)],
        )
        self.assertFalse(
            ops._check_create(before, wrong_service, "army", "东欧", True)["verified"])
        changed_old = snapshot(
            [formation("201", units=9), created],
            [formation("401", "fleet", 5)],
        )
        self.assertFalse(
            ops._check_create(before, changed_old, "army", "东欧", True)["verified"])
        self.assertFalse(
            ops._check_create(before, after, "army", "东欧", False)["verified"])

    def test_split_requires_nonempty_new_formation_source_and_conservation(self):
        before = snapshot([
            formation("201", units=10),
            formation("202", units=5, hq="西欧"),
        ], [formation("401", "fleet", 3)])
        after = snapshot([
            formation("201", units=6),
            formation("203", units=4),
            formation("202", units=5, hq="西欧"),
        ], [formation("401", "fleet", 3)])
        result = ops._check_split(before, after, "201", True)
        self.assertTrue(result["verified"])
        self.assertTrue(result["total_conserved"])
        self.assertTrue(result["new_formation_not_shell"])
        self.assertFalse(result["empty_shell"])
        shell = snapshot([
            formation("201", units=10),
            formation("202", units=5, hq="西欧"),
            formation("203", units=0),
        ], [formation("401", "fleet", 3)])
        shell_result = ops._check_split(before, shell, "201", True)
        self.assertFalse(shell_result["verified"])
        self.assertTrue(shell_result["empty_shell"])
        self.assertFalse(shell_result["new_formation_not_shell"])
        emptied = snapshot([
            formation("201", units=0),
            formation("202", units=5, hq="西欧"),
            formation("203", units=10),
        ], [formation("401", "fleet", 3)])
        self.assertFalse(ops._check_split(before, emptied, "201", True)["verified"])
        wrong_hq = snapshot([
            formation("201", units=6),
            formation("202", units=5, hq="西欧"),
            formation("203", units=4, hq="西欧"),
        ], [formation("401", "fleet", 3)])
        self.assertFalse(ops._check_split(before, wrong_hq, "201", True)["verified"])
        other_changed = snapshot([
            formation("201", units=6),
            formation("202", units=4, hq="西欧"),
            formation("203", units=5),
        ], [formation("401", "fleet", 3)])
        self.assertFalse(
            ops._check_split(before, other_changed, "201", True)["verified"])

    def test_transfer_rejects_wrong_target_unmoved_counts_and_side_effects(self):
        before = snapshot([
            formation("201", units=10),
            formation("202", units=5),
            formation("203", units=3),
        ], [formation("401", "fleet", 4)])
        after = snapshot([
            formation("201", units=7),
            formation("202", units=8),
            formation("203", units=3),
        ], [formation("401", "fleet", 4)])
        result = ops._check_transfer(before, after, "201", "202", True)
        self.assertTrue(result["verified"])
        self.assertTrue(result["total_conserved"])
        wrong_target = snapshot([
            formation("201", units=7),
            formation("202", units=5),
            formation("203", units=6),
        ], [formation("401", "fleet", 4)])
        self.assertFalse(
            ops._check_transfer(before, wrong_target, "201", "202", True)["verified"])
        not_moved = snapshot([
            formation("201", units=10),
            formation("202", units=8),
            formation("203", units=3),
        ], [formation("401", "fleet", 4)])
        self.assertFalse(
            ops._check_transfer(before, not_moved, "201", "202", True)["verified"])
        other_changed = snapshot([
            formation("201", units=6),
            formation("202", units=10),
            formation("203", units=2),
        ], [formation("401", "fleet", 4)])
        self.assertFalse(
            ops._check_transfer(before, other_changed, "201", "202", True)["verified"])
        wrong_hq = snapshot([
            formation("201", units=7, hq="西欧"),
            formation("202", units=8),
            formation("203", units=3),
        ], [formation("401", "fleet", 4)])
        self.assertFalse(
            ops._check_transfer(before, wrong_hq, "201", "202", True)["verified"])

    def test_invasion_verification_matches_exact_new_state_and_formations(self):
        before = invasion_pack(
            invasion(name="旧登陆", target="澳门"), include_existing=False)
        before["invasions"] = [invasion(name="旧登陆", target="澳门")]
        before["invading_armies"] = []
        before["invading_fleets"] = []
        new = invasion(name="香港行动", target="香港", invaded="CHI")
        after = invasion_pack(new)
        result = ops._check_invasion(before, after, "香港", "201", "401", True)
        self.assertTrue(result["verified"])
        self.assertTrue(result["preparing"])
        self.assertEqual(result["army_ids"], ["201"])
        self.assertEqual(result["fleet_ids"], ["401"])
        self.assertFalse(
            ops._check_invasion(before, after, "澳门", "201", "401", True)["verified"])
        self.assertFalse(
            ops._check_invasion(before, after, "香港", "202", "401", True)["verified"])
        self.assertFalse(
            ops._check_invasion(before, after, "香港", "201", "402", True)["verified"])
        for key, value in (
            ("ended", True), ("valid", False),
            ("is_naval_invasion", False), ("on_invader_side", False),
        ):
            bad = invasion_pack(invasion(
                name="香港行动", target="香港", invaded="CHI", **{key: value}))
            self.assertFalse(
                ops._check_invasion(before, bad, "香港", "201", "401", True)["verified"],
                key,
            )
        duplicate_existing = {
            "invasions": [
                invasion(name="旧登陆", target="澳门"),
                invasion(name="旧登陆", target="澳门"),
            ],
            "invading_armies": [],
            "invading_fleets": [],
        }
        self.assertFalse(ops._check_invasion(
            before, duplicate_existing, "澳门", "201", "401", True)["verified"])
        duplicate_plus_new = invasion_pack(new)
        duplicate_plus_new["invasions"].append(
            invasion(name="旧登陆", target="澳门"))
        self.assertFalse(ops._check_invasion(
            before, duplicate_plus_new, "香港", "201", "401", True)["verified"])

    def test_invasion_target_selection_and_exclusion(self):
        targets = [
            {"state_id": "926", "state_name": "澳门", "country": "POR"},
            {"state_id": "927", "state_name": "香港", "country": "CHI"},
        ]
        scan = {"invasions": [
            invasion(target="澳门"),
            invasion(name="已结束", target="香港", ended=True),
        ]}
        eligible, blocked = ops._eligible_invasion_targets(targets, scan)
        self.assertEqual([row["state_name"] for row in eligible], ["香港"])
        self.assertEqual([row["state_name"] for row in blocked], ["澳门"])
        self.assertEqual(ops._select_target_state(targets, "926", "澳门"), targets[0])
        self.assertIsNone(ops._select_target_state(targets, "926", "香港"))
        duplicate_name = targets + [
            {"state_id": "928", "state_name": "澳门", "country": "POR"},
        ]
        self.assertIsNone(ops._select_target_state(duplicate_name, "926", "澳门"))


class ExecutionTest(TestCase):
    def test_create_uses_native_option_and_reports_empty_shell(self):
        before = snapshot([formation("201", units=10)],
                          [formation("401", "fleet", 5)])
        after = snapshot([
            formation("201", units=10),
            formation("202", units=0, hq="东欧"),
        ], [formation("401", "fleet", 5)])
        bridge = Mock()
        options = [{"title": "东欧", "can_click": True, "highlighted": False}]
        with patch.object(ops, "_formations", side_effect=[before, after]), \
                patch.object(ops, "_ui_flags", side_effect=[{}, {}]), \
                patch.object(ops, "_open_create_interaction",
                             return_value=(True, {"create_interaction": True})), \
                patch.object(ops, "_map_options", return_value=options), \
                patch.object(ops, "_click_map_option", return_value=True) as click, \
                patch.object(ops, "_reset_ui") as reset, \
                patch.object(ops.time, "sleep"):
            result = ops.execute(
                bridge, "PRU", "1839.1.1",
                Action("formation_create", ("army", "东欧")),
            )
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertTrue(result["added"])
        self.assertTrue(result["empty_shell"])
        self.assertEqual(result["added_ids"], ["202"])
        self.assertEqual(result["new_formation"]["hq_name"], "东欧")
        self.assertEqual(result["new_formation"]["units"], 0)
        click.assert_called_once()
        reset.assert_called_once()

    def test_create_refuses_duplicate_same_name_hq_options(self):
        before = snapshot([formation("201", units=10)], [])
        options = [
            {"title": "东欧", "can_click": True, "highlighted": False},
            {"title": "东欧", "can_click": True, "highlighted": False},
        ]
        with patch.object(ops, "_formations", return_value=before), \
                patch.object(ops, "_ui_flags", return_value={}), \
                patch.object(ops, "_open_create_interaction",
                             return_value=(True, {"create_interaction": True})), \
                patch.object(ops, "_map_options", return_value=options), \
                patch.object(ops, "_click_map_option") as click, \
                patch.object(ops, "_reset_ui") as reset:
            result = ops._execute_create(
                Mock(), "PRU", "1839.1.1", "army", "东欧")
        self.assertFalse(result["called"])
        self.assertFalse(result["verified"])
        self.assertIn("not uniquely clickable", result["detail"])
        click.assert_not_called()
        reset.assert_called_once()

    def test_empty_shells_and_cross_service_or_existing_landings_fail_before_ui(self):
        one_army = snapshot([formation("201", units=1)], [])
        with patch.object(ops, "_formations", return_value=one_army), \
                patch.object(ops, "_ui_flags") as ui:
            result = ops._execute_split(Mock(), "PRU", "1839.1.1", "201", 50)
        self.assertFalse(result["verified"])
        ui.assert_not_called()

        mixed = snapshot([formation("201", units=10)],
                         [formation("401", "fleet", 5)])
        with patch.object(ops, "_formations", return_value=mixed), \
                patch.object(ops, "_ui_flags") as ui:
            result = ops._execute_transfer(
                Mock(), "PRU", "1839.1.1", "201", "401", 50)
        self.assertFalse(result["verified"])
        ui.assert_not_called()

        empty = snapshot([formation("201", units=0)],
                         [formation("401", "fleet", 5)])
        with patch.object(ops, "_formations", return_value=empty), \
                patch.object(ops, "_invasion_scan") as scan:
            result = ops._execute_naval_invasion(
                Mock(), "GBR", "1839.1.1", "926", "澳门", "201", "401")
        self.assertFalse(result["verified"])
        scan.assert_not_called()

        ready = snapshot([formation("201", units=5)],
                         [formation("401", "fleet", 3)])
        existing = {"invasions": [invasion(target="澳门")]}
        with patch.object(ops, "_formations", return_value=ready), \
                patch.object(ops, "_invasion_scan", return_value=existing), \
                patch.object(ops, "_target_states") as targets, \
                patch.object(ops, "_ui_flags") as ui:
            result = ops._execute_naval_invasion(
                Mock(), "GBR", "1839.1.1", "926", "澳门", "201", "401")
        self.assertFalse(result["verified"])
        self.assertTrue(result["already_present"])
        self.assertFalse(result["added"])
        targets.assert_not_called()
        ui.assert_not_called()

    def test_wrong_state_identity_never_opens_invasion_planner(self):
        ready = snapshot([formation("201", units=5)],
                         [formation("401", "fleet", 3)])
        wrong_targets = [
            {"state_id": "927", "state_name": "澳门", "country": "POR"},
        ]
        with patch.object(ops, "_formations", return_value=ready), \
                patch.object(ops, "_invasion_scan", return_value={"invasions": []}), \
                patch.object(ops, "_target_states", return_value=wrong_targets), \
                patch.object(ops, "_ui_flags") as ui:
            result = ops._execute_naval_invasion(
                Mock(), "GBR", "1839.1.1", "926", "澳门", "201", "401")
        self.assertFalse(result["called"])
        self.assertFalse(result["verified"])
        self.assertIn("do not identify one unique invasion target", result["detail"])
        ui.assert_not_called()

    def test_confirmation_only_matches_the_bound_command_and_live_answer(self):
        guard = ops.gate("GBR", "1839.1.1")
        with patch.object(ops, "_patch",
                          side_effect=lambda name, anchor, body: anchor + "\n" + body):
            panel = ops._confirmation_panel("GBR", guard)
        self.assertIn(
            "EqualTo_string(GetVariableSystem.Get('astra_op_confirm_armed'),'yes')",
            panel,
        )
        self.assertIn(
            "EqualTo_string(ConfirmationWindow.GetDesc,"
            "GetVariableSystem.Get('astra_op_confirm_desc'))",
            panel,
        )
        self.assertIn("ConfirmationWindow.CanConfirm", panel)
        self.assertLess(
            panel.index("EqualTo_string(ConfirmationWindow.GetDesc"),
            panel.index("PopupManager.AnswerYes(ConfirmationWindow.Self)"),
        )
        calls = "\n".join(ops._confirmation_set_calls("TransferFormationPopup.Confirm"))
        self.assertIn("GetDesc(TransferFormationPopup.Confirm)", calls)
        self.assertIn("astra_op_confirm_armed", calls)

        bridge = Mock()
        bridge.run.return_value = []
        with patch.object(ops, "_patch",
                          side_effect=lambda name, anchor, body: body), \
                patch.object(ops, "_clear_transfer_flags"), \
                patch.object(ops, "_clear_confirmation_binding") as clear, \
                patch.object(ops, "_answer_confirmation") as answer:
            called, mode, _info = ops._confirm_transfer(
                bridge, "GBR", guard, {"ask_confirm": True}, None, "201")
        self.assertFalse(called)
        self.assertEqual(mode, "ask_then_yes")
        answer.assert_not_called()
        clear.assert_called_once()

    def test_confirmation_binding_is_cleared_when_probe_fails(self):
        bridge = Mock()
        bridge.run.side_effect = RuntimeError("no report")
        with patch.object(ops, "_patch",
                          side_effect=lambda name, anchor, body: body), \
                patch.object(ops, "_clear_confirmation_binding") as clear:
            with self.assertRaisesRegex(RuntimeError, "no report"):
                ops._answer_confirmation(bridge, "GBR", ops.gate("GBR", "1839.1.1"))
        clear.assert_called_once()


class ScanAndIntegrationTest(TestCase):
    def test_scan_has_no_caps_filters_duplicate_hq_and_excludes_existing_landing(self):
        army = formation("201", units=10)
        empty_army = formation("202", units=0)
        fleet = formation("401", "fleet", 5)
        empty_fleet = formation("402", "fleet", 0)
        data = snapshot([army, empty_army], [fleet, empty_fleet])
        targets = [
            {"state_id": str(900 + index), "state_name": f"州{index}", "country": "X"}
            for index in range(12)
        ]
        options = {
            "army": [
                {"title": "东欧", "can_click": True, "highlighted": False},
                {"title": "东欧", "can_click": True, "highlighted": False},
                {"title": "西欧", "can_click": True, "highlighted": False},
                {"title": "北海", "can_click": False, "highlighted": False},
                {"title": "坏[名]", "can_click": True, "highlighted": False},
            ],
            "fleet": [
                {"title": "东欧", "can_click": True, "highlighted": False},
            ],
        }
        seat = SimpleNamespace(tag="PRU", choices=[], status={})
        with patch.object(ops, "_formations", return_value=data), \
                patch.object(ops, "_ui_flags",
                             return_value={"any_interaction": False,
                                           "list_interaction": False}), \
                patch.object(ops, "_create_options",
                             side_effect=lambda b, tag, guard, service:
                             (True, {"create_interaction": True}, options[service])), \
                patch.object(ops, "_reset_ui") as reset, \
                patch.object(ops, "_target_states", return_value=targets), \
                patch.object(ops, "_invasion_scan", return_value={"invasions": [
                    invasion(target="州0"),
                    invasion(name="已结束", target="州1", ended=True),
                ]}):
            ops.scan(Mock(), SimpleNamespace(date="1839.1.1"), seat)
        choices = {(action.kind, action.args) for action in seat.choices}
        self.assertEqual(len(choices), len(seat.choices))
        self.assertIn(("formation_create", ("army", "西欧")), choices)
        self.assertNotIn(("formation_create", ("army", "东欧")), choices)
        self.assertIn(("formation_create", ("fleet", "东欧")), choices)
        self.assertNotIn(("formation_create", ("army", "坏[名]")), choices)
        self.assertEqual(
            {args for kind, args in choices if kind == "formation_split"},
            {("201", "50"), ("401", "50")},
        )
        self.assertEqual(
            {args for kind, args in choices if kind == "formation_transfer"},
            {("201", "202", "50"), ("401", "402", "50")},
        )
        invasion_args = {args for kind, args in choices if kind == "naval_invasion"}
        self.assertEqual(len(invasion_args), 11)
        self.assertIn(("901", "州1", "201", "401"), invasion_args)
        self.assertNotIn(("900", "州0", "201", "401"), invasion_args)
        status = seat.status["operations_controls"]
        self.assertEqual(
            [row["state_name"] for row in status["naval_invasion_targets"]],
            [f"州{index}" for index in range(1, 12)],
        )
        self.assertEqual(
            [row["state_name"] for row in status["existing_invasion_targets"]],
            ["州0"],
        )
        self.assertEqual(status["choice_counts"], {
            "formation_create": 2,
            "formation_split": 2,
            "formation_transfer": 2,
            "naval_invasion": 11,
        })
        self.assertEqual(reset.call_count, 2)

    def test_cabinet_briefing_and_labels_cover_the_new_controls(self):
        packet = {
            "seat": "PRU",
            "date": "1839.1.1",
            "own": {
                "operations_controls": {
                    "armies": [
                        {"id": "201", "name": "本土军团"},
                        {"id": "202", "name": "远征军团"},
                    ],
                    "fleets": [{"id": "401", "name": "波罗的海舰队"}],
                    "naval_invasion_targets": [
                        {"state_id": "926", "state_name": "澳门", "country": "POR"},
                    ],
                },
            },
            "public": {},
            "actions": {
                "1": ["formation_create", "army", "东欧"],
                "2": ["formation_split", "201", 50],
                "3": ["formation_transfer", "201", "202", 50],
                "4": ["naval_invasion", 926, "澳门", "201", "401"],
            },
        }
        cabinet = Cabinet(packet)
        self.assertIn("本土军团", cabinet._text(2))
        self.assertIn("远征军团", cabinet._text(3))
        self.assertIn("波罗的海舰队", cabinet._text(4))
        self.assertIn("澳门", cabinet._text(4))
        for kind in ops.KINDS:
            self.assertEqual(_KIND_TOPIC[kind], "military")
            self.assertIn(kind, _KINDS["military"])
        view = decision_view(packet, [], {
            "topics": ["military", "other"],
            "aim": "核对军事操作简报",
            "constraints": "只读",
        })
        self.assertIn("operations_controls", view["brief"]["own"])
        self.assertTrue(action_text(packet["actions"]["1"]).startswith("新建编制"))
        self.assertIn("50%", action_text(packet["actions"]["2"]))
        invasion_text = action_text(packet["actions"]["4"])
        self.assertIn("澳门", invasion_text)
        self.assertIn("201 + 401", invasion_text)


if __name__ == "__main__":
    TestCase.run()
