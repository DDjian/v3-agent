"""Ownership level and GUI context regressions."""
import unittest
from types import SimpleNamespace
from bridge import m4_controls as m4
from bridge.actions import Action

class FakeBridge:
    def __init__(self, response=None):
        self.response = response
        self.calls = []

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        if callable(self.response):
            return self.response(body, len(self.calls))
        return [] if self.response is None else self.response


class SequenceBridge(FakeBridge):
    def __init__(self, rows):
        super().__init__()
        self.rows = list(rows)

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        if not self.rows:
            raise AssertionError("unexpected bridge read")
        return self.rows.pop(0)


def mask(valid, width):
    selected = set(valid)
    return "".join("1" if level in selected else "0"
                   for level in range(1, width + 1))


def scan_mask_rows(bid, valid, width, chunk=16):
    rows = []
    for start in range(1, width + 1, chunk):
        end = min(start + chunk - 1, width)
        rows.append(
            f"m4_s_nat_mask|{bid}|{start}|"
            + mask(valid, width)[start - 1:end]
        )
    return rows


def ownership_rows(*, bid="b:1", levels=70, private_levels=70,
                   valid=(), width=0, probe=None):
    row = (
        f"m4_r_building|{bid}|textile_mill|s:1|{levels}|0|0|"
        f"{mask(valid, width)}"
    )
    if probe is not None:
        row += f"|{probe}"
    rows = [row]
    if private_levels:
        rows.append(f"m4_r_building_owner|{bid}|{private_levels}|0")
    if private_levels < levels:
        rows.append(
            f"m4_r_building_owner|{bid}|{levels - private_levels}|1"
        )
    return rows


def scan_turn():
    return SimpleNamespace(
        date="1837.1.2",
        facilities={
            101: (1, "textile_mill", 1, "S1", 70, ["pm_default"]),
            102: (2, "textile_mill", 2, "S2", 90, ["pm_default"]),
        },
        seats=lambda: {"GBR": (1, False), "FRA": (2, False)},
    )


class OwnershipScan(unittest.TestCase):
    def test_scan_probes_only_current_seat_actual_max_and_allows_above_64(self):
        building = (
            "m4_s_building|b:1|textile_mill|State One|70|1|0"
        )
        bridge = FakeBridge([
            building,
            *scan_mask_rows("b:1", range(1, 71), 70),
            "m4_s_building_owner|b:1|70|0",
        ])
        seat = SimpleNamespace(tag="GBR", choices=[], status={})

        m4.scan(bridge, scan_turn(), seat)

        body, guard, _ = bridge.calls[0]
        self.assertIn("NationalizeBuildingLevels('(int32)70')", body)
        self.assertNotIn("NationalizeBuildingLevels('(int32)71')", body)
        self.assertNotIn("NationalizeBuildingLevels('(int32)90')", body)
        self.assertIn("Building.GetState.GetNameNoFormatting", body)
        self.assertNotIn("Building.GetState.GetIDString", body)
        self.assertNotIn("Building.", guard)
        self.assertEqual(
            seat.status["building_ownership"][0]["can_nationalize_levels"],
            70,
        )
        nationalize = [
            action for action in seat.choices
            if action.kind == "nationalize_building"
        ]
        self.assertEqual(len(nationalize), 70)
        self.assertIn(("b:1", 70), [action.args for action in nationalize])

    def test_scan_limits_nationalize_levels_to_real_and_private_levels(self):
        bridge = FakeBridge([
            "m4_s_building|b:1|textile_mill|State One|3|1|0",
            "m4_s_nat_mask|b:1|1|1111",
            "m4_s_building_owner|b:1|2|0",
            "m4_s_building_owner|b:1|1|1",
        ])
        seat = SimpleNamespace(tag="GBR", choices=[], status={})

        m4.scan(bridge, scan_turn(), seat)

        nationalize = [
            action.args for action in seat.choices
            if action.kind == "nationalize_building"
        ]
        self.assertEqual(nationalize, [("b:1", 1), ("b:1", 2)])
        self.assertEqual(
            seat.status["building_ownership"][0]["can_nationalize_levels"],
            2,
        )


class OwnershipExecution(unittest.TestCase):
    def test_readback_uses_exact_request_and_top_level_guard_is_local(self):
        bridge = SequenceBridge([
            ownership_rows(levels=70, private_levels=70, probe=1),
            ["m4_x_nationalize_done|b:1|70"],
            ownership_rows(levels=70, private_levels=0, probe=0),
        ])

        result = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("nationalize_building", ("b:1", 70)),
        )

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        self.assertEqual(len(bridge.calls), 3)
        exact = "IsValid(Building.NationalizeBuildingLevels('(int32)70'))"
        for call in (bridge.calls[0], bridge.calls[2]):
            self.assertIn(exact, call[0])
            self.assertNotIn("Building.", call[1])
        self.assertNotIn("Building.", bridge.calls[1][1])

    def test_unknown_level_above_64_is_not_treated_as_valid(self):
        bridge = FakeBridge(
            ownership_rows(
                levels=70, private_levels=70, width=64, valid=(1, 2),
            )
        )

        result = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("nationalize_building", ("b:1", 70)),
        )

        self.assertFalse(result["called"])
        self.assertEqual(result["reason"], "nationalization level is not valid")
        self.assertEqual(len(bridge.calls), 1)


class ContextReads(unittest.TestCase):
    def test_decree_active_rows_run_inside_decree_context(self):
        bridge = FakeBridge([])

        m4._decree_read(bridge, "GBR", 1837, 1)

        body, guard, _ = bridge.calls[0]
        self.assertEqual(body.count('datamodel = "[State.AccessDecrees]"'), 2)
        self.assertNotIn("Decree.", guard)

    def test_company_disband_uses_company_type_context(self):
        bridge = SequenceBridge([
            ["m4_r_company|company_steel|Steel|1"],
            ["m4_x_company_done|remove|company_steel"],
            [],
        ])

        result = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("company_disband", ("company_steel",)),
        )

        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        body, guard, _ = bridge.calls[1]
        self.assertIn('datacontext = "[Company.GetCompanyType]"', body)
        self.assertIn("Execute(GetPlayer.RemoveCompany(CompanyType.Self))", body)
        self.assertNotIn("Company.", guard)
        self.assertEqual(m4.KINDS, set(m4._executors))


if __name__ == "__main__":
    unittest.main()
