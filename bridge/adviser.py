"""Read-only advice. Numeric thresholds belong to this install. Decisions belong to the cabinet."""
from __future__ import annotations
import re
from .config import NATIVE

WANTED=('CONSTRUCTION_DEBT_PAUSE','CONSTRUCTION_DEBT_RESUME',
        'CONSTRUCTION_DEBT_PAUSE_CRITICAL_CONSTRUCTION','PRODUCTION_METHOD_UNDESIRABLE_GOODS_PRICE_THRESHOLD',
        'MONEY_SPENDING_INFRASTRUCTURE_CRITICAL_THRESHOLD','MONEY_SPENDING_INFRASTRUCTURE_DESIRED_THRESHOLD',
        'MONEY_SPENDING_CONSTRUCTION_CRITICAL_THRESHOLD','MONEY_SPENDING_CONSTRUCTION_EXCESSIVE_THRESHOLD',
        'MONEY_SPENDING_MIN_GOLD_RESERVE_FRACTION_TO_ADD_SHOULD_HAVE','MONEY_SPENDING_MIN_GOLD_RESERVE_FRACTION_TO_ADD_WANTS_TO_HAVE')

def extract(GAME):
    c=GAME/'common'
    lines=(c/'defines/00_ai.txt').read_text('utf-8-sig').splitlines()
    found={}
    for i,line in enumerate(lines,1):
        m=re.match(r'\s*([A-Z_]+)\s*=\s*([-\d.]+)\s*(?:#|$)',line)
        if m and m[1] in WANTED:found[m[1]]={'value':float(m[2]),'line':i}
    if found.keys()!=set(WANTED):raise ValueError('unrecognized AI definitions')
    strategy=(c/'ai_strategies/01_admin_strategies.txt').read_text('utf-8-sig')
    strategy=strategy.split('ai_strategy_industrial_expansion = {',1)[1].split('\n}',1)[0]
    supply=re.findall(r'(?m)^\s*(\w+)\s*=\s*\{[ \t]*stance\s*=\s*wants_high_supply[ \t]*\}',strategy)
    goods=(c/'goods/00_goods.txt').read_text('utf-8-sig')
    prices={}
    for name,entry in re.findall(r'(?ms)^(\w+)\s*=\s*\{(.*?)^\}',goods):
        m=re.search(r'(?m)^\s*cost\s*=\s*(\d+)',entry)
        if m:prices[name]=int(m[1])
    if not {'iron','coal','tools'}<=set(supply) or prices.get('iron')!=40:raise ValueError('check price definitions')
    return {'game':'1.15.3','defines':found,'base_price':prices,'industrial_high_supply':supply}

def analyse(own,infra):
    def rule(k):return NATIVE['defines'][k]['value']
    prices=NATIVE['base_price']
    market=own['market']
    expensive={k:round(v/prices[k],2) for k,v in market.items() if prices.get(k) and
               v>prices[k]*rule('PRODUCTION_METHOD_UNDESIRABLE_GOODS_PRICE_THRESHOLD')}
    debt=own['resources']['debt_pct']/100
    critical=rule('MONEY_SPENDING_INFRASTRUCTURE_CRITICAL_THRESHOLD')
    desired=rule('MONEY_SPENDING_INFRASTRUCTURE_DESIRED_THRESHOLD')
    status='high_debt' if debt>=rule('CONSTRUCTION_DEBT_PAUSE') else 'low_debt' if debt<=rule('CONSTRUCTION_DEBT_RESUME') else 'between_thresholds'
    goods=NATIVE['industrial_high_supply']
    return {'industrial_high_supply':[k for k in goods if k in market],
            'inputs_above_base_x1_5':expensive,
            'infra_below_80pct':sorted(k for k,(have,use) in infra.items() if use and have<use*critical),
            'infra_80_to_120pct':sorted(k for k,(have,use) in infra.items() if use and use*critical<=have<use*desired),
            'construction_debt_band':status,
            'noncritical_pause_resume_pct':[round(rule(k)*100) for k in ('CONSTRUCTION_DEBT_PAUSE','CONSTRUCTION_DEBT_RESUME')]}
