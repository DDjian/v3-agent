import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bridge import deployment as dep
from bridge import navigation as nav


class Bridge:
    """Scripted GUI batches: report=True consumes one read result, UI calls return []."""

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


def roster(interaction=False, seat='1', fronts=None, fleet_available='1'):
    if fronts is None:
        fronts = [('6', '印度洋领地前线'), ('7', '西印度群岛前线')]
    rows = [f'head|{seat}|0|0|{int(interaction)}0000', 'sizes|1|2|1',
            f'war|3|4|1836年5月6日|{len(fronts)}']
    rows += [f'front|3|4|{fid}|{name}' for fid, name in fronts]
    rows += ['army|149|001|第1军团', f'fleet|160|00{fleet_available}|第1舰队',
             'fleet|161|001|第2舰队']
    return rows


def army_state(flags='1100000', cur=('-', '-'), tgt=('-', '-'), days='-', label='-', aid='149'):
    return [f'ast1|{aid}|第1军团|{flags}',
            f'ast2|{cur[0]}|{cur[1]}|{tgt[0]}|{tgt[1]}',
            f'ast3|{days}|{label}']


def panel(index='0', fid='6', bits='101'):
    return [f'seen|{index}|{fid}', f'opt|{index}|{bits}']


def planner(aid='149', front='1', selected='0', count='2', name='印度洋领地前线',
            chosen=None, fleets=(('160', '11'), ('161', '11'))):
    rows = [f'planner|{aid}|{front}{selected}|{count}|{name}']
    rows += [f'cand|{fid}|{bits}|舰队{fid}' for fid, bits in fleets]
    if chosen:
        rows.append(f'chosen|{chosen[0]}|{chosen[1]}')
    return rows


TOOLTIP_NAME = '\x15tooltippable_name \x15tooltip:dw_1024131813,CgAAAA==,DATA_FRONT_NAME_TOOLTIP,FrontTooltip 上安达卢西亚前线\x15!\x15!'


class DeploymentTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(nav.config, 'GAME', root))
        self.enterContext(patch('bridge.engine.TAGS', ['GBR']))
        (root / 'gui').mkdir()
        (root / 'gui' / nav.LIST).write_text(
            'widget = {\nname = "military_formation_deploy_map_list_panel"\n}', encoding='utf-8')
        (root / 'gui' / nav.PLANNER).write_text(
            'widget = {\nname = "transport_planner_popup"\n}', encoding='utf-8')
        (root / 'gui' / nav.MARKERS).write_text(
            'widget = {\ndatacontext = "[FrontMovementMarker.GetFront]"\n}', encoding='utf-8')

    def deployment(self, bridge):
        return dep.Deployment(bridge, 'GBR', '1836.5.6')

    def test_discover_only_reads(self):
        b = Bridge(roster())
        out = self.deployment(b).discover()
        self.assertEqual([army['id'] for army in out['armies']], ['149'])
        self.assertEqual([fleet['id'] for fleet in out['fleets']], ['160', '161'])
        self.assertEqual({front['id']: front['name'] for front in out['fronts']},
                         {'6': '印度洋领地前线', '7': '西印度群岛前线'})
        self.assertEqual(len(b.calls), 1)
        self.assertIn('TimeKeeper.GetCurrentDate.GetString', b.code)

    def test_commit_runs_the_proven_sea_path(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(selected='1', chosen=('160', '1010')),
            roster() + army_state('1010100'),
        )
        out = self.deployment(b).commit('149', '6', '160')
        self.assertTrue(out['submitted'])
        self.assertEqual(out['route'], {'index': 0, 'enabled': True, 'can_travel': False,
                                        'requires_naval_transport': True})
        self.assertEqual(out['selected'], {'fleet': '160', 'start_valid': True, 'confirmation': False})
        self.assertEqual(out['verdict'], 'in_transit')
        self.assertFalse(out['arrived'])
        code = b.code
        for needle in ('MilitaryFormation.OnDeployToFrontClicked', 'MapListOption.OnClick',
                       'TransportPlannerPopup.OnSelectedFleet(MilitaryFormation.AccessSelf)',
                       'Execute(TransportPlannerPopup.StartTransport)',
                       'PopupManager.HideTransportPlannerPopup'):
            self.assertIn(needle, code)
        self.assertNotIn('MilitaryFormation.Select', code)
        self.assertNotIn('MilitaryFormation.ToggleSelected', code)
        self.assertNotIn('Concatenate2(', code)
        self.assertIn('Concatenate(', code)

    def test_dp_start_gate_binds_army_fleet_and_front_target(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(selected='1', chosen=('160', '1010')),
            roster() + army_state('1010100'),
        )
        self.deployment(b).commit('149', '6', '160')
        start = next(call for call in b.calls if 'name = dp_start' in call)
        for needle in ("EqualTo_string(TransportPlannerPopup.GetArmyFormation.GetIDString,'149')",
                       "EqualTo_string(TransportPlannerPopup.GetSelectedFleet.GetIDString,'160')",
                       'TransportPlannerPopup.HasSelectedFleet',
                       'TransportPlannerPopup.HasFrontTarget'):
            self.assertIn(needle, start)
        self.assertNotIn('印度洋领地前线', start)
        fleet = next(call for call in b.calls if 'name = dp_fleet' in call)
        self.assertIn("EqualTo_string(TransportPlannerPopup.GetArmyFormation.GetIDString,'149')", fleet)
        hide = next(call for call in b.calls if 'name = dp_hide' in call)
        self.assertIn("EqualTo_string(TransportPlannerPopup.GetArmyFormation.GetIDString,'149')", hide)

    def test_planner_tooltip_name_is_unwrapped_for_strict_match(self):
        fronts = [('6', '上安达卢西亚前线'), ('7', '西印度群岛前线')]
        b = Bridge(
            roster(fronts=fronts) + army_state(),
            roster(interaction=True, fronts=fronts) + panel(),
            roster(interaction=True, fronts=fronts) + planner(name=TOOLTIP_NAME),
            roster(interaction=True, fronts=fronts) + planner(name=TOOLTIP_NAME, selected='1',
                                                             chosen=('160', '1010')),
            roster(fronts=fronts) + army_state('1010100'),
        )
        out = self.deployment(b).commit('149', '6', '160')
        self.assertTrue(out['submitted'])
        self.assertEqual(out['planner']['target_name'], '上安达卢西亚前线')
        self.assertNotIn('\x15', b.code)

    def test_planner_candidate_description_keeps_every_character(self):
        rows = {'planner': [['149', '10', '2', '印度洋领地前线']],
                'cand': [['160', '11', '舰队160'], ['161', '11', '舰', '队161']],
                'chosen': []}
        snap = {'units': {'149': {'kind': 'army'}, '160': {'kind': 'fleet'}, '161': {'kind': 'fleet'}}}
        out = dep._read_planner(rows, snap, '149')
        self.assertEqual(out['candidates']['160']['description'], '舰队160')
        self.assertEqual(out['candidates']['161']['description'], '舰|队161')

    def test_selected_planner_must_keep_front_target(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(front='0', selected='1', chosen=('160', '1010')),
            planner(front='0', selected='1', chosen=('160', '1010')),
            roster(),
        )
        with self.assertRaisesRegex(ValueError, '失去战线目标'):
            self.deployment(b).commit('149', '6', '160')
        self.assertNotIn('Execute(TransportPlannerPopup.StartTransport)', b.code)
        self.assertIn('PopupManager.HideTransportPlannerPopup', b.code)

    def test_foreign_army_readback_is_rejected(self):
        b = Bridge(roster() + army_state(aid='150'))
        with self.assertRaisesRegex(ValueError, '与请求不符'):
            self.deployment(b).status('149', '6')
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(selected='1', chosen=('160', '1010')),
            roster() + army_state('1010100', aid='150'),
        )
        with self.assertRaisesRegex(ValueError, 'StartTransport 后军团回执与请求不符'):
            self.deployment(b).commit('149', '6', '160')

    def test_awaiting_transport_is_not_arrived(self):
        b = Bridge(roster() + army_state('1101011', cur=('6', '印度洋领地前线'),
                                         tgt=('6', '印度洋领地前线')))
        out = self.deployment(b).status('149', '6')
        self.assertEqual(out['verdict'], 'awaiting_transport')
        self.assertFalse(out['arrived'])

    def test_preview_failure_closes_planner_before_raising(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(name='西印度群岛前线'),
            planner(name='西印度群岛前线'),
            roster(),
        )
        with self.assertRaisesRegex(ValueError, '目标与指定战线不符'):
            self.deployment(b).preview('149', '6', '160')
        self.assertIn('PopupManager.HideTransportPlannerPopup', b.code)
        self.assertNotIn('Execute(TransportPlannerPopup.StartTransport)', b.code)

    def test_preview_stops_before_execute_and_restores(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(selected='1', chosen=('160', '1010')),
            planner(selected='1', chosen=('160', '1010')),
            roster(),
        )
        out = self.deployment(b).preview('149', '6', '160')
        self.assertFalse(out['submitted'])
        self.assertTrue(out['ready'])
        self.assertTrue(out['closed'])
        self.assertNotIn('Execute(TransportPlannerPopup.StartTransport)', b.code)
        self.assertIn('PopupManager.HideTransportPlannerPopup', b.code)

    def test_selected_receipt_mismatch_is_rejected_and_cleaned(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(),
            roster(interaction=True) + planner(selected='1', chosen=('161', '1010')),
            planner(selected='1', chosen=('161', '1010')),
            roster(),
        )
        with self.assertRaisesRegex(ValueError, '选中舰队回执不符'):
            self.deployment(b).commit('149', '6', '160')
        self.assertNotIn('Execute(TransportPlannerPopup.StartTransport)', b.code)
        self.assertIn('GetArmyFormation.GetIDString', b.code)
        self.assertIn('PopupManager.HideTransportPlannerPopup', b.code)

    def test_same_name_fronts_are_rejected(self):
        b = Bridge(roster(fronts=[('6', '同名前线'), ('7', '同名前线')]) + army_state())
        with self.assertRaisesRegex(ValueError, '同名战线'):
            self.deployment(b).commit('149', '6', '160')
        self.assertEqual(len(b.calls), 1)

    def test_unavailable_army_and_fleet_are_rejected(self):
        b = Bridge(roster() + army_state('1010100'))
        with self.assertRaisesRegex(ValueError, '在途'):
            self.deployment(b).commit('149', '6', '160')
        b = Bridge(roster() + army_state('0100000'))
        with self.assertRaisesRegex(ValueError, '未动员'):
            self.deployment(b).commit('149', '6', '160')
        b = Bridge(roster(fleet_available='0') + army_state())
        with self.assertRaisesRegex(ValueError, '舰队已有任务'):
            self.deployment(b).commit('149', '6', '160')

    def test_wrong_planner_target_is_rejected(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(),
            roster(interaction=True) + planner(name='西印度群岛前线'),
            planner(name='西印度群岛前线'),
            roster(),
        )
        with self.assertRaisesRegex(ValueError, '目标与指定战线不符'):
            self.deployment(b).commit('149', '6', '160')

    def test_seat_change_is_rejected(self):
        b = Bridge(roster() + army_state(), roster(seat='2', interaction=True) + panel())
        with self.assertRaisesRegex(ValueError, '本席席位已变'):
            self.deployment(b).commit('149', '6', '160')

    def test_cleanup_does_not_close_a_foreign_panel(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + ['seen|0|7', 'opt|0|101'],
            roster(interaction=True) + ['seen|0|7', 'opt|0|101'],
        )
        with self.assertRaisesRegex(ValueError, '没有唯一指定'):
            self.deployment(b).commit('149', '6', '160')
        self.assertNotIn('MapListPanelManager.CloseCurrentPanel', b.code)

    def test_own_list_panel_cleanup_uses_reset(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + panel(bits='001'),
            roster(interaction=True) + panel(bits='001'),
            roster(),
        )
        with self.assertRaisesRegex(ValueError, '不可选择'):
            self.deployment(b).commit('149', '6', '160')
        self.assertIn('MapListPanelManager.CloseCurrentPanel', b.code)
        self.assertIn('MapListPanelManager.ResetActiveMapInteraction', b.code)
        self.assertIn('MapListPanelManager.HasCurrentInteraction', b.code)

    def test_status_separates_sent_from_arrived(self):
        b = Bridge(roster() + army_state('1010100'))
        out = self.deployment(b).status('149', '6')
        self.assertEqual(out['verdict'], 'in_transit')
        self.assertFalse(out['arrived'])
        self.assertIsNone(out['current_front'])

        b = Bridge(roster() + army_state('1100011', cur=('6', '印度洋领地前线'),
                                         tgt=('6', '印度洋领地前线')))
        out = self.deployment(b).status('149', '6')
        self.assertEqual(out['verdict'], 'arrived')
        self.assertTrue(out['arrived'])

        b = Bridge(roster() + army_state('1100011', cur=('7', '西印度群岛前线'),
                                         tgt=('7', '西印度群岛前线')))
        out = self.deployment(b).status('149', '6')
        self.assertEqual(out['verdict'], 'other_front')
        self.assertFalse(out['arrived'])

        b = Bridge(roster() + army_state('1101000'))
        self.assertEqual(self.deployment(b).status('149', '6')['verdict'], 'awaiting_transport')

    def test_reassignment_clears_arrival_claim(self):
        # 9.20: after arriving at 6 the army is sent on to 10; the readback is being=true with no fronts.
        b = Bridge(roster() + army_state('1010100'))
        out = self.deployment(b).status('149', '10')
        self.assertEqual(out['verdict'], 'in_transit')
        self.assertFalse(out['arrived'])
        b = Bridge(roster() + army_state('1100011', cur=('6', '印度洋领地前线'), tgt=('6', '印度洋领地前线')))
        out = self.deployment(b).status('149', '10')
        self.assertEqual(out['verdict'], 'other_front')
        self.assertFalse(out['arrived'])

    def test_duplicate_option_and_missing_front(self):
        b = Bridge(
            roster() + army_state(),
            roster(interaction=True) + ['seen|0|6', 'seen|1|6', 'opt|0|101'],
        )
        with self.assertRaisesRegex(ValueError, '没有唯一指定'):
            self.deployment(b).commit('149', '6', '160')
        b = Bridge(roster() + army_state())
        with self.assertRaisesRegex(ValueError, '不在本席参战列表'):
            self.deployment(b).commit('149', '9', '160')


if __name__ == '__main__':
    unittest.main()
