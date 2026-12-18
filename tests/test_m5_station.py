"""Offline checks for exact-selection formation station controls."""
from collections import deque
from types import SimpleNamespace
from unittest import TestCase

from bridge import formation_controls as fc
from bridge.actions import Action


def station_row(selection='1001;1002', state_id='12', state_name='约克',
                valid=True, no_sea=True, no_confirm=True):
    return '|'.join((
        'm5fs_target', selection, state_id, state_name,
        str(int(valid)), str(int(no_sea)), str(int(no_confirm)),
    ))


class Bridge:
    def __init__(self, *replies):
        self.replies = deque(replies)
        self.scripts = []

    def run(self, script, **_kwargs):
        self.scripts.append(script)
        return list(self.replies.popleft())


class StationTests(TestCase):
    def execute(self, replies, action=None, selection='1001;1002'):
        action = action or fc.formation_station(selection, '12', '约克')
        bridge = Bridge(*replies)
        result = fc.execute(bridge, 'GBR', '1836.6.1', action)
        return bridge, result

    def test_action_scan_and_group_keep_the_exact_selection(self):
        self.assertEqual(fc.KINDS, frozenset({'formation_station'}))
        action = fc.formation_station('1001;1002', '12', '约克')
        self.assertEqual(action.args, ('1001;1002', '12', '约克'))
        self.assertEqual(fc.group(action), ('formation_station', '1001;1002'))
        bridge = Bridge([
            'm5fs_scan|1001;1002|12|约克',
            'm5fs_scan||12|约克',
            'm5fs_scan|1001;1002|12|约克',
        ])
        seat = SimpleNamespace(tag='GBR', choices=[])
        fc.scan(bridge, SimpleNamespace(date='1836.6.1'), seat)
        self.assertEqual(
            [(a.kind, a.args) for a in seat.choices],
            [('formation_station', ('1001;1002', '12', '约克'))],
        )
        scan = bridge.scripts[0]
        self.assertIn('Country.AccessStates', scan)
        self.assertIn('GetSelectedFormationsList', scan)
        self.assertIn('IsValid(State.GetStationSelectedFormationsCommand)', scan)
        self.assertIn(
            'Not(State.RequiresNavalTransportForSelectedFormations)', scan)

    def test_execute_rechecks_and_reports_unverifiable_arrival(self):
        bridge, result = self.execute((
            [station_row()],
            ['m5fs_exec|1'],
        ))
        self.assertTrue(result['called'])
        self.assertIs(result['verified'], False)
        self.assertIsNone(result['rejected'])
        execute = bridge.scripts[1]
        self.assertIn("EqualTo_string(GetSelectedFormationsList,'1001;1002')",
                      execute)
        self.assertIn('Not(ShouldAskConfirmation(', execute)
        self.assertIn('Execute(State.GetStationSelectedFormationsCommand)',
                      execute)

    def test_rejects_empty_and_changed_selections_before_execute(self):
        bridge, result = self.execute(
            ([station_row(selection='')],), selection='')
        self.assertEqual(result['rejected'], 'empty_selection')
        self.assertEqual(len(bridge.scripts), 1)
        bridge, result = self.execute(
            ([station_row(selection='1001;1003')],))
        self.assertEqual(result['rejected'], 'selection_changed')
        self.assertFalse(result['called'])
        self.assertIs(result['verified'], False)
        self.assertEqual(len(bridge.scripts), 1)

    def test_rejects_confirmation_naval_transport_and_missing_state(self):
        cases = (
            (station_row(no_confirm=False), 'confirmation_required'),
            (station_row(no_sea=False), 'naval_transport_required'),
            (station_row(valid=False), 'invalid_command'),
        )
        for row, reason in cases:
            with self.subTest(reason=reason):
                bridge, result = self.execute(([row],))
                self.assertEqual(result['rejected'], reason)
                self.assertEqual(len(bridge.scripts), 1)
        _, result = self.execute(([],))
        self.assertEqual(result['rejected'], 'inaccessible_state')

    def test_execute_guard_refuses_a_race_or_late_confirmation(self):
        bridge, result = self.execute(([station_row()], []))
        self.assertFalse(result['called'])
        self.assertIs(result['verified'], False)
        self.assertEqual(result['rejected'], 'precondition_changed')
        self.assertIn('Not(ShouldAskConfirmation(', bridge.scripts[1])

    def test_group_ignores_other_kinds(self):
        self.assertIsNone(fc.group(Action('other', ())))
