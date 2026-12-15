"""Pause on new queues. Each interruption is one private, durable event ballot."""
from __future__ import annotations
import json,re
from collections import defaultdict
from dataclasses import asdict
from datetime import date
from .actions import local
from .engine import TAGS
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
    known={k:set() for k in TAGS}
    for tag,seat in seats.items():
        chosen={a.args[0] for a in seat.select(orders['picks'][tag]) if a.kind=='event'}
        known[tag]={v['id'] for v in seat.status['events'] if v['id'] not in chosen}
    for receipt in p.glob('interrupts/*/receipt.json'):
        row=read(receipt)
        if row['choice'][0]=='allow_expiry':known[row['seat']].add(row['choice'][1])
    return known

def handle_one(b,y,m,p,monthly,notice,snap):
    tag,key=notice['seat'],notice['id']
    day=game_day(snap['date'],y,m)
    root=p/'interrupts'
    root.mkdir(exist_ok=True)
    index=1+len(list(root.glob('*/receipt.json')))
    ticket=root/f'{index:03d}-{tag}'
    ticket.mkdir(exist_ok=True)
    if (ticket/'issued.json').exists():
        raise RuntimeError('Interrupted after event dispatch. Read live queue before retrying.')
    b.select(tag,y,m)
    gate=local(tag,y,m)
    rows=b.run(pending(tag,y,m,key),gate,1.15,panels=event_panel(tag,y,m))
    seat=event_seat(tag,day,key,rows,monthly)
    brief=ticket/(tag+'.json')
    if not brief.exists():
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
    create(ticket/'issued.json',{'seat':tag,'date':day,'choice':a.description()})
    done=b.run(pending(tag,y,m,key),gate,1.10,panels=event_panel(tag,y,m,a.args[:2]))
    after=census(b,y,m)
    if done.count(tag+'|select|'+key)!=1 or after['date']!=snap['date'] or any(e['seat']==tag and e['id']==key for e in after['events']):
        raise RuntimeError('Event still pending or duplicated. Inspect in-game before any retry.')
    receipt={'date':day,'seat':tag,'choice':a.description(),'days_left':notice['days'],'removed':True}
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
        game_day(now['date'],y,m)
        incoming=[row for row in now['drafts'] if row['to']==seat_ids[row['seat']]]
        if incoming:
            report={'date':game_day(now['date'],y,m),'incoming':incoming}
            if not (p/'draft-notice.json').exists():create(p/'draft-notice.json',report)
            notice=incoming[0]
            if not handle_letter(b,y,m,p,seats[notice['seat']],notice,now):return None
            continue
        unseen=[x for x in now['events'] if x['id'] not in known[x['seat']]]
        if unseen:
            notice=unseen[0]
            if not handle_one(b,y,m,p,seats[notice['seat']],notice,now):return None
            continue
        save=b.advance(y,m,watch=lambda flag:watch_body(y,m,known,flag))
        if save is not None:return save
