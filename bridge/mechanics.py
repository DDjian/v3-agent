"""Extract numeric 1.15.3 tooltips from the local installation for the referee."""
import re
from .config import METHODS, REGIONS


def extract(GAME):
    methods={}
    for p in sorted((GAME/'common/production_methods').glob('*.txt')):
        if p.name[:2] not in ('01','02','03','04','07','09','11','13'):continue
        raw=re.sub('#[^\n]*','',p.read_text('utf-8-sig'))
        for name,block in re.findall(r'(?ms)^(pm_\w+)\s*=\s*\{(.*?)^\}',raw):
            vals={}
            for key,v in re.findall(r'(?m)^\s*((?:goods_(?:input|output)_\w+|country_(?:construction|bureaucracy|weekly_innovation)|state_infrastructure|building_employment_\w+)_add)\s*=\s*(-?[\d.]+)\s*$',block):
                key=key.removesuffix('_add').replace('goods_input_','in_').replace('goods_output_','out_').removeprefix('country_')
                if key.startswith('building_employment_'): key='jobs'
                vals[key]=vals.get(key,0)+(float(v) if '.' in v else int(v))
            methods[name]=vals
    regions=[]
    for p in sorted((GAME/'map_data/state_regions').glob('*.txt')):
        if p.name[:2] not in ('03','04','05','06','07','12','13'):continue
        regions+=re.findall(r'(?m)^(STATE_[A-Z_0-9]+)\s*=\s*\{',p.read_text('utf-8-sig'))
    return {'methods':methods,'regions':sorted(set(regions))}

def difference(old,new):
    """Base changes per full level. Actual staffing and market prices still matter."""
    if old not in METHODS or new not in METHODS:return {}
    a,b=METHODS[old],METHODS[new]
    return {k:b.get(k,0)-a.get(k,0) for k in sorted(a.keys()|b.keys()) if a.get(k,0)!=b.get(k,0)}

def sector_cost(active,prices):
    result={}
    for name in sorted(set(active)):
        row=METHODS.get(name,{})
        goods={k[3:]:v for k,v in row.items() if k.startswith('in_')}
        if 'construction' in row and goods and set(goods)<=set(prices):
            result[name]={'added_capacity':row['construction'],'inputs':goods,
                          'full_use_materials_at_market_prices':round(sum(prices[k]*v for k,v in goods.items()))}
    return result
