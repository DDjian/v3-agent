import unittest

from bridge import command_controls as cc
from bridge.actions import Action


class Bridge:
    def __init__(self, *batches):
        self.batches = list(batches)
        self.calls = []

    def run(self, body, *, guard=None, **kwargs):
        self.calls.append((body, guard))
        if not self.batches:
            raise AssertionError('unexpected bridge batch')
        return self.batches.pop(0)

    @property
    def code(self):
        return '\n'.join(body for body, _ in self.calls)


class Turn:
    date = '1836.6.1'


class Seat:
    tag = 'GBR'

    def __init__(self):
        self.choices = []


def read_row(char_id, current, following, prefix='m5co_rg'):
    return '|'.join((prefix, char_id, current, following))


class CommandControlsTest(unittest.TestCase):
    def test_scan_builds_choices_from_valid_assigned_commander_orders(self):
        rows = [
            'm5co_sg|g1|Advance|Defend|Defend',
            'm5co_sg|g1|Defend|Defend|-',
            'm5co_sa|a1|Blockade|Patrol|Patrol',
        ]
        b = Bridge(rows)
        seat = Seat()

        cc.scan(b, Turn(), seat)

        self.assertEqual(
            seat.choices,
            [
                Action('commander_order', ('a1', 'Blockade')),
                Action('commander_order', ('g1', 'Advance')),
            ],
        )
        code = b.code
        for fragment in (
            'Country.GetAssignedGenerals', 'Country.GetAssignedAdmirals',
            'Character.AccessOrders', 'CommanderOrderType.GetNameNoFormatting',
            cc._VALID_ORDER,
        ):
            self.assertIn(fragment, code)

    def test_execute_uses_native_selection_and_independent_current_next_reads(self):
        b = Bridge(
            [read_row('g1', 'Defend', 'Defend')],
            ['m5co_xg|1'],
            [read_row('g1', 'Advance', 'Advance')],
        )

        result = cc.execute(
            b, 'GBR', '1836.6.1', cc.commander_order('g1', 'Advance')
        )

        self.assertTrue(result['called'])
        self.assertTrue(result['verified'])
        self.assertEqual(result['before'], {'current': 'Defend', 'next': 'Defend'})
        self.assertEqual(result['after'], {'current': 'Advance', 'next': 'Advance'})
        self.assertEqual(len(b.calls), 3)
        read_code = b.calls[0][0]
        self.assertIn("Concatenate(Character.GetIDString,", read_code.replace(" ", ""))
        execute_code = b.calls[1][0]
        self.assertIn('Character.GetOrderType.GetNameNoFormatting', read_code)
        self.assertIn('Character.GetNextOrderType.GetNameNoFormatting', read_code)
        self.assertNotIn('Character.AccessOrders', read_code)
        self.assertIn('Country.GetAssignedGenerals', execute_code)
        self.assertIn('Country.GetAssignedAdmirals', execute_code)
        self.assertIn('Character.AccessOrders', execute_code)
        self.assertIn(
            "EqualTo_string(CommanderOrderType.GetNameNoFormatting,'Advance')", execute_code
        )
        self.assertIn(cc._VALID_ORDER, execute_code)
        self.assertIn(cc._ORDER_EXEC, execute_code)

    def test_missing_dispatch_marker_cannot_count_as_verified(self):
        b = Bridge(
            [read_row('g1', 'Defend', 'Defend')],
            [],
            [read_row('g1', 'Advance', 'Advance')],
        )

        result = cc.execute(
            b, 'GBR', '1836.6.1', cc.commander_order('g1', 'Advance')
        )

        self.assertFalse(result['called'])
        self.assertFalse(result['verified'])

    def test_unchanged_independent_read_cannot_count_as_verified(self):
        b = Bridge(
            [read_row('g1', 'Defend', 'Defend')],
            ['m5co_xg|1'],
            [read_row('g1', 'Defend', 'Defend')],
        )

        result = cc.execute(
            b, 'GBR', '1836.6.1', cc.commander_order('g1', 'Advance')
        )

        self.assertTrue(result['called'])
        self.assertFalse(result['verified'])

    def test_command_shares_character_conflict_group(self):
        action = cc.commander_order('g1', 'Advance')

        self.assertIn(action.kind, cc.KINDS)
        self.assertEqual(cc.group(action), ('commander', 'g1'))


if __name__ == '__main__':
    unittest.main()
