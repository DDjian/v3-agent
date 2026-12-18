from unittest import TestCase
from unittest.mock import Mock, patch

from bridge import screen_controls as ui, formation_controls as fc, objective_controls as oc, wargoal_controls as wg
from bridge.actions import Action
from bridge.referee import Seat
from coach.cabinet import Cabinet

DATE = '1839.1.1'


class ControlsTest(TestCase):
    def test_screen_requires_readback_and_never_answers_events(self):
        b = Mock()
        b.run.side_effect = [['panel|politics', 'feed|2', 'toast|1'], ['hud_clear|1'], ['feed|0']]
        with patch.object(ui.config, 'GAME') as game:
            source = game.__truediv__.return_value.__truediv__.return_value
            source.read_text.return_value = 'name = "message_feed_widget"\nnotifications_toasts = {'
            result = ui.clear_screen(b, 'GBR', DATE)
        self.assertFalse(result['verified'])
        calls = b.run.call_args_list[1].args[0]
        self.assertIn('HideOpenEvent', calls)
        self.assertNotIn('EventOption.Select', calls)
        self.assertNotIn('Confirm(', calls)
        handlers = b.run.call_args_list[1].kwargs['panels']
        self.assertIn('MessageFeedHandler.MarkAllForDelete', handlers['ingame_hud.gui'])
        self.assertIn('ToastMessageHandler.DismissMessage', handlers['notifications.gui'])

    def test_rejects_other_formation_and_tracks_travel(self):
        b = Mock()
        action = fc.formation_station('army:41', '2', 'York')
        b.run.return_value = ['m6_pick|army:41', 'm6_read|army|42|0|1']
        self.assertFalse(fc.execute(b, 'GBR', DATE, action)['called'])
        b.run.assert_called_once()
        b.run.side_effect = [['m6_pick|army:41', 'm6_read|army|41|0|1'],
                             ['m5fs_target|army:41|2|York|1|1|1'], ['m5fs_exec|1'],
                             ['m6_read|army|41|1|0']]
        result = fc.execute(b, 'GBR', DATE, action)
        self.assertTrue(result['verified'])
        self.assertIsNone(result['arrived'])

    def test_new_tickets_and_duplicate_drafts(self):
        seat = Seat('GBR', DATE, {}, [])
        ui.scan(None, None, seat)
        seat.status['foreign_controls'] = {'diplomatic_plays': [dict(fingerprint='fp',initiator='GBR',target='FRA')]}
        rows = ['goal_draft|FRA|Paris']*2 + ['goal_draft|FRA|Orleans']
        with patch.object(wg, '_panel', side_effect=[['goal_type|Conquest'], rows]):
            wg.scan(None, Mock(date=DATE), seat)
        cabinet = Cabinet(seat.packet())
        self.assertEqual(cabinet.screen_clear(), 1)
        self.assertEqual(cabinet.wargoal_add('fp','Conquest','FRA','Orleans'), 2)
        self.assertEqual(len(seat.choices), 2)

    def test_objective_on_already_selected_army_requires_state_change(self):
        action = oc.strategic_objective('army:149', '10', 'Cadiz', True)
        picked = ['m6_read|army|149|1|1']
        before = ['m5obj_target|army:149|10|Cadiz|1|0|1']
        for after, expected in [(before, False), (['m5obj_target|army:149|10|Cadiz|0|1|1'], True)]:
            bridge = Mock()
            bridge.run.side_effect = [picked, before, ['m5obj_exec|1'], picked, after]
            result = oc.execute(bridge, 'GBR', DATE, action)
            self.assertTrue(result['called'])
            self.assertEqual(result['verified'], expected)

    def test_goal_receipt_alone_does_not_verify(self):
        action = Action('wargoal_add', ('fp','Demand','FRA','Payment'))
        with patch.object(wg, '_read_plays', return_value=[{'fingerprint':'fp'}]), \
             patch.object(wg, '_demands', return_value=[]), \
             patch.object(wg, '_panel', side_effect=[['goal_type|Demand'],['goal_draft|FRA|Payment'],['goal_added|1']]):
            self.assertFalse(wg.execute(None, 'GBR', DATE, action)['verified'])
