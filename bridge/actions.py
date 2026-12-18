"""Translate seat-specific choices to the same game commands used in vanilla GUI scripts."""
from __future__ import annotations
from dataclasses import dataclass
import re
from .mechanics import REGIONS, difference
from .engine import actor, and_, atom, at, console, context, emit, model, PAUSED, state
from .journal_desk import BUTTON, DECISION, desk_rows, match_control, ok_buttons
from .partner_desk import DIRECT, KINDS, partner_rows, submit

LEVELS = dict(very_low="VeryLow",low="Low",medium="Medium",high="High",very_high="VeryHigh")
BUDGET = {"tax":("SetTaxLevel","HasAnyTaxes"),"civil":("SetGovernmentWageLevel","HasGovernmentWages"),
          "milpay":("SetMilitaryWageLevel","HasMilitaryWages")}
TECH = ("Production","Society","Military","Other")
def eq(expr,s): return f"EqualTo_string({expr},{atom(s)})"
def local_country(): return "GetMetaPlayer.GetPlayedOrObservedCountry"
def local(tag,y,m): return and_(PAUSED,at(y,m),eq(local_country()+'.GetTagName',tag))
def wrap(tag,source,body):return context(actor(tag),model('Country.'+source,body))
def research_cmd(): return "Technology.Research(Country.Self)"
def dip(tag,target,kind='improve'):
    # Old three-seat menus used a registered global country instead of a saved locator.
    if kind not in KINDS or tag==target:raise ValueError('invalid direct diplomatic action')
    action=DIRECT[kind.removeprefix('stop_')]
    d=f"GetCountryDiplomaticAction('{action}',{actor(tag)}.Self,{actor(target)}.Self)"
    pact=d+'.IsActivePact'
    active=pact if kind.startswith('stop_') else 'Not('+pact+')'
    gate=and_(active,eq(actor(target)+'.GetTagName',target),no_dialog(d+'.ExecuteAction'),
              'Not('+d+'.RequiresApproval)','Not('+d+'.RequiresConfirmation)')
    return gate,d+'.ExecuteWithConfirmation'
def legal(cmd):return f"IsValid({cmd})"
def bld(kind):
    return f"State.GetBuilding({atom('building_'+kind)}).QueueConstruction"
def combo(*args):
    assert len(args) in range(2,9)
    return 'Concatenate'+str(len(args))+'('+','.join(args)+')'
TARIFFS=tuple(side+'Tariffs'+level for side in ('Import','Export') for level in ('None','Low','High','Max'))
DIPLOMACY={'improve':'increase_relations','damage':'damage_relations','rivalry':'rivalry','embargo':'embargo'}
PM_ACTIVE='Building.AccessProductionMethod(ProductionMethodGroup.Self).GetKey'
PM_TARGET='ProductionMethod.GetKey'
PM_SWITCH='ProductionMethod.GetSwitch(Building.Self)'
PM_GROUP='ProductionMethodGroup.GetKey'
QUEUE='ConstructionQueueElement'
ASSIGN='Character.AssignToFormation(MilitaryFormation.Self)'

def fixed_int(expr,percent=False):
    if percent:expr=f"Multiply_CFixedPoint({expr},'(CFixedPoint)100')"
    return 'ToString_int32(FixedPointToInt('+expr+'))'

def no_dialog(cmd):
    return and_(legal(cmd),'Not(ShouldAskConfirmation('+cmd+'))')

def pm_rows(body):
    return model('State.AccessBuildings',model('Building.AccessProductionMethodGroups',
        model('ProductionMethodGroup.AccessBuildingProductionMethods(Building.Self)',body)))

def pm_allowed():
    return and_('Building.IsActive','Building.GetOwner.IsLocalPlayer',
                f'Not(EqualTo_string({PM_ACTIVE},{PM_TARGET}))',no_dialog(PM_SWITCH))

def colony_rows(record):
    body=''
    for key in REGIONS:
        body+=context('GetStateRegion('+atom(key)+')',record('colonize',
            combo(atom(key),"'|'",'StateRegion.GetNameNoFormatting'),no_dialog('StateRegion.Colonize')))
    return body

def domestic_rows(record,rows):
    code=''
    for name,method in (('capacity','CalcBaseConstructionSpeed'),('government_use','CalcUsedGovernmentConstruction'),
                         ('private_use','CalcUsedPrivateConstruction'),('unused','CalcUnusedConstruction'),
                         ('government_goods','GetGovernmentConstructionGoodsExpenses'),('infamy','GetInfamy'),
                         ('credit','GetRemainingCredit'),('current_week','GetWeeklyBalance')):
        code+=record(name,fixed_int('Country.'+method))
    for power in ('influence','bureaucracy','authority'):
        code+=record(power,fixed_int("Country.GetPowerDelta('"+power+"')"))
    code+=record('queue_weeks','ToString_int32(Country.EstimatedGovernmentConstructionQueueDuration)')
    code+=record('battalions','ToString_int32(Country.GetNumBattalions)')
    code+=record('ships','ToString_int32(Country.GetNumShips)')
    code+=record('at_war',atom('yes'),'Country.IsAtWar')
    code+=record('in_play',atom('yes'),'Country.IsCommittedInDiplomaticPlay')
    law='Country.GetLawBeingEnacted'
    code+=record('checkpoint','ToString_int32('+law+'.GetCheckpointRemainingDays)','Country.IsEnactingLaw')
    for field in ('Progress','SuccessChance','AdvanceChance','DebateChance','StallChance'):
        code+=record('law'+field,fixed_int(law+'.GetCheckpoint'+field,True),'Country.IsEnactingLaw')
    code+=rows('AccessStates','regional',combo('State.GetIDString',"'|'",fixed_int('State.GetInfrastructureBalance'),
        "'|'",fixed_int('State.GetMarketAccess',True),"'|'",'ToString_int64(State.GetNumUnemployedWorkingAdults)'))
    code+=rows('AccessInterests','interest','Interest.GetStrategicRegion.GetNameNoFormatting','Interest.IsActive')
    tier=combo('StrategicRegion.GetNameNoFormatting',"'|'", "Select_CString(Interest.IsActive,'1','0')",
               "'|'",'Country.GetCurrentInterestTierTypeIn(StrategicRegion.Self).GetNameNoFormatting')
    code+=model('Country.AccessInterests',context('Interest.GetStrategicRegion',
        record('interest_tier',tier,'StrategicRegion.IsValid')))
    code+=rows('AccessStates','colony',combo('State.GetIDString',"'|'",'ToString_int32(State.GetColonyProgressAsDays)'),
               'State.IsBeingColonized')
    code+=rows('AccessStates','paused_colony','State.GetIDString',and_('State.IsBeingColonized','State.IsColonizationPaused'))
    code+=rows('AccessStates','toggle_colony','State.GetIDString',and_('State.IsBeingColonized',no_dialog('State.TogglePauseColonization')))
    queue=combo('ToString_int32('+QUEUE+'.GetQueueNumber)',"'|'",QUEUE+'.GetBuilding.GetBuildingType.GetKey',"'|'",'State.GetIDString')
    code+=model('Country.AccessGovernmentConstructionQueue',context(QUEUE+'.GetState',
        record('priority',queue,and_('Not('+QUEUE+'.IsPrivatelyFundedConstruction)',legal(QUEUE+'.MoveToTop')))))
    code+=model('Country.AccessStates',pm_rows(record('pm',combo('Building.GetIDString',"'|'",PM_GROUP,"'|'",PM_ACTIVE,"'|'",PM_TARGET),pm_allowed())))
    army='MilitaryFormation.'
    code+=rows('GetMilitaryFormationsArmy','forces',combo(army+'GetIDString',"'|'",'ToString_int32('+army+'GetNumRegulars)',
             "'|'",'ToString_int64('+army+'GetCurrentManpower)',"'|'",'ToString_int64('+army+'GetMaxManpower)'))
    code+=rows('GetMilitaryFormationsArmy','mobilized',army+'GetIDString',army+'IsMobilized')
    code+=rows('GetMilitaryFormationsArmy','demob',army+'GetIDString',and_(army+'IsMobilized',no_dialog(army+'Demobilize')))
    code+=rows('AccessGenerals','general',combo('Character.GetIDString',"'|'",'Character.GetFullNameNoFormatting',"'|'",'Character.GetRankName'))
    code+=model('Country.AccessGenerals',model('Country.GetMilitaryFormationsArmy',
        record('assign',combo('Character.GetIDString',"'|'",army+'GetIDString'),
               and_('Character.IsGeneral','Not(Character.IsBusy)',no_dialog(ASSIGN)))))
    return code+colony_rows(record)

def catalogue_body(tag,y,m,targets,building_types=None):
    """Static binding names. No game text or model-supplied string is evaluated."""
    if building_types is None:
        from .config import BUILDINGS
        building_types = BUILDINGS
    c=actor(tag)
    gate=local(tag,y,m)
    seq=iter(range(10000))
    def record(k,val,guard="IsInGame",delay=.16):
        return state("scan_"+str(next(seq))+"_"+k,and_(gate,guard),[emit(tag+'|'+k+'|',val)],delay)
    def rows(table,k,val,guard="IsInGame"):
        return model("Country."+table,record(k,val,guard))
    from .staff import collect_staff
    from .industry_desk import jobs_rows,market_rows
    from .queue_evidence import rows as queue_rows
    body=record('seat','Country.GetIDString')+domestic_rows(record,rows)+collect_staff(tag,record,rows)+queue_rows(record)
    body+=jobs_rows(record)
    body+=record('leg','ToString_int32(Country.GetGovernmentLegitimacy)')
    body+=record('rank','ToString_int32(Country.GetRankNumber)')
    body+=rows('AccessAllInterestGroups','ig','InterestGroup.GetNameNoFormatting','InterestGroup.IsInGovernment')
    body+=rows('AccessLawsWithGovernmentOrMovementSupport','law','Law.GetNameNoFormatting',legal('Law.StartEnacting'))
    for typ in TECH:
        body+=rows('AccessResearchableTechnologies'+typ,'res'+typ,'Technology.GetNameNoFormatting',legal(research_cmd()))
    body+=rows('AccessInstitutions','ins',combo('Institution.GetNameNoFormatting',"'|'",
               'ToString_int32(Institution.GetInvestmentLevel)',"'|'",'ToString_int32(Institution.GetTargetInvestmentLevel)'))
    for level in range(1,6):
        cmd=f"Institution.StartChangingLevelTo('(int32){level}')"
        body+=rows('AccessInstitutions','level'+str(level),'Institution.GetNameNoFormatting',
            and_(f"Not(EqualTo_int32(Institution.GetInvestmentLevel,'(int32){level}'))",
                 f"Not(EqualTo_int32(Institution.GetTargetInvestmentLevel,'(int32){level}'))",legal(cmd)))
    body+=desk_rows(record)
    body+=rows('AccessGenerals','promote',combo('Character.GetIDString',"'|'",'Character.GetFullNameNoFormatting'),
               legal('Character.GetPromoteCommand'))
    body+=rows('GetMilitaryFormationsArmy','army',combo('MilitaryFormation.GetIDString',"'|'",
               'MilitaryFormation.GetNameNoFormatting'),'MilitaryFormation.IsArmy')
    body+=rows('GetMilitaryFormationsArmy','mob','MilitaryFormation.GetIDString',legal('MilitaryFormation.Mobilize'))
    goods_ctx=and_(gate,'Goods.HasMarketContext','Goods.GetMarket.IsSame(Country.GetCapital.GetMarket)')
    prices=record('price',combo('Goods.GetKey',"'|'","ToString_int32(FixedPointToInt(Goods.GetMarketPrice))"),goods_ctx)
    prices+=market_rows(record,goods_ctx)
    for suffix in TARIFFS:
        current='Country.Has'+suffix+'(Goods.Self)'
        prices+=record('has'+suffix,'Goods.GetKey',and_(goods_ctx,current))
        prices+=record('can'+suffix,'Goods.GetKey',and_(goods_ctx,'Not('+current+')',legal('Country.Set'+suffix+'(Goods.Self)')))
    market='Market.GetGoodsSortedByBalance'
    market_size=record('market_size','ToString_int32(GetDataModelSize('+market+'))',delay=.38)
    body+=context("Country.GetCapital.GetMarket",model(market,prices)+market_size)
    for typ in dict.fromkeys(building_types):
        if not re.fullmatch(r"[A-Za-z0-9_]+", typ):
            raise ValueError("invalid building type")
        body+=rows('AccessStates','build_'+typ,'State.GetIDString',no_dialog(bld(typ)))
    for kind,(meth,prereq) in BUDGET.items():
        for lvl,tail in LEVELS.items():
            body+=record(kind+tail,atom(lvl),and_("Country."+prereq,legal("Country."+meth+tail)))
    from .play_stance import options
    body+=partner_rows(tag,targets,record)+options(record)
    return context(c,body)

@dataclass(frozen=True)
class Action:
    kind: str
    args: tuple
    def description(self):
        if self.kind=='play_stance':
            from .play_stance import describe
            return describe(self.args)
        if self.kind in KINDS:return [self.kind,self.args[0]]
        if self.kind=="journal":return [self.kind,*self.args[:2]]
        if self.kind=="decision":return [self.kind,self.args[0]]
        if self.kind=="pm":
            bid,group,old,new,kind,region,levels=self.args
            return ['pm',kind,region,levels,old,new,difference(old,new)]
        if self.kind=='assign':return [self.kind,*self.args[2:]]
        if self.kind in ('pause_colony','resume_colony'):return [self.kind,self.args[1]]
        if self.kind=='priority':return [self.kind,self.args[0],self.args[1],self.args[3]]
        if self.kind=="build":return [self.kind,self.args[0],self.args[2],self.args[3],self.args[4]]
        if self.kind=="research":return [self.kind,self.args[1]]
        if self.kind=="promote":return [self.kind,self.args[1]]
        return [self.kind,*self.args]
    def group(self):
        if self.kind=='pm':return ('pm',self.args[0],self.args[1])
        if self.kind.removeprefix('stop_') in DIPLOMACY:return ('dip',self.args[0])
        if self.kind in ('pause_colony','resume_colony'):return ('colony_sid',int(self.args[0]))
        if self.kind in ('mobilize','demobilize'):return ('mobilization',self.args[0])
        if self.kind=='tariff':
            return ('tariff',self.args[0],'Import' if self.args[1].startswith('Import') else 'Export')
        if self.kind=='priority':return ('priority',)
        if self.kind=='colonize':return ('colonize',self.args[0])
        if self.kind in ('assign','promote','decision'):return (self.kind,self.args[0])
        if self.kind=='journal':return ('journal',self.args[0],self.args[1])
        if self.kind=="allow_expiry": return ("event",self.args[0])
        if self.kind=='build':return ('build',self.args[0],self.args[1])
        if self.kind in BUDGET or self.kind in ('law','reform','research'):
            return (self.kind,)
        from . import controls
        if controls.is_custom(self.kind):
            return controls.group(self)
        return (self.kind,self.args[0])
    def colony_identifiers(self):
        """Aliases available on one colony command; intersects only the same target."""
        kind,args=self.kind,self.args
        if kind=='colonize':
            return {('region',str(args[0]).upper()),
                    ('name',' '.join(str(args[1]).split()).casefold())}
        if kind in ('pause_colony','resume_colony'):
            return {('sid',int(args[0])),('region',str(args[1]).upper())}
        if kind in ('colony_growth_pause','colony_growth_resume'):
            return {('sid',int(args[0])),
                    ('name',' '.join(str(args[1]).split()).casefold())}
        return set()
    def conflicts_with(self,other):
        if self.kind=='build' or other.kind=='build':return False
        a,b=self.group(),other.group()
        if a is not None and a==b:return True
        return bool(self.colony_identifiers() & other.colony_identifiers())

def compile_action(tag,y,m,a,seq):
    k=a.kind
    values=a.args
    gate=local(tag,y,m)
    def issue(command,more="IsInGame",override=None):
        ok=and_(gate,more,legal(command)) if override is None else and_(gate,more)
        call=f"Execute({command})" if override is None else override
        return state("submit_"+str(seq),ok,[emit(tag+'|attempt|',atom(str(seq))),call],.12+.10*seq)
    if k=='play_stance':
        from .play_stance import compile_order
        return compile_order(tag,y,m,values,issue)
    if k=="pm":
        bid,group,old,new,kind,region,levels=values
        match=and_(pm_allowed(),eq('Building.GetIDString',str(bid)),eq('Building.GetBuildingType.GetKey','building_'+kind),
                   eq(PM_GROUP,group),eq(PM_ACTIVE,old),eq(PM_TARGET,new))
        return wrap(tag,'AccessStates',pm_rows(issue(PM_SWITCH,match)))
    if k=='priority':
        index,kind,sid,_=values
        match=and_('Not('+QUEUE+'.IsPrivatelyFundedConstruction)',eq('State.GetIDString',str(sid)),
                   eq(QUEUE+'.GetBuilding.GetBuildingType.GetKey','building_'+kind),
                   f"EqualTo_int32({QUEUE}.GetQueueNumber,'(int32){int(index)}')")
        return wrap(tag,'AccessGovernmentConstructionQueue',context(QUEUE+'.GetState',issue(QUEUE+'.MoveToTop',match)))
    if k=='colonize':
        key=values[0]
        if key not in REGIONS:raise ValueError('unknown state region')
        return context('GetStateRegion('+atom(key)+')',issue('StateRegion.Colonize',no_dialog('StateRegion.Colonize')))
    if k in ('pause_colony','resume_colony'):
        paused='State.IsColonizationPaused'
        match=and_(eq('State.GetIDString',str(values[0])),'State.IsBeingColonized',
                   paused if k=='resume_colony' else 'Not('+paused+')',no_dialog('State.TogglePauseColonization'))
        return wrap(tag,'AccessStates',issue('State.TogglePauseColonization',match))
    if k=='demobilize':
        match=and_(eq('MilitaryFormation.GetIDString',values[0]),'MilitaryFormation.IsMobilized',no_dialog('MilitaryFormation.Demobilize'))
        return wrap(tag,'GetMilitaryFormationsArmy',issue('MilitaryFormation.Demobilize',match))
    if k=='assign':
        general,army=values[:2]
        match=and_('Character.IsGeneral','Not(Character.IsBusy)',eq('Character.GetIDString',general),
                   eq('MilitaryFormation.GetIDString',army),no_dialog(ASSIGN))
        return wrap(tag,'AccessGenerals',model('Country.GetMilitaryFormationsArmy',issue(ASSIGN,match)))
    if k in BUDGET:
        method,flag=BUDGET[k]
        return context(actor(tag), issue('Country.'+method+LEVELS[values[0]],'Country.'+flag))
    if k=="build":
        kind,sid=values[:2]
        return wrap(tag,"AccessStates",issue(bld(kind),and_(eq("State.GetIDString",str(sid)),no_dialog(bld(kind)))))
    if k=="law":
        return wrap(tag,"AccessLawsWithGovernmentOrMovementSupport",issue("Law.StartEnacting",eq("Law.GetNameNoFormatting",values[0])))
    if k=="research":
        typ,n=values
        if typ not in TECH:raise ValueError("technology category")
        return wrap(tag,"AccessResearchableTechnologies"+typ,issue(research_cmd(),eq("Technology.GetNameNoFormatting",n)))
    if k=="institution":
        n,l=values
        if l not in range(1,6):raise ValueError("institution level")
        guard=and_(eq("Institution.GetNameNoFormatting",n),f"Not(EqualTo_int32(Institution.GetTargetInvestmentLevel,'(int32){l}'))")
        return wrap(tag,"AccessInstitutions",issue(f"Institution.StartChangingLevelTo('(int32){l}')",guard))
    if k=="decision":
        return wrap(tag,'GetDecisions',issue(DECISION,match_control(k,values)))
    if k=="journal":
        return wrap(tag,"AccessActiveJournalEntries",model("JournalEntry.GetScriptedButtons",
                    issue(BUTTON,match_control(k,values))))
    if k.removeprefix("stop_") in DIPLOMACY:
        if len(values)!=1:return submit(tag,k,values,issue)
        active,execute=dip(tag,values[0],k)
        return issue(None,active,execute)
    if k=="tariff":
        goods,suffix=values
        if suffix not in TARIFFS:raise ValueError('tariff')
        checks=and_('Goods.HasMarketContext','Goods.GetMarket.IsSame(Country.GetCapital.GetMarket)',eq("Goods.GetKey",goods))
        act=issue('Country.Set'+suffix+'(Goods.Self)',and_(checks,'Not(Country.Has'+suffix+'(Goods.Self))'))
        return context(actor(tag),context('Country.GetCapital.GetMarket',model('Market.GetGoodsSortedByBalance',act)))
    if k=="mobilize":
        check=and_(eq('MilitaryFormation.GetIDString',values[0]),'Not(MilitaryFormation.IsMobilized)')
        return wrap(tag,'GetMilitaryFormationsArmy',issue('MilitaryFormation.Mobilize',check))
    if k=="promote":
        return wrap(tag,'AccessGenerals',issue('Character.GetPromoteCommand',eq('Character.GetIDString',values[0])))
    raise ValueError(f"No validated dispatch for {k}")
