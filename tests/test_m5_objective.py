"""Offline checks for selected-formation strategic objective controls."""
from collections import deque
from types import SimpleNamespace
from unittest import TestCase

from bridge import objective_controls as oc
from bridge.actions import Action


def target_row(selection='1001;1002', state_id='12', state_name='约克',
               can_set=True, can_cancel=False, valid=True):
    return '|'.join((
        'm5obj_target', selection, state_id, state_name,
        str(int(can_set)), str(int(can_cancel)), str(int(valid)),
    ))


class Bridge:
    def __init__(self, *replies):
        self.replies = deque(replies)
        self.scripts = []

    def run(self, script, **_kwargs):
        self.scripts.append(script)
        return list(self.replies.popleft())


class ObjectiveTests(TestCase):
    def execute(self, replies, action=None, selection='1001;1002'):
        action = action or oc.strategic_objective(selection, '12', '约克', True)
        bridge = Bridge(*replies)
        result = oc.execute(bridge, 'GBR', '1836.6.1', action)
        return bridge, result

    def test_scan_offers_only_currently_allowed_directions(self):
        self.assertEqual(oc.KINDS, frozenset({'strategic_objective'}))
        action = oc.strategic_objective('1001;1002', '12', '约克', True)
        self.assertEqual(action.args, ('1001;1002', '12', '约克', True))
        self.assertEqual(oc.group(action),
                         ('strategic_objective', '1001;1002'))
        bridge = Bridge([
            'm5obj_scan|1001;1002|12|约克|1|0|1',
            'm5obj_scan|1001;1002|12|约克|0|1|1',
            'm5obj_scan|1001;1002|13|兰开夏|1|0|0',
            'm5obj_scan||12|约克|1|1|1',
        ])
        seat = SimpleNamespace(tag='GBR', choices=[])
        oc.scan(bridge, SimpleNamespace(date='1836.6.1'), seat)
        self.assertEqual(
            [(a.kind, a.args) for a in seat.choices],
            [
                ('strategic_objective', ('1001;1002', '12', '约克', False)),
                ('strategic_objective', ('1001;1002', '12', '约克', True)),
            ],
        )
        scan = bridge.scripts[0]
        self.assertIn('Country.AccessStates', scan)
        self.assertIn('datacontext = "[WarParticipant.GetCountry]"', scan)
        self.assertNotIn("WarParticipant.GetCountry.AccessStates", scan)
        self.assertIn("WarParticipant.GetCountry.IsAtWarWith(GetPlayer.Self)", scan)
        self.assertIn('GetSelectedFormationsList', scan)
        self.assertIn('HasValidSelectedFormationsToSetStrategicObjective(State.Self)', scan)
        self.assertIn('HasValidSelectedFormationsToCancelStrategicObjective(State.Self)', scan)
        self.assertIn('IsValid(SetStrategicObjectiveForSelectedFormations(State.Self))', scan)

    def test_duplicate_war_participant_state_is_not_executed(self):
        bridge, result = self.execute(([target_row(), target_row()],))
        self.assertFalse(result["called"])
        self.assertEqual(len(bridge.scripts), 1)

    def test_set_rechecks_then_verifies_reverse_availability(self):
        bridge, result = self.execute((
            [target_row()],
            ['m5obj_exec|1'],
            [target_row(can_set=False, can_cancel=True)],
        ))
        self.assertTrue(result['called'])
        self.assertTrue(result['verified'])
        self.assertTrue(result['reverse_available'])
        self.assertIsNone(result['rejected'])
        execute = bridge.scripts[1]
        self.assertIn("EqualTo_string(GetSelectedFormationsList,'1001;1002')",
                      execute)
        self.assertIn("EqualTo_string(State.GetIDString,'12')", execute)
        self.assertIn("EqualTo_string(State.GetNameNoFormatting,'约克')", execute)
        self.assertIn('HasValidSelectedFormationsToSetStrategicObjective(State.Self)',
                      execute)
        self.assertIn('IsValid(SetStrategicObjectiveForSelectedFormations(State.Self))',
                      execute)
        self.assertIn('Execute(SetStrategicObjectiveForSelectedFormations(State.Self))',
                      execute)

    def test_cancel_uses_cancel_availability_and_set_for_readback(self):
        bridge, result = self.execute((
            [target_row(can_set=False, can_cancel=True)],
            ['m5obj_exec|1'],
            [target_row(can_set=True, can_cancel=False)],
        ), action=oc.strategic_objective('1001;1002', '12', '约克', False))
        self.assertIs(result['desired'], False)
        self.assertTrue(result['called'])
        self.assertTrue(result['verified'])
        self.assertTrue(result['reverse_available'])
        self.assertIn('HasValidSelectedFormationsToCancelStrategicObjective(State.Self)',
                      bridge.scripts[1])

    def test_readback_missing_reverse_availability_is_unverified(self):
        _, result = self.execute((
            [target_row()],
            ['m5obj_exec|1'],
            [target_row()],
        ))
        self.assertTrue(result['called'])
        self.assertFalse(result['reverse_available'])
        self.assertIs(result['verified'], False)

    def test_rejects_changed_selection_wrong_direction_and_invalid_command(self):
        bridge, result = self.execute(
            ([target_row(selection='1001;1003')],),
        )
        self.assertEqual(result['rejected'], 'selection_changed')
        self.assertEqual(len(bridge.scripts), 1)
        bridge, result = self.execute(
            ([target_row(can_set=False, can_cancel=True)],),
        )
        self.assertEqual(result['rejected'], 'set_not_available')
        self.assertEqual(len(bridge.scripts), 1)
        bridge, result = self.execute(([target_row(valid=False)],))
        self.assertEqual(result['rejected'], 'invalid_command')
        self.assertEqual(len(bridge.scripts), 1)
        _, result = self.execute(([],))
        self.assertEqual(result['rejected'], 'inaccessible_state')

    def test_execute_guard_refuses_a_race(self):
        bridge, result = self.execute(([target_row()], []))
        self.assertFalse(result['called'])
        self.assertIs(result['verified'], False)
        self.assertEqual(result['rejected'], 'precondition_changed')
        self.assertEqual(len(bridge.scripts), 2)

    def test_group_ignores_other_kinds(self):
        self.assertIsNone(oc.group(Action('other', ())))
