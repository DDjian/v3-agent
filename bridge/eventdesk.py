"""Pause on new queues. Each interruption is one private, durable event ballot."""
from __future__ import annotations
import json,re
from collections import Counter,defaultdict
from dataclasses import asdict
from datetime import date
from .actions import local
from .engine import TAGS,stamp
from .event_identity import identity
from .forms import pending,event_panel
from .monitor import census,watch_body
from .referee import Seat,append_events

def read(p):return json.loads(p.read_text('utf-8-sig'))
def create(p,data):
    with p.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2)

def game_day(raw,y,m):
    match=re.fullmatch(r'(\d+)月\s*(\d+),\s*(\d+)',raw.strip())
    if not match or (int(match[3]),int(match[1]))!=(y,m):raise ValueError('unexpected live calendar: '+raw)
    day=int(match[2])
    date(y,m,day)
    return f'{y}.{m}.{day}'

def event_seat(tag,day,key,rows,monthly):
    if monthly.tag!=tag:raise ValueError('other seat in event review')
    data=defaultdict(list)
    for row in rows:
        owner,kind,rest=row.split('|',2)
        if owner!=tag:raise ValueError("other seat in event view")
        if rest.split('|',1)[0]==key:data[kind].append(rest)
    status={'mode':'event_only','as_of':monthly.date,
            'month_start':{k:monthly.status[k] for k in ('cash','weeklyDiff','research','legitimacy','law','government','resources') if k in monthly.status}}
    options=[]
    append_events(status,options,data,day)
    if len(data['pending'])!=1 or not options or not any(a.kind=='event' for a in options):
        raise RuntimeError(f'{tag} event {key} missing or ambiguous. Paused.')
    return Seat(tag,day,status,options,monthly.public)

def reviewed(seats,orders,p):
    """An expiry ballot only covers the observed item. Older receipts may lack evidence."""
    known={k:[] for k in TAGS}
    for tag,seat in seats.items():
        chosen={a.args[0] for a in seat.select(orders['picks'][tag]) if a.kind=='event'}
        known[tag]=[(seat.date,row) for row in seat.status.get('events',())
                    if row['id'] not in chosen and not row.get('separate_review')]
    for receipt in p.glob('interrupts/*/receipt.json'):
        row=read(receipt)
        if row['choice'][0]=='allow_expiry' and 'days_left' in row:
            item=row.get('event',{'id':row['choice'][1],'days':row['days_left']})
            known[row['seat']].append((row['date'],item))
    return known

def unreviewed(events,known,day):
    """Match one to one within this month. Drop a deferral once its original row disappears."""
    unseen=list(events)
    for tag,old in known.items():
        kept=[]
        for when,row in old:
            elapsed=int(day.split('.')[2])-int(when.split('.')[2])
            matches=[e for e in unseen if e['seat']==tag and e['id']==row['id'] and
                     e['days']==row['days']-elapsed and all(row[k]==e[k] for k in
                     ('category','location','expiry','title') if k in row and k in e)]
            if len(matches)==1:
                unseen.remove(matches[0])
                kept.append((day,matches[0]))
        known[tag]=kept
    return unseen

def siblings(snap,notice):
    return [e for e in snap['events'] if e['seat']==notice['seat'] and e['id']==notice['id']]

def target_row(snap,notice):
    # These are the fields the native option window can also check. Position alone is not enough.
    group=siblings(snap,notice)
    same=[e for e in group if all(e.get(k)==notice.get(k) for k in ('category','days','location'))]
    if same!=[notice] or (len(group)>1 and 'position' not in notice):
        raise RuntimeError('Cannot uniquely identify this event window. Still paused.')
    count=sum((e['seat'],e['category'])==(notice['seat'],notice['category']) for e in snap['events'])
    target=dict(notice,date_label=snap['date'],count=count)
    if 'tick' in snap:target['tick']=snap['tick']
    return target

def inspect_event(b,y,m,monthly,notice,snap):
    target=target_row(snap,notice)
    tag=monthly.tag
    rows=b.run(pending(tag,y,m,target),local(tag,y,m),1.15,panels=event_panel(tag,y,m,target=target))
    seat=event_seat(tag,game_day(snap['date'],y,m),notice['id'],rows,monthly)
    event=seat.status['events'][0]
    if any(event.get(k)!=notice[k] for k in ('id','days','category','location','expiry','position','title')
           if k in notice and (k!='category' or 'position' in notice)):
        raise RuntimeError('Event changed while opening its window. Still paused.')
    return seat

def dispatch_event(b,y,m,notice,snap,choice,ticket=None):
    tag,key=notice['seat'],notice['id']
    # Switching seats or opening a window may have reordered the source list.
    check=census(b,y,m)
    if (check['date']!=snap['date'] or check.get('tick')!=snap.get('tick') or
            siblings(check,notice)!=siblings(snap,notice)):
        raise RuntimeError('Event queue changed before dispatch. Still paused.')
    target=target_row(check,notice)
    flag='astra_event_'+stamp()
    body=pending(tag,y,m,target,flag=flag)
    panels=event_panel(tag,y,m,choice.args[:2],target=target,flag=flag)
    if ticket:
        create(ticket/'issued.json',{'seat':tag,'date':game_day(check['date'],y,m),'choice':choice.description()})
    done=b.run(body,local(tag,y,m),1.10,panels=panels)
    after=census(b,y,m,release=flag)
    expected=Counter(identity(e) for e in siblings(check,notice))
    expected[identity(notice)]-=1
    if (done.count(tag+'|select|'+key)!=1 or after['date']!=check['date'] or
            after.get('tick')!=check.get('tick') or Counter(map(identity,siblings(after,notice)))!=expected):
        raise RuntimeError('Did not confirm removal of exactly the selected event. Inspect before retrying.')
    return done

def dispatch_monthly(b,y,m,monthly,choice):
    tag,key=monthly.tag,choice.args[0]
    snap=census(b,y,m)
    group=siblings(snap,{'seat':tag,'id':key})
    if len(group)!=1 or game_day(snap['date'],y,m)!=monthly.date:
        raise RuntimeError('Monthly event missing or no longer unique. Still paused.')
    seat=inspect_event(b,y,m,monthly,group[0],snap)
    original,=[e for e in monthly.status['events'] if e['id']==key]
    event=seat.status['events'][0]
    # Earlier monthly actions may have removed unrelated rows. A unique key is re-located above.
    if (any(event.get(k)!=v for k,v in original.items() if k!='position') or
            [a for a in monthly.choices if a.kind=='event' and a.args[0]==key]!=
            [a for a in seat.choices if a.kind=='event']):
        raise RuntimeError('Monthly event or its options changed. Still paused.')
    return dispatch_event(b,y,m,group[0],snap,choice)

def handle_one(b,y,m,p,monthly,notice,snap):
    tag,key=notice['seat'],notice['id']
    day=game_day(snap['date'],y,m)
    root=p/'interrupts'
    root.mkdir(exist_ok=True)
    index=1+len(list(root.glob('*/receipt.json')))
    ticket=root/f'{index:03d}-{tag}'
    if monthly.tag!=tag:raise ValueError('wrong event recipient')
    if any(path!=ticket and not (path/'receipt.json').exists() for path in root.iterdir() if path.is_dir()):
        raise RuntimeError('Another event ballot is already pending.')
    if (ticket/'issued.json').exists():
        raise RuntimeError('Interrupted after event dispatch. Read live queue before retrying.')
    group=siblings(snap,notice)
    binding={'tick':snap.get('tick'),'rows':group}
    brief=ticket/(tag+'.json')
    file=ticket/'target.json'
    legacy=brief.exists() and not file.exists()
    if (legacy and len(group)!=1) or (file.exists() and read(file)!=binding):
        raise RuntimeError('The event queue changed. Still paused.')
    target_row(snap,notice)
    b.select(tag,y,m)
    seat=inspect_event(b,y,m,monthly,notice,snap)
    if legacy:
        # Old tickets have no slot metadata. Require a unique live row and the entire old view.
        event=seat.status['events'][0]
        for field in ('category','location','position','expiry'):
            event.pop(field,None)
    else:
        # A same-day vote from another ticket must not be reusable just because labels match.
        offset=sum(len(read(path.parent/(tag+'.json'))['actions'])
                   for path in root.glob('*-'+tag+'/receipt.json') if read(path)['date']==day)
        if offset:seat.status['event_id_offset']=offset
    if not brief.exists():
        ticket.mkdir(exist_ok=True)
        create(file,binding)
        create(brief,seat.packet())
        create(ticket/'referee.json',{tag:asdict(seat)})
    elif read(brief)!=seat.packet():
        raise RuntimeError('The event view changed. Still paused.')
    decision=ticket/(tag+'.decision.json')
    if not decision.exists():
        print('REVIEW '+ticket.name,flush=True)
        return False
    reply=read(decision)
    if reply['seat']!=tag or reply['date']!=day:raise ValueError('incorrect event seat')
    picked=seat.select(reply['picks'])
    if len(picked)!=1 or picked[0].kind!='event' or picked[0].args[0]!=key or [picked[0].description()]!=reply['chosen']:
        raise ValueError('one live event choice required')
    a=picked[0]
    dispatch_event(b,y,m,notice,snap,a,ticket)
    receipt={'date':day,'seat':tag,'choice':a.description(),'days_left':notice['days'],'removed':True,
             'event':seat.status['events'][0]}
    create(ticket/'receipt.json',receipt)
    print('EVENT '+json.dumps(receipt,ensure_ascii=False),flush=True)
    return True

def run_clock(b,y,m,p,seats,orders,seat_ids):
    from .letterdesk import handle_letter
    for folder in ('letters','interrupts'):
        if any(not (f.parent/'receipt.json').exists() for f in (p/folder).glob('*/issued.json')):
            raise RuntimeError('Unresolved issued ballot. Inspect live queue first.')
    known=reviewed(seats,orders,p)
    while True:
        now=census(b,y,m)
        day=game_day(now['date'],y,m)
        unseen=unreviewed(now['events'],known,day)
        incoming=[row for row in now['drafts'] if row['to']==seat_ids[row['seat']]]
        waiting=any(not (path.parent/'receipt.json').exists() for path in (p/'interrupts').glob('*/referee.json'))
        if waiting and not unseen:raise RuntimeError('The pending event ballot no longer matches the queue.')
        if incoming and not waiting:
            report={'date':game_day(now['date'],y,m),'incoming':incoming}
            if not (p/'draft-notice.json').exists():create(p/'draft-notice.json',report)
            notice=incoming[0]
            if not handle_letter(b,y,m,p,seats[notice['seat']],notice,now):return None
            continue
        if unseen:
            notice=unseen[0]
            if not handle_one(b,y,m,p,seats[notice['seat']],notice,now):return None
            continue
        baseline={tag:[row for _,row in accepted] for tag,accepted in known.items()}
        save=b.advance(y,m,watch=lambda flag:watch_body(y,m,baseline,flag))
        if save is not None:return save
