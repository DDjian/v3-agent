"""Offline checks for runtime building discovery and unrestricted expansion."""
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest.mock import Mock, patch

from bridge import config
from bridge.actions import catalogue_body
from bridge.referee import _building_states, enrich


class BuildingDiscoveryTests(unittest.TestCase):
    def test_discovers_every_definition_in_common_buildings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "common/buildings"
            (root / "nested").mkdir(parents=True)
            (root / "00_base.txt").write_text(
                "\ufeff# building_commented = {}\n"
                "building_unlisted_foundry = {\n\tbuilding_group = building_group_heavy\n}\n"
                "building_second_type = {}\n", "utf-8")
            (root / "nested/01_extra.txt").write_text(
                "building_second_type = {}\nbuilding_nested_estate = {}\n", "utf-8")

            self.assertEqual(
                config.discover_buildings(Path(temp)),
                ["nested_estate", "second_type", "unlisted_foundry"],
            )

    def test_old_saved_tables_inherit_runtime_buildings_without_rewriting_package(self):
        with tempfile.TemporaryDirectory() as temp:
            install = Path(temp)
            game = install / "game"
            buildings = game / "common/buildings"
            buildings.mkdir(parents=True)
            (buildings / "00_buildings.txt").write_text(
                "building_legacy_package_type = {}\n", "utf-8")

            old = (dict(config.METHODS), dict(config.NATIVE), list(config.REGIONS),
                   list(config.GOODS), list(config.BUILDINGS), config.GAME,
                   {k: dict(v) for k, v in config.CATALOGUE.items()})
            self.addCleanup(self._restore, old)
            config.GAME = game
            config.BUILDINGS[:] = []
            tables = {"methods": {}, "native": {}, "regions": [], "goods": [],
                      "catalogue": {k: {} for k in ("law", "research", "institution")}}

            config.load_tables(tables)

            self.assertEqual(config.BUILDINGS, ["legacy_package_type"])
            tables["buildings"] = ["stale_package_snapshot"]
            config.load_tables(tables)
            self.assertEqual(config.BUILDINGS, ["legacy_package_type"])

    @staticmethod
    def _restore(old):
        methods, native, regions, goods, buildings, game, catalogue = old
        config.METHODS.clear()
        config.METHODS.update(methods)
        config.NATIVE.clear()
        config.NATIVE.update(native)
        config.REGIONS[:] = regions
        config.GOODS[:] = goods
        config.BUILDINGS[:] = buildings
        config.GAME = game
        for key, mapping in catalogue.items():
            config.CATALOGUE[key].clear()
            config.CATALOGUE[key].update(mapping)


class BuildingExpansionTests(unittest.TestCase):
    def test_catalogue_scans_every_runtime_type_per_state_without_a_cap(self):
        kinds = [f"runtime_type_{i:03d}" for i in range(96)]

        body = catalogue_body("GBR", 1836, 6, {}, kinds)

        for kind in kinds:
            self.assertIn("GBR|build_" + kind + "|", body)
            self.assertIn("State.GetBuilding('building_" + kind +
                          "').QueueConstruction", body)

    def test_referee_accepts_every_scanned_state_for_unknown_building_type(self):
        kind = "unlisted_foundry"
        state_ids = list(range(1000, 1080))
        turn = Mock(
            date="1836.6.1",
            _states={sid: (1, f"STATE_{sid}") for sid in state_ids},
            facilities={}, colonies={}, partners={},
        )
        turn.seats.return_value = {"GBR": (1, False)}
        turn.public.return_value = {"GBR": {"rank": 1}}
        data = defaultdict(list)
        for key in ("capacity", "government_use", "private_use", "unused",
                    "government_goods", "queue_weeks", "credit", "authority",
                    "influence", "bureaucracy", "infamy", "current_week",
                    "battalions", "ships"):
            data[key] = ["10"]
        data["regional"] = [f"{sid}|5|100|0" for sid in state_ids]
        data["build_" + kind] = [str(sid) for sid in state_ids]
        status = {"construction_sectors": [], "market": {}}
        added = []

        with patch("bridge.referee.staff_report"), \
                patch.dict("bridge.industry_desk.NATIVE", {"base_price": {}}):
            enrich(turn, "GBR", status, {}, data,
                   lambda action, *args: added.append((action, args)),
                   prices={"iron": "40"})

        builds = [args for action, args in added if action == "build"]
        self.assertEqual(len(builds), len(state_ids))
        self.assertEqual({args[0] for args in builds}, {kind})
        self.assertEqual({args[1] for args in builds}, set(state_ids))
        self.assertEqual(set(status["regions"]), {f"STATE_{sid}" for sid in state_ids})

    def test_building_state_filter_has_no_hidden_cap(self):
        state_ids = set(range(2000, 2250))
        data = defaultdict(list)
        data["build_runtime_type"] = [str(i) for i in sorted(state_ids)]
        regions = {i: f"S{i}" for i in state_ids}

        rows = _building_states(data, regions)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "runtime_type")
        self.assertEqual(rows[0][1], state_ids)


if __name__ == "__main__":
    unittest.main()
