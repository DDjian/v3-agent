"""Offline contract tests for the M4 bridge module."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from bridge import controls, m4_controls as m4
from bridge.actions import Action


class FakeBridge:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        if callable(self.response):
            return self.response(body, len(self.calls))
        return self.response


class SequenceBridge(FakeBridge):
    def __init__(self, rows):
        super().__init__(None)
        self.rows = list(rows)

    def run(self, body, guard="", delay=0, timeout=0, **kwargs):
        self.calls.append((body, guard, kwargs))
        if not self.rows:
            raise AssertionError("unexpected bridge read")
        return self.rows.pop(0)


def mask(*valid):
    bits = set(valid)
    return "".join("1" if n in bits else "0" for n in range(1, 65))


def ownership_rows(*, privatized=0, toggle=1, levels=(1, 2), private_levels=2):
    rows = [f"m4_r_building|b:1|textile_mill|s:1|4|{privatized}|{toggle}|{mask(*levels)}"]
    rows.append(f"m4_r_building_owner|b:1|{private_levels}|0")
    rows.append("m4_r_building_owner|b:1|1|1")
    return rows


def company_read(available=(), companies=(), slots=None):
    if slots is None:
        used = len(companies)
        slots = (used, max(used, 2))
    rows = [
        f"m4_r_company_slots|{slots[0]}|{slots[1]}",
        *[f"m4_r_company_available|{key}|{name}" for key, name in available],
    ]
    for company in companies:
        can_disband = "1" if company.get("can_disband", True) else "0"
        rows.append(f"m4_r_company|{company['id']}|{company['name']}|{can_disband}")
        for key, name, active in company.get("charters", ()):
            rows.append(f"m4_r_company_charter|{company['id']}|{key}|{name}|{active}|1")
    return rows


def movement_row(*, bolstered=0, suppressed=0, bolster_valid=1, suppress_valid=1):
    return (
        "m4_r_movement|m:1|Land Reform|425|612|"
        f"{bolstered}|{suppressed}|{bolster_valid}|{suppress_valid}"
    )


class M4Scan(unittest.TestCase):
    def test_company_scan_uses_panel_context_and_only_untargeted_charters(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from bridge import config
        bridge = FakeBridge([])
        with TemporaryDirectory() as tmp, patch.object(config, "GAME", Path(tmp)):
            gui = Path(tmp) / "gui"
            gui.mkdir()
            (gui / m4.COMPANIES_PANEL).write_text(m4.COMPANIES_ITEM_ANCHOR, encoding="utf8")
            m4.scan(bridge, SimpleNamespace(date="1839.1.1"),
                    SimpleNamespace(tag="GBR", choices=[], status={}))
        body, _, kwargs = bridge.calls[0]
        self.assertIn("m4_s_company_available", kwargs["panels"][m4.COMPANIES_PANEL])
        self.assertNotIn("CompaniesPanel.GetFilteredCompanyTypes", body)
        self.assertNotIn("Company.GetActiveCharters(", body)
        self.assertIn("Not(Or(CompanyCharterType.IsTargettingRegions,CompanyCharterType.IsTargettingBuildings))", body)
        self.assertIn("Or(And(CompanyCharterType.IsInvestmentCharter", body)

    def test_registry_and_complete_scan_cover_all_14_kinds(self):
        self.assertIn("m4", controls.GROUPS)
        self.assertEqual(m4.KINDS, set(m4._executors))
        self.assertTrue(m4.KINDS <= controls.kinds())

        rows = [
            "m4_s_state|s:1|State One",
            "m4_s_decree_active|s:1|road_maintenance|1",
            "m4_s_decree_available|s:1|encourage_manufacturing|1",
            "m4_s_building|b:1|textile_mill|State One|4|0|1",
            "m4_s_nat_mask|b:1|1|1100000000000000",
            "m4_s_building_owner|b:1|2|0",
            "m4_s_building_owner|b:1|2|1",
            "m4_s_building|b:2|furniture_manufactory|State One|2|1|1",
            "m4_s_nat_mask|b:2|1|0000000000000000",
            "m4_s_building_owner|b:2|2|1",
            "m4_s_company_slots|2|2",
            "m4_s_company_available|company_steel|Steel Company",
            "m4_s_company|c:1|Steel Works|1",
            "m4_s_charter|c:1|charter_coal|Coal Charter|0|1",
            "m4_s_charter|c:1|charter_iron|Iron Charter|1|1",
            "m4_s_company|c:2|Old Company|0",
            "m4_s_movement|m:1|Land Reform|425|612|0|0|1|1",
            "m4_s_movement|m:2|Old Guard|100|200|1|1|1|1",
            "m4_s_formation|f:germany|0|0|1",
            "m4_s_formation_candidate|f:germany|PRU|Prussia",
            "m4_s_formation_candidate|f:germany|AUS|Austria",
            "m4_s_formation|f:italy|1|0|1",
        ]
        bridge = FakeBridge(rows)
        seat = SimpleNamespace(tag="GBR", choices=[], status={})
        m4.scan(bridge, SimpleNamespace(date="1837.1.2"), seat)

        self.assertEqual({action.kind for action in seat.choices}, set(m4.KINDS))
        self.assertEqual(len(seat.choices), len(set(seat.choices)))
        self.assertEqual(seat.status["state_decrees"][0]["active"], ["road_maintenance"])
        self.assertEqual(seat.status["state_decrees"][0]["available"],
                         ["encourage_manufacturing"])
        self.assertEqual(seat.status["state_decrees"][0]["removable"],
                         ["road_maintenance"])
        self.assertEqual(seat.status["building_ownership"][0]["can_nationalize_levels"], 2)
        self.assertNotIn("private_levels", seat.status["building_ownership"][0])
        self.assertEqual(seat.status["companies"]["available"],
                         [{"key": "company_steel", "name": "Steel Company"}])
        self.assertEqual(seat.status["companies"]["slots"],
                         {"used": 2, "max": 2, "free": 0})
        company = seat.status["companies"]["established"][0]
        self.assertEqual(company["id"], "c:1")
        self.assertTrue(company["can_disband"])
        self.assertTrue(company["charters"][0]["can_grant"])
        self.assertTrue(company["charters"][1]["can_revoke"])
        self.assertFalse(seat.status["companies"]["established"][1]["can_disband"])
        self.assertIn(Action("company_disband", ("c:1",)), seat.choices)
        self.assertNotIn(Action("company_disband", ("c:2",)), seat.choices)
        movement = seat.status["political_movements"][0]
        self.assertEqual((movement["support"], movement["radicalism"]), (425, 612))
        formation = seat.status["country_formations"][0]
        self.assertTrue(formation["available"] and formation["can_support"])
        self.assertEqual(formation["support_candidates"], [
            {"id": "AUS", "name": "Austria"},
            {"id": "PRU", "name": "Prussia"},
        ])
        self.assertIn(Action("form_country", ("f:germany", "PRU")), seat.choices)
        self.assertIn(Action("form_country", ("f:germany", "AUS")), seat.choices)
        self.assertNotIn(Action("form_country", ("f:germany",)), seat.choices)
        self.assertIn(Action("form_country", ("f:italy",)), seat.choices)
        self.assertIn("State.GetPotentialDecrees", bridge.calls[0][0])
        self.assertIn("CountryFormation.SupportCandidate(GetPlayer, Country.Self)",
                      bridge.calls[0][0])

    def test_company_read_reports_slots_and_can_disband(self):
        bridge = FakeBridge(company_read(
            slots=(1, 2),
            companies=(
                {"id": "c:1", "name": "Steel Works", "can_disband": True},
                {"id": "c:2", "name": "Old Company", "can_disband": False},
            ),
        ))

        companies = m4._companies_read(bridge, "GBR", 1839, 1)

        self.assertEqual(companies["slots"], {"used": 1, "max": 2, "free": 1})
        self.assertEqual(
            [row["can_disband"] for row in companies["established"]],
            [True, False],
        )
        body = bridge.calls[0][0]
        self.assertIn("GetPlayer.GetNumCompanies", body)
        self.assertIn("GetPlayer.GetMaxNumCompanies", body)
        self.assertIn("Company.GetCompanyType", body)
        self.assertIn("RemoveCompany(CompanyType.Self)", body)


class M4Execute(unittest.TestCase):
    def run_action(self, action, before, marker, after):
        bridge = SequenceBridge([before, marker, after])
        result = m4.execute(bridge, "GBR", "1837.1.2", action)
        self.assertEqual(len(bridge.calls), 3)
        self.assertEqual(result["kind"], action.kind)
        self.assertTrue(result["called"])
        self.assertTrue(result["verified"])
        commands = {
            "decree_add": "Execute(DecreeType.GetSetCommand(State.Self))",
            "decree_remove": "Execute(Decree.GetRemoveCommand)",
            "privatize_on": "Execute(Building.TogglePrivatization)",
            "privatize_off": "Execute(Building.TogglePrivatization)",
            "company_establish": "Execute(GetPlayer.CreateCompany(CompanyType.Self))",
            "company_disband": "Execute(GetPlayer.RemoveCompany(CompanyType.Self))",
            "company_charter_grant": "Execute(Company.ToggleCharter(CompanyCharterType.Self))",
            "company_charter_revoke": "Execute(Company.ToggleCharter(CompanyCharterType.Self))",
            "movement_bolster": "Execute(PoliticalMovement.ToggleBolstering)",
            "movement_suppress": "Execute(PoliticalMovement.ToggleSuppression)",
            "movement_stop_bolster": "Execute(PoliticalMovement.ToggleBolstering)",
            "movement_stop_suppress": "Execute(PoliticalMovement.ToggleSuppression)",
            "form_country": "Execute(CountryFormation.FormCountry(GetPlayer))",
        }
        if action.kind == "nationalize_building":
            expected = (
                "Execute(Building.NationalizeBuildingLevels('(int32)"
                + str(action.args[1]) + "'))"
            )
        else:
            expected = commands[action.kind]
        self.assertIn(expected, bridge.calls[1][0])
        return result, bridge

    def test_all_14_executors_use_live_readback(self):
        decree_active = [
            "m4_r_dec_active|s:1|road_maintenance",
            "m4_r_dec_available|s:1|encourage_manufacturing",
            "m4_r_dec_removable|s:1|road_maintenance",
        ]
        decree_available = [
            "m4_r_dec_active|s:1|road_maintenance",
            "m4_r_dec_active|s:1|encourage_manufacturing",
            "m4_r_dec_available|s:1|encourage_manufacturing",
            "m4_r_dec_removable|s:1|road_maintenance",
        ]
        self.run_action(
            Action("decree_add", ("s:1", "encourage_manufacturing")),
            decree_active,
            ["m4_x_decree_done|s:1|encourage_manufacturing"],
            decree_available,
        )
        removed = ["m4_r_dec_available|s:1|encourage_manufacturing"]
        self.run_action(
            Action("decree_remove", ("s:1", "road_maintenance")),
            decree_available,
            ["m4_x_decree_done|s:1|road_maintenance"],
            removed,
        )
        self.run_action(
            Action("privatize_on", ("b:1",)),
            ownership_rows(privatized=0),
            ["m4_x_privatize_done|b:1"],
            ownership_rows(privatized=1),
        )
        self.run_action(
            Action("privatize_off", ("b:1",)),
            ownership_rows(privatized=1),
            ["m4_x_privatize_done|b:1"],
            ownership_rows(privatized=0),
        )
        self.run_action(
            Action("nationalize_building", ("b:1", 1)),
            ownership_rows(private_levels=2),
            ["m4_x_nationalize_done|b:1|1"],
            ownership_rows(private_levels=1),
        )
        self.run_action(
            Action("company_establish", ("company_steel",)),
            company_read(available=(("company_steel", "Steel"),)),
            ["m4_x_company_done|create|company_steel"],
            company_read(companies=({
                "id": "company_steel", "name": "Steel", "charters": (),
            },)),
        )
        self.run_action(
            Action("company_disband", ("company_steel",)),
            company_read(companies=({
                "id": "company_steel", "name": "Steel", "charters": (),
            },)),
            ["m4_x_company_done|remove|company_steel"],
            company_read(),
        )
        self.run_action(
            Action("company_charter_grant", ("company_steel", "charter_coal")),
            company_read(companies=({
                "id": "company_steel", "name": "Steel",
                "charters": (("charter_coal", "Coal", 0),),
            },)),
            ["m4_x_company_done|company_charter_grant|company_steel|charter_coal"],
            company_read(companies=({
                "id": "company_steel", "name": "Steel",
                "charters": (("charter_coal", "Coal", 1),),
            },)),
        )
        self.run_action(
            Action("company_charter_revoke", ("company_steel", "charter_coal")),
            company_read(companies=({
                "id": "company_steel", "name": "Steel",
                "charters": (("charter_coal", "Coal", 1),),
            },)),
            ["m4_x_company_done|company_charter_revoke|company_steel|charter_coal"],
            company_read(companies=({
                "id": "company_steel", "name": "Steel",
                "charters": (("charter_coal", "Coal", 0),),
            },)),
        )
        self.run_action(
            Action("movement_bolster", ("m:1",)),
            [movement_row()],
            ["m4_x_movement_done|m:1|movement_bolster"],
            [movement_row(bolstered=1)],
        )
        self.run_action(
            Action("movement_suppress", ("m:1",)),
            [movement_row()],
            ["m4_x_movement_done|m:1|movement_suppress"],
            [movement_row(suppressed=1)],
        )
        self.run_action(
            Action("movement_stop_bolster", ("m:1",)),
            [movement_row(bolstered=1)],
            ["m4_x_movement_done|m:1|movement_stop_bolster"],
            [movement_row()],
        )
        self.run_action(
            Action("movement_stop_suppress", ("m:1",)),
            [movement_row(suppressed=1)],
            ["m4_x_movement_done|m:1|movement_stop_suppress"],
            [movement_row()],
        )
        self.run_action(
            Action("form_country", ("f:germany",)),
            ["m4_r_formation|f:germany|1|0|1"],
            ["m4_x_formation_done|form|f:germany"],
            [],
        )

    def test_support_uses_explicit_candidate_and_verifies_that_candidate(self):
        bridge = SequenceBridge([
            [
                "m4_r_formation|f:germany|0|0|1",
                "m4_r_formation_candidate|f:germany|PRU|Prussia",
            ],
            ["m4_x_formation_done|support|f:germany|PRU"],
            [
                "m4_r_formation|f:germany|0|1|1",
                "m4_r_formation_supported|f:germany|PRU",
            ],
        ])
        out = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("form_country", ("f:germany", "PRU")),
        )
        self.assertTrue(out["called"] and out["verified"])
        self.assertEqual(out["target"]["candidate_id"], "PRU")
        self.assertIn("CountryFormation.SupportCandidate", bridge.calls[1][0])
        self.assertIn("PRU", bridge.calls[1][0])

        bridge = SequenceBridge([
            [
                "m4_r_formation|f:germany|0|0|1",
                "m4_r_formation_candidate|f:germany|PRU|Prussia",
                "m4_r_formation_candidate|f:germany|AUS|Austria",
            ],
            ["m4_x_formation_done|support|f:germany|AUS"],
            [
                "m4_r_formation|f:germany|0|1|1",
                "m4_r_formation_supported|f:germany|AUS",
            ],
        ])
        out = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("form_country", ("f:germany", "AUS")),
        )
        self.assertTrue(out["called"] and out["verified"])
        self.assertEqual(out["target"]["candidate_id"], "AUS")
        self.assertIn("AUS", bridge.calls[1][0])

        bridge = FakeBridge([
            "m4_r_formation|f:germany|0|0|1",
            "m4_r_formation_candidate|f:germany|PRU|Prussia",
            "m4_r_formation_candidate|f:germany|AUS|Austria",
        ])
        out = m4.execute(bridge, "GBR", "1837.1.2", Action("form_country", ("f:germany",)))
        self.assertFalse(out["called"])
        self.assertIn("candidate_id", out["reason"])
        self.assertEqual(len(bridge.calls), 1)

    def test_support_readback_must_match_the_specific_candidate(self):
        bridge = SequenceBridge([
            [
                "m4_r_formation|f:germany|0|0|1",
                "m4_r_formation_candidate|f:germany|PRU|Prussia",
                "m4_r_formation_candidate|f:germany|AUS|Austria",
            ],
            ["m4_x_formation_done|support|f:germany|PRU"],
            [
                "m4_r_formation|f:germany|0|1|1",
                "m4_r_formation_supported|f:germany|AUS",
            ],
        ])
        out = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("form_country", ("f:germany", "PRU")),
        )
        self.assertTrue(out["called"])
        self.assertFalse(out["verified"])
        self.assertTrue(out["after"]["supported"])
        self.assertEqual(out["after"]["supported_candidate_id"], "AUS")

        bridge = FakeBridge([
            "m4_r_formation|f:germany|0|0|1",
            "m4_r_formation_candidate|f:germany|PRU|Prussia",
        ])
        out = m4.execute(
            bridge, "GBR", "1837.1.2",
            Action("form_country", ("f:germany", "AUS")),
        )
        self.assertFalse(out["called"])
        self.assertIn("not a currently valid", out["reason"])
        self.assertEqual(len(bridge.calls), 1)

    def test_marker_without_readback_change_is_not_verified(self):
        bridge = SequenceBridge([
            [movement_row()],
            ["m4_x_movement_done|m:1|movement_bolster"],
            [movement_row()],
        ])
        out = m4.execute(bridge, "GBR", "1837.1.2",
                         Action("movement_bolster", ("m:1",)))
        self.assertTrue(out["called"])
        self.assertFalse(out["verified"])

    def test_invalid_nationalize_level_is_rejected_before_dispatch(self):
        bridge = FakeBridge(ownership_rows())
        out = m4.execute(bridge, "GBR", "1837.1.2",
                         Action("nationalize_building", ("b:1", 0)))
        self.assertFalse(out["called"])
        self.assertIn("positive integer", out["reason"])
        self.assertEqual(bridge.calls, [])

    def test_grouping_reflects_conflicting_targets(self):
        self.assertEqual(
            m4.group(Action("decree_add", ("s:1", "road_maintenance"))),
            m4.group(Action("decree_remove", ("s:1", "road_maintenance"))),
        )
        self.assertEqual(
            m4.group(Action("privatize_on", ("b:1",))),
            m4.group(Action("nationalize_building", ("b:1", 1))),
        )
        self.assertEqual(
            m4.group(Action("movement_bolster", ("m:1",))),
            m4.group(Action("movement_suppress", ("m:1",))),
        )


if __name__ == "__main__":
    unittest.main()
