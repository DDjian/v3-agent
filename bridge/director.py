"""Generate per-seat menus and dispatch validated IDs while paused."""
from __future__ import annotations
import json
import sys
import time
from .engine import TAGS
from .actions import Action, catalogue_body, compile_action, local
from .partner_desk import KINDS
from .forms import event_panel, govt, pending
from .intel import Turn
from .saves import verify
from .referee import Seat, seat_for, validate
from . import controls

def ym(date):return tuple(map(int,date.split('.')[:2]))

def dump(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf8')

def collect(b,turn,include_gov=False):
    seats={}
    verify(turn,turn.date)
    y,m=ym(turn.date)
    # When a plugin registers more seats, collect in reverse dispatch order.
    for tag in reversed(TAGS):
        b.select(tag,y,m)
        payload=catalogue_body(tag,y,m,turn.partners)
        def read():
            return b.run(payload+pending(tag,y,m),local(tag,y,m),delay=1.44,
                         timeout=14,panels=event_panel(tag,y,m))
        rows=read()
        expected=f'{tag}|seat|{turn.seats()[tag][0]}'
        signals=[row for row in rows if row.startswith(tag+'|seat|')]
        # Hot reload can emit a complete catalogue twice. Never discard a foreign row.
        if len(signals)>1 and set(signals)=={expected} and all(row.startswith(tag+'|') for row in rows):
            time.sleep(.75)
            rows=read()
        if include_gov:
            rows+=govt(b,tag,y,m)
        seats[tag]=seat_for(turn,tag,rows)
        controls.scan(b,turn,seats[tag])
    return seats

def load_seats(p):
    d=json.loads((p/'referee.json').read_text('utf8'))
    return {k:Seat(r['tag'],r['date'],r['status'],[Action(a['kind'],tuple(a['args'])) for a in r['choices']],r.get('public',{})) for k,r in d.items()}

def dispatch_orders(b,turn,p,reply):
    if set(reply)!={'turn','picks'} or reply['turn']!=p.name: raise ValueError("Wrong turn")
    seats=load_seats(p)
    picked=validate(seats,reply['picks'],turn.date)
    y,m=ym(turn.date)
    planned={}
    for tag,actions in picked.items():
        for a in actions:
            if a.kind in KINDS and len(a.args)!=1 and turn.partners.get(a.args[0])!=a.args[1:3]:
                raise ValueError('Diplomatic target changed. Rescan before dispatch.')
        planned[tag]=''.join(compile_action(tag,y,m,a,i) for i,a in enumerate(actions)
                             if a.kind not in ('event','reform','allow_expiry') and not controls.is_custom(a.kind))
    # Persist the intent before issuing anything. Interrupted or rejected turns must be observed again.
    with (p/'submitted.json').open('x',encoding='utf8') as f:json.dump(reply,f)
    ledger={}
    read_only=set()
    for tag,actions in picked.items():
        ledger[tag]=[]
        if not actions:continue
        b.select(tag,y,m)
        seat=local(tag,y,m)
        rows=[]
        for a in actions:
            if a.kind=='event':
                from .eventdesk import dispatch_monthly
                rows+=dispatch_monthly(b,y,m,seats[tag],a)
            elif a.kind=='reform':
                rows+=govt(b,tag,y,m,a.args[0],True,a.args[1:])
        priority=next((a for a in actions if a.kind=='priority'),None)
        if priority:
            from .queue_evidence import snapshot
            begin=snapshot(b,tag,y,m)
        stances=[a.args for a in actions if a.kind=='play_stance']
        if stances:
            from . import play_stance
            pre=play_stance.snapshot(b,tag,y,m)
            if not all(play_stance.match(pre,a) for a in stances):
                raise RuntimeError('Diplomatic play changed. Still paused.')
        if planned[tag]:
            delay=max(1.1,0.40+0.12*len(actions))
            timeout=max(8,int(delay)+8)
            rows+=b.run(planned[tag],seat,delay,timeout=timeout)
        results={}
        edits={i:a for i,a in enumerate(actions) if a.kind in controls.REFORM_EDITS
               or a.kind=='interest_group_commit'}
        for i,a in enumerate(actions):
            if i in results:
                continue
            if i in edits and a.kind in controls.REFORM_EDITS:
                from .reform_batch import execute_draft
                results.update(execute_draft(b,tag,y,m,edits))
            elif controls.is_custom(a.kind):
                results[i]=controls.execute(b,tag,turn.date,a)
        if stances:
            post=play_stance.snapshot(b,tag,y,m)
            with (p/(tag+'.stance.json')).open('x',encoding='utf8') as f:
                json.dump(dict(tag=tag,orders=stances,before=pre,after=post),f,ensure_ascii=False,indent=2)
        if priority:
            end=snapshot(b,tag,y,m)
            evidence={'seat':tag,'date':turn.date,'args':list(priority.args),'before':begin,'after':end}
            with (p/(tag+'.queue.json')).open('x',encoding='utf8') as f:
                json.dump(evidence,f,ensure_ascii=False,indent=2)
        for i,a in enumerate(actions):
            marker=tag+'|attempt|'+str(i)
            if a.kind=='event':marker=tag+'|select|'+a.args[0]
            if a.kind=='reform':marker=tag+'|gov_submit|'+str(a.args[0])
            if i in results:
                out=results[i]
                ledger[tag].append({"choice":a.description(),"called":out.get('called'),
                                    "verified":out.get('verified')})
                if ((a.kind=='deploy_preview' and 'ready' in out)
                        or (a.kind=='deploy_status' and out.get('verdict') is not None)):
                    read_only.add((tag,i))
            else:
                ledger[tag].append({"choice":a.description(),"called":rows.count(marker)==1 if a.kind!='allow_expiry' else None})
        if results:
            dump(p/(tag+'.controls.json'),[
                {"index":i,"kind":a.kind,"args":list(a.args),**results[i]}
                for i,a in enumerate(actions) if i in results])
        dump(p/'dispatch.json',ledger)
    missed=[f"{t}: {e['choice']}" for t,entries in ledger.items() for i,e in enumerate(entries)
            if e["called"] is False and (t,i) not in read_only]
    if missed:
        print("警告：以下指令未观测到游戏调用回执（仍继续推进）：", "; ".join(missed), file=sys.stderr)
    dump(p/'dispatch.json',ledger)
    return ledger

def record_result(b,turn,p,ledger,save,t):
    # Neither a UI click nor a marker is proof of acceptance. Read the resulting save.
    result=Turn.load(save,options=False)
    verify(result,result.date)
    receipt={"before":turn.date,"after":result.date,"seconds":round(time.monotonic()-t,2),
        "seats":result.seats(),"dispatch":ledger,"timing":b.times}
    dump(p/'result.json',receipt)
    for tag in TAGS:
        dump(p/(tag+'_after.json'),json.loads(result.packet(tag,result.date)))
    return receipt
