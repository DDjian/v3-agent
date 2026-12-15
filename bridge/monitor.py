"""Referee-only, cross-seat event queue. No popups or tag commands during the watch."""
from __future__ import annotations
from collections import Counter
from .engine import TAGS, PAUSED, actor, and_, at, atom, context, emit, model, state
from .actions import combo, eq
from .event_identity import CATEGORIES, matches, parse_event, queue_expr
from .referee import clean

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

def census(b,y,m,*,release=None):
    """Get every participant's private queue into the referee. Only route one key to one seat."""
    gate=and_(PAUSED,at(y,m))
    def inspect(tag,cat,src):
        prefix=tag+'|'+cat+'|'
        count=state('count_'+tag+cat,gate,[emit('N|'+prefix,'ToString_int32(GetDataModelSize('+src+'))')],.11)
        items=state('entry_'+tag+cat,gate,[emit('E|'+prefix,queue_expr(cat))],.11)
        return count+model(src,items)
    code=state('day',gate,[emit('date|','TimeKeeper.GetCurrentDate.GetString'),emit('local|','GetPlayer.GetIDString'),
                           emit('tick|','ToString_int32(TimeKeeper.GetTickOfDay)')],.11)
    if release:
        code+=state('release_event',gate,[f'GetVariableSystem.Clear({atom(release)})'],.04)
    def drafts(tag,src):
        pair=combo('Treaty.GetFirstCountry.GetIDString',"'|'","Treaty.GetSecondCountry.GetIDString")
        return state('drafts_'+tag,gate,[emit('DN|'+tag+'|','ToString_int32(GetDataModelSize('+src+'))')],.11)+model(src,
             state('dr_'+tag,gate,[emit('D|'+tag+'|',pair)],.11))
    rows=b.run(code+queues(inspect)+draft_watch(drafts),gate,.58)
    draft_counts={};drafts_seen=[]
    expected={}; entries=[]; header={}
    for line in rows:
        k,*parts=line.split('|')
        if k in ('date','local','tick'):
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
            if tag not in TAGS or cat not in CATEGORIES:raise ValueError('invalid event owner or category')
            if len(data)==2: # Earlier log rows carried only the key and days.
                row=parse_event('|'.join(data)+'|',clean)
                del row['title']
            else:
                row=parse_event('|'.join(data),clean)
                if row.get('category')!=cat:raise ValueError('invalid event category')
                row['watch_title']='|'.join(data[6:])
            entries.append({**row,'seat':tag,'category':cat})
    measured=Counter((e['seat'],e['category']) for e in entries)
    if not {'date','local'}<=header.keys() or set(expected)!={(t,c) for t in TAGS for c in CATEGORIES} or any(measured[k]!=v for k,v in expected.items()):
        raise RuntimeError('Incomplete event queue snapshot')
    slots=Counter((e['seat'],e['category'],e['position']) for e in entries if 'position' in e)
    if any(n!=1 or not 0<=i<expected[t,c] for (t,c,i),n in slots.items()):
        raise RuntimeError('Inconsistent event queue positions')
    if set(draft_counts)!=set(TAGS) or any(sum(d['seat']==tag for d in drafts_seen)!=n for tag,n in draft_counts.items()):
        raise RuntimeError('Incomplete treaty snapshot')
    return {**header,'drafts':sorted(drafts_seen,key=lambda row:(row['seat'],row['from'],row['to'])),'events':sorted(entries,key=lambda e:(e['days'],e['seat'],e['id'],e['category'],e.get('position',0)))}

def watch_body(y,m,known,flag):
    """Set one shared UI latch, even if multiple queues receive events at the same instant."""
    def sensor(tag,cat,src):
        conditions=[at(y,m)]
        # An old key alone cannot exempt a new row. Bind each exclusion to a current slot.
        baseline=[row for row in known.get(tag,()) if isinstance(row,dict) and row.get('category')==cat]
        for row in baseline:
            same=matches(row,watching=True)
            if row.get('watch_title') and '"' not in row['watch_title']:
                try:same=and_(same,eq('Event.GetTitle',row['watch_title']))
                except ValueError:pass # Decorated text may be unsafe as a GUI literal.
            conditions.append('Not('+same+')')
        latch=[f"GetVariableSystem.Set({atom(flag)},'incoming')"]
        mark=state('alert_'+tag+cat,and_(*conditions),latch,0)
        size=''
        if baseline:
            changed=f"Not(EqualTo_int32(GetDataModelSize({src}),'(int32){len(baseline)}'))"
            size=state('size_'+tag+cat,and_(at(y,m),changed),latch,0)
        return size+model(src,mark)
    def notice(tag,src):
        gate=and_(at(y,m),'Treaty.IsDraft','EqualTo_string(Treaty.GetSecondCountry.GetIDString,Country.GetIDString)')
        return model(src,state('offer_'+tag,gate,[f"GetVariableSystem.Set({atom(flag)},'incoming')"],0))
    return queues(sensor)+draft_watch(notice)
