import json
import os
from pathlib import Path
import types
import unittest


from bridge import military_controls as mc
from bridge.actions import Action
from coach.cabinet import Cabinet


def army(ident, **values):
    row = {
        "id": ident, "name": "army " + ident, "mobilized": True, "can_deploy": True,
        "traveling": False, "awaiting_transport": False, "being_transported": False,
        "has_commander": True, "can_raise_conscripts": False, "can_disband": False,
        "disband_asks": False, "current_front": None, "target_front": None,
    }
    row.update(values)
    return row


def scan_data(armies):
    officers = {key: [] for key in (
        "assigned_generals", "assigned_admirals", "unassigned_generals",
        "unassigned_admirals", "generals_offer", "admirals_offer", "recruit_pairs")}
    return {
        "head": {}, "armies": armies, "fleets": [], "mission_types": {}, "supply": [],
        "mobilization": [], "borrow": [], "groups": [], "units": [], "officers": officers,
        "shipyard": {"templates": [], "constructions": [], "fleet_queue": [], "state": {}},
        "ships": {},
    }


def choices_for(armies):
    front6 = {"id": "6", "name": "印度洋领地前线"}
    front7 = {"id": "7", "name": "西印度群岛前线"}
    deployment = {
        "armies": [], "fronts": [front6, front7],
        "fleets": [{"id": "156", "available": True}, {"id": "157", "available": False}],
    }
    seat = types.SimpleNamespace(choices=[])
    mc._choices(seat, scan_data(armies), deployment)
    return seat.choices


def keyed(choices, kind):
    return {(action.kind, action.args) for action in choices if action.kind == kind}


class RedeployMenuTest(unittest.TestCase):
    def test_stationed_redeploy_and_transit_status_are_offered(self):
        stationed = army("67109360", current_front={"id": "6", "name": "印度洋领地前线"},
                         target_front={"id": "6", "name": "印度洋领地前线"})
        idle = army("151")
        other_target = army("153", current_front={"id": "6", "name": "印度洋领地前线"},
                            target_front={"id": "7", "name": "西印度群岛前线"})
        target_known = army("154", traveling=True,
                            target_front={"id": "7", "name": "西印度群岛前线"})
        target_unknown = army("155", being_transported=True)
        unavailable = army("156", can_deploy=False)
        choices = choices_for([stationed, idle, other_target, target_known, target_unknown,
                               unavailable])

        deploy = keyed(choices, "deploy_front")
        preview = keyed(choices, "deploy_preview")
        status = keyed(choices, "deploy_status")

        self.assertEqual(deploy, {
            ("deploy_front", ("67109360", "7", "156")),
            ("deploy_front", ("151", "6", "156")),
            ("deploy_front", ("151", "7", "156")),
        })
        self.assertEqual(preview, {
            ("deploy_preview", ("67109360", "7", "156")),
            ("deploy_preview", ("151", "6", "156")),
            ("deploy_preview", ("151", "7", "156")),
        })
        self.assertEqual(status, {
            ("deploy_status", ("154", "7")),
            ("deploy_status", ("155", "6")),
            ("deploy_status", ("155", "7")),
        })

    def test_args_and_conflict_groups_match_executor_and_cabinet(self):
        choices = choices_for([
            army("151"),
            army("154", awaiting_transport=True, target_front={"id": "7", "name": "西印度群岛前线"}),
        ])
        for action in choices:
            if action.kind == "deploy_status":
                self.assertEqual(len(action.args), 2)
                self.assertIsNone(mc.group(action))
            elif action.kind in ("deploy_preview", "deploy_front"):
                self.assertEqual(len(action.args), 3)
                self.assertEqual(mc.group(action), ("deploy_front", action.args[0]))
        preview = next(action for action in choices if action.kind == "deploy_preview")
        commit = Action("deploy_front", preview.args)
        self.assertEqual(mc.group(preview), mc.group(commit))

    @unittest.skipUnless(os.environ.get("CABINET_REAL_PACKET"),
                         "set CABINET_REAL_PACKET to run the real packet check")
    @unittest.skipUnless(os.environ.get("CABINET_REAL_PACKET"), "requires real packet")
    def test_specified_british_packet_accepts_deploy_menu(self):
        path = Path(os.environ["CABINET_REAL_PACKET"])
        packet = json.loads(path.read_text(encoding="utf-8-sig"))
        choices = choices_for([
            army("67109360", current_front={"id": "6", "name": "印度洋领地前线"},
                 target_front={"id": "6", "name": "印度洋领地前线"}),
            army("154", traveling=True),
        ])
        next_id = max(map(int, packet["actions"])) + 1
        ids = {}
        for offset, action in enumerate(choices):
            if not action.kind.startswith("deploy_"):
                continue
            prefix = next_id + offset
            packet["actions"][str(prefix)] = [action.kind, *action.args]
            ids[action.kind, action.args] = prefix

        cabinet = Cabinet(packet)
        preview = cabinet.deploy_preview("67109360", "7", "156")
        commit = cabinet.deploy_front("67109360", "7", "156")
        status = cabinet.deploy_status("154", "6")
        self.assertEqual(preview, ids["deploy_preview", ("67109360", "7", "156")])
        self.assertEqual(commit, ids["deploy_front", ("67109360", "7", "156")])
        self.assertEqual(status, ids["deploy_status", ("154", "6")])
        self.assertEqual(cabinet.explain(preview)["params"],
                         {"army_id": "67109360", "front_id": "7", "fleet_id": "156"})
        self.assertEqual(cabinet.explain(status)["params"],
                         {"army_id": "154", "front_id": "6"})


if __name__ == "__main__":
    unittest.main()
