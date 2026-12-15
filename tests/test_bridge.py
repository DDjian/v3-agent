"""Offline smoke checks. Synthetic text, fake transport and stub votes only."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from bridge import campaign, config, engine, monitor
from bridge.actions import Action
from bridge.eventdesk import event_seat, read
from bridge.industry_desk import pm_menu
from bridge.intel import Turn
from bridge.letterdesk import handle_letter, validate_reply
from bridge.referee import Seat, enrich, validate
from bridge.saves import verify


def synthetic(date="1836.6.1", player=1, disabled=(1,), tax="medium", tags=config.SUPPORTED):
    """Only the records touched by the save reader, with fictitious numbers."""
    data = ["SAV-test", "meta_data={", '\tversion="1.15.3"', f"\tgame_date={date}",
            "\tironman=no", "\tnumber_of_players=1", "}"]
    sections = ("variables provinces ai war_manager country_manager states interest_groups country_rankings "
                "laws institutions cultural_communities technology events pacts relations diplomatic_plays "
                "building_manager building_ownership_manager parties ship_manager political_lobbies casualties "
                "amendment_manager ship_templates_manager political_movement_manager political_lobbies "
                "journal_entry_manager tutorial_manager military_formation_manager parties character_manager "
                "market_manager player_manager sways")
    for name in sections.split():
        data.append(name + "={")
        if name == "country_manager":
            for n, tag in enumerate(tags, 1):
                data += [f"{n}={{", "\tis_main_tag=yes", f'\tdefinition="{tag}"', f"\ttax_level={tax}",
                         "\tpop_statistics={", "\t\tpopulation_lower_strata=3", "\t\tpopulation_middle_strata=2",
                         "\t\tpopulation_upper_strata=1", "\t\tpopulation_unemployed_workforce=0", "\t}",
                         "\tbudget={", "\t\tmoney=23", "\t\tweekly_income={ 11 }", "\t\tweekly_expenses={ 7 }",
                         "\t}", "}"]
        if name == "ai":
            for n in range(1, max(4, len(tags)) + 1):
                data += [f"{n}={{", f"\tcountry={n}", "\tenabled=" + ("no" if n in disabled else "yes"), "}"]
        if name == "player_manager":
            data += ["0={", f"\tcountry={player}", "}"]
        data += ["}"]
    return ("\n".join(data) + "\n").encode()


class LocalBridgeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        config.configure(root, root / "install", ["GBR"])
        self.addCleanup(config.configure, config.DEFAULT_ROOT, root / "install", ["GBR"])
        self.folder = config.PROFILE / "save games"
        for path in (self.folder, config.RUNS, root / "evidence"):
            path.mkdir(parents=True)
        self.source = self.folder / "autosave.v3"
        self.source.write_bytes(synthetic())

    def test_country_scope_and_ai(self):
        for cid, tag in enumerate(config.SUPPORTED, 1):
            config.configure(config.ROOT, config.GAME.parent, [tag])
            t = Turn(synthetic(player=cid, disabled=(cid,)))
            verify(t, t.date)
            self.assertEqual(set(t.seats()), {tag})
            for other in set(config.SUPPORTED) - {tag}:
                with self.assertRaises(ValueError):
                    t.packet(other, t.date)
            for disabled in ((1, 2, 3), (cid, 4), ()):
                with self.assertRaises(ValueError):
                    verify(Turn(synthetic(player=cid, disabled=disabled)), t.date)
            with self.assertRaises(ValueError):
                verify(Turn(synthetic(player=cid % 3 + 1, disabled=(cid,))), t.date)
            watch = monitor.watch_body(1836, 6, {}, "flag")
            self.assertEqual(watch.count("Country.GetEventsByCategory"), 4)
            self.assertEqual(watch.count("Country.GetDraftTreaties"), 1)
            self.assertIn("astra_" + tag.lower(), watch)

    def test_arbitrary_country_tags_and_version_relaxed(self):
        config.configure(config.ROOT, config.GAME.parent, ["CHI"])
        raw = synthetic(player=1, disabled=(1,), tags=("CHI", "AUS")).replace(
            b'version="1.15.3"', b'version="1.16.0"'
        ).replace(
            b"country_rankings={\n}",
            b"country_rankings={\n\t{ country=1 rank=great_power prestige=500 score=1 }\n}",
        )
        t = Turn(raw)
        verify(t, t.date)
        self.assertEqual(set(t.seats()), {"CHI"})
        self.assertIn("CHI", t.public("CHI"))

    def test_no_implicit_multiplayer(self):
        with patch("bridge.config.import_module") as load:
            config.configure(config.ROOT, config.GAME.parent, ["GBR"])
            load.assert_not_called()
            self.assertIsNone(config.plugin)
        with self.assertRaises(ValueError):
            config.configure(config.ROOT, config.GAME.parent, ["GBR", "FRA"])
        with patch("bridge.config.import_module", side_effect=ModuleNotFoundError):
            with self.assertRaisesRegex(ValueError, "extensions/multi_agent.py"):
                config.configure(config.ROOT, config.GAME.parent, ["GBR", "FRA"], multi=True)
        with self.assertRaises(ValueError):
            validate({}, {"FRA": []}, "1836.6.1")

    def test_explicit_bundled_extension(self):
        from v3 import main
        root, game = config.ROOT, config.GAME.parent
        with patch("bridge.config.setup", side_effect=config.configure), contextlib.redirect_stdout(io.StringIO()):
            main(["setup", "--game", str(game), "--runtime", str(root), "--multi", "GBR", "FRA", "PRU"])
            self.assertEqual(config.plugin.__name__, "extensions.multi_agent")
            verify(Turn(synthetic(disabled=(1, 2, 3))), "1836.6.1")
            watch = monitor.watch_body(1836, 6, {}, "flag")
            self.assertEqual(watch.count("Country.GetEventsByCategory"), 12)
            self.assertEqual(watch.count("Country.GetDraftTreaties"), 3)
            bridge = engine.Bridge()
            bridge.run = Mock()
            bridge.select("FRA", 1836, 6)
            self.assertIn("tag FRA", bridge.run.call_args.args[0])

            def decide(packet, history, *, provider):
                tag = packet["seat"]
                self.assertEqual(history, [{"private": tag}])
                self.assertEqual(packet, {"seat": tag, "own": {"private": tag}})
                self.assertEqual(provider, "responses")
                return tag

            jobs = {tag: ({"seat": tag, "own": {"private": tag}}, [{"private": tag}]) for tag in config.TAGS}
            self.assertEqual(config.plugin.vote(decide, jobs, "responses"), {t: t for t in config.SUPPORTED})
            main(["setup", "--game", str(game), "--runtime", str(root)])
            self.assertEqual(config.TAGS, ["GBR"])
            self.assertIsNone(config.plugin)
            bridge.select("GBR", 1836, 6)
            self.assertEqual(bridge.run.call_args.args[0], "")

    def test_setup_local_only_and_no_tag_switch(self):
        folder = config.GAME / "gui"
        folder.mkdir(parents=True)
        (config.GAME.parent / "launcher").mkdir()
        (config.GAME.parent / "launcher/launcher-settings.json").write_text('{"rawVersion":"1.15.3"}')
        for name in ("eventwindow.gui", "politics_panel_reform_government.gui"):
            (folder / name).write_text("fixture")
        engine.setup()
        script = (config.MOD / "common/scripted_guis/astra.txt").read_text("utf-8-sig")
        self.assertIn("c:GBR", script)
        self.assertNotIn("c:FRA", script)
        self.assertNotIn("c:PRU", script)
        b = engine.Bridge()
        b.run = Mock(side_effect=[[], ["ID|GBR|1"], []])
        with patch("bridge.engine.time.sleep"):
            b.init(1836, 6)
            b.select("GBR", 1836, 6)
        self.assertIn("disable_ai GBR", b.run.call_args_list[0].args[0])
        self.assertNotIn("disable_ai FRA", b.run.call_args_list[0].args[0])
        self.assertEqual(b.run.call_args_list[2].args[0], "")
        with self.assertRaises(ValueError):
            b.select("PRU", 1836, 6)

    @patch("bridge.config.subprocess.Popen")
    def test_start_from_saved_config(self, popen):
        root = config.ROOT / "独立 配置"
        game = config.ROOT / "游戏 安装" / "Victoria 3"
        root.mkdir()
        spec = {"game": str(game), "seats": ["FRA"], "multi": False}
        tables = {"methods": config.METHODS, "regions": config.REGIONS, "native": config.NATIVE,
                  "goods": config.GOODS, "catalogue": config.CATALOGUE}
        for name, data in (("config", spec), ("tables", tables)):
            (root / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False), "utf8")
        with patch.dict("os.environ", SSH_CONNECTION=""):
            self.assertIs(config.start(root), popen.return_value)
        exe = game / "binaries/victoria3.exe"
        popen.assert_called_once_with(
            [str(exe), "-gdpr-compliant", "-debug_mode", f"-userdir={root.as_posix()}/profile",
             "-windowed", "-filewatcher"], cwd=exe.parent)
        self.assertEqual(config.TAGS, ["FRA"])
        original = popen.call_args.args[0]
        with patch.dict("os.environ", SSH_CONNECTION=""):
            config.start(root, resume=True)
        popen.assert_called_with([*original, "-continuelastsave"], cwd=exe.parent)

    @patch("bridge.config.subprocess.Popen")
    def test_start_requires_desktop_even_with_direct_ssh_login(self, popen):
        with patch.dict("os.environ", SSH_CONNECTION="test"), self.assertRaisesRegex(RuntimeError, "桌面"):
            config.start(config.ROOT)
        popen.assert_not_called()

    def test_visibility_and_ballot_types(self):
        seat = event_seat("GBR", "1836.6.8", "sample.3",
                         ["GBR|pending|sample.3|4|测试", "GBR|event|sample.3|0|确定"],
                         Seat("GBR", "1836.6.1", {}, []))
        packet = seat.packet()
        reply = {"seat": "GBR", "date": packet["date"], "picks": [1], "provided_ids": [1],
                 "chosen": [packet["actions"]["1"]]}
        campaign.check_vote(packet, reply, seat)
        for changes in ({"seat": "PRU"}, {"provided_ids": []}, {"picks": [True]}, {"picks": [1, 1]}):
            with self.assertRaises(ValueError):
                campaign.check_vote(packet, {**reply, **changes}, seat)
        offer = {**packet, "actions": {"1": ["treaty_reply", "decline"]}}
        answer = {**reply, "chosen": [offer["actions"]["1"]]}
        self.assertEqual(validate_reply(offer, answer), "decline")
        with self.assertRaises(ValueError):
            validate_reply(offer, {**answer, "seat": "FRA"})

    def test_resume_single_clause_treaty(self):
        seat = Seat("GBR", "1836.6.1", {}, [])
        notice = {"seat": "GBR", "from": 2, "to": 1}
        snap = {"date": "6月 5, 1836", "local": "1", "drafts": [notice]}
        review = dict(seat="GBR", date="1836.6.5", date_label=snap["date"], sender="法国",
                      sender_id=2, recipient_id=1, title="投资协定", binding_days=365, influence_cost_milli=0,
                      articles=[dict(type="foreign_investment_rights", source_id=2, target_id=1, effects="")],
                      effects="", immediate="", relations="", checks={}, choices=["decline"], review_only=[])
        ticket = config.RUNS / "letters/001-GBR"
        ticket.mkdir(parents=True)
        vote = {"seat": "GBR", "date": review["date"], "picks": [1], "chosen": [["treaty_reply", "decline"]]}
        (ticket / "GBR.decision.json").write_text(json.dumps(vote), "utf8")
        bridge = Mock()
        bridge.run.side_effect = [[], ["N|0"], [], ["GBR|treaty_dispatch|decline"], ["N|0"]]
        with patch("bridge.letterdesk.read_probe", return_value=review), \
                patch("bridge.letterdesk.census", side_effect=[snap, {**snap, "drafts": []}]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(handle_letter(bridge, 1836, 6, config.RUNS, seat, notice, snap))
        self.assertIn("Treaty.DeclineTreatyProposal", bridge.run.call_args_list[3].args[0])
        self.assertTrue(read(ticket / "receipt.json")["removed"])

    def test_unrestricted_select_multi_build_tariffs_and_pm_menu(self):
        choices = [
            Action("build", ("iron_mine", 10, "YORKSHIRE", 2, 100)),
            Action("build", ("iron_mine", 11, "LANCASHIRE", 1, 80)),
            Action("tariff", ("iron", "ImportTariffsNone")),
            Action("tariff", ("iron", "ExportTariffsHigh")),
            Action("promote", ("1", "General A")),
            Action("promote", ("2", "General B")),
            Action("assign", ("1", "100", "General A", "Army 1")),
            Action("assign", ("2", "101", "General B", "Army 2")),
            Action("colonize", ("STATE_A", "A")),
            Action("colonize", ("STATE_B", "B")),
        ]
        seat = Seat("GBR", "1836.6.1", {"events": []}, choices)
        # More than 6 actions, repeated build ID (multi-level), same building in 2 states,
        # import+export tariff on same good, multiple promotes/assigns/colonies all pass.
        picked = seat.select([1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
        self.assertEqual(len(picked), 12)
        with self.assertRaises(ValueError):
            seat.select([3, 3])  # non-build duplicate rejected

        # pm_menu returns >26 PMs and includes trade_center
        sites = {i: (1, "trade_center" if i == 1 else "iron_mine", i, f"STATE_{i}", 1, ["pm_old"])
                 for i in range(1, 35)}
        staff = {i: [100, 100] for i in sites}
        rows = [f"{i}|pmg_base|pm_old|pm_new" for i in sites]
        with patch("bridge.industry_desk.difference", return_value={"out_iron": 10}):
            offered, counts = pm_menu(rows, sites, staff, {}, "1836.6.1")
        self.assertEqual(len(offered), 34)
        self.assertEqual(counts[2], 34)
        self.assertTrue(any(a[4] == "trade_center" for a in offered))

        # enrich exposes all valid existing+free states and respects config.GOODS
        from collections import defaultdict
        fake_turn = Mock(
            date="1836.6.1",
            _states={10: (1, "S1"), 11: (1, "S2"), 12: (1, "S3"), 13: (1, "S4")},
            facilities={
                100: (1, "iron_mine", 10, "S1", 2, ["pm_a"]),
                101: (1, "iron_mine", 11, "S2", 1, ["pm_a"]),
                102: (1, "iron_mine", 12, "S3", 3, ["pm_a"]),
            },
            colonies={},
            partners={},
        )
        fake_turn.seats.return_value = {"GBR": (1, False)}
        fake_turn.public.return_value = {"GBR": {"rank": 1}}
        data = defaultdict(list)
        for k in ("capacity", "government_use", "private_use", "unused", "government_goods",
                  "queue_weeks", "credit", "authority", "influence", "bureaucracy", "infamy",
                  "current_week", "battalions", "ships"):
            data[k] = ["10"]
        data["regional"] = ["10|5|100|0", "11|5|100|0", "12|5|100|0", "13|5|100|100"]
        data["build_iron_mine"] = ["10", "11", "12", "13"]
        data["orders"] = ["iron|1000|1000|0", "luxuries|500|500|0"]
        data["hasImportTariffsHigh"] = ["luxuries"]
        status = {"construction_sectors": [], "market": {"iron": 40, "luxuries": 60}}
        added = []
        old_goods = config.GOODS[:]
        config.GOODS[:] = ["iron", "luxuries"]
        try:
            with patch("bridge.referee.staff_report"), \
                    patch.dict("bridge.industry_desk.NATIVE", {"base_price": {"iron": 40, "luxuries": 60}}):
                enrich(fake_turn, "GBR", status,
                       {"iron_mine": [["S1", 2, 100, 10], ["S2", 1, 80, 11], ["S3", 3, 50, 12]]},
                       data, lambda kind, *args: added.append((kind, args)),
                       prices={"iron": "40", "luxuries": "60"})
        finally:
            config.GOODS[:] = old_goods
        iron_builds = [args for kind, args in added if kind == "build" and args[0] == "iron_mine"]
        self.assertEqual(len(iron_builds), 4)
        self.assertEqual(set(status["regions"]), {"S1", "S2", "S3", "S4"})
        self.assertEqual(status["tariffs"]["luxuries"], ["ImportTariffsHigh"])

    def test_initialize_rejects_wrong_save_before_transport(self):
        b = Mock()
        self.source.write_bytes(synthetic(disabled=(1, 2, 3)))
        with self.assertRaises(ValueError):
            campaign.initialize(b, self.source.name)
        b.run.assert_not_called()
        b.init.assert_not_called()
        with self.assertRaises(ValueError):
            campaign.local_save("../outside.v3")

    def test_one_synthetic_month_and_offline_verify(self):
        b = Mock(times=[])
        b.init.return_value = {"GBR": 1}
        def run(code, *args, **kwargs):
            if "check_player" in code:
                return ["player|1", "tag|GBR", "day|6月 1, 1836"]
            if "submit_0" in code:
                return ["GBR|attempt|0"]
            if "drafts_GBR" in code:
                return ["local|1", "date|6月 1, 1836", "DN|GBR|0"] + [
                    "N|GBR|" + cat + "|0" for cat in monitor.CATEGORIES]
            self.fail("unexpected command")
        b.run.side_effect = run
        def advance(*args, **kwargs):
            self.source.write_bytes(synthetic("1836.7.1", tax="high"))
            return self.source
        b.advance.side_effect = advance
        seat = Seat("GBR", "1836.6.1", {"events": []}, [Action("tax", ("high",))])
        vote = {"date": seat.date, "seat": seat.tag, "picks": [1], "provided_ids": [1], "chosen": [["tax", "high"]]}
        coach = Mock()
        coach.decide.return_value = vote
        with patch.dict(sys.modules, coach=coach), \
                patch.object(campaign, "collect", return_value={"GBR": seat}), \
                contextlib.redirect_stdout(io.StringIO()):
            campaign.initialize(b, self.source.name)
            b.advance.assert_not_called()
            path = campaign.scan(b)
            campaign.decide_round("decide")
            self.assertEqual(coach.decide.call_args.args, (seat.packet(), []))
            self.assertTrue(campaign.play(b))
            self.assertFalse((path / "save-audit.json").exists())
            self.assertTrue((path / "result.json").exists())
            self.assertEqual(campaign.history("GBR")[0]["after"]["tax_level"], "high")
            self.assertEqual(len(list((config.ROOT / "evidence").glob("*.v3"))), 2)
            report = config.ROOT / "reports" / path.name / "report.md"
            self.assertIn("已调用", report.read_text("utf8"))
            campaign.verify_rounds()
            self.assertEqual(read(path / "save-audit.json")["counts"], {"verified": 1})
            with self.assertRaises(ValueError):
                campaign.play(b)
            b.advance.assert_called_once()
            self.source.write_bytes(b"altered")
            with self.assertRaises(ValueError):
                campaign.baseline()

    def test_run_months_with_interrupt_and_resume(self):
        b = Mock(times=[])
        b.init.return_value = {"GBR": 1}
        day = ["6月 1, 1836"]

        def run(code, *args, **kwargs):
            if "check_player" in code:
                return ["player|1", "tag|GBR", f"day|{day[0]}"]
            if "submit_0" in code:
                return ["GBR|attempt|0"]
            if "drafts_GBR" in code:
                if day[0] == "6月 1, 1836":
                    return ["local|1", "date|6月 1, 1836", "DN|GBR|0"] + [
                        "N|GBR|" + cat + "|0" for cat in monitor.CATEGORIES]
                if day[0] == "6月 5, 1836" and not (config.RUNS / campaign.active().name / "interrupts/001-GBR/issued.json").exists():
                    return ["local|1", "date|6月 5, 1836", "DN|GBR|0",
                            "N|GBR|none|1", "E|GBR|none|sample.3|5",
                            "N|GBR|enactment|0", "N|GBR|negotiation|0", "N|GBR|revolution|0"]
                return ["local|1", f"date|{day[0]}", "DN|GBR|0"] + [
                    "N|GBR|" + cat + "|0" for cat in monitor.CATEGORIES]
            if "events_none" in code:
                if (config.RUNS / campaign.active().name / "interrupts/001-GBR/issued.json").exists():
                    return ["GBR|select|sample.3"]
                return ["GBR|pending|sample.3|5|测试事件", "GBR|event|sample.3|0|同意"]
            self.fail("unexpected command: " + code)

        b.run.side_effect = run
        advances = [0]

        def advance(*args, **kwargs):
            advances[0] += 1
            if advances[0] == 1:
                day[0] = "6月 5, 1836"
                return None
            self.source.write_bytes(synthetic("1836.7.1", tax="high"))
            return self.source

        b.advance.side_effect = advance
        monthly_seat = Seat("GBR", "1836.6.1", {"events": []}, [Action("tax", ("high",))])
        coach = Mock()
        coach.decide.side_effect = [
            {"date": "1836.6.1", "seat": "GBR", "picks": [1], "provided_ids": [1], "chosen": [["tax", "high"]]},
            {"date": "1836.6.5", "seat": "GBR", "picks": [1], "provided_ids": [1], "chosen": [["event", "sample.3", 0, "同意"]]},
        ]
        with patch.dict(sys.modules, coach=coach), \
                patch.object(campaign, "collect", return_value={"GBR": monthly_seat}), \
                patch("bridge.eventdesk.event_panel", return_value={"eventwindow.gui": "stub"}), \
                contextlib.redirect_stdout(io.StringIO()):
            campaign.initialize(b, self.source.name)
            campaign.run_months(b, months=1)
        self.assertEqual(advances[0], 2)
        self.assertEqual(coach.decide.call_count, 2)
        self.assertEqual(campaign.current()["date"], "1836.7.1")


if __name__ == "__main__":
    unittest.main()
