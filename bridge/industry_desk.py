"""Paused capital market and active domestic workplaces. No command execution or forecasts."""
from collections import Counter
from .adviser import NATIVE
from .engine import and_, model
from .mechanics import difference

EXTRA = (
    'explosives_factory', 'synthetics_plant', 'automotive_industry', 'electrics_industry',
    'rice_farm', 'maize_farm', 'millet_farm', 'gold_mine', 'coffee_plantation',
    'cotton_plantation', 'dye_plantation', 'opium_plantation', 'tea_plantation',
    'tobacco_plantation', 'banana_plantation', 'silk_plantation', 'art_academy',
    'power_plant', 'rubber_plantation', 'whaling_station', 'oil_rig', 'trade_center',
)


def jobs_rows(record):
    from .staff import columns
    own = and_('Building.IsActive', 'Building.GetOwner.IsLocalPlayer')
    jobs = columns('Building.GetIDString', 'ToString_int64(Building.GetNoOfEmployed)',
                   'ToString_int64(Building.GetEmployeeCap)', "Select_CString(Building.HasAnyInputShortage,'1','0')")
    short = columns('Building.GetIDString', 'Building.GetWorstGoodsShortage.GetKey')
    return model('Country.AccessStates', model('State.AccessBuildings',
        record('jobs',jobs,own) + record('shortage',short,
            and_(own,'Building.HasAnyInputShortage','Building.GetWorstGoodsShortage.IsValid'))))


def market_rows(record, guard):
    from .staff import columns
    def milli(field):
        return "ToString_int32(FixedPointToInt(Multiply_CFixedPoint(Goods.GetMarket"+field+",'(CFixedPoint)1000')))"
    return record('orders', columns('Goods.GetKey',milli('BuyOrders'),milli('SellOrders'),
                  "Select_CString(Goods.HasShortageInMarket,'1','0')"),guard)


def observations(facilities, cid, data, prices):
    """Join only the seat's own buildings. A missing, ambiguous or invalid measurement stays unknown."""
    known = NATIVE['base_price']
    sites = {bid:f for bid,f in facilities.items() if f[0] == cid}
    def unique(key, valid):
        rows = [row.split('|') for row in data.get(key, ())]
        seen = Counter(r[0] for r in rows)
        return {r[0]:r[1:] for r in rows if seen[r[0]] == 1 and valid(r[0])}
    book = {}
    for k, fields in unique('orders', known.__contains__).items():
        if len(fields) == 3 and all(v.isdecimal() for v in fields) and fields[2] in ('0','1'):
            buy,sell,flag = map(int,fields)
            book[k] = [int(prices[k]) if k in prices else None, buy/1000, sell/1000, flag]
    def own(key):
        return key.isdecimal() and str(int(key)) == key and int(key) in sites
    worst = unique('shortage', own)
    staff,shortages = {},[]
    for key, fields in unique('jobs', own).items():
        if len(fields) != 3 or not all(v.isdecimal() for v in fields) or fields[2] not in ('0','1'):
            continue
        n,cap,flag = map(int,fields)
        bid = int(key)
        staff[bid] = [n,cap]
        if flag:
            row = worst.get(key, [])
            good = row[0] if len(row)==1 and row[0] in known else None
            shortages.append([sites[bid][1], sites[bid][3], good])
    summary = {'jobs_coverage':[len(staff),len(sites)], 'market_rows':len(book),
               'market_shortages':sorted(k for k,v in book.items() if v[3]),
               'input_shortage_sites':len(shortages),
               'input_shortages':sorted(shortages,key=str)}
    return sites,staff,book,summary


def pm_menu(rows, sites, staff, book, date):
    """Spread the 26 slots across recipes. Prefer verifiable relief and reserve up to four rotating slots."""
    def score(delta, bid, levels):
        flows = Counter()
        for k,v in delta.items():
            if k.startswith('out_'):flows[k[4:]] += v
            if k.startswith('in_'):flows[k[3:]] -= v
        relief = exposure = False
        gap = strain = 0
        for k,q in flows.items():
            if k not in book:continue
            _,buy,sell,flag = book[k]
            if q>0:
                relief |= bool(flag)
                if buy>sell:gap = max(gap,(buy-sell)/buy)
            elif q<0:
                exposure |= bool(flag)
                if buy>sell:strain = max(strain,(buy-sell)/buy)
        service = any(delta.get(k,0)>0 for k in ('state_infrastructure','construction','bureaucracy','weekly_innovation'))
        more = any(v>0 and k.startswith('out_') for k,v in delta.items())
        n,cap = staff.get(bid,(0,0))
        return (relief and not exposure,not exposure,service or (more and gap>0),
                more,service,gap-strain,n/cap if cap else -1,levels)

    pool = []
    for row,count in Counter(rows).items():
        parts = row.split('|')
        if count!=1 or len(parts)!=4 or not parts[0].isdecimal():continue
        key,group,old,new = parts
        bid = int(key)
        info = sites.get(bid)
        if not info or old not in info[5] or new in info[5]:continue
        _,kind,_,region,n,_ = info
        delta = difference(old,new)
        if not delta:continue
        pool.append((score(delta,bid,n),(bid,group,old,new,kind,region,n)))

    ranked = [args for _,args in sorted(pool,reverse=True)]
    recipes = {args[1:5] for args in ranked}
    return ranked,[len(ranked),len(recipes),len(ranked)]


def site_jobs(actions, sites, staff):
    """IDs refer to the final menu, never disclose building or state IDs to the model."""
    index = {(v[1],v[2]):bid for bid,v in sites.items()}
    result = {}
    for i,a in enumerate(actions,1):
        if a.kind == 'build' and a.args[3]:bid = index.get(a.args[:2])
        elif a.kind == 'pm':bid = a.args[0]
        else:continue
        if bid in staff:result[str(i)] = staff[bid]
    return result
