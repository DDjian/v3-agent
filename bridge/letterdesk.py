"""Single-seat diplomatic mail, kept separate from domestic event tickets."""
from __future__ import annotations
import json
from .treaty_terms import QUANTITY, expand, compound_command
from .actions import local, combo
from .engine import actor, context, emit, model, state, and_
from .journal_desk import plain
from .monitor import census
from .treaty_desk import _SUPPORTED, _ONE_TIME, read_probe, probe_body, command_body

def normalize(review):
    for key in ('effects','immediate','relations'):
        review[key]=plain(review[key],6000)
    for term in review['articles']:
        term['effects']=plain(term['effects'],6000)
    for command in review['checks'].values():
        command['description']=plain(command['description'],6000)
    return review

def packet(monthly,review,*,first_id=1):
    if monthly['seat']!=review['seat'] or monthly['date'].split('.')[:2]!=review['date'].split('.')[:2]:
        raise ValueError('mail is not for this cabinet/month')
    if not review['choices'] or review['review_only']:
        raise ValueError('unverified letter: '+str(review['review_only']))
    own=monthly['own']
    fields=('cash','weeklyDiff','resources','legitimacy','diplomacy','military','interests','colonies','ruler','position')
    letter={k:v for k,v in review.items() if k not in ('checks','choices','review_only','date_label','influence_cost_milli','draft_count')}
    letter['influence_cost']=review['influence_cost_milli']/1000
    return {'seat':monthly['seat'],'date':review['date'],
            'own':{'mode':'treaty_only','as_of':monthly['date'],'month_start':{k:own[k] for k in fields if k in own},'letter':letter},
            'actions':{str(i):['treaty_reply',c] for i,c in enumerate(review['choices'],first_id)},'public':monthly.get('public',{})}

def validate_reply(packet,reply):
    picks=reply.get('picks')
    if (reply.get('date')!=packet['date'] or reply.get('seat')!=packet['seat'] or type(picks)!=list or
        len(picks)!=1 or type(picks[0])!=int or str(picks[0]) not in packet['actions'] or
        reply.get('chosen')!=[packet['actions'][str(picks[0])]]):
        raise ValueError('single live reply required')
    return reply['chosen'][0][1]

def in_force(b,review):
    tag=review['seat']
    y,m,_=map(int,review['date'].split('.'))
    gate=local(tag,y,m)
    src='Country.GetInForceTreaties'
    pair=and_(gate,'Treaty.IsValid',f"EqualTo_string(Treaty.GetOtherCountry(GetPlayer.Self).GetIDString,'{review['sender_id']}')")
    count=state('n_live',gate,[emit('N|','ToString_int32(GetDataModelSize('+src+'))')],.12)
    partner=combo('Treaty.GetOtherCountry(GetPlayer.Self).GetIDString',"'|'",
                  'ToString_int32(GetDataModelSize(Treaty.GetAllArticles))')
    mark=state('live_id',gate,[emit('T|',partner)],.12)
    entry=combo('Treaty.GetNameNoFormatting',"'|'",'Article.GetNameNoFormatting',"'|'",
                'Article.GetFirstOrSourceCountry.GetIDString',"'|'",'Article.GetSecondOrTargetCountry.GetIDString')
    goods="Article.HasType('goods_transfer')"
    item=combo(entry,"'|'",'Article.GetGoods.GetKey',"'|'",'ToString_int32('+QUANTITY+')')
    terms=model('Treaty.GetAllArticles',
                state('live_terms',and_(pair,'Not('+goods+')'),[emit('A|',entry)],.12)
                +state('live_goods',and_(pair,goods,'Article.GetGoods.IsValid'),[emit('G|',item)],.12))
    rows=b.run(context(actor(tag),count+model(src,mark+terms)),gate,.65)
    totals=[];partners=[];articles=[];expected=0
    for row in rows:
        kind,*parts=row.split('|')
        if kind=='N' and len(parts)==1:
            totals.append(int(parts[0]))
        elif kind=='T' and len(parts)==2:
            partner_id,size=map(int,parts)
            partners.append(partner_id)
            if partner_id==review['sender_id']:
                expected+=size
        elif (kind=='A' and len(parts)==4 or kind=='G' and len(parts)==6) and all(parts):
            if kind=='G' and not (parts[-1].isdecimal() and 0<int(parts[-1])<2**31):
                raise ValueError('invalid live goods quantity')
            articles.append(parts)
        else:
            raise ValueError('bad in-force treaty row')
    if totals!=[len(partners)] or len(articles)!=expected:
        raise ValueError('incomplete in-force treaty list')
    return dict(total=totals[0],bilateral=partners.count(review['sender_id']),articles=sorted(articles))

def verify_live(review,before,after,choice):
    # Signing may change the display title. Compare full directed clauses, including multiplicity.
    if choice=='decline':
        return (after['total']==before['total'] and after['bilateral']==before['bilateral']
                and after['articles']==sorted(before['articles']))
    if (choice!='accept' or after['total']!=before['total']+1
            or after['bilateral']!=before['bilateral']+1
            or not 0<=before['bilateral']<=before['total'] or not review['articles']
            or any(t['type'] in _ONE_TIME for t in review['articles'])):
        return False
    def terms_by_title(snapshot):
        groups={}
        for row in snapshot['articles']:
            if len(row) not in (4,6) or not all(row):return None
            title,*clause=row
            groups.setdefault(title,[]).append(clause)
        if len(groups)!=snapshot['bilateral']:return None
        return {title:sorted(terms) for title,terms in groups.items()}
    old,new=terms_by_title(before),terms_by_title(after)
    if old is None or new is None or any(new.get(k)!=v for k,v in old.items()):return False
    added=new.keys()-old.keys()
    if len(added)!=1:return False
    expected=[]
    for term in review['articles']:
        row=[term['name'],str(term['source_id']),str(term['target_id'])]
        if term['type']=='goods_transfer':
            if not term.get('goods') or type(term.get('quantity_milli')) is not int:return False
            row.extend([term['goods'],str(term['quantity_milli'])])
        expected.append(row)
    return new[added.pop()]==sorted(expected)

def outcome(review,before,after,choice):
    """Immediate effects require their own evidence even when continuing clauses match."""
    ongoing=[a for a in review['articles'] if a['type'] not in _ONE_TIME]
    if choice=='accept' and len(ongoing)!=len(review['articles']):
        if ongoing:
            matched=verify_live({**review,'articles':ongoing},before,after,choice)
        else:
            matched=before==after
        return 'pending_immediate_effects' if matched else 'mismatch'
    return 'matched' if verify_live(review,before,after,choice) else 'mismatch'

def draft_queue(rows):
    return sorted(rows,key=lambda d:(d['seat'],d['from'],d['to']))

def expected_queue(rows,notice):
    # Managed senders may expose a second view of the very same draft.
    pair={notice['from'],notice['to']}
    selected=[d for d in rows if {d['from'],d['to']}==pair]
    if (selected.count(notice)!=1 or len(selected)>2 or
            any(d['from']!=notice['from'] for d in selected)):
        raise ValueError('missing or ambiguous bilateral draft, inspect queue.json')
    return [d for d in rows if d not in selected]

def handle_letter(b,y,m,p,monthly,notice,snap):
    from .eventdesk import game_day,read,create
    tag=notice['seat']
    day=game_day(snap['date'],y,m)
    if tag!=monthly.tag or notice['from']==notice['to']:raise ValueError('bad recipient')
    root=p/'letters'
    root.mkdir(exist_ok=True)
    completed=list(root.glob('*/receipt.json'))
    ticket=root/f"{1+len(completed):03d}-{tag}"
    if any(path!=ticket and not (path/'receipt.json').exists() for path in root.iterdir() if path.is_dir()):
        raise RuntimeError('another letter is already pending')
    ticket.mkdir(exist_ok=True)
    if (ticket/'issued.json').exists():raise RuntimeError('Inspect issued treaty before any further dispatch')
    def freeze(name,value):
        path=ticket/name
        if not path.exists():create(path,value)
        elif read(path)!=value:raise ValueError('letter changed: '+name)
    queue=draft_queue(snap['drafts'])
    freeze('queue.json',{'date':day,'selected':notice,'drafts':queue})
    expected=expected_queue(queue,notice)
    count=sum(d['seat']==tag for d in queue)
    b.select(tag,y,m)
    gate=local(tag,y,m)
    args=(tag,y,m,notice['from'],notice['to'])
    def inspect():
        review=read_probe(b.run(probe_body(*args),gate,.97),*args,live=True)
        if review['date']!=day or review.get('draft_count',1)!=count:
            raise ValueError('live date or inbox size mismatch')
        return normalize(expand(b,review))
    review=inspect()
    freeze('review.json',review)
    # Different same-day ballots for this cabinet must not accept each other's menu IDs.
    prior=sum(path.parent.name.endswith('-'+tag) for path in completed)
    context_packet=packet(monthly.packet(),review,first_id=1+2*prior)
    freeze(tag+'.json',context_packet)
    answer=ticket/(tag+'.decision.json')
    if not answer.exists():
        print('LETTER '+ticket.name,flush=True)
        return False
    choice=validate_reply(context_packet,read(answer))
    before=in_force(b,review)
    check=census(b,y,m)
    if check['date']!=snap['date'] or check['local']!=str(notice['to']) or draft_queue(check['drafts'])!=queue:
        raise RuntimeError('date or inbox changed')
    compound=len(review['articles'])!=1 or review['articles'][0]['type'] not in _SUPPORTED
    build=compound_command if compound else command_body
    if compound or count>1:
        dry=b.run(build(review,inspect(),choice,preview=True),gate,.85)
        if dry!=[tag+'|treaty_preview|'+choice]:raise RuntimeError('clause preview blocked')
    cmd=build(review,inspect(),choice)
    record={'seat':tag,'date':day,'sender':review['sender'],'sender_id':notice['from'],'title':review['title'],
            'recipient_id':notice['to'],'choice':['treaty_reply',choice],'before':before}
    create(ticket/'issued.json',record)
    done=b.run(cmd,gate,.85)
    after=census(b,y,m)
    force=in_force(b,review)
    remaining=draft_queue(after['drafts'])
    proof={**record,'markers':done,'after':force,'remaining':notice in remaining,'date_after':after['date'],
           'other_drafts_preserved':remaining==expected,'terms_check':outcome(review,before,force,choice)}
    create(ticket/'observed.json',{**proof,'drafts':remaining})
    if (done!=[tag+'|treaty_dispatch|'+choice] or after['date']!=snap['date'] or
        after['local']!=str(notice['to']) or not proof['other_drafts_preserved'] or proof['terms_check']=='mismatch'):
        raise RuntimeError('Inspect treaty response and in-force terms. Do not repeat.')
    receipt={**proof,'removed':True,'in_force_delta':force['bilateral']-before['bilateral']}
    create(ticket/'receipt.json',receipt)
    print('DIPLOMACY '+json.dumps(receipt,ensure_ascii=False),flush=True)
    return True
