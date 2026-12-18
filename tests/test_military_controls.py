import unittest
import re
from unittest.mock import patch

from bridge import military_controls as mc
from bridge import military_scans as ms
from bridge.actions import Action
from bridge.referee import Seat


class Bridge:
    """Scripted GUI batches; report=False calls return [] and are recorded."""

    def __init__(self, *batches):
        self.batches = list(batches)
        self.calls = []

    def run(self, body, *, guard=None, report=True, panels=None, **kwargs):
        self.calls.append(body + '\n'.join((panels or {}).values()))
        if not report:
            return []
        if not self.batches:
            raise AssertionError('unexpected read: ' + body[:120])
        return self.batches.pop(0)

    @property
    def code(self):
        return '\n'.join(self.calls)


class Turn:
    date = '1836.6.1'


class FakeDeploy:
    def __init__(self, bridge, tag, date):
        self.tag = tag

    def discover(self):
        return {'tag': self.tag, 'date': '1836.6.1', 'seat': '1',
                'armies': [{'id': '149', 'name': '第1军团', 'available': True}],
                'fleets': [{'id': '160', 'name': '第1舰队', 'available': True}],
                'fronts': [{'id': '6', 'name': '印度洋领地前线'}, {'id': '7', 'name': '西印度群岛前线'}], 'interaction': False}


def bits(*values):
    return ''.join('1' if v else '0' for v in values)


def sample_rows():
    rows = [
        'mso_head|GBR|6月 1, 1836|3|1|30|50|1|500|1|1',
        'mso_a|149|第1军团|' + bits(1, 1, 0, 0, 0, 1, 0, 1, 1, 0) +
        '|6|印度洋领地前线|6|印度洋领地前线|3|20|0|1',
        'mso_a|150|第2军团|' + bits(0, 1, 0, 0, 0, 0, 1, 1, 1, 0) +
        '|-|-|-|-|-|5|0|0',
        'mso_f|160|第1舰队|' + bits(1, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1) +
        '|拦截|0|2|3|5|0|1',
        'mso_f|161|第2舰队|' + bits(0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0) +
        '|-|-|-|-|4|0|1',
        'mso_fr|160|英吉利海峡',
        'mso_ft|160|拦截|1|1',
        'mso_ft|160|封锁|1|1',
        'mso_ft|161|拦截|1|1',
        'mso_w|玻利维亚战争|500|1836年5月6日|1|1',
        'mso_wf|玻利维亚战争|6|印度洋领地前线|10|20|3',
        'mso_b|玻利维亚战争|拉巴斯战役|大英帝国|大英帝国|玻利维亚|100|200|300|400|1836年5月1日',
        'mso_wi|玻利维亚战争|入侵1|大英帝国|玻利维亚|拉巴斯|500|10|00100|2|1',
        'mso_ag|char1|约翰·科尔伯恩|110|149|第1军团|1|1|1|20|上校',
        'mso_ug|char2|托马斯|100|-|-|1|0|1|10|少校',
        'mso_go|char3|威廉|100|-|-|1|0|1|8|少校',
        'mso_ao|char4|海军上将|010|-|-|1|0|1|8|准将',
        'mso_grp|char3|150|第2军团|1',
        'mso_arp|char4|161|第2舰队|1',
        'mso_ugp|149|g1|Infantry|1|Line Infantry',
        'mso_ugp|150|g1|Infantry|1|-',
        'mso_au|149|g1|Infantry|Line Infantry|1|1|1|1|1|20|0|0|0|20|0',
        'mso_au|150|g1|Infantry|Line Infantry|1|1|1|1|1|5|0|0|0|5|0',
        'mso_mo|149|Mobilization|征兵|1|1|0',
        'mso_sp|149|low|0|1',
        'mso_sp|149|medium|1|1',
        'mso_sp|149|high|0|1',
        'mso_bs|149|志愿服役|0|1',
        'mso_st|Fleet Frigate|1|0|1|0|0',
        'mso_sc|0|0|500|0|0|Fleet Frigate|第1舰队|1|1|1|1|1|160',
        'mso_sy|0|1|10|5|8|1|0|1|1|1|1|1|160|第1舰队',
        'mso_sf|Fleet Frigate|161|1',
        'mso_sh|160|HMS Victory|1000|1|0|1|1|1|1|1',
        'mso_sh|160|HMS Beagle|0100|1|0|1|1|1|1|1',
    ]
    return rows


def edit(rows, prefix, new):
    return [new if r.startswith(prefix) else r for r in rows]


def fleet_mission_row(ident, name, *, selected=False, checked=False,
                      mission='拦截', regions=(), ships=5):
    return 'mi_nar_fleet|' + '|'.join([
        ident, name, '0', '1',
        '1' if selected else '0',
        '1' if checked else '0',
        '1',
        mission,
        str(len(regions)),
        str(ships),
    ])


def fleet_mission_snapshot(*, target_regions=(), target_checked=False,
                           target_selected=True, other_regions=('北海',),
                           other_checked=False, other_mission='拦截',
                           target_ships=5):
    rows = [
        fleet_mission_row('160', '第1舰队', selected=target_selected,
                          checked=target_checked, mission='拦截',
                          regions=target_regions, ships=target_ships),
        fleet_mission_row('161', '第2舰队', selected=False,
                          checked=other_checked, mission=other_mission,
                          regions=other_regions, ships=4),
    ]
    for region in other_regions:
        rows.append('mi_nar_region|161|' + region)
    for region in target_regions:
        rows.append('mi_nar_region|160|' + region)
    return rows


class MarkerBridge:
    """Dispatch new sea-region UI batches by their marker names."""

    def __init__(self, snapshots, *, selection=None, observations=None, actions=None):
        self.snapshots = list(snapshots)
        self.selection = (['m6_read|fleet|160|0|1'] if selection is None else selection)
        self.observations = (
            ['mi_nar_obs|英吉利海峡|xNODE|1|0|0|0|1|0|0']
            if observations is None else observations
        )
        self.actions = (
            ['mi_nar_act|英吉利海峡|xNODE|1|1|'
             'OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)']
            if actions is None else actions
        )
        self.calls = []

    def run(self, body, *, report=True, panels=None, **kwargs):
        script = body + '\n' + '\n'.join((panels or {}).values())
        self.calls.append(script)
        if not report:
            return []
        if 'm6_read|' in script:
            return list(self.selection)
        if 'mi_nar_obs|' in script:
            return list(self.observations)
        if 'mi_nar_act|' in script:
            return list(self.actions)
        if 'mi_nar_fleet|' in script:
            if not self.snapshots:
                raise AssertionError('unexpected fleet mission read')
            return self.snapshots.pop(0)
        raise AssertionError('unexpected read: ' + script[:120])

    @property
    def code(self):
        return '\n'.join(self.calls)


def naval_scan_overview(*fleets):
    rows = ['mso_head|GBR|6月 1, 1836|3|1|30|50|1|500|1|1']
    for fleet in fleets:
        mission = fleet.get('mission')
        regions = fleet.get('regions', ())
        if mission:
            flags = bits(1, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1)
            rows.append(
                'mso_f|' + '|'.join([
                    fleet['id'], fleet.get('name', '舰队'), flags, mission,
                    str(len(regions)), str(fleet['capacity']), '-', '5', '0', '1',
                ])
            )
        else:
            flags = bits(0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 0, 1)
            rows.append(
                'mso_f|' + '|'.join([
                    fleet['id'], fleet.get('name', '舰队'), flags, '-', '-', '-',
                    '-', '5', '0', '1',
                ])
            )
        rows.extend('mso_fr|' + fleet['id'] + '|' + region for region in regions)
    return rows


class NavalScanBridge:
    """Stateful scan bridge that models temporary fleet selection and checkbox changes."""

    def __init__(self, overview, fleets, observations):
        self.overview = list(overview)
        self.fleets = [dict(fleet, regions=list(fleet.get('regions', ()))) for fleet in fleets]
        self.observations = observations
        self.selected = {fleet['id'] for fleet in fleets if fleet.get('selected')}
        self.checked = {fleet['id'] for fleet in fleets if fleet.get('checked')}
        self.calls = []
        self.picked = []
        self.panel_count = 0

    def _fleet_rows(self):
        rows = []
        for fleet in self.fleets:
            ident = fleet['id']
            mission = fleet.get('mission')
            rows.append('mi_nar_fleet|' + '|'.join([
                ident, fleet.get('name', '舰队'), '0', '1',
                '1' if ident in self.selected else '0',
                '1' if ident in self.checked else '0',
                '1' if mission else '0',
                mission or '-',
                str(len(fleet['regions'])) if mission else '-',
                '5',
            ]))
            rows.extend('mi_nar_region|' + ident + '|' + region for region in fleet['regions'])
        return rows

    def _mutate(self, script):
        ids = re.findall(r"EqualTo_string\(MilitaryFormation\.GetIDString,'([^']+)'\)", script)
        if 'mi_nar_check' in script:
            self.checked.update(ids)
        elif 'mi_nar_uncheck_' in script:
            self.checked.difference_update(ids)
        elif 'mi_nar_deselect' in script:
            self.selected.difference_update(ids)

    def run(self, body, *, report=True, panels=None, **kwargs):
        script = body + '\n' + '\n'.join((panels or {}).values())
        self.calls.append(script)
        if 'm6_pick' in script:
            picked = re.findall(r"EqualTo_string\(MilitaryFormation\.GetIDString,'([^']+)'\)", body)
            self.picked.extend(picked)
            self.selected.update(picked)
        if not report:
            self._mutate(script)
            return []
        if 'mso_head' in body:
            return list(self.overview)
        if 'm6_read|' in body:
            return [
                'm6_read|fleet|' + ident + '|0|1' for ident in sorted(self.selected)
            ]
        if 'mi_nar_obs|' in script:
            self.panel_count += 1
            self.assert_single_checked()
            ident = next(iter(self.selected))
            rows = (
                self.observations.get(ident, [])
                if isinstance(self.observations, dict) else self.observations
            )
            return list(rows)
        if 'mi_nar_fleet|' in body:
            return self._fleet_rows()
        raise AssertionError('unexpected read: ' + body[:120])

    def assert_single_checked(self):
        if len(self.selected) != 1 or self.checked != self.selected:
            raise AssertionError(
                'marker scan was not isolated: selected=%r checked=%r'
                % (sorted(self.selected), sorted(self.checked))
            )

    @property
    def code(self):
        return '\n'.join(self.calls)


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.seat = Seat('GBR', '1836.6.1', {}, [])

    def test_parse_has_no_errors_and_all_sections(self):
        d = ms.parse(sample_rows())
        self.assertEqual(d['errors'], [])
        self.assertEqual(d['head']['speed'], 3)
        self.assertEqual([a['id'] for a in d['armies']], ['149', '150'])
        self.assertEqual(d['fleets'][0]['mission_type'], '拦截')
        self.assertEqual(d['mission_regions']['160'], ['英吉利海峡'])
        self.assertEqual(d['mission_types']['160']['封锁'], {'create': True, 'change': True})
        self.assertEqual(len(d['officers']['assigned_generals']), 1)
        self.assertEqual(d['units'][0]['unit_type'], 'Line Infantry')
        self.assertEqual(d['ships']['160'][0]['flagship'], True)

    def test_scan_fills_status_and_choices(self):
        b = Bridge(sample_rows())
        with patch.object(mc, 'Deployment', FakeDeploy):
            mc.scan(b, Turn(), self.seat)
        st = self.seat.status['military_controls']
        self.assertEqual(st['armies'][0]['id'], '149')
        self.assertEqual(st['deploy']['fronts'][0]['id'], '6')
        kinds = {a.kind for a in self.seat.choices}
        # The sample reports zero regions but enumerates the English Channel.
        self.assertNotIn('naval_mission_area', kinds)
        self.assertNotIn('mi_nar_fleet|', b.code)
        for expected in ('game_speed', 'mob_all', 'demob_all', 'raise_conscripts',
                         'supply_priority', 'mob_option', 'borrow_setting',
                         'unit_type_default', 'unit_type_upgrade', 'unit_type_disband',
                         'naval_mission_create', 'naval_mission_change', 'naval_mission_stop',
                         'commander_promote', 'commander_recruit', 'commander_assign',
                         'ship_queue', 'ship_cancel', 'ship_move', 'ship_flagship',
                         'ship_repair', 'deploy_front', 'disband_formation'):
            self.assertIn(expected, kinds)
        self.assertIn(('deploy_front', ('149', '7', '160')), {(a.kind, a.args) for a in self.seat.choices})
        self.assertNotIn(('deploy_front', ('149', '6', '160')), {(a.kind, a.args) for a in self.seat.choices})
        # all args are flat strings and there are no duplicate choices
        for a in self.seat.choices:
            self.assertTrue(all(isinstance(x, str) for x in a.args))
        keys = [(a.kind, a.args) for a in self.seat.choices]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertNotIn('Concatenate2(', b.code)

    def test_scan_skips_selected_supply_level(self):
        b = Bridge(sample_rows())
        with patch.object(mc, 'Deployment', FakeDeploy):
            mc.scan(b, Turn(), self.seat)
        supply = {a.args for a in self.seat.choices if a.kind == 'supply_priority'}
        self.assertIn(('149', 'low'), supply)
        self.assertNotIn(('149', 'medium'), supply)

    def test_scan_skips_borrow_labels_with_control_markup(self):
        rows = sample_rows() + [
            'mso_bs|149|任何友方\x15tooltippable_concept \x15tooltip:test\x15!\x15!|0|1']
        b = Bridge(rows)
        with patch.object(mc, 'Deployment', FakeDeploy):
            mc.scan(b, Turn(), self.seat)
        borrow = {a.args for a in self.seat.choices if a.kind == 'borrow_setting'}
        self.assertIn(('149', '志愿服役'), borrow)
        self.assertFalse(any('\x15' in value for _, value in borrow))

    def test_scan_guards_seat_and_day(self):
        b = Bridge(sample_rows())
        with patch.object(mc, 'Deployment', FakeDeploy):
            mc.scan(b, Turn(), self.seat)
        self.assertIn("TimeKeeper.GetCurrentDate.GetString", b.calls[0])
        self.assertIn("6月 1, 1836", b.calls[0])
        self.assertNotIn('ConstructionPanel.GetShipConstructions', b.calls[0])
        self.assertIn('Country.GetShipList.GetShipConstructions', b.calls[0])
        self.assertIn('Country.GetMilitaryFormationsFleet', b.calls[0])
        self.assertIn('MilitaryFormation.GetShipList.GetShipConstructions', b.calls[0])
        self.assertIn('ToString_int32(ShipConstruction.GetIndex)', b.calls[0])
        self.assertIn('ToString_int32(ShipConstruction.GetPlaceInQueue)', b.calls[0])

    def test_scan_emits_unique_addable_naval_areas_and_cleans_up(self):
        fleets = [
            {'id': '160', 'mission': '拦截', 'regions': ['北海'], 'capacity': 2},
            {'id': '161', 'mission': '封锁', 'regions': [], 'capacity': 3},
            {'id': '162', 'mission': None, 'regions': [], 'capacity': 2},
            {'id': '163', 'mission': '拦截', 'regions': ['地中海'], 'capacity': 1},
        ]
        observations = {
            '160': [
                'mi_nar_obs|英吉利海峡|xA|1|0|0|0|1|0|0',
                'mi_nar_obs|波罗的海|xB|1|0|0|0|1|0|0',
                'mi_nar_obs|红海|xC|1|0|0|0|1|0|0',
                'mi_nar_obs|北海|xExisting|1|0|0|0|1|0|0',
                'mi_nar_obs|地中海|xNo|0|0|0|0|1|0|0',
            ],
            '161': ['mi_nar_obs|波斯湾|xD|1|0|0|0|1|0|0'],
        }
        b = NavalScanBridge(naval_scan_overview(*fleets), fleets, observations)
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(b, Turn(), self.seat)

        areas = {(a.args[0], a.args[1])
                 for a in self.seat.choices if a.kind == 'naval_mission_area'}
        self.assertEqual(areas, {
            ('160', '英吉利海峡'), ('160', '波罗的海'), ('160', '红海'),
            ('161', '波斯湾'),
        })
        self.assertEqual(b.picked, ['160', '161'])
        self.assertEqual(b.panel_count, 2)
        self.assertEqual(b.selected, set())
        self.assertEqual(b.checked, set())
        self.assertIn('MilitaryFormation.Deselect', b.code)
        self.assertIn('mi_nar_uncheck_', b.code)
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)
        self.assertNotIn('mi_nar_act|', b.code)
        self.assertIn('game_speed', {a.kind for a in self.seat.choices})

    def test_scan_skips_duplicate_marker_names(self):
        fleets = [{'id': '160', 'mission': '拦截', 'regions': [], 'capacity': 2}]
        observations = [
            'mi_nar_obs|英吉利海峡|x1|1|0|0|0|1|0|0',
            'mi_nar_obs|英吉利海峡|x2|1|0|0|0|1|0|0',
            'mi_nar_obs|爱尔兰海|x3|1|0|0|0|1|0|0',
            'mi_nar_obs|爱尔兰海|x4|0|0|0|0|1|0|0',
            'mi_nar_obs|波罗的海|x5|1|0|0|0|1|0|0',
        ]
        b = NavalScanBridge(naval_scan_overview(*fleets), fleets, observations)
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(b, Turn(), self.seat)

        areas = {(a.args[0], a.args[1])
                 for a in self.seat.choices if a.kind == 'naval_mission_area'}
        self.assertEqual(areas, {('160', '波罗的海')})
        self.assertEqual(b.selected, set())
        self.assertEqual(b.checked, set())
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)

    def test_scan_preserves_other_checked_fleet_and_skips_ineligible_fleets(self):
        fleets = [
            {'id': '160', 'mission': '拦截', 'regions': [], 'capacity': 2},
            {'id': '161', 'mission': None, 'regions': [], 'capacity': 2, 'checked': True},
            {'id': '163', 'mission': '拦截', 'regions': ['地中海'], 'capacity': 1},
        ]
        b = NavalScanBridge(
            naval_scan_overview(*fleets), fleets,
            ['mi_nar_obs|英吉利海峡|x1|1|0|0|0|1|0|0'],
        )
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(b, Turn(), self.seat)

        self.assertEqual(
            {a.args for a in self.seat.choices if a.kind == 'naval_mission_area'}, set())
        self.assertEqual(b.picked, [])
        self.assertEqual(b.panel_count, 0)
        self.assertEqual(b.checked, {'161'})
        self.assertEqual(b.selected, set())
        self.assertNotIn('ToggleChecked', b.code)
        self.assertNotIn('MilitaryFormation.Deselect', b.code)
        self.assertIn('game_speed', {a.kind for a in self.seat.choices})

    def test_scan_preserves_user_check_and_cleans_added_selection(self):
        fleets = [
            {'id': '160', 'mission': '拦截', 'regions': [], 'capacity': 2, 'checked': True},
            {'id': '161', 'mission': '封锁', 'regions': [], 'capacity': 2},
        ]
        observations = {'160': ['mi_nar_obs|英吉利海峡|xA|1|0|0|0|1|0|0']}
        b = NavalScanBridge(naval_scan_overview(*fleets), fleets, observations)
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(b, Turn(), self.seat)

        areas = {(a.args[0], a.args[1])
                 for a in self.seat.choices if a.kind == 'naval_mission_area'}
        self.assertEqual(areas, {('160', '英吉利海峡')})
        self.assertEqual(b.checked, {'160'})
        self.assertEqual(b.selected, set())
        self.assertNotIn('mi_nar_uncheck_', b.code)
        self.assertIn('MilitaryFormation.Deselect', b.code)
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)

    def test_scan_skips_multi_fleet_selection(self):
        fleets = [
            {'id': '160', 'mission': '拦截', 'regions': [], 'capacity': 2, 'selected': True},
            {'id': '161', 'mission': '封锁', 'regions': [], 'capacity': 2, 'selected': True},
        ]
        observations = [
            'mi_nar_obs|英吉利海峡|xA|1|0|0|0|1|0|0',
        ]
        b = NavalScanBridge(naval_scan_overview(*fleets), fleets, observations)
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(b, Turn(), self.seat)

        self.assertEqual(
            {a.args for a in self.seat.choices if a.kind == 'naval_mission_area'}, set())
        self.assertEqual(b.panel_count, 0)
        self.assertEqual(b.selected, {'160', '161'})
        self.assertEqual(b.checked, set())
        self.assertNotIn('MilitaryFormation.Deselect', b.code)

    def test_scan_no_candidates_or_marker_failure_keeps_other_scan_choices(self):
        fleets = [{'id': '160', 'mission': '拦截', 'regions': [], 'capacity': 2}]
        no_add = NavalScanBridge(
            naval_scan_overview(*fleets), fleets,
            ['mi_nar_obs|英吉利海峡|xA|0|0|0|0|1|0|0'],
        )
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel',
                             side_effect=lambda name, anchor, body: body):
            mc.scan(no_add, Turn(), self.seat)
        self.assertNotIn('naval_mission_area', {a.kind for a in self.seat.choices})
        self.assertIn('game_speed', {a.kind for a in self.seat.choices})
        self.assertEqual(no_add.selected, set())
        self.assertEqual(no_add.checked, set())
        self.assertNotIn('naval_area_error', self.seat.status['military_controls'])

        self.seat = Seat('GBR', '1836.6.1', {}, [])
        failed = NavalScanBridge(naval_scan_overview(*fleets), fleets, [])
        with patch.object(mc, 'Deployment', FakeDeploy), \
                patch.object(mc, '_patched_panel', side_effect=RuntimeError('panel missing')):
            mc.scan(failed, Turn(), self.seat)
        self.assertNotIn('naval_mission_area', {a.kind for a in self.seat.choices})
        self.assertIn('game_speed', {a.kind for a in self.seat.choices})
        self.assertEqual(failed.selected, set())
        self.assertEqual(failed.checked, set())
        self.assertEqual(self.seat.status['military_controls']['naval_area_error'], 'panel missing')


class ExecuteTest(unittest.TestCase):
    def test_naval_mission_area_uses_live_marker_and_exact_region_add(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
        ])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: anchor + '\n' + body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertTrue(out['called'])
        self.assertTrue(out['verified'])
        self.assertTrue(out['added'])
        self.assertFalse(out['already_present'])
        self.assertEqual(out['added_regions'], ['英吉利海峡'])
        self.assertEqual(out['removed_regions'], [])
        self.assertEqual(out['before']['regions'], [])
        self.assertEqual(out['after']['regions'], ['英吉利海峡'])
        self.assertEqual(out['checked_at_call'], ['160'])
        self.assertIn('name = "sea_node_movement_marker"', b.code)
        self.assertIn('WouldAddSeaRegionToSelectedFleetMissions', b.code)
        self.assertIn(
            'SeaNodeMovementMarker.GetSeaNode.OnSelectedFleetsRightClick('
            'PdxGuiWidget.AccessSelf)', b.code)
        self.assertNotIn('OnEditMissionSeaRegionsClicked', b.code)
        self.assertIn('mi_nar_uncheck_0', b.code)

    def test_naval_mission_area_existing_region_is_not_reported_as_added(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False,
                                   target_regions=('英吉利海峡',)),
        ])
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertTrue(out['verified'])
        self.assertFalse(out['added'])
        self.assertTrue(out['already_present'])
        self.assertNotIn('m6_read|', b.code)
        self.assertNotIn('ToggleChecked', b.code)
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)

    def test_naval_mission_area_rejects_foreign_checked_fleet_before_ui(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False, other_checked=True),
        ])
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertFalse(out['added'])
        self.assertIn('another fleet is checked', out['detail'])
        self.assertNotIn('m6_read|', b.code)
        self.assertNotIn('ToggleChecked', b.code)

    def test_naval_mission_area_rejects_multi_fleet_selection(self):
        b = MarkerBridge(
            [fleet_mission_snapshot(target_selected=False)],
            selection=['m6_read|fleet|160|0|1', 'm6_read|fleet|161|0|1'],
        )
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertIn('not the unique requested fleet', out['detail'])
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)

    def test_naval_mission_area_rejects_wrong_fleet_and_other_fleet_change(self):
        wrong = MarkerBridge(
            [fleet_mission_snapshot(target_selected=False)],
            selection=['m6_read|fleet|161|0|1'],
        )
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                wrong, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertIn('not the unique requested fleet', out['detail'])
        self.assertNotIn('OnSelectedFleetsRightClick', wrong.code)

        changed = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(
                target_selected=True, target_checked=True,
                target_regions=('英吉利海峡',),
                other_regions=('北海', '波罗的海'),
            ),
            fleet_mission_snapshot(
                target_selected=True, target_checked=True,
                target_regions=('英吉利海峡',),
                other_regions=('北海', '波罗的海'),
            ),
        ])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                changed, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertTrue(out['called'])
        self.assertFalse(out['verified'])
        self.assertFalse(out['other_fleets_unchanged'])
        self.assertIn('another fleet mission changed', out['detail'])

        malformed = MarkerBridge([
            fleet_mission_snapshot(target_selected=False) + ['mi_nar_fleet|broken|row'],
        ])
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                malformed, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertIn('malformed rows', out['detail'])
        self.assertNotIn('m6_read|', malformed.code)

    def test_naval_mission_area_cleans_unexpected_second_checked_fleet(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   other_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   other_checked=True),
        ])
        with patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertIn('not the only checked formation', out['detail'])
        self.assertIn("EqualTo_string(MilitaryFormation.GetIDString,'160')", b.code)
        self.assertIn("EqualTo_string(MilitaryFormation.GetIDString,'161')", b.code)
        self.assertIn('mi_nar_uncheck_1', b.code)

    def test_naval_mission_area_rejects_wrong_region_or_missing_callback(self):
        wrong = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('北海',)),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('北海',)),
        ])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                wrong, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertTrue(out['called'])
        self.assertFalse(out['verified'])
        self.assertFalse(out['added'])
        self.assertEqual(out['added_regions'], ['北海'])

        silent = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
        ], actions=[])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                silent, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertFalse(out['added'])

    def test_naval_mission_area_rejects_ambiguous_marker_nodes(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False),
            fleet_mission_snapshot(target_selected=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
        ], observations=[
            'mi_nar_obs|英吉利海峡|xNODE1|1|0|0|0|1|0|0',
            'mi_nar_obs|英吉利海峡|xNODE2|1|0|0|0|1|0|0',
        ])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertFalse(out['called'])
        self.assertFalse(out['verified'])
        self.assertIn('multiple sea_node_movement_markers', out['detail'])
        self.assertNotIn('mi_nar_act|', b.code)
        self.assertNotIn('OnSelectedFleetsRightClick', b.code)

    def test_naval_mission_area_clears_preexisting_target_check(self):
        b = MarkerBridge([
            fleet_mission_snapshot(target_selected=False, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
            fleet_mission_snapshot(target_selected=True, target_checked=True,
                                   target_regions=('英吉利海峡',)),
        ])
        with patch.object(mc, '_patched_panel',
                          side_effect=lambda name, anchor, body: body), \
                patch.object(mc.time, 'sleep'):
            out = mc.execute(
                b, 'GBR', '1836.6.1',
                Action('naval_mission_area', ('160', '英吉利海峡')),
            )
        self.assertTrue(out['verified'])
        self.assertNotIn("name = mi_nar_check", b.code)
        self.assertIn('mi_nar_uncheck_0', b.code)

    def test_naval_mission_create_verified(self):
        before = sample_rows()
        after = edit(before, 'mso_f|161|', 'mso_f|161|第2舰队|' +
                     bits(1, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 0) + '|拦截|0|2|0|4|0|1')
        b = Bridge(before, ['mi_nmc|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('naval_mission_create', ('161', '拦截')))
        self.assertTrue(out['called'])
        self.assertTrue(out['verified'])
        self.assertIn('CreateNavalMission(NavalMissionType.AccessSelf)', b.calls[1])
        self.assertIn("EqualTo_string(MilitaryFormation.GetIDString,'161')", b.calls[1])
        self.assertIn("NavalMissionType.GetNameNoFormatting,'拦截'", b.calls[1])

    def test_naval_mission_create_unverified_when_state_unchanged(self):
        before = sample_rows()
        b = Bridge(before, ['mi_nmc|1'], before)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('naval_mission_create', ('161', '拦截')))
        self.assertTrue(out['called'])
        self.assertFalse(out['verified'])

    def test_naval_mission_stop(self):
        before = sample_rows()
        after = edit(before, 'mso_f|160|', 'mso_f|160|第1舰队|' +
                     bits(0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 1) + '|-|-|-|-|5|0|1')
        b = Bridge(before, ['mi_nmst|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('naval_mission_stop', ('160',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn('RemoveNavalMission', b.calls[1])

    def test_mob_option_toggle(self):
        before = sample_rows()
        after = edit(before, 'mso_mo|', 'mso_mo|149|Mobilization|征兵|0|1|0')
        b = Bridge(before, ['mi_mo|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1',
                         Action('mob_option', ('149', 'Mobilization', '征兵')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn('MobilizationOption.Toggle(MilitaryFormation.AccessSelf)', b.calls[1])

    def test_supply_priority(self):
        before = sample_rows()
        after = edit(before, 'mso_sp|149|low|', 'mso_sp|149|low|1|1')
        b = Bridge(before, ['mi_sp|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('supply_priority', ('149', 'low')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn("SelectSupplyPriority('low')", b.calls[1])

    def test_borrow_setting_clicks_and_verifies_selected(self):
        before = sample_rows()
        after = edit(before, 'mso_bs|149|志愿服役|', 'mso_bs|149|志愿服役|1|1')
        b = Bridge(before, ['mi_bs|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1',
                         Action('borrow_setting', ('149', '志愿服役')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['before'], {'selected': False})
        self.assertEqual(out['after'], {'selected': True})
        self.assertIn('MilitaryFormationBorrowSetting.OnClicked', b.calls[1])
        self.assertNotIn('Execute(MilitaryFormationBorrowSetting.GetBorrowingCommand)', b.calls[1])

    def test_game_speed(self):
        before = sample_rows()
        before = edit(before, 'mso_head|GBR|6月 1, 1836|3|',
                      'mso_head|GBR|6月 1, 1836|3|0|30|50|1|500|1|1')
        after = edit(before, 'mso_head|GBR|6月 1, 1836|3|',
                     'mso_head|GBR|6月 1, 1836|2|0|30|50|1|500|1|1')
        b = Bridge(before, ['mi_spd|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('game_speed', ('2',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn("TimeKeeper.SetGameSpeed('(int32)2')", b.calls[1])
        self.assertNotIn('Execute(TimeKeeper.SetGameSpeed', b.calls[1])

    def test_game_speed_paused_reports_observability_limit(self):
        before = sample_rows()
        b = Bridge(before, ['mi_spd|1'], before)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('game_speed', ('2',)))
        self.assertTrue(out['called'])
        self.assertIsNone(out['verified'])
        self.assertIn('paused', out['limitation'])

    def test_unit_type_default(self):
        before = sample_rows()
        after = edit(before, 'mso_ugp|149|g1|', 'mso_ugp|149|g1|Infantry|1|Artillery')
        b = Bridge(before, ['mi_ud|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1',
                         Action('unit_type_default', ('149', 'g1', 'Artillery')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn('GetSetDefaultUnitTypeCommand(CombatUnitType.Self)', b.calls[1])

    def test_commander_promote(self):
        before = sample_rows()
        after = edit(before, 'mso_ag|char1|',
                     'mso_ag|char1|约翰·科尔伯恩|110|149|第1军团|1|1|1|20|少将')
        b = Bridge(before, ['mi_cp_g|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('commander_promote', ('char1',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['before']['rank'], '上校')
        self.assertEqual(out['after']['rank'], '少将')
        self.assertIn('name = mi_cp_g_mark', b.calls[1])
        self.assertIn('name = mi_cp_g_do', b.calls[1])
        self.assertIn('Execute(Character.GetPromoteCommand)', b.calls[1])

    def test_commander_promote_accepts_rank_change_when_marker_lost(self):
        before = sample_rows()
        after = edit(before, 'mso_ag|char1|',
                     'mso_ag|char1|约翰·科尔伯恩|110|149|第1军团|1|1|1|20|少将')
        b = Bridge(before, [], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('commander_promote', ('char1',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['after']['rank'], '少将')

    def test_ship_cancel_reads_ship_list_independent_of_panel(self):
        before = sample_rows()
        after = [row for row in before if not row.startswith('mso_sc|')]
        b = Bridge(before, ['mi_sc|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('ship_cancel', ('0',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn('Country.GetShipList.GetShipConstructions', b.calls[1])
        self.assertIn("ShipConstruction.GetFleet.GetIDString,'160'", b.calls[1])

    def test_ship_cancel_verifies_when_survivor_reuses_index(self):
        before = sample_rows() + [
            'mso_sc|1|2|0|0|0|Transport|第1舰队|1|1|1|1|1|160']
        after = edit(sample_rows(), 'mso_sc|',
                     'mso_sc|0|1|0|0|0|Transport|第1舰队|1|1|1|1|1|160')
        b = Bridge(before, ['mi_sc|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1', Action('ship_cancel', ('0',)))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['after']['matching_before'], 1)
        self.assertEqual(out['after']['matching_after'], 0)

    def test_ship_move_verifies_reindexed_construction(self):
        before = edit(sample_rows(), 'mso_sc|',
                      'mso_sc|0|2|500|0|0|Fleet Frigate|第1舰队|1|1|1|1|1|160')
        after = edit(before, 'mso_sc|',
                     'mso_sc|4|1|500|0|0|Fleet Frigate|第1舰队|1|1|1|1|1|160')
        b = Bridge(before, ['mi_sm|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1',
                         Action('ship_move', ('0', 'top')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['before']['place'], 2)
        self.assertEqual(out['after']['place'], 1)

    def test_ship_flagship(self):
        before = sample_rows()
        after = edit(before, 'mso_sh|160|HMS Beagle|', 'mso_sh|160|HMS Beagle|1100|1|0|1|1|1|1|1')
        after = edit(after, 'mso_sh|160|HMS Victory|', 'mso_sh|160|HMS Victory|0000|1|0|1|1|1|1|1')
        b = Bridge(before, ['mi_ship|1'], after)
        out = mc.execute(b, 'GBR', '1836.6.1',
                         Action('ship_flagship', ('160', 'HMS Beagle')))
        self.assertTrue(out['called'] and out['verified'])
        self.assertIn('Ship.AssignAsFlagship', b.calls[1])

    def test_deploy_front_delegates_to_deployment(self):
        seen = {}

        class Dep:
            def __init__(self, bridge, tag, date):
                seen['args'] = (tag, date)

            def commit(self, army, front, fleet):
                seen['commit'] = (army, front, fleet)
                return {'submitted': True, 'arrived': True, 'before': {'id': army},
                        'status': {'id': army}, 'verdict': 'arrived'}

        with patch.object(mc, 'Deployment', Dep):
            out = mc.execute(Bridge(), 'GBR', '1836.6.1',
                             Action('deploy_front', ('149', '6', '160')))
        self.assertEqual(seen['commit'], ('149', '6', '160'))
        self.assertTrue(out['called'] and out['verified'])
        self.assertEqual(out['verdict'], 'arrived')

    def test_deploy_front_reports_check_failure_as_not_called(self):
        class Dep:
            def __init__(self, *a):
                pass

            def commit(self, army, front, fleet):
                raise ValueError('军团未动员或不可派往战线')

        with patch.object(mc, 'Deployment', Dep):
            out = mc.execute(Bridge(), 'GBR', '1836.6.1',
                             Action('deploy_front', ('149', '6', '160')))
        self.assertFalse(out['called'])
        self.assertIn('未动员', out['detail'])


class GroupTest(unittest.TestCase):
    def test_conflict_keys(self):
        self.assertEqual(mc.group(Action('naval_mission_stop', ('160',))),
                         mc.group(Action('naval_mission_create', ('160', '拦截'))))
        self.assertEqual(mc.group(Action('commander_promote', ('c1',))),
                         mc.group(Action('commander_unassign', ('c1',))))
        self.assertEqual(mc.group(Action('ship_flagship', ('160', 'A'))),
                         mc.group(Action('ship_unflagship', ('160', 'B'))))
        self.assertNotEqual(mc.group(Action('supply_priority', ('149', 'low'))),
                            mc.group(Action('supply_priority', ('150', 'low'))))
        self.assertEqual(mc.group(Action('game_speed', ('2',))), ('game_speed',))

    def test_every_kind_is_groupable_or_explicit(self):
        for kind in mc.KINDS:
            if kind in ('deploy_status',):
                continue
            args = ('1',) * 4
            self.assertIsNotNone(mc.group(Action(kind, args)), kind)


class ParseTest(unittest.TestCase):
    def test_round_trip_row_counts(self):
        d = ms.parse(sample_rows())
        self.assertEqual(len(d['groups']), 2)
        self.assertEqual(d['groups'][0]['selected_unit'], 'Line Infantry')
        self.assertIsNone(d['groups'][1]['selected_unit'])
        self.assertEqual(d['mobilization'][0]['option'], '征兵')
        self.assertEqual(d['shipyard']['state']['default_fleet_id'], '160')
        self.assertEqual(d['shipyard']['constructions'][0]['index'], 0)
        self.assertEqual(d['invasions'][0]['name'], '入侵1')

    def test_bad_row_is_recorded_not_crashing(self):
        rows = sample_rows() + ['mso_a|broken|row']
        d = ms.parse(rows)
        self.assertIn('army row', d['errors'])


if __name__ == '__main__':
    unittest.main()
