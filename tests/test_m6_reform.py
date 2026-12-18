import unittest
from unittest.mock import patch

from bridge.actions import Action
from bridge.referee import Seat
from bridge import reform_batch as draft
from coach.cabinet import Cabinet


class ReformBatchTest(unittest.TestCase):
    def setUp(self):
        self.seat = Seat('GBR', '1839.1.1', {}, [
            Action('party_stage', ('Tories',)), Action('party_unstage', ('Whigs',)),
            Action('interest_group_stage', ('Farmers',)), Action('interest_group_commit', (False,)),
            Action('interest_group_unstage', ('Farmers',)), Action('interest_group_reset', ())])

    def test_shared_draft_and_conflicts(self):
        c = Cabinet(self.seat.packet())
        ids = [c.party_stage('Tories'), c.party_unstage('Whigs'),
               c.interest_group_stage('Farmers'), c.interest_group_commit(False)]
        self.assertEqual(self.seat.select(ids), self.seat.choices[:4])
        for invalid in ([1, 4, 3], [3, 5], [1, 6]):
            with self.assertRaises(ValueError):
                self.seat.select(invalid)

    def run_draft(self, rows, after):
        with patch.object(draft, '_government_read', side_effect=[['Workers'], after]), \
             patch.object(draft, '_reform_run', return_value=rows) as panel, \
             patch.object(draft, '_close_reform_session'):
            results = draft.execute_draft(None, 'GBR', 1839, 1, dict(enumerate(self.seat.choices[:4])))
        panel.assert_called_once()
        body = panel.call_args.args[4]
        self.assertIn('StageParty(Party.AccessSelf)', body)
        self.assertIn('UnstageParty(Party.AccessSelf)', body)
        self.assertIn('StageInterestGroup(InterestGroup.AccessSelf)', body)
        self.assertIn('Not(ShouldAskConfirmation(ReformGovernment.Confirm))', body)
        return results

    def test_commit_is_verified_against_closed_panel(self):
        rows = ['draft_edit|0', 'draft_edit|1', 'draft_edit|2', 'draft_Party|Tories',
                'draft_InterestGroup|Farmers', 'draft_seen|1', 'draft_commit|1']
        self.assertTrue(all(r['verified'] for r in self.run_draft(rows, ['Farmers']).values()))
        self.assertFalse(self.run_draft(rows, ['Workers'])[3]['verified'])
        self.assertFalse(self.run_draft(rows[:1], ['Workers'])[3]['called'])
