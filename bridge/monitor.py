"""Referee-only, cross-seat event queue. No popups or tag commands during the watch."""
from __future__ import annotations
from collections import Counter
import re
from .engine import TAGS, PAUSED, actor, and_, at, atom, context, emit, model, state
from .actions import combo, eq

CATEGORIES=('none','enactment','negotiation','revolution')

def queues(make):
    body=''
    for tag in TAGS:
        by_country=''
        for cat in CATEGORIES:
            src=f"Country.GetEventsByCategory('{cat}')"
            by_country+=make(tag,cat,src)
        body+=context(actor(tag),by_country)
    return body

def draft_watch(make):
    return ''.join(context(actor(tag),make(tag,'Country.GetDraftTreaties')) for tag in TAGS)

def census(b,y,m):
    """Get every participant's private queue into the referee. Only route one key to one seat."""
    gate=and_(PAUSED,at(y,m))
    info=combo("Event.GetKey","'|'","ToString_int32(Event.GetNumRemainingDays)")
    def inspect(tag,cat,src):
        prefix=tag+'|'+cat+'|'
        count=state('count_'+tag+cat,gate,[emit('N|'+prefix,'ToString_int32(GetDataModelSize('+src+'))')],.11)
        items=state('entry_'+tag+cat,gate,[emit('E|'+prefix,info)],.11)
        return count+model(src,items)
    code=state('day',gate,[emit('date|','TimeKeeper.GetCurrentDate.GetString'),emit('local|','GetPlayer.GetIDString')],.11)
    def drafts(tag,src):
        pair=combo('Treaty.GetFirstCountry.GetIDString',"'|'","Treaty.GetSecondCountry.GetIDString")
        return state('drafts_'+tag,gate,[emit('DN|'+tag+'|','ToString_int32(GetDataModelSize('+src+'))')],.11)+model(src,
             state('dr_'+tag,gate,[emit('D|'+tag+'|',pair)],.11))
    rows=b.run(code+queues(inspect)+draft_watch(drafts),gate,.58)
    draft_counts={};drafts_seen=[]
    expected={}; entries=[]; header={}
    for line in rows:
        k,*parts=line.split('|')
        if k in ('date','local'):
            header[k]=parts[0]
            continue
        if k=='DN':
            draft_counts[parts[0]]=int(parts[1])
            continue
        if k=='D':
            tag,source,receiver=parts
            if tag not in TAGS or not source.isdecimal() or not receiver.isdecimal():raise ValueError('invalid treaty')
            drafts_seen.append({'seat':tag,'from':int(source),'to':int(receiver)})
            continue
        tag,cat,*data=parts
        if k=='N':expected[tag,cat]=int(data[0])
        if k=='E':
            key,days=data
            if not re.fullmatch(r'[A-Za-z0-9_]+\.\d+',key):raise ValueError('invalid event key')
            entries.append({'seat':tag,'category':cat,'id':key,'days':int(days)})
    measured=Counter((e['seat'],e['category']) for e in entries)
    if set(header)!={'date','local'} or set(expected)!={(t,c) for t in TAGS for c in CATEGORIES} or any(measured[k]!=v for k,v in expected.items()):
        raise RuntimeError('Incomplete event queue snapshot')
    if set(draft_counts)!=set(TAGS) or any(sum(d['seat']==tag for d in drafts_seen)!=n for tag,n in draft_counts.items()):
        raise RuntimeError('Incomplete treaty snapshot')
    return {**header,'drafts':sorted(drafts_seen,key=lambda row:(row['seat'],row['from'],row['to'])),'events':sorted(entries,key=lambda e:(e['days'],e['seat'],e['id']))}

def watch_body(y,m,known,flag):
    """Set one shared UI latch, even if multiple queues receive events at the same instant."""
    def sensor(tag,cat,src):
        conditions=[at(y,m)]
        for key in sorted(known.get(tag,())):
            conditions.append('Not('+eq('Event.GetKey',key)+')')
        mark=state('alert_'+tag+cat,and_(*conditions),[f"GetVariableSystem.Set({atom(flag)},'incoming')"],0)
        return model(src,mark)
    def notice(tag,src):
        gate=and_(at(y,m),'Treaty.IsDraft','EqualTo_string(Treaty.GetSecondCountry.GetIDString,Country.GetIDString)')
        return model(src,state('offer_'+tag,gate,[f"GetVariableSystem.Set({atom(flag)},'incoming')"],0))
    return queues(sensor)+draft_watch(notice)
