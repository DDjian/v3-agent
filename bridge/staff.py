"""Departmental reports. All live calls use the current seat's game-visible panels."""
from collections import defaultdict
from .engine import TAGS,actor,atom,model,and_
from .actions import TECH,DIPLOMACY,combo,fixed_int,legal,research_cmd
from .adviser import analyse

FINANCE={
    'weekly_income':'WeeklyIncome','weekly_expenses':'WeeklyExpenses',
    'income_tax':'IncomeTaxIncome','poll_tax':'PollTaxIncome','consumption_tax':'ConsumptionTaxIncome',
    'interest':'InterestPayment','investment_pool':'InvestmentPool',
    'uncollected_tax':'UnrealizedTaxesFromUncollected','tax_waste':'UnrealizedTaxesFromWaste',
    'government_goods':'GovernmentGoodsExpenses','government_wages':'GovernmentWagesExpenses',
    'military_wages':'MilitaryWagesExpenses','military_goods':'MilitaryGoodsExpenses',
    'government_construction_goods':'GovernmentConstructionGoodsExpenses',
    'investment_income':'InvestmentIncome','market_fees':'MarketFeesIncome',
}

def columns(*fields):
    values=[]
    for v in fields:values.extend(["'|'",v])
    return combo(*values[1:])

def collect_staff(tag,record,rows):
    body=''
    for field,fn in (('reserve_pct','GetGoldReserveRatio'),('debt_pct','GetCreditRatio'),
                     ('max_credit','GetMaxCredit'),('innovation','GetWeeklyInnovation')):
        body+=record(field,fixed_int('Country.'+fn,fn.endswith('Ratio')))
    for fn in ('GDP',*FINANCE.values()):
        body+=record(fn,fixed_int('Country.Get'+fn))
    body+=record('insufficient','ToString_int32(Country.GetNumInsufficientTaxCapacityStates)')
    for fn in ('NumRadicals','NumLoyalists'):
        body+=record(fn,'ToString_int64(Country.Get'+fn+')')
    body+=record('ruler','Country.GetRuler.GetFullNameNoFormatting')
    body+=record('sol','Country.GetFormattedStandardOfLivingAll')
    body+=rows('AccessGenerals','command',columns('Character.GetIDString','Character.GetMilitaryFormation.GetNameNoFormatting'),'Character.HasMilitaryFormation')
    mf='MilitaryFormation.'
    body+=rows('GetMilitaryFormationsArmy','hq',columns(mf+'GetIDString',mf+'GetCurrentHQ.GetName',fixed_int(mf+'GetOrganizationRaw'),fixed_int(mf+'GetSupplyRaw')),mf+'GetCurrentHQ.IsValid')
    body+=rows('GetMilitaryFormationsArmy','front',columns(mf+'GetIDString',mf+'GetCurrentFront.GetNameNoFormatting'),mf+'GetCurrentFront.IsValid')
    body+=rows('AccessStates','infra',columns('State.GetIDString',fixed_int('State.GetInfrastructure'),fixed_int('State.GetInfrastructureUsage')))
    body+=rows('GetInForceTreaties','treaty',columns('Treaty.GetNameNoFormatting','Treaty.GetOtherCountry(GetPlayer.Self).GetNameNoFormatting'))
    body+=model('Country.GetInForceTreaties',model('Treaty.GetAllArticles',record('terms',columns('Treaty.GetNameNoFormatting','Treaty.GetOtherCountry(GetPlayer.Self).GetNameNoFormatting','Article.GetNameNoFormatting'))))
    bloc='Country.GetPowerBloc.'
    body+=record('bloc',columns(bloc+'GetNameNoFormatting',bloc+'GetLeader.GetNameNoFormatting',fixed_int(bloc+'GetCohesion'),'ToString_int32('+bloc+'GetNumMembers)'),'Country.IsInPowerBloc')
    body+=rows('AccessActiveDiplomaticPlays','crisis',columns('DiplomaticPlay.GetName','DiplomaticPlay.GetPhaseName','DiplomaticPlay.GetInitiator.GetNameNoFormatting','DiplomaticPlay.GetTarget.GetNameNoFormatting'))
    body+=model('Country.AccessActiveDiplomaticPlays',model('DiplomaticPlay.AccessUndecided',record('sway',columns('DiplomaticPlay.GetName','Country.GetNameNoFormatting'),"DiplomaticPlay.CanSwayCountry(GetPlayer.Self,Country.Self)")))
    body+=rows('AccessWars','war','War.GetNameNoFormatting')
    body+=model('Country.AccessWars',model('War.AccessFronts',record('warfront',columns('War.GetNameNoFormatting','Front.GetNameNoFormatting'))))
    war=record('conflict',columns('War.GetNameNoFormatting',fixed_int('War.GetWarSupport(Country.Self)'),
                                  fixed_int('War.GetCasualties(Country.Self)')))
    front=columns('Front.GetNameNoFormatting',*['ToString_int32(Front.GetPlayer'+fn+')'
                  for fn in ('AdvantageRaw','SideNumUnitsAtFront','SideNumUnitsTraveling')])
    body+=model('Country.AccessWars',war+model('War.AccessFronts',record('front_stats',front)))
    for typ in TECH:
        body+=rows('AccessResearchableTechnologies'+typ,'tech'+typ,columns('Technology.GetNameNoFormatting',fixed_int('Technology.GetCost(Country.Self)'),fixed_int('Technology.GetProgress(Country.Self)')),legal(research_cmd()))
    for other in TAGS:
        if tag==other:continue
        for k,action in DIPLOMACY.items():
            d=f"GetCountryDiplomaticAction('{action}',{actor(tag)}.Self,{actor(other)}.Self)"
            cmd=d+'.ExecuteAction'
            prefix=(atom(other),atom(k))
            body+=record('blocked',columns(*prefix,'GetDesc('+cmd+')'),'Not('+legal(cmd)+')')
            body+=record('blocked',columns(*prefix,atom('需外交确认窗口')),and_(legal(cmd),d+'.RequiresConfirmation'))
    from .front_desk import front_rows
    from .politics_desk import politics_rows
    return body+front_rows(record)+politics_rows(record)

def staff_report(status,data,regions,generals,army,clean):
    def pair(key):
        return sorted([clean(x) for x in line.split('|')] for line in set(data[key]))
    def one(k):return int(data[k][0])
    def measured(key,convert=int):
        vals=data.get(key,())
        return convert(vals[0]) if len(vals)==1 and vals[0].strip() else None
    for key in ('reserve_pct','debt_pct','max_credit'):status['resources'][key]=one(key)
    status.update(live_gdp=measured('GDP'),live_sol=measured('sol',clean),ruler=measured('ruler',clean),
                  radicals=measured('NumRadicals'),loyalists=measured('NumLoyalists'))
    status['budget']={key:measured(fn) for key,fn in FINANCE.items()}
    status['budget']['insufficient_tax_states']=measured('insufficient')
    infra={}
    for entry in data['infra']:
        sid,have,use=map(int,entry.split('|'))
        if sid in regions:infra[regions[sid]]=(have,use)
    status['native_advice']=analyse(status,infra)
    mil=status['military']
    mil['commanders']=[[generals[gid][0],clean(force)] for gid,force in pair('command') if gid in generals]
    mil['deployment']=[[army[sid],hq,int(org),int(supply)] for sid,hq,org,supply in pair('hq') if sid in army]
    mil['on_front']=[[army[sid],front] for sid,front in pair('front') if sid in army]
    mil['wars']=sorted({clean(x) for x in data['war']})
    mil['fronts']=pair('warfront')
    # The front probe uses the player's side. Do not join similarly named fronts across wars.
    mil['war_status']=[dict(name=name,support=int(s) if s else None,casualties=int(c) if c else None)
                       for name,s,c in pair('conflict')] or (None if mil.get('at_war') or mil['wars'] else [])
    mil['front_status']=[dict(name=name,advantage_raw=int(a) if a else None,
                              side_at_front=int(n) if n else None,side_traveling=int(t) if t else None)
                         for name,a,n,t in pair('front_stats')] or (None if mil['fronts'] else [])
    dip=status['diplomacy']={'plays':pair('crisis'),'swayable':pair('sway'),'blocked':{},'treaties':[]}
    if data['bloc']:
        name,lead,cohesion,count=data['bloc'][0].split('|')
        dip['bloc']={'name':clean(name),'leader':clean(lead),'cohesion':int(cohesion),'members':int(count)}
    terms=defaultdict(set)
    for name,partner,term in pair('terms'):terms[name,partner].add(term)
    for name,partner in pair('treaty'):
        dip['treaties'].append([name,partner,sorted(terms[name,partner])])
    for r in data['blocked']:
        other,kind,reason=r.split('|',2)
        dip['blocked'].setdefault(other,{})[kind]=clean(reason) or '当前不可用'
    tech=status['technology']={'weekly_innovation':one('innovation')}
    for kind in TECH:
        tech[kind]=[[name,int(cost),int(progress)] for name,cost,progress in pair('tech'+kind)]
    if data.get('fd_counts'):
        from .front_desk import front_report
        front_report(status,data,army,clean)
    from .politics_desk import politics_report
    politics_report(status,data)
