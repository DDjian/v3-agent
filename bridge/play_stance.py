"""Only public lean/return-to-fence buttons. No backing or commitment commands."""
from collections import Counter
from datetime import date as Date
import re
from .engine import actor, and_, atom, context, emit, model, state
from .front_desk import INDEX, _bits, _id, _role, _roles

SOURCE = 'Country.AccessActiveDiplomaticPlays'
P = 'DiplomaticPlay.'
MASK = 'Concatenate('+_roles(P)+','+_bits(P+'IsOnTheFence(GetPlayer.Self)',
       P+'HasEscalatedIntoWar',P+'IsInvolved(GetPlayer.Self)')+')'
BUTTONS = {'lean_initiator':('LeanTowardsInitiator','倾向发起方'),
           'lean_target':('LeanTowardsTarget','倾向目标方'),
           'on_the_fence':('BeOnTheFence','恢复观望')}

def button(kind):
    method = BUTTONS[kind][0]
    cmd = P+method+'(GetPlayer)'
    return cmd, and_(P+'IsValid',P+'GetInitiator.IsValid',P+'GetTarget.IsValid',
        'Not(DiplomaticPlay.HasEscalatedIntoWar)',P+'IsUndecidedParticipant(GetPlayer)',
        'Not(DiplomaticPlay.IsBacker(GetPlayer))',P+'Can'+method+'(GetPlayer)',
        'IsValid('+cmd+')','Not(ShouldAskConfirmation('+cmd+'))')

def options(record):
    return model(SOURCE,''.join(record('stance_option',f"Concatenate3({INDEX},'|','{k}')",button(k)[1])
                               for k in BUTTONS))

def date_label(date):
    y,m,d=map(int,date.split('.'))
    if d!=1 or date!=f'{y}.{m}.1':raise ValueError('not a monthly stance')
    Date(y,m,d)
    return f'{m}月 1, {y}'

def current(bits):
    return 'lean_initiator' if bits[6]=='1' else 'lean_target' if bits[7]=='1' else 'on_the_fence' if bits[8]=='1' else None

def valid(seat,first,second,bits):
    _,committed,undecided=_role(seat,first,second,bits[:8])
    return (len(bits)==11 and not committed and undecided and '1' not in bits[2:6]
            and bits[9:]=='01' and bits[8] in '01' and bits[6:9].count('1')<=1)

def eligible(args):
    slot,seat,first,second,start,level,bits,date,kind,*labels=args
    for value in (slot,seat,first,second,level):_id(value)
    date_label(date)
    return (kind in BUTTONS and bool(re.fullmatch(r'[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日',start))
            and valid(seat,first,second,bits) and kind!=current(bits)
            and (kind!='on_the_fence' or current(bits) in ('lean_initiator','lean_target')))

def choices(data,date,clean):
    """front_report has checked all live row counts, indices, seat and opposite roles."""
    def table(name):
        rows=[s.split('|') for s in data[name]]
        if len({r[0] for r in rows})!=len(rows):raise ValueError('duplicate play')
        return {k:v for k,*v in rows}
    seat,=data['seat']
    roles,phases,labels=map(table,('fd_role','fd_phase','fd_play'))
    pairs=Counter((a,b,phases[k][0]) for k,(a,b,_) in roles.items())
    for line,n in sorted(Counter(data['stance_option']).items()):
        k,kind=line.split('|')
        if n!=1 or k not in roles or kind not in BUTTONS:continue
        a,b,bits=roles[k]
        start,phase,level=phases[k]
        if pairs[a,b,start]!=1:continue
        args=(k,seat,a,b,start,level,bits,date,kind,*map(clean,labels[k]),clean(phase))
        if eligible(args):yield args

def describe(args):
    return ['play_stance',BUTTONS[args[8]][1],*args[9:],args[4],int(args[5])]

def compile_order(tag,y,m,args,issue):
    slot,seat,first,second,start,level,bits,date,kind,*_=args
    if date!=f'{y}.{m}.1' or not eligible(args):raise ValueError('unavailable stance')
    cmd,guard=button(kind)
    equal=lambda key,value: f"EqualTo_string({key},{atom(value)})"
    checks=and_(guard,f"EqualTo_string(TimeKeeper.GetCurrentDate.GetString,'{date_label(date)}')",
        equal('Country.GetIDString',seat),equal('GetPlayer.GetIDString',seat),equal(INDEX,slot),
        equal(P+'GetInitiator.GetIDString',first),equal(P+'GetTarget.GetIDString',second),
        equal(P+'GetStartDate',start),equal('ToString_int32('+P+'GetEscalation)',level),equal(MASK,bits))
    return context(actor(tag),model(SOURCE,issue(cmd,checks)))

def snapshot(b,tag,y,m):
    from .actions import local
    from .staff import columns
    gate=local(tag,y,m)
    header=columns('Country.GetIDString','TimeKeeper.GetCurrentDate.GetString','ToString_int32(GetDataModelSize('+SOURCE+'))')
    key=columns(INDEX,P+'GetInitiator.GetIDString',P+'GetTarget.GetIDString',P+'GetStartDate')
    row=columns(key,'ToString_int32('+P+'GetEscalation)',MASK)
    code=state('stance_local',gate,[emit('head|',header)],.15)+model(SOURCE,state('stance_play',gate,[emit('play|',row)],.15))
    lines=b.run(context(actor(tag),code),gate,.74)
    (seat,day,n),=[s.split('|')[1:] for s in lines if s.startswith('head|')]
    plays=[s.split('|')[1:] for s in lines if s.startswith('play|')]
    if len(plays)!=int(n) or {r[0] for r in plays}!={str(i) for i in range(int(n))}:raise ValueError('incomplete plays')
    return dict(seat=seat,day=day,plays=plays)

def match(snap,args,after=False):
    slot,seat,a,b,start,level,bits,date,kind,*_=args
    if snap['seat']!=seat or snap['day']!=date_label(date) or not eligible(args):return False
    matches=[r for r in snap['plays'] if r[1:4]==[a,b,start]]
    if len(matches)!=1 or matches[0][4]!=level:return False
    observed=matches[0][5]
    if not after:return matches[0][0]==slot and observed==bits
    return valid(seat,a,b,observed) and current(observed)==kind

def verified(record,tag,cid,date,args):
    return (record['tag']==tag and args[1]==str(cid) and date==args[7] and list(args) in record['orders']
            and match(record['before'],args) and match(record['after'],args,True))
