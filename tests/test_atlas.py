"""Offline contract tests for the curated coach.atlas dictionary."""
from copy import deepcopy
from unittest import TestCase

from coach import atlas

FIELDS = {"kind", "key", "name", "aliases", "modern", "context"}
UK_STATES = (
    "BAHAMAS", "BERMUDA", "CEYLON", "CONNAUGHT", "EAST_ANGLIA", "GUATEMALA",
    "GUAYANA", "HIGHLANDS", "HOME_COUNTIES", "INDIAN_OCEAN_TERRITORY",
    "JAMAICA", "LANCASHIRE", "LEINSTER", "LOWLANDS", "MALAYA", "MALTA",
    "MIDLANDS", "MUNSTER", "NEWFOUNDLAND", "SOUTH_ATLANTIC_ISLANDS",
    "ULSTER", "UPPER_ANDALUSIA", "WALES", "WEST_COUNTRY", "WEST_INDIES",
    "YORKSHIRE",
)
PUBLIC_TAGS = (
    "AUS", "BAD", "BAV", "BEL", "BRZ", "CHI", "DEN", "EGY", "FRA", "GBR",
    "GRE", "HAN", "JAP", "KOR", "MEX", "NET", "PAP", "PER", "POR", "PRU",
    "RUS", "SAR", "SAX", "SIC", "SPA", "SWE", "SWI", "TUR", "USA", "WUR",
)


class LookupContract(TestCase):
    def test_record_shape(self):
        for query, kind in (("GBR", "country"), ("YORKSHIRE", "state"),
                            ("ENGLISH_CHANNEL", "sea")):
            hits = atlas.lookup(query, kind)
            self.assertTrue(hits, query)
            for item in hits:
                self.assertEqual(set(item), FIELDS)
                self.assertEqual(item["kind"], kind)
                self.assertFalse(item["key"].startswith("STATE_"))
                self.assertIsInstance(item["name"], str)
                self.assertTrue(item["name"])
                self.assertIsInstance(item["aliases"], list)
                self.assertIn(item["name"], item["aliases"])
                self.assertTrue(item["modern"].startswith("今"))
                self.assertTrue(item["context"])
        self.assertIn("历史区域不是现代行政区", atlas.MODERN_NOTE)
        self.assertIn("不代表本局", atlas.HISTORY_NOTE)

    def test_every_record_has_modern_reference(self):
        for record in atlas.RECORDS:
            self.assertTrue(record["modern"].startswith("今"), record["key"])
            self.assertTrue(record["context"], record["key"])
            self.assertNotIn("维多利亚3", record["context"], record["key"])

    def test_uk_menu_states_and_public_countries_covered(self):
        for key in UK_STATES:
            hits = atlas.lookup(key, "state")
            self.assertEqual([h["key"] for h in hits], [key], key)
        for tag in PUBLIC_TAGS:
            hits = atlas.lookup(tag, "country")
            self.assertEqual([h["key"] for h in hits], [tag], tag)

    def test_codes_names_aliases_and_prefixes(self):
        self.assertEqual(atlas.lookup("gbr")[0]["key"], "GBR")
        self.assertEqual(atlas.lookup("大不列颠", "country")[0]["key"], "GBR")
        self.assertEqual(atlas.lookup("英国", "country")[0]["key"], "GBR")
        self.assertEqual(atlas.lookup("Britain", "country")[0]["key"], "GBR")
        self.assertEqual(atlas.lookup("UK", "country")[0]["key"], "GBR")
        self.assertEqual(atlas.lookup("STATE_YORKSHIRE", "state")[0]["key"], "YORKSHIRE")
        self.assertEqual(atlas.lookup("约克郡", "state")[0]["key"], "YORKSHIRE")
        self.assertEqual(atlas.lookup("english channel")[0]["key"], "ENGLISH_CHANNEL")
        self.assertEqual(atlas.lookup("英吉利海峡", "sea")[0]["key"], "ENGLISH_CHANNEL")
        self.assertEqual(atlas.lookup("圭亚那", "state")[0]["key"], "GUAYANA")
        self.assertEqual(atlas.lookup("斐济", "state")[0]["key"], "FIJI")
        self.assertEqual(atlas.lookup("上安达卢西亚", "state")[0]["key"], "UPPER_ANDALUSIA")
        self.assertEqual(atlas.lookup("英属印度", "country")[0]["key"], "BIC")
        self.assertEqual(atlas.lookup("卡纳提克", "country")[0]["key"], "CAR")
        self.assertEqual(atlas.lookup("奥斯曼", "country")[0]["key"], "TUR")
        self.assertEqual(atlas.lookup("威尼斯", "country")[0]["key"], "VEN")
        self.assertEqual(atlas.lookup("委内瑞拉", "country")[0]["key"], "VNZ")
        self.assertEqual(atlas.lookup("大清", "country")[0]["key"], "CHI")
        self.assertEqual(atlas.lookup("大韩", "country")[0]["key"], "KOR")

    def test_localised_names_match_the_game_reference(self):
        cases = {
            "GBR": "大不列颠", "FRA": "法兰西", "TUR": "土耳其", "USA": "美利坚",
            "NET": "尼德兰", "PAP": "罗马", "KOR": "大韩", "CHI": "中国",
            "BIC": "东印度", "VEN": "威尼斯",
            "MIDLANDS": "中英格兰", "WEST_COUNTRY": "西南诸郡",
            "WESTPHALIA": "威斯特伐利亚", "FRANCHE_COMTE": "弗朗什孔泰",
            "ORLEANS": "奥尔良‑贝里", "MADRAS": "卡纳提克",
            "NORTHEAST_ATLANTIC_COAST": "大西洋海岸东北部",
        }
        for key, name in cases.items():
            hits = atlas.lookup(key)
            self.assertTrue(hits, key)
            self.assertEqual(hits[0]["name"], name, key)

    def test_england_is_not_great_britain(self):
        self.assertEqual(atlas.lookup("英格兰", "country")[0]["key"], "ENG")
        self.assertNotIn("英格兰", atlas.lookup("GBR", "country")[0]["aliases"])
        self.assertNotIn("England", atlas.lookup("GBR", "country")[0]["aliases"])
        self.assertEqual([h["key"] for h in atlas.lookup("英国", "country")], ["GBR"])

    def test_state_prefix_never_matches_a_country(self):
        self.assertEqual(atlas.lookup("STATE_GBR"), [])
        self.assertEqual(atlas.lookup("STATE_GBR", "country"), [])
        self.assertEqual(atlas.lookup("STATE_GBR", "state"), [])
        self.assertEqual([h["key"] for h in atlas.lookup("STATE_YORKSHIRE")], ["YORKSHIRE"])
        hits = atlas.lookup("STATE_ENGLISH_CHANNEL")
        self.assertEqual([(h["kind"], h["key"]) for h in hits], [("sea", "ENGLISH_CHANNEL")])

    def test_removed_fabricated_key(self):
        self.assertEqual(atlas.lookup("QNG"), [])
        self.assertNotIn("QNG", {r["key"] for r in atlas.RECORDS})

    def test_same_name_ambiguity_returns_every_candidate(self):
        hits = atlas.lookup("低地")
        self.assertEqual({h["key"] for h in hits}, {"LOWLANDS", "FRENCH_LOW_COUNTRIES"})
        self.assertTrue(all(h["kind"] == "state" for h in hits))
        self.assertEqual(atlas.lookup("低地", "state"), hits)
        hits = atlas.lookup("卡纳提克")
        self.assertEqual({(h["kind"], h["key"]) for h in hits},
                         {("country", "CAR"), ("state", "MADRAS")})
        self.assertEqual([h["key"] for h in atlas.lookup("卡纳提克", "country")], ["CAR"])
        self.assertEqual([h["key"] for h in atlas.lookup("卡纳提克", "state")], ["MADRAS"])

    def test_gibraltar_is_an_anchor_inside_upper_andalusia(self):
        for query in ("直布罗陀", "Gibraltar"):
            hits = atlas.lookup(query, "state")
            self.assertEqual([h["key"] for h in hits], ["UPPER_ANDALUSIA"])
            self.assertIn("锚点", hits[0]["context"])
            self.assertIn("不等于整个", hits[0]["context"])
        self.assertFalse(any(r["key"] == "GIBRALTAR" for r in atlas.RECORDS))

    def test_kind_filter_and_invalid_kind(self):
        self.assertEqual(atlas.lookup("英国", "state"), [])
        self.assertEqual(atlas.lookup("YORKSHIRE", "country"), [])
        with self.assertRaises(ValueError):
            atlas.lookup("GBR", "city")
        with self.assertRaises(TypeError):
            atlas.lookup(3)

    def test_unknown_and_empty_are_empty_lists(self):
        self.assertEqual(atlas.lookup(""), [])
        self.assertEqual(atlas.lookup("  "), [])
        self.assertEqual(atlas.lookup("STATE_UNKNOWN"), [])
        self.assertEqual(atlas.lookup("不存在的地方"), [])

    def test_returned_aliases_are_not_shared_state(self):
        hit = atlas.lookup("约克郡", "state")[0]
        hit["aliases"].append("changed")
        self.assertNotIn("changed", atlas.lookup("约克郡", "state")[0]["aliases"])


class GlossaryContract(TestCase):
    def packet(self):
        return {
            "seat": "GBR",
            "public": {"FRA": {}, "PRU": {}},
            "own": {
                "regions": {"WALES": [0, 0, 0], "YORKSHIRE": [0, 0, 0]},
                "diplomacy": {"upkeep": {"FRA": {"damage": 1}}},
            },
            "actions": {
                "1": ["build", "iron_mine", "YORKSHIRE", 0, 0],
                "2": ["pm", "rye_farm", "MIDLANDS", 1, "old", "new", {}],
                "3": ["priority", 2, "iron_mine", "LOWLANDS"],
                "4": ["colonize", "STATE_FIJI", "斐济"],
                "5": ["damage", "USA"],
                "6": ["improve", "PRU"],
                "7": ["event", "agitator_legal_events.21", 0, "欢迎约克郡与威尔士的支持。"],
                "8": ["decision", "在约克郡建厂"],
                "9": ["journal", "some_key", "约克郡日志"],
                "10": ["research", "分馏"],
                "11": ["law", "公立学校"],
                "12": ["tariff", "iron", "ImportTariffsNone"],
            },
            "note": "PRU YORKSHIRE FRA",
            "unrelated": {"state": "CANADA"},
        }

    def test_groups_deduplicates_and_skips_unknown(self):
        packet = self.packet()
        original = deepcopy(packet)
        out = atlas.glossary(packet)
        self.assertEqual(set(out), {"country", "state", "sea"})
        self.assertEqual([x["key"] for x in out["country"]], ["GBR", "FRA", "PRU", "USA"])
        self.assertEqual([x["key"] for x in out["state"]],
                         ["WALES", "YORKSHIRE", "MIDLANDS", "LOWLANDS", "FIJI"])
        self.assertEqual(out["sea"], [])
        self.assertEqual(packet, original)
        for rows in out.values():
            self.assertEqual(len({x["key"] for x in rows}), len(rows))
            for item in rows:
                self.assertEqual(set(item), FIELDS)
                self.assertTrue(item["modern"].startswith("今"))
                self.assertTrue(item["context"])

    def test_does_not_scan_free_text(self):
        out = atlas.glossary(self.packet())
        keys = {x["key"] for rows in out.values() for x in rows}
        self.assertNotIn("ZZZ", keys)
        self.assertNotIn("CANADA", keys)
        # Event/decision/journal titles mention 约克郡 etc. but only structured slots count.
        self.assertTrue(keys <= set(UK_STATES) | set(PUBLIC_TAGS) | {"FIJI", "MIDLANDS", "LOWLANDS"})

    def test_full_february_uk_code_sets_are_exact(self):
        brief = {"seat": "GBR",
                 "public": {tag: {} for tag in PUBLIC_TAGS},
                 "own": {"regions": {key: [] for key in UK_STATES}},
                 "actions": {}}
        out = atlas.glossary(brief)
        self.assertEqual({x["key"] for x in out["country"]}, set(PUBLIC_TAGS))
        self.assertEqual({x["key"] for x in out["state"]}, set(UK_STATES))
        self.assertEqual(out["sea"], [])

    def test_front_names_resolve_to_state_codes(self):
        brief = {"seat": "GBR", "own": {"military": {
            "fronts": [["某战争", "上安达卢西亚前线"]],
            "front_status": [{"name": "约克郡前线"}],
            "on_front": [["本土军团", "约克郡前线"]],
            "war_status": [{"name": "威尔士"}],
            "war_roles": [{"name": "威尔士"}],
        }}}
        self.assertEqual({x["key"] for x in atlas.glossary(brief)["state"]},
                         {"UPPER_ANDALUSIA", "YORKSHIRE"})

    def test_event_text_is_not_a_place(self):
        brief = {"actions": {
            "1": ["event", "agitator_legal_events.21", 0, "约克郡与英吉利海峡"],
            "2": ["allow_expiry", "agitator_legal_events.21"],
            "3": ["decision", "英吉利海峡贸易"],
        }}
        out = atlas.glossary(brief)
        self.assertEqual(out, {"country": [], "state": [], "sea": []})

    def test_empty_or_malformed_brief_is_harmless(self):
        self.assertEqual(atlas.glossary({}), {"country": [], "state": [], "sea": []})
        self.assertEqual(atlas.glossary({"seat": None, "public": [], "actions": "x"}),
                         {"country": [], "state": [], "sea": []})
