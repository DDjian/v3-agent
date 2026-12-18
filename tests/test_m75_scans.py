"""Regression coverage for live M7 event and military scan failures."""
from unittest import TestCase

from bridge import event_identity, military_scans as ms


def invasion_row(flags='001', *, war='war', name='invasion', invader='FRA',
                 invaded='GBR', target='State', progress='500', prep='10',
                 defending='2', invading='1'):
    return '|'.join(('mso_wi', war, name, invader, invaded, target, progress,
                     prep, flags, defending, invading))


def defense_row(prefix, formation, *, valid, war='war', name='invasion',
                invader='FRA', invaded='GBR', target='State', progress='500',
                prep='10', flags='001'):
    return '|'.join((prefix, formation, war, name, invader, invaded, target,
                     progress, prep, flags, '1' if valid else '0'))


class EventLocationTest(TestCase):
    def test_queue_location_uses_const_safe_numeric_state_id(self):
        self.assertIn('ToString_int32(Event.GetState.GetID)', event_identity.LOCATION)
        self.assertNotIn('GetIDString', event_identity.LOCATION)
        row = {'id': 'test.3', 'days': 5, 'location': '42'}
        self.assertIn(event_identity.LOCATION, event_identity.matches(row))


class InvasionScanTest(TestCase):
    def test_invasion_row_has_no_missing_formation_context(self):
        code = ms.overview_body('PAUSED')
        start = code.index('name = mso_wi')
        end = code.index('\nstate =', start + 1)
        row = code[start:end]
        self.assertNotIn('MilitaryFormation.Self', row)
        self.assertIn('Invasion.GetNumDefendingArmies', row)
        self.assertIn('Invasion.GetNumInvadingArmies', row)

    def test_defense_eligibility_is_scanned_per_own_formation(self):
        code = ms.invasion_defense_body('PAUSED')
        self.assertIn('datamodel = "[AccessPlayer.GetMilitaryFormationsArmy]', code)
        self.assertIn('datamodel = "[AccessPlayer.GetMilitaryFormationsFleet]', code)
        self.assertIn('IsValid(Invasion.DeployArmyToDefend(MilitaryFormation.Self))', code)
        self.assertIn('IsValid(Invasion.DeployFleetToDefend(MilitaryFormation.Self))', code)

    def test_invasion_survives_without_any_own_formation_rows(self):
        parsed = ms.parse([invasion_row()])
        self.assertEqual(len(parsed['invasions']), 1)
        self.assertFalse(parsed['invasions'][0]['can_defend_army'])
        self.assertFalse(parsed['invasions'][0]['can_defend_fleet'])

    def test_defense_rows_aggregate_without_duplicating_the_invasion(self):
        rows = [
            invasion_row(),
            defense_row('mso_wda', '149', valid=False),
            defense_row('mso_wda', '150', valid=True),
            defense_row('mso_wdf', '161', valid=True),
            defense_row('mso_wdf', '162', valid=False),
            defense_row('mso_wda', '149', valid=True, name='other'),
        ]
        parsed = ms.parse(rows)
        self.assertEqual(len(parsed['invasions']), 1)
        self.assertTrue(parsed['invasions'][0]['valid'])
        self.assertTrue(parsed['invasions'][0]['can_defend_army'])
        self.assertTrue(parsed['invasions'][0]['can_defend_fleet'])

    def test_legacy_flag_layout_remains_supported(self):
        parsed = ms.parse([invasion_row(flags='00110')])
        self.assertTrue(parsed['invasions'][0]['valid'])
        self.assertTrue(parsed['invasions'][0]['can_defend_army'])
        self.assertFalse(parsed['invasions'][0]['can_defend_fleet'])


if __name__ == '__main__':
    import unittest
    unittest.main()
