"""Bind map commands to one local formation, even if no panel was open."""
from .actions import eq
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import cat, gate

SOURCES = {'army': 'Country.GetMilitaryFormationsArmy', 'fleet': 'Country.GetMilitaryFormationsFleet'}


def addressed(seat, objective=False):
    military = getattr(seat, 'status', {}).get('military_controls', {})
    for service, field in [('army', 'armies'), ('fleet', 'fleets')]:
        if objective and service != 'army':
            continue
        for row in military.get(field, ()):
            yield service + ':' + str(row['id'])


def observe(b, tag, date, target, *, select=False):
    g = gate(tag, date)
    service, ident = target.split(':', 1)
    match = and_(g, eq('MilitaryFormation.GetIDString', ident))
    body = ''
    if select:
        # Opening an already selected formation toggles its panel off.
        body = model(SOURCES[service], state('m6_pick', and_(match, 'Not(MilitaryFormation.IsSelected)'),
            ["InformationPanelBar.OpenMilitaryFormationPanelTab(MilitaryFormation.Self,'default')",
             emit('m6_pick|', atom(target))], .10))
    for key, source in SOURCES.items():
        fields = cat('MilitaryFormation.GetIDString',
                     "Select_CString(MilitaryFormation.IsTraveling,'1','0')",
                     "Select_CString(MilitaryFormation.IsSelected,'1','0')")
        body += model(source, state('m6_read_' + key, g, [emit('m6_read|' + key + '|', fields)], .45))
    rows = b.run(context(actor(tag), body), guard=g, delay=.85, timeout=18)
    selected, traveling = set(), None
    for line in rows:
        if line.startswith('m6_read|'):
            _, kind, num, moving, active = line.split('|')
            name = kind + ':' + num
            if active == '1':
                selected.add(name)
            if name == target:
                traveling = moving == '1'
    return dict(selected=sorted(selected), traveling=traveling, ready=selected == {target})


def run_target(b, tag, guard, target, body):
    service, ident = target.split(':', 1)
    match = and_(guard, eq('MilitaryFormation.GetIDString', ident), 'MilitaryFormation.IsSelected')
    return b.run(context(actor(tag), model(SOURCES[service],
                         body(match, f"Concatenate('{service}:',MilitaryFormation.GetIDString)"))), guard=guard,
                 delay=.8, timeout=18)
