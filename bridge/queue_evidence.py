"""Read back construction order while still paused. A completed building alone cannot prove reordering."""
from __future__ import annotations
import re
from .engine import actor,and_,context,model,emit,state

SOURCE='Country.AccessGovernmentConstructionQueue'
ELEMENT='ConstructionQueueElement'
def rows(record):
    q=ELEMENT
    speed=f"ToString_int32(FixedPointToInt(Multiply_CFixedPoint({q}.GetConstructionSpeed,'(CFixedPoint)1000')))"
    progress=f"ToString_int32(FixedPointToInt(Multiply_CFixedPoint({q}.CalcPercentComplete,'(CFixedPoint)1000')))"
    data=f"Concatenate7(ToString_int32({q}.GetQueueNumber),'|',{q}.GetBuilding.GetBuildingType.GetKey,'|',State.GetIDString,'|',{q}.GetBuilding.GetIDString)"
    eta=f"Concatenate7(ToString_int32({q}.GetWeeksLeft),'|',{progress},'|',{speed},'|',Select_CString({q}.IsCurrentlyUnderConstruction,'1','0'))"
    entry=f"Concatenate3({data},'|',{eta})"
    return record('queue_count',f'ToString_int32(GetDataModelSize({SOURCE}))')+model(SOURCE,context(q+'.GetState',
        record('queue_item',entry,'Not('+q+'.IsPrivatelyFundedConstruction)')))

def parse(sizes,items):
    if len(sizes)!=1 or not sizes[0].isdecimal() or int(sizes[0])!=len(items):
        raise ValueError('incomplete government queue')
    entries=[]
    for row in items:
        rank,building,sid,bid,weeks,progress,speed,active=row.split('|')
        if (not re.fullmatch(r'building_[a-z0-9_]+',building) or active not in ('0','1')
            or not all(n.isdecimal() for n in (rank,sid,bid))):raise ValueError('bad queue identity')
        entries.append(dict(position=int(rank),kind=building[9:],state=int(sid),building_id=int(bid),
                            weeks=int(weeks),progress_raw=int(progress)/1000,speed=int(speed)/1000,active=active=='1'))
    entries.sort(key=lambda r:r['position'])
    if [v['position'] for v in entries]!=list(range(1,len(items)+1)):raise ValueError('ambiguous queue numbers')
    return entries

def describe(data,regions):
    out=[]
    for item in parse(data['queue_count'],data['queue_item']):
        region=regions.get(item['state'])
        if region is None:continue
        out.append({'position':item['position'],'project':item['kind'],'state':region,'active':item['active'],
                    'weeks':item['weeks'] if item['active'] else None,'progress_raw':item['progress_raw'],'speed':item['speed']})
    return out[:12]

def snapshot(b,tag,y,m):
    from .actions import local
    gate=local(tag,y,m)
    def record(key,value,check='IsInGame'):
        return state('queue_'+key,and_(gate,check),[emit(key+'|',value)],.13)
    code=record('local','Country.GetIDString')+record('date','TimeKeeper.GetCurrentDate.GetString')+rows(record)
    lines=b.run(context(actor(tag),code),gate,.62)
    def grab(key):return [s.split('|',1)[1] for s in lines if s.startswith(key+'|')]
    local_id,=grab('local')
    day,=grab('date')
    return {'country_id':int(local_id),'day':day,'items':parse(grab('queue_count'),grab('queue_item'))}

def moved(proof,tag,cid,date,args):
    idx,kind,sid,_=args
    y,m,day=map(int,date.split('.'))
    if (day!=1 or proof.get('seat')!=tag or proof.get('date')!=date or proof.get('args')!=list(args)
        or type(idx)!=int or idx<2):return False
    a,z=proof['before'],proof['after']
    if not all(s['country_id']==cid and re.fullmatch(rf'{m}月\s*1,\s*{y}',s['day']) for s in (a,z)):return False
    identity=lambda item:(item['kind'],item['state'],item['building_id'])
    for s in (a,z):
        if [x['position'] for x in s['items']]!=list(range(1,len(s['items'])+1)):return False
    first,last=([identity(v) for v in s['items']] for s in (a,z))
    if len(first)<idx or len(last)<len(first) or first[idx-1][:2]!=(kind,sid):return False
    item=first[idx-1]
    # Building IDs may repeat for additional levels. Only a unique old instance can prove the move.
    return (first.count(item)==last.count(item)==1 and
            last[:len(first)]==[item]+first[:idx-1]+first[idx:])
