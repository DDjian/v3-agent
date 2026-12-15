"""Read only the completed months the referee supplied to this cabinet."""
from __future__ import annotations

import json
import re
from datetime import date


_TAG_RE = re.compile(r'^[A-Z0-9]{2,4}$')
_RECENT = ('weeklyDiff', 'cash', 'sol', 'legitimacy', 'jobless', 'law', 'research')
_BENCHMARK = ('gdp', 'cash', 'weeklyDiff', 'sol', 'lit', 'jobless', 'legitimacy', 'position',
              'radicals', 'loyalists')
_POLITICS = ('ruler', 'government', 'law', 'research', 'tax_level', 'salaries', 'mil_salaries')
_MAX_ARCHIVE = 16000


def _date(value):
    return date(*map(int, value.split('.')))


def _month(day):
    return day.year * 12 + day.month


def _pick(row, fields):
    return {k: row[k] for k in fields if k in row}


def _observed(action, old, current):
    """A newly visible target is evidence, not proof that our order caused it."""
    own = current['own']
    kind, *args = action
    if kind in ('tax', 'civil', 'milpay'):
        field = {'tax': 'tax_level', 'civil': 'salaries', 'milpay': 'mil_salaries'}[kind]
        if own.get(field) == args[0]:
            return '目标档位可见'
    elif kind == 'tariff' and args[1] in own.get('tariffs', {}).get(args[0], ()):
        return '目标关税可见'
    elif kind == 'build':
        target = args[:2]
        if own.get('gov', [])[1:].count(target) > old.get('gov', [])[1:].count(target):
            return '官建队列新增同州同类项目'
    elif kind == 'priority' and own.get('gov', [])[1:2] == [args[1:3]]:
        return '目标现居队首'
    elif kind == 'reform':
        groups = old.get('cabinet_options', {}).get(str(args[0]))
        if groups and set(own.get('government', ())) == set(groups):
            return '目标组阁可见'
    elif kind == 'institution':
        for name, level, target in own.get('institutions', ()):
            if name == args[0]:
                if str(args[1]) == str(level):
                    return '目标等级可见'
                if str(args[1]) == str(target):
                    return '目标等级在途'
    elif kind in ('law', 'research') and own.get(kind) and own[kind] != old.get(kind):
        return '现行项目变为 ' + own[kind]
    elif kind == 'event' and 'events' in own and not any(e['id'] == args[0] for e in own['events']):
        return '已离开待办，效果待核'
    elif kind in ('improve', 'damage', 'rivalry', 'embargo'):
        pact = {'improve': 'increase_relations', 'damage': 'damage_relations'}.get(kind, kind)
        if pact in current.get('public', {}).get(args[0], {}).get('your_actions', []):
            return '外交行动可见'
    return '待核'


def _compact(archive):
    """Keep entire records and the last month's checks ahead of older context."""
    for key in ('political_changes', 'strategy_history', 'benchmarks'):
        rows = archive.get(key, [])
        while rows and len(json.dumps(archive, ensure_ascii=False, separators=(',', ':'))) > _MAX_ARCHIVE:
            rows.pop(0)
        if not rows:
            archive.pop(key, None)
    return archive


def cabinet_memory(packet, history=()):
    """Validate identities and calendar boundaries before constructing any model input."""
    tag, now = packet["seat"], _date(packet["date"])
    own = packet["own"]
    if not isinstance(tag, str) or not _TAG_RE.fullmatch(tag) or any(own.get(k, tag) != tag for k in ("tag", "seat")):
        raise ValueError("wrong cabinet")
    if own.get("mode") in ("event_only", "treaty_only"):
        start = _date(own["as_of"])
        if start.day != 1 or _month(start) != _month(now):
            raise ValueError("wrong month for ballot")
        for record in (own.get("month_start", {}), own.get("letter", {})):
            if any(record.get(k, tag) != tag for k in ("tag", "seat")):
                raise ValueError("wrong ballot recipient")
    elif now.day != 1 or own.get("mode") is not None:
        raise ValueError("wrong monthly view")
    records = []
    seen = set()
    for entry in history:
        day = _date(entry["date"])
        before, decision, after = entry["own"], entry["decision"], entry["after"]
        if (decision.get("seat") != tag or decision.get("date") != entry["date"]
                or after.get("tag", after.get("seat")) != tag
                or any(row.get(k, tag) != tag for row in (entry, before, decision, after)
                       for k in ("tag", "seat"))):
            raise ValueError("wrong cabinet history")
        close = _date(after["date"])
        age = _month(now) - _month(day)
        if (day.day != 1 or age <= 0 or day in seen or before.get("mode")
                or close.day != 1 or _month(close) != _month(day) + 1):
            raise ValueError("duplicate, incomplete or non-past month")
        seen.add(day)
        if age <= 12 or age in (24, 36):
            row = _pick(decision, ("date", "chosen", "line", "watch", "strategy"))
            row.update(seat=tag, then=_pick(before, _RECENT))
            records.append((age, row, before))
    records.sort(key=lambda record: -record[0])
    history = [row for _, row, _ in records[-6:]]
    archive = dict(benchmarks=[], political_changes=[], strategy_history=[])
    year = [r for r in records if r[0] <= 12]
    for age, row, own in records:
        if age in (6, 12, 24, 36) or (year and age == year[0][0] and age > 4):
            point = {'date': row['date'], **_pick(own, _BENCHMARK)}
            point.update(_pick(own.get('construction', {}), ('capacity',)))
            archive['benchmarks'].append(point)
    latest = None
    for age, row, own in year:
        if row.get('strategy'):
            latest = row
            if age > 4:
                archive['strategy_history'].append({'date': row['date'], 'strategy': row['strategy'][:200]})
        if age == 1 and not packet['own'].get('mode'):
            archive['last_month'] = {'date': row['date'], 'in_chosen_order':
                [_observed(a, own, packet) for a in row['chosen']]}
    if records and records[-1][0]==1:
        prev=records[-1][-1]
        if prev.get('budget'):
            archive['previous_budget']=_pick(prev['budget'],('tax_waste','uncollected_tax','military_goods','military_wages','interest','government_construction_goods','weekly_income','weekly_expenses'))
        if prev.get('acquired_technologies') and packet['own'].get('acquired_technologies'):
            gained=sorted(set(packet['own']['acquired_technologies'])-set(prev['acquired_technologies']))
            if gained:archive['new_technologies']=gained
    if latest and not history[-1].get('strategy'):
        archive['last_strategy'] = _pick(latest, ('date', 'strategy'))
    archive['strategy_history'] = archive['strategy_history'][::3][-3:]
    timeline = [(row['date'], own) for _, row, own in year]
    for (_, old), (day, new) in zip(timeline, timeline[1:]):
        changes = {k: new[k] for k in _POLITICS if k in old and k in new and old[k] != new[k]}
        if changes:
            archive['political_changes'].append({'date': day, 'now': changes})
    archive['political_changes'] = archive['political_changes'][-6:]
    return history, _compact(archive)
