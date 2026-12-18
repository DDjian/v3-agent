"""Offline event queues, ballot replays and GUI source generation. No game required."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from bridge import config, eventdesk as desk, forms, monitor
from bridge.referee import Seat, append_events
from coach import _reply


def row(pos=0, location='42', days=5, **more):
    return dict(seat='GBR', id='test.3', days=days, category='none', position=pos,
                location=location, expiry='6月 6, 1836', title='示例', **more)


def raw(event):
    return '|'.join([event['id'],str(event['days']),'@'+event['category'],str(event['position']),
                     event['location'],event['expiry'],event['title']])


def snap(*events):
    return dict(date='6月 1, 1836', tick='1', local='1', drafts=[], events=list(events))


def monthly(*events):
    seat=Seat('GBR','1836.6.1',{},[])
    data=defaultdict(list,pending=list(map(raw,events)),event=['test.3|0|确认'])
    append_events(seat.status,seat.choices,data,seat.date)
    return seat


class EventIdentity(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        game=patch.object(config,'GAME',self.path)
        game.start()
        self.addCleanup(game.stop)
        (self.path/'gui').mkdir()
        (self.path/'gui/eventwindow.gui').write_text(
            'datamodel = "[EventWindow.GetOptions]" spacing = 5 item = { container = { } }','utf8')
        self.a,self.b=row(),row(1,'68')
        self.s=monthly(self.a,self.b)
        self.now=snap(self.a,self.b)
        self.bridge=Mock()
        self.view=['GBR|pending|'+raw(self.a),'GBR|event|test.3|0|确认']

    def test_duplicate_due_items_do_not_collapse_or_force_a_monthly_deferral(self):
        seat=monthly(self.a,row(1,'68',40))
        events=seat.status['events']
        self.assertEqual([(e['days'],e['due']) for e in events],[(5,True),(40,False)])
        self.assertTrue(all(e['separate_review'] for e in events))
        self.assertEqual(seat.choices,[])
        self.assertEqual(seat.select([]),[])
        self.assertEqual(_reply({'picks':[]},{},seat.status)['chosen'],[])
        self.assertFalse(desk.reviewed({'GBR':seat},{'picks':{'GBR':[]}},self.path)['GBR'])
        with self.assertRaises(ValueError):
            monthly(self.a).select([])

    def test_one_deferral_only_covers_the_original_matching_row(self):
        known=desk.reviewed({'GBR':monthly(self.a)},{'picks':{'GBR':[2]}},self.path)
        old=dict(self.a,position=1,days=3)
        new=dict(self.b,position=0,days=3)
        foreign=dict(old,seat='FRA')
        self.assertEqual(desk.unreviewed([new,old,foreign],known,'1836.6.3'),[new,foreign])
        early=dict(old,days=1)
        self.assertEqual(desk.unreviewed([early],known,'1836.6.3'),[early])
        self.assertEqual(desk.unreviewed([old],known,'1836.6.3'),[old])

    def test_census_and_live_watch_bind_slot_deadline_location_and_category(self):
        lines=['local|1','date|6月 1, 1836','tick|1','DN|GBR|1','D|GBR|3|1']
        lines+=['N|GBR|'+c+'|'+str(int(c=='none')) for c in monitor.CATEGORIES]
        self.bridge.run.return_value=lines+['E|GBR|none|'+raw(self.a)]
        now=monitor.census(self.bridge,1836,6)
        self.assertEqual(now['drafts'],[{'seat':'GBR','from':3,'to':1}])
        self.assertEqual(now['events'],[dict(self.a,watch_title='示例')])
        code=monitor.watch_body(1836,6,{'GBR':now['events']},'flag')
        for text in ('GetDataModelSize','GetIndexInDataModel','ToString_int32(Event.GetState.GetID)','GetCurrentDateWithDiff'):
            self.assertIn(text,code)
        self.assertEqual(code.count('test.3'),1)
        self.assertNotIn('test.3',monitor.watch_body(1836,6,{'GBR':{'test.3'}},'flag'))
        self.bridge.run.return_value=lines+['E|GBR|none|'+raw(self.b)]
        with self.assertRaisesRegex(RuntimeError,'positions'):
            monitor.census(self.bridge,1836,6)

    def test_indistinguishable_windows_or_changed_slots_never_issue(self):
        twin=dict(self.a,position=1)
        with self.assertRaisesRegex(RuntimeError,'uniquely'):
            desk.handle_one(self.bridge,1836,6,self.path,self.s,self.a,snap(self.a,twin))
        self.bridge.run.assert_not_called()
        self.bridge.run.return_value=self.view
        self.assertFalse(desk.handle_one(self.bridge,1836,6,self.path,self.s,self.a,self.now))
        shifted=dict(self.a,position=1)
        with self.assertRaisesRegex(RuntimeError,'queue changed'):
            desk.handle_one(self.bridge,1836,6,self.path,self.s,shifted,snap(shifted,dict(self.b,position=0)))
        self.bridge.run.return_value=[self.view[0],'GBR|event|test.3|0|已变化']
        with self.assertRaisesRegex(RuntimeError,'view changed'):
            desk.handle_one(self.bridge,1836,6,self.path,self.s,self.a,self.now)
        self.assertFalse(list(self.path.glob('interrupts/*/issued.json')))

    def test_duplicate_review_resumes_and_only_one_row_is_removed(self):
        orders={'picks':{'GBR':[]}}
        other=snap(dict(self.b,position=0))
        self.bridge.advance.side_effect=AssertionError('should pause for second event')
        second=['GBR|pending|'+raw(other['events'][0]),self.view[1]]
        self.bridge.run.side_effect=[self.view,self.view,['GBR|select|test.3'],second]
        with patch.object(desk,'census',side_effect=[self.now,self.now,self.now,other,other]):
            args=(self.bridge,1836,6,self.path,{'GBR':self.s},orders,{'GBR':1})
            self.assertIsNone(desk.run_clock(*args))
            ticket=self.path/'interrupts/001-GBR'
            desk.create(ticket/'GBR.decision.json',dict(seat='GBR',date='1836.6.1',picks=[1],
                        chosen=[['event','test.3',0,'确认']]))
            self.assertIsNone(desk.run_clock(*args))
        self.assertEqual(desk.read(ticket/'receipt.json')['event']['location'],'42')
        packet=desk.read(self.path/'interrupts/002-GBR/GBR.json')
        self.assertEqual(packet['own']['events'][0]['location'],'68')
        self.assertNotIn('1',packet['actions'])
        from bridge.director import load_seats
        second=load_seats(self.path/'interrupts/002-GBR')['GBR']
        self.assertEqual(second.packet(),packet)
        with self.assertRaisesRegex(ValueError,'Invalid ID'):
            second.select([1])
        dispatch=self.bridge.run.call_args_list[2]
        body=dispatch.args[0]
        panel=dispatch.kwargs['panels']['eventwindow.gui']
        self.assertEqual(body.count('PopupManager.OpenEvent'),1)
        self.assertIn('GetIndexInDataModel',body)
        self.assertIn('EventOption.IsEnabled',panel)
        self.assertIn('GetVariableSystem.HasValue',panel)
        self.assertLess(panel.index("'spent'"),panel.index('EventOption.Select'))
        self.assertEqual(panel.count('EventOption.Select'),1)

    def test_wrong_removal_double_marker_and_tick_change_fail_closed(self):
        action=monthly(self.a).choices[0]
        for after,markers in [(snap(self.a),1),(snap(),1),(snap(self.b),2)]:
            self.bridge.run.return_value=['GBR|select|test.3']*markers
            with patch.object(desk,'census',side_effect=[self.now,after]), self.assertRaisesRegex(RuntimeError,'removal'):
                desk.dispatch_event(self.bridge,1836,6,self.a,self.now,action)
        self.bridge.reset_mock()
        with patch.object(desk,'census',return_value=dict(self.now,tick='2')), self.assertRaisesRegex(RuntimeError,'queue changed'):
            desk.dispatch_event(self.bridge,1836,6,self.a,self.now,action)
        self.bridge.run.assert_not_called()

    def test_monthly_choice_rechecks_all_options_and_new_duplicates(self):
        seat=monthly(self.a)
        with patch.object(desk,'census',return_value=self.now), self.assertRaisesRegex(RuntimeError,'unique'):
            desk.dispatch_monthly(self.bridge,1836,6,seat,seat.choices[0])
        self.bridge.run.assert_not_called()
        self.bridge.run.return_value=self.view+['GBR|event|test.3|1|不同选项']
        with patch.object(desk,'census',return_value=snap(self.a)), self.assertRaisesRegex(RuntimeError,'options changed'):
            desk.dispatch_monthly(self.bridge,1836,6,seat,seat.choices[0])
        self.bridge.run.side_effect=[self.view,['GBR|select|test.3']]
        with patch.object(desk,'census',side_effect=[snap(self.a),snap(self.a),snap()]):
            self.assertEqual(desk.dispatch_monthly(self.bridge,1836,6,seat,seat.choices[0]),['GBR|select|test.3'])

    def test_old_single_ticket_requires_same_view_and_a_unique_live_key(self):
        seat=monthly(self.a)
        ticket=self.path/'interrupts/001-GBR'
        ticket.mkdir(parents=True)
        old=desk.event_seat('GBR','1836.6.1','test.3',['GBR|pending|test.3|5|示例',self.view[1]],seat)
        desk.create(ticket/'GBR.json',old.packet())
        desk.create(ticket/'GBR.decision.json',dict(seat='GBR',date='1836.6.1',picks=[1],
                    chosen=[['event','test.3',0,'确认']]))
        with self.assertRaisesRegex(RuntimeError,'queue changed'):
            desk.handle_one(self.bridge,1836,6,self.path,seat,self.a,self.now)
        self.bridge.run.assert_not_called()
        self.bridge.run.side_effect=[self.view,['GBR|select|test.3']]
        with patch.object(desk,'census',side_effect=[snap(self.a),snap()]):
            self.assertTrue(desk.handle_one(self.bridge,1836,6,self.path,seat,self.a,snap(self.a)))

    def test_legacy_duplicate_rows_and_cross_seat_leaks(self):
        data=defaultdict(list,pending=['x.1|7|甲','x.1|2|乙'],event=['x.1|0|通过'])
        state,choices={},[]
        append_events(state,choices,data,'1836.6.1')
        self.assertEqual([e['title'] for e in state['events']],['乙','甲'])
        self.assertEqual(choices,[])
        with self.assertRaisesRegex(ValueError,'other seat'):
            desk.event_seat('GBR','1836.6.1','test.3',self.view+['FRA|event|test.3|0|私有'],self.s)
        with self.assertRaisesRegex(ValueError,'missing live'):
            forms.event_panel('GBR',1836,6,('test.3',0))
