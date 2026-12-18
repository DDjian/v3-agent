"""The referee owns the whole save. Only packet() and integer replies cross the model boundary."""
from __future__ import annotations
import calendar
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import config
from .engine import TAGS, atom
from .event_identity import parse_event
from .actions import Action, TECH, LEVELS, BUDGET, TARIFFS
from .mechanics import sector_cost, REGIONS
from .industry_desk import observations, pm_menu, site_jobs
from .staff import staff_report
from .journal_desk import read_desk, plain
from .partner_desk import offers

GOODS=("wood","iron","coal","grain","tools","paper","glass","fabric","clothes","steel","engines","transportation","groceries","furniture","dye","fertilizer")
_BUDGET_STATUS = {"tax": "tax_level", "civil": "salaries", "milpay": "mil_salaries"}


def _interest_tiers(rows):
    unique = {
        (clean(region), active == '1', clean(tier))
        for region, active, tier in (row.split('|', 2) for row in rows)
    }
    return [
        {'region': region, 'active': active, 'tier': tier}
        for region, active, tier in sorted(unique)
    ]


def _goods():
    return tuple(config.GOODS) if config.GOODS else GOODS


def _building_states(data, regions):
    """Every building type actually scanned, restricted to the seat's valid states."""
    kinds = sorted(k[6:] for k in data if k.startswith("build_"))
    return [(kind, {int(x) for x in data["build_" + kind]} & regions.keys()) for kind in kinds]


def _live_budget_levels(data):
    """Recover the current tax/pay level from the live command menu.

    The game makes the command for the selected level invalid while exposing
    the other four levels.  The saved country block is not a live readback, so
    it can remain stale after an immediate order.
    """
    levels = {}
    for kind, field in _BUDGET_STATUS.items():
        missing = [level for level, suffix in LEVELS.items()
                   if level not in data[kind + suffix]]
        if len(missing) == 1:
            levels[field] = missing[0]
    return levels


def clean(s):
    s=re.sub(r'\x16[^!\s]{1,90}!', '',s)
    s=re.sub('\x15[^\\s\\x15]+ ?', '',s)
    return re.sub(r'[\x00-\x1f]+',' ',s).strip()[:120]

def allow_literal(s):
    try: atom(str(s))
    except ValueError: return False
    return True

@dataclass
class Seat:
    tag:str
    date:str
    status:dict
    choices:list[Action]
    public:dict=field(default_factory=dict)
    def first_id(self):
        return 1+self.status.get("event_id_offset",0) if self.status.get("mode")=="event_only" else 1
    def packet(self):
        result={"seat":self.tag, "date":self.date,
                "own":self.status,
                "actions":{str(i):a.description() for i,a in enumerate(self.choices,self.first_id())}}
        if self.public:result["public"]=self.public
        return result
    def select(self,reply):
        """A seat never supplies a country, a game command, a target string or raw script."""
        if not isinstance(reply,list) or not all(type(i) is int for i in reply):
            raise ValueError("Please return only an array containing offered IDs")
        first=self.first_id()
        if not all(first<=i<first+len(self.choices) for i in reply):
            raise ValueError("Invalid ID")
        actions=[self.choices[i-first] for i in reply]
        from .controls import REFORM_EDITS
        edits=[i for i,a in enumerate(actions) if a.kind in REFORM_EDITS]
        if edits and any(a.kind in ('reform','interest_group_reset') or
                         (a.kind=='interest_group_commit' and i<edits[-1])
                         for i,a in enumerate(actions)):
            raise ValueError("Finish government edits before committing; reset or presets require a separate draft")
        seen_ids=set()
        chosen=[]
        for i,a in zip(reply,actions):
            if a.kind=='build':
                continue
            if i in seen_ids:
                raise ValueError("Duplicate ID")
            seen_ids.add(i)
            if any(a.conflicts_with(previous) for previous in chosen):
                raise ValueError("Conflicting choices")
            chosen.append(a)
        due={v["id"] for v in self.status.get("events",[]) if v["due"] and not v.get("separate_review")}
        acknowledged={a.args[0] for a in actions if a.kind in ("event","allow_expiry")}
        if due-acknowledged: raise ValueError("Choose or explicitly defer each event expiring before the next round")
        return actions

def enrich(turn,tag,status,candidates,data,add,prices=None):
    """Only own state/building IDs may join live choices. Public fields come from Turn.public."""
    cid=turn.seats()[tag][0]
    regions={sid:name for sid,(owner,name) in turn._states.items() if owner==cid}
    def integer(k):
        if len(data[k])!=1:raise ValueError('incomplete own field '+k)
        return int(data[k][0])
    status['position']=turn.public(tag)[tag]['rank']
    status['construction']={k:integer(k) for k in ('capacity','government_use','private_use','unused','government_goods','queue_weeks')}
    status['construction']['one_level']=sector_cost(
        [pm for row in status['construction_sectors'] for pm in row['pm']],status['market'])
    status['resources']={k:integer(k) for k in ('credit','authority','influence','bureaucracy','infamy','current_week')}
    if data['checkpoint']:
        status.setdefault('legislation',{}).update(days_left=integer('checkpoint'),
            percent={key:integer('law'+key) for key in ('Progress','SuccessChance','AdvanceChance','DebateChance','StallChance')})
    status['interests']=sorted({clean(x) for x in data['interest']})
    status['interest_tiers']=_interest_tiers(data['interest_tier'])
    status['colonies']=[]
    for line in sorted(data['colony']):
        sid,days=line.split('|')
        if int(sid) not in regions:continue
        name=regions[int(sid)]
        paused=sid in data['paused_colony']
        status['colonies'].append({'region':name,'paused':paused,'days_to_growth':int(days)})
        if sid in data['toggle_colony']:add('resume_colony' if paused else 'pause_colony',int(sid),name)
    for item in sorted(set(data['colonize'])):
        key,name=item.split('|',1)
        if key in REGIONS:add('colonize',key,clean(name))
    region_stats={}
    for item in data['regional']:
        sid,infra,access,jobless=map(int,item.split('|'))
        if sid in regions:region_stats[sid]=[infra,access,jobless]
    status['regions']={regions[sid]:stats for sid,stats in region_stats.items()}
    active={(kind,sid) for owner,kind,sid,*_ in turn.facilities.values() if owner==cid}
    for kind, valid in _building_states(data, regions):
        expand=[row for row in candidates.get(kind,[]) if row[-1] in valid]
        for name,levels,profit,sid in expand:
            add('build',kind,sid,name,levels,profit)
        free=[sid for sid in valid if (kind,sid) not in active]
        free.sort(key=lambda x:(region_stats.get(x,[0,0,0])[1],region_stats.get(x,[0,0,0])[0]>=5,region_stats.get(x,[0,0,0])[2],-x),reverse=True)
        for sid in free:
            add('build',kind,sid,regions[sid],0,0)
    if data['queue_count']:
        from .queue_evidence import describe
        status['construction']['projects']=describe(data,regions)
    for item in sorted(set(data['priority'])):
        pos,building,sid=item.split('|')
        if int(pos)>1 and int(sid) in regions and building.startswith('building_'):
            add('priority',int(pos),building[9:],int(sid),regions[int(sid)])
    # A PM must match BOTH this month's save and a currently commandable, unambiguous live row.
    sites,staff,book,summary=observations(turn.facilities,cid,data,prices or status['market'])
    if not prices:
        raise ValueError(f'{tag}: incomplete market, no prices observed')
    offered,summary['pm_counts']=pm_menu(data['pm'],sites,staff,book,turn.date)
    for args in offered:add('pm',*args)
    status.update(industry_signals=summary,market_orders=book)
    status['tariffs']={good:[s for s in TARIFFS if good in data['has'+s]] for good in _goods() if good in status['market']}
    army=dict(x.split('|',1) for x in data['army'] if '|' in x)
    status['military']={'at_war':bool(data['at_war']),'in_diplomatic_play':bool(data['in_play']),
                       'battalions':integer('battalions'),'ships':integer('ships'),'formations':[]}
    for item in sorted(data['forces']):
        sid,regulars,current,maximum=item.split('|')
        if sid in army:
            status['military']['formations'].append([army[sid],int(regulars),int(current),int(maximum),sid in data['mobilized']])
    for sid in sorted(data['demob']):
        if sid in army:add('demobilize',sid,army[sid])
    generals={}
    for line in data['general']:
        gid,name,rank=line.split('|',2)
        generals[gid]=[clean(name),clean(rank)]
    status['military']['generals']=sorted(generals.values())
    staff_report(status,data,regions,generals,army,clean)
    if data['stance_option'] and data['fd_counts']:
        from .play_stance import choices
        for args in choices(data,turn.date,clean):add('play_stance',*args)
    if data['dip_budget'] or data['diplomacy']:
        offers(tag,turn.partners,data,status,add)
    for sid,(owner,region) in turn.colonies.items():
        if owner==cid and not any(x['region']==region for x in status['colonies']):
            status['colonies'].append({'region':region,'progress_in_save':turn.colony_progress.get(sid)})
    for item in sorted(set(data['assign'])):
        gid,sid=item.split('|')
        if gid in generals and sid in army:add('assign',gid,sid,generals[gid][0],army[sid])

    return sites,staff

def seat_for(turn,tag,rows):
    if tag not in TAGS: raise ValueError("unknown country")
    status=json.loads(turn.packet(tag,turn.date))
    candidates=status.pop('options',{})
    data=defaultdict(list)
    for raw in rows:
        country,kind,details=raw.split('|',2)
        if country!=tag:raise ValueError('Other country data in seat feed')
        data[kind].append(details if kind in ('desk_help','option_help') else re.sub(r'\x15(?:!|[^\s\x15]+ ?)', '',details))
    if data['seat']!=[str(turn.seats()[tag][0])]:
        raise ValueError('Unexpected game seat. No information dispatched')
    if len(data['leg'])!=1 or len(data['rank'])!=1:raise ValueError("Incomplete live snapshot")
    status.update(legitimacy=int(data['leg'][0]),rank_tier_code=int(data['rank'][0]),
                  government=sorted(set(data['ig'])))
    status.update(_live_budget_levels(data))
    decisions,journal=read_desk(status,data['desk_help'])
    status.pop('tag',None)
    status.pop('date',None)
    status['institutions']=[s.split('|') for s in sorted(set(data['ins']))]
    prices=dict(x.split('|',1) for x in data['price'])
    status['market']={k:int(prices[k]) for k in _goods() if k in prices}
    status['armies']=[v.split('|',1)[1] for v in sorted(data['army']) if '|' in v]
    actions=[]
    def add(kind,*args):
        if all(allow_literal(v) for v in args if type(v)!=int):
            actions.append(Action(kind,tuple(args)))
    sites,staff=enrich(turn,tag,status,candidates,data,add,prices)
    status['site_jobs']=site_jobs(actions,sites,staff)
    for key in BUDGET:
        for lvl,suffix in LEVELS.items():
            if lvl in data[key+suffix]:add(key,lvl)
    for typ in TECH:
        for label in sorted(set(data['res'+typ])):
            if data['res'+typ].count(label)==1:add('research',typ,label)
    for item in sorted(set(data['law'])):
        if data['law'].count(item)==1:add('law',item)
    actions.extend(Action('decision',args) for args in decisions)
    for i in range(1,6):
        for label in sorted(set(data['level'+str(i)])):
            if all(row[0]!=label or str(i) not in row[1:3] for row in status['institutions']):add('institution',label,i)
    actions.extend(Action('journal',args) for args in journal)
    for good in _goods():
        for suffix in TARIFFS:
            if good in data['can'+suffix]:add('tariff',good,suffix)
    for x in sorted(data['promote']):
        if x.count('|')==1:add("promote",*x.split('|'))
    army=dict(x.split('|',1) for x in data['army'] if '|' in x)
    for sid in sorted(data['mob']):
        if sid in army:add('mobilize',sid,army[sid])
    for i in range(3):
        value=data['gov'+str(i)]
        if len(value)==1:
            predicted,radicals,loyalists=map(int,value[0].split('|'))
            add('reform',i,predicted,radicals,loyalists)
            groups=sorted({clean(v) for v in data['cabinet'+str(i)]})
            if groups:status.setdefault('cabinet_options',{})[str(i)]=groups
    append_events(status,actions,data,turn.date)
    if len(actions)!=len(set(actions)):raise ValueError("Ambiguous catalog")
    return Seat(tag,turn.date,status,actions,turn.public(tag))

def append_events(status,actions,data,date):
    y,m,d=map(int,date.split(".")[:3])
    days=calendar.monthrange(y,m)[1]-d+1
    events=[parse_event(value,clean) for value in data['pending']]
    seen=Counter(row['id'] for row in events)
    deadlines={}
    for row in events:
        row['due']=row['days']<=days
        if seen[row['id']]>1:
            row['separate_review']=True
        else:
            deadlines[row['id']]=row
    status["events"]=sorted(events,key=lambda row:(row['id'],row['days'],row.get('category',''),row.get('position',0)))
    options=defaultdict(list)
    for item in data['event']:
        if item.count('|')>=2:
            key,idx,title=item.split('|',2)
            if re.fullmatch(r'[A-Za-z_0-9]+\.[0-9]+',key) and idx.isdigit():
                options[key].append((int(idx),clean(title)))
    offered=set()
    for key,choices in options.items():
        if seen[key]!=1 or len({v[0] for v in choices})!=len(choices):continue
        for i,title in sorted(choices):
            actions.append(Action('event',(key,i,title)))
            offered.add((key,str(i)))
    effects=defaultdict(list)
    for item in data['option_help']:
        if item.count('|')>=2:
            key,index,raw=item.split('|',2)
            if (key,index) in offered:effects[key,index].append(raw)
    for (key,index),texts in effects.items():
        if len(texts)!=1:continue
        raw=re.sub(r'\x15indent_newline:\d+ ?', '\n', texts[0])
        if 'AS_ROW ' in raw or re.search(r'(?m)^\s*[A-Z]{3}\|',raw):continue
        lines=(plain(line,6000) for line in raw.splitlines())
        value='\n'.join(filter(None,lines))
        if value:deadlines[key].setdefault('effects',{})[index]=value
    for key,info in deadlines.items():
        if info["due"]: actions.append(Action("allow_expiry",(key,)))

def validate(seats,replies,date):
    if set(seats)!=set(TAGS) or set(replies)!=set(TAGS): raise ValueError("Each registered cabinet must respond, [] is allowed")
    result={}
    for tag in TAGS:
        seat=seats[tag]
        if (seat.tag,seat.date)!=(tag,date): raise ValueError('Wrong country or stale seat')
        result[tag]=seat.select(replies[tag])
    return result
