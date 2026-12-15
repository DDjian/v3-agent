"""Single-seat diplomatic mail, kept separate from domestic event tickets."""
from __future__ import annotations
import json
from .treaty_terms import expand,compound_command
from .actions import local, combo
from .engine import actor, context, emit, model, state, and_
from .journal_desk import plain
from .monitor import census
from .treaty_desk import _SUPPORTED, read_probe, probe_body, command_body

def normalize(review):
    for key in ('effects','immediate','relations'):
        review[key]=plain(review[key],6000)
    for term in review['articles']:
        term['effects']=plain(term['effects'],6000)
    for command in review['checks'].values():
        command['description']=plain(command['description'],6000)
    return review

def packet(monthly,review):
    if monthly['seat']!=review['seat'] or monthly['date'].split('.')[:2]!=review['date'].split('.')[:2]:
        raise ValueError('mail is not for this cabinet/month')
    if not review['choices'] or review['review_only']:
        raise ValueError('unverified letter: '+str(review['review_only']))
    own=monthly['own']
    fields=('cash','weeklyDiff','resources','legitimacy','diplomacy','military','interests','colonies','ruler','position')
    letter={k:v for k,v in review.items() if k not in ('checks','choices','review_only','date_label','influence_cost_milli')}
    letter['influence_cost']=review['influence_cost_milli']/1000
    return {'seat':monthly['seat'],'date':review['date'],
            'own':{'mode':'treaty_only','as_of':monthly['date'],'month_start':{k:own[k] for k in fields if k in own},'letter':letter},
            'actions':{str(i):['treaty_reply',c] for i,c in enumerate(review['choices'],1)},'public':monthly.get('public',{})}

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
    mark=state('live_id',gate,[emit('T|','Treaty.GetOtherCountry(GetPlayer.Self).GetIDString')],.12)
    entry=combo('Treaty.GetNameNoFormatting',"'|'",'Article.GetNameNoFormatting',"'|'",
                'Article.GetFirstOrSourceCountry.GetIDString',"'|'",'Article.GetSecondOrTargetCountry.GetIDString')
    terms=model('Treaty.GetAllArticles',state('live_terms',pair,[emit('A|',entry)],.12))
    rows=b.run(context(actor(tag),count+model(src,mark+terms)),gate,.65)
    totals=[int(r[2:]) for r in rows if r.startswith('N|')]
    partners=[int(r[2:]) for r in rows if r.startswith('T|')]
    articles=[r[2:].split('|') for r in rows if r.startswith('A|')]
    if totals!=[len(partners)] or any(len(a)!=4 for a in articles):
        raise ValueError('incomplete in-force treaty list')
    return dict(total=totals[0],bilateral=partners.count(review['sender_id']),articles=sorted(articles))

def verify_live(review,before,after,choice):
    # Signing may change the display title. Compare full directed clauses, including multiplicity.
    if choice=='decline':
        return (after['total']==before['total'] and after['bilateral']==before['bilateral']
                and after['articles']==sorted(before['articles']))
    if (choice!='accept' or after['total']!=before['total']+1
            or after['bilateral']!=before['bilateral']+1
            or not 0<=before['bilateral']<=before['total'] or not review['articles']):
        return False
    def terms_by_title(snapshot):
        groups={}
        for row in snapshot['articles']:
            if len(row)!=4 or not all(row):return None
            title,*clause=row
            groups.setdefault(title,[]).append(clause)
        if len(groups)!=snapshot['bilateral']:return None
        return {title:sorted(terms) for title,terms in groups.items()}
    old,new=terms_by_title(before),terms_by_title(after)
    if old is None or new is None or any(new.get(k)!=v for k,v in old.items()):return False
    added=new.keys()-old.keys()
    if len(added)!=1:return False
    expected=sorted([t['name'],str(t['source_id']),str(t['target_id'])] for t in review['articles'])
    return new[added.pop()]==expected

def handle_letter(b,y,m,p,monthly,notice,snap):
    from .eventdesk import game_day,read,create
    tag=notice['seat']
    day=game_day(snap['date'],y,m)
    if tag!=monthly.tag or notice['from']==notice['to']:raise ValueError('bad recipient')
    root=p/'letters'
    root.mkdir(exist_ok=True)
    ticket=root/f"{1+len(list(root.glob('*/receipt.json'))):03d}-{tag}"
    ticket.mkdir(exist_ok=True)
    if (ticket/'issued.json').exists():raise RuntimeError('Inspect issued treaty before any further dispatch')
    b.select(tag,y,m)
    gate=local(tag,y,m)
    args=(tag,y,m,notice['from'],notice['to'])
    def inspect():
        return normalize(expand(b,read_probe(b.run(probe_body(*args),gate,.97),*args)))
    review=inspect()
    if review['date']!=day:raise ValueError('live date mismatch')
    def freeze(name,value):
        path=ticket/name
        if not path.exists():create(path,value)
        elif read(path)!=value:raise ValueError('letter changed: '+name)
    freeze('review.json',review)
    context_packet=packet(monthly.packet(),review)
    freeze(tag+'.json',context_packet)
    answer=ticket/(tag+'.decision.json')
    if not answer.exists():
        print('LETTER '+ticket.name,flush=True)
        return False
    choice=validate_reply(context_packet,read(answer))
    before=in_force(b,review)
    check=census(b,y,m)
    if check['date']!=snap['date'] or check['local']!=str(notice['to']) or check['drafts']!=snap['drafts']:
        raise RuntimeError('date or inbox changed')
    if len(review['articles'])!=1 or review['articles'][0]['type'] not in _SUPPORTED:
        dry=b.run(compound_command(review,inspect(),choice,preview=True),gate,.85)
        if dry!=[tag+'|treaty_preview|'+choice]:raise RuntimeError('clause preview blocked')
        cmd=compound_command(review,inspect(),choice)
    else:
        cmd=command_body(review,inspect(),choice)
    record={'seat':tag,'date':day,'sender':review['sender'],'sender_id':notice['from'],'title':review['title'],
            'choice':['treaty_reply',choice],'before':before}
    create(ticket/'issued.json',record)
    done=b.run(cmd,gate,.85)
    after=census(b,y,m)
    force=in_force(b,review)
    proof={**record,'markers':done,'after':force,'remaining':notice in after['drafts'],'date_after':after['date']}
    create(ticket/'observed.json',proof)
    if (done!=[tag+'|treaty_dispatch|'+choice] or after['date']!=snap['date'] or
        after['local']!=str(notice['to']) or proof['remaining'] or not verify_live(review,before,force,choice)):
        raise RuntimeError('Inspect treaty response and in-force terms. Do not repeat.')
    receipt={**proof,'removed':True,'in_force_delta':force['bilateral']-before['bilateral']}
    create(ticket/'receipt.json',receipt)
    print('DIPLOMACY '+json.dumps(receipt,ensure_ascii=False),flush=True)
    return True
