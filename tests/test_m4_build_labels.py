"""Offline checks for build labels and search across new and expanded buildings."""
from unittest import TestCase

from coach.cabinet import Cabinet
from presentation.labels import label


def packet():
    return {
        "seat": "GBR",
        "date": "1836.6.1",
        "own": {
            "building_ownership": [
                {
                    "building_id": "b:71",
                    "building_type": "big_ben",
                    "state_id": "HOME_COUNTIES",
                },
                {
                    "building_id": "b:72",
                    "building_type": "building_arms_industry",
                    "state_id": "MIDLANDS",
                },
            ],
        },
        "actions": {
            "1": ["build", "big_ben", "HOME_COUNTIES", 0, 0],
            "2": ["build", "arms_industry", "MIDLANDS", 3, 484],
            "3": ["build", "power_bloc_statue", "LANCASHIRE", 0, 0],
            "4": ["build", "art_academy", "LANCASHIRE", 0, 0],
            "5": ["build", "whaling_station", "HIGHLANDS", 0, 0],
            "6": ["build", "future_dynamic_building", "LOWLANDS", 0, 0],
            "7": ["auto_expand_on", "b:71"],
            "8": ["auto_expand_off", "b:72"],
        },
    }


class BuildLabelTests(TestCase):
    def setUp(self):
        self.cabinet = Cabinet(packet())

    def search_ids(self, query):
        return {item["id"] for item in self.cabinet.search(query, kind="build")}

    def test_live_ownership_uses_prefixed_building_keys(self):
        self.assertEqual(label("building_livestock_ranch"), "畜牧场")
        self.assertEqual(label("building_future_dynamic"), "building_future_dynamic")
        self.assertIn("军工厂", self.cabinet.explain(8)["text"])

    def test_big_ben_and_new_names_are_searchable_in_build_menu(self):
        self.assertEqual(label("big_ben"), "大本钟")
        self.assertEqual(label("power_bloc_statue"), "权力集团雕像")
        self.assertEqual(label("arms_industry"), "军工厂")
        self.assertEqual(label("art_academy"), "艺术学院")
        self.assertEqual(label("whaling_station"), "捕鲸站")
        self.assertIn(1, self.search_ids("大本钟"))
        self.assertIn(2, self.search_ids("军工厂"))
        self.assertIn(3, self.search_ids("权力集团雕像"))
        self.assertIn(4, self.search_ids("艺术学院"))
        self.assertIn(5, self.search_ids("捕鲸站"))

    def test_new_and_expansion_options_keep_english_key_search(self):
        self.assertEqual(self.search_ids("big_ben"), {1})
        self.assertEqual(self.search_ids("arms_industry"), {2})
        self.assertIn("现有 0 级", self.cabinet.explain(1)["text"])
        self.assertIn("现有 3 级", self.cabinet.explain(2)["text"])

    def test_existing_building_expansion_uses_translated_names(self):
        self.assertEqual(
            [item["id"] for item in self.cabinet.search("大本钟", kind="auto_expand_on")],
            [7],
        )
        self.assertEqual(
            [item["id"] for item in self.cabinet.search("军工厂", kind="auto_expand_off")],
            [8],
        )

    def test_unknown_dynamic_building_keys_still_fall_back_to_verbatim(self):
        self.assertEqual(label("future_dynamic_building"), "future_dynamic_building")
        self.assertEqual(
            [item["id"] for item in
             self.cabinet.search("future_dynamic_building", kind="build")],
            [6],
        )
