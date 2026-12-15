import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import navigation as nav


def roster(selected=None, checked=None, extra=(), interaction=False):
    rows = [f'head|3|{int(bool(selected))}|{int(selected == "20")}|{int(interaction)}000{int(bool(selected))}',
            'sizes|1|1|1', 'war|3|4|1839年1月1日|2', 'front|3|4|7|北线', 'front|3|4|8|北线']
    if selected:
        rows.append('global_id|' + selected)
    for kind, ident in (('army', '10'), ('fleet', '20')):
        rows.append(f'{kind}|{ident}|{int(selected==ident)}{int(checked==ident)}1|{kind}')
    return rows + list(extra)


class Bridge:
    """Recorded GUI batches only. A UI call has no result until a separate read batch."""
    def __init__(self, *batches):
        self.batches = iter(batches)
        self.calls = []

    def run(self, body, *, guard, report=True, panels=None, **kwargs):
        self.calls.append(body + '\n'.join((panels or {}).values()))
        if report:
            return next(self.batches)
        return []

    @property
    def code(self):
        return '\n'.join(self.calls)


class Navigation(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(nav.config, 'GAME', root))
        self.enterContext(patch('bridge.engine.TAGS', ['GBR']))
        (root / 'gui').mkdir()
        for name, text in ((nav.LIST, 'name = "military_formation_deploy_map_list_panel"'),
                           (nav.PLANNER, 'name = "transport_planner_popup"'),
                           (nav.MARKERS, 'datacontext = "[SeaNodeMarker]"\ndatacontext = "[FrontMovementMarker.GetFront]"')):
            (root / 'gui' / name).write_text('widget = {\n'+text+'\n}', encoding='utf-8')
        seas = root / 'map_data/state_regions/99_seas.txt'
        seas.parent.mkdir(parents=True)
        seas.write_text('STATE_TEST = { id = 3001 provinces = { "x01ABCD" } }\n'
                        'STATE_BAD = { id = 3002 provinces = { "x012345" "x123456" } }', encoding='utf-8')

    def run_preview(self, b, **kwargs):
        try:
            return nav.preview(b, 'GBR', '1839.1.2', **kwargs)
        finally:
            self.assertNotRegex(b.code, r'(?<!\.)Execute\(|OnSelectedFleetsRightClick|\.OnClick\b|\.OnSelectedFleet\b')
            self.assertNotIn('ExecuteConsoleCommands', b.code)

    def test_selection_only_and_empty_start(self):
        b = Bridge(roster(), roster('10', '10'), roster())
        out = self.run_preview(b, army=10)
        self.assertTrue(out['restored'])
        self.assertFalse(out['submitted'])
        self.assertEqual(out['observations'][0]['checked'], ['10'])
        self.assertEqual(out['after']['selected_count'], 0)
        self.assertIn("TimeKeeper.GetCurrentDate.GetString,'1月 2, 1839'", b.code)
        self.assertIn('MilitaryFormation.Deselect]', b.code)
        self.assertNotIn('OnDeployToFrontClicked', b.code)
        for initial in (roster('20'), roster(checked='20'), roster(interaction=True)):
            b = Bridge(initial)
            with self.assertRaises(ValueError):
                self.run_preview(b, army=10)
            self.assertEqual(len(b.calls), 1)

    def test_selection_disagreement_and_failed_restoration(self):
        bad = roster('10')
        bad[5] = 'global_id|20'
        b = Bridge(roster(), bad, roster())
        with self.assertRaisesRegex(ValueError, '全局选中'):
            self.run_preview(b, army=10)
        self.assertIn('MilitaryFormation.Deselect]', b.code)
        with self.assertRaisesRegex(RuntimeError, '未恢复'):
            self.run_preview(Bridge(roster(), roster('10'), roster(checked='10')), army=10)

    def test_route_by_id_and_target_list(self):
        extra = ['command|7|10|详情', 'marker|7|10', 'lists|2|0|0', 'seen_Valid|0|8',
                 'seen_Valid|1|7', 'option_Valid|1|110|-2', 'days_Valid|1|12']
        b = Bridge(roster(), roster('10'), roster('10', extra=extra, interaction=True), roster())
        out = self.run_preview(b, army=10, front=7)
        self.assertEqual(out['route']['route'], 'land')
        self.assertEqual(out['route']['days'], 12)
        self.assertTrue(out['route']['direct_preview'])
        self.assertIn('War.AccessFronts', b.code)
        self.assertIn('GetWar.GetStartDate', b.code)
        self.assertIn('IsValid(Front.GetDeploySelectedFormationsCommand)', b.code)
        for key in ('Valid', 'Failed', 'Invalid'):
            self.assertIn('MapListPanel.Access'+key+'Options', b.code)
        self.assertLess(b.code.index('CloseCurrentPanel'), b.code.index('ResetActiveMapInteraction'))
        self.assertLess(b.code.index('ResetActiveMapInteraction'), b.code.index('MilitaryFormation.Deselect]'))
        extra[3] = 'seen_Valid|0|7'
        b = Bridge(roster(), roster('10'), roster('10', extra=extra), roster())
        with self.assertRaises(ValueError):
            self.run_preview(b, army=10, front=7)
        self.assertIn('MilitaryFormation.Deselect]', b.code)

    def test_no_inference_from_command_alone(self):
        def path(*lines):
            return nav._read_route(nav._rows(['command|7|10|ok', *lines]), '7')['route']
        self.assertEqual(path(), 'panel_missing')
        self.assertEqual(path('lists|0|0|0'), 'empty')
        self.assertEqual(path('lists|1|0|0', 'seen_Valid|0|8'), 'target_missing')
        options = ['lists|0|1|0', 'seen_Failed|0|7', 'option_Failed|0|001|8']
        self.assertEqual(path(*options), 'sea')
        self.assertEqual(path(*options, 'marker|7|10'), 'conflict')
        with self.assertRaises(ValueError):
            path(*options, 'days_Failed|0|3')

    def test_planner_is_read_only_and_name_is_not_identity(self):
        rows = ['planner|10|11|1|北线', 'candidate|20|11|ok', 'chosen|20|1010']
        b = Bridge(roster(extra=rows))
        planner = self.run_preview(b, planner=True, army='10', front='7')['planner']
        self.assertFalse(planner['front_verified'])
        self.assertIn('战线 ID', planner['gap'])
        self.assertEqual(planner['selected_fleet'], '20')
        self.assertIn('GetFleetsForTransport', b.code)
        self.assertNotIn('MilitaryFormation.Select]', b.code)
        self.assertEqual(len(b.calls), 1)
        b = Bridge(roster(extra=['planner|10|00|0|州', 'target|23|州']))
        self.assertEqual(self.run_preview(b, planner=True)['planner']['target_state']['id'], '23')
        b = Bridge(roster(extra=rows[:-1]))
        with self.assertRaises(ValueError):
            self.run_preview(b, planner=True)

    def test_fleet_selection_matrix_and_exact_province(self):
        node = ['region|3001', 'node|3001|x01ABCD|234|1', 'new_mission|1000', 'mission|0|示例|10|详情']
        b = Bridge(roster(), roster(checked='20'), roster(), roster('20'),
                   roster('20', extra=node), roster('20', '20', node), roster())
        out = self.run_preview(b, fleet=20, sea='STATE_TEST')
        obs = [row for row in out['observations'] if 'sea' in row]
        self.assertEqual([(r['selected'], r['checked']) for r in obs], [([], ['20']), (['20'], []), (['20'], ['20'])])
        self.assertIn('SeaNodeMarker.GetProvince', obs[0]['sea']['gap'])
        self.assertTrue(obs[2]['sea']['missions'][0]['valid'])
        self.assertEqual(obs[1]['sea']['province_index'], 234)
        self.assertIn('AssignSelectedFleetsToNewMissionInRegion(NavalMissionType.Self)', b.code)
        self.assertIn('HasSelectionEditNavalMissionInteraction', b.code)
        bad = nav._read_sea(nav._rows(['node|3001|xFFFF00|234|0']), out['sea'])
        self.assertIn('不匹配', bad['gap'])
        self.assertFalse(bad['missions'])

    def test_invalid_input_and_ambiguous_template(self):
        for bad in (dict(front=7), dict(army="1'"), dict(fleet=20), dict(army=10, fleet=20, sea='STATE_TEST'),
                    dict(fleet=20, sea='STATE_BAD'), dict(fleet=20, sea='STATE_UNKNOWN')):
            with self.assertRaises(ValueError):
                self.run_preview(Bridge(), **bad)
        with self.assertRaises(ValueError):
            self.run_preview(Bridge(roster()), army=10, front=9)
        path = nav.config.GAME / 'gui' / nav.PLANNER
        path.write_text(path.read_text() * 2)
        with self.assertRaises(ValueError):
            self.run_preview(Bridge(), planner=True)
