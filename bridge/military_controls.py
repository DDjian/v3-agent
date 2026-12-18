"""Military control group: formation orders, mobilisation, commanders, units, fleet missions, shipyards and clock.

Every choice comes from a live scan of the current seat (see ``military_scans.read``).  The
executors repeat the target identity in their guards, run the native ``Execute(...)`` command
and read the same fields again to decide whether the state actually changed.
"""
from __future__ import annotations

from collections import Counter
import time

from .actions import Action, eq
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import MF, NM, gate, read, S, cat
from .deployment import Deployment

KINDS = frozenset({
    'disband_formation',
    'deploy_front', 'deploy_preview', 'deploy_status',
    'mob_option', 'mob_all', 'demob_all', 'raise_conscripts',
    'supply_priority', 'borrow_setting',
    'commander_recruit', 'commander_assign', 'commander_unassign',
    'commander_promote', 'commander_recruit_reserve',
    'unit_type_default', 'unit_group_upgrade', 'unit_type_upgrade', 'unit_type_disband',
    'recruit_unit',
    'naval_mission_create', 'naval_mission_change', 'naval_mission_stop', 'naval_mission_area',
    'ship_queue', 'ship_queue_fleet', 'ship_cancel', 'ship_move',
    'shipyard_pause', 'shipyard_resume', 'shipyard_supply_level',
    'shipyard_default_fleet', 'ship_template_default',
    'ship_flagship', 'ship_unflagship', 'ship_repair', 'ship_decommission',
    'ship_retrofit', 'ship_cancel_retrofit', 'fleet_recall', 'fleet_replace_lost',
    'game_speed',
})

SUPPLY_LEVELS = ('low', 'medium', 'high')
SUPPLY_LEVEL_CAP = {'very_low': 'VeryLow', 'low': 'Low', 'medium': 'Medium',
                    'high': 'High', 'very_high': 'VeryHigh'}


# ---------------------------------------------------------------------------
# scan: status summary + choices
# ---------------------------------------------------------------------------

def _summary(d):
    return {k: d[k] for k in ('armies', 'fleets', 'mission_types', 'mission_regions', 'officers',
                              'groups', 'units', 'mobilization', 'supply', 'borrow', 'shipyard',
                              'ships', 'wars', 'fronts', 'battles', 'invasions', 'head', 'errors')}


def scan(b, turn, seat):
    date = turn.date
    d = read(b, seat.tag, date)
    seat.status['military_controls'] = _summary(d)
    try:
        disc = Deployment(b, seat.tag, date).discover()
        seat.status['military_controls']['deploy'] = disc
    except Exception as exc:  # a missing deploy panel must not kill the whole seat scan
        seat.status['military_controls']['deploy'] = {'error': str(exc)}
        disc = None
    try:
        naval_areas = _scan_naval_areas(b, seat.tag, date, d)
    except (OSError, RuntimeError, ValueError) as exc:
        seat.status['military_controls']['naval_area_error'] = str(exc)
        naval_areas = []
    _choices(seat, d, disc, naval_areas)


def _choices(seat, d, disc, naval_areas=()):
    seen = set()
    areas_by_fleet = {}
    for fleet, region in naval_areas:
        areas_by_fleet.setdefault(str(fleet), []).append(str(region))

    def add(kind, *args):
        args = tuple(str(a) for a in args)
        key = (kind,) + args
        if key in seen:
            return
        seen.add(key)
        seat.choices.append(Action(kind, args))

    head = d['head']
    if head.get('speed') is not None:
        for speed in range(0, 5):
            if speed != head['speed']:
                add('game_speed', speed)
    if head.get('can_mob_all'):
        add('mob_all')
    if head.get('can_demob_all'):
        add('demob_all')

    for a in d['armies']:
        if a['can_raise_conscripts']:
            add('raise_conscripts', a['id'])
        if a['can_disband'] and not a['disband_asks']:
            add('disband_formation', 'army', a['id'])
    for f in d['fleets']:
        if f['has_mission'] and f['can_remove_mission']:
            add('naval_mission_stop', f['id'])
        if f['can_recall'] and not f['recalled_for_repairs']:
            add('fleet_recall', f['id'])
        if f['can_replace_lost']:
            add('fleet_replace_lost', f['id'])
        if f['can_disband'] and not f['disband_asks']:
            add('disband_formation', 'fleet', f['id'])
        if _has_naval_area_room(f):
            existing = set(d.get('mission_regions', {}).get(f['id'], ()))
            for region in areas_by_fleet.get(f['id'], ()):
                if region not in existing:
                    add('naval_mission_area', f['id'], region)
        for name, flags in d['mission_types'].get(f['id'], {}).items():
            if flags['create'] and name != f['mission_type']:
                add('naval_mission_create', f['id'], name)
            if flags['change'] and name != f['mission_type']:
                add('naval_mission_change', f['id'], name)

    for s in d['supply']:
        if s['valid'] and not s['selected']:
            add('supply_priority', s['army'], s['level'])
    for m in d['mobilization']:
        if m['can_toggle']:
            add('mob_option', m['army'], m['group'], m['option'])
    for bs in d['borrow']:
        if bs['valid'] and not bs['selected']:
            try:
                atom(bs['setting'])
            except ValueError:
                # A few localized settings contain tooltip markup that cannot be a safe literal.
                continue
            add('borrow_setting', bs['army'], bs['setting'])

    selected = {(g['army'], g['group']): g['selected_unit'] for g in d['groups']}
    for g in d['groups']:
        if g['can_upgrade']:
            add('unit_group_upgrade', g['army'], g['group'])
    for u in d['units']:
        if u['can_set_default'] and u['unit_type'] != selected.get((u['army'], u['group'])):
            add('unit_type_default', u['army'], u['group'], u['unit_type'])
        if u['can_upgrade_regular'] and not u['upgrading_regular']:
            add('unit_type_upgrade', u['army'], u['group'], u['unit_type'], 'regular')
        if u['can_upgrade_conscript'] and not u['upgrading_conscript']:
            add('unit_type_upgrade', u['army'], u['group'], u['unit_type'], 'conscript')
        if u['can_disband_regular']:
            add('unit_type_disband', u['army'], u['group'], u['unit_type'], 'regular')
        if u['can_disband_conscript']:
            add('unit_type_disband', u['army'], u['group'], u['unit_type'], 'conscript')

    officers = d['officers']
    commander = {a['id']: a['has_commander'] for a in d['armies']}
    commander.update({f['id']: f['has_commander'] for f in d['fleets']})
    for key in ('assigned_generals', 'assigned_admirals', 'unassigned_generals',
                'unassigned_admirals', 'generals_offer', 'admirals_offer'):
        for c in officers[key]:
            if c['promotable']:
                add('commander_promote', c['id'])
            if c['unassignable']:
                add('commander_unassign', c['id'])
    for key in ('generals_offer', 'admirals_offer'):
        for c in officers[key]:
            if c['reserve_recruitable']:
                add('commander_recruit_reserve', c['id'])
    for pair in officers['recruit_pairs']:
        if pair['valid'] and not commander.get(pair['formation'], False):
            add('commander_recruit', pair['character'], pair['formation'], pair['service'])
    for c in officers['unassigned_generals']:
        for a in d['armies']:
            if not a['has_commander']:
                add('commander_assign', c['id'], a['id'], 'army')
    for c in officers['unassigned_admirals']:
        for f in d['fleets']:
            if not f['has_commander']:
                add('commander_assign', c['id'], f['id'], 'navy')

    sy = d['shipyard']
    for t in sy['templates']:
        if t['can_queue']:
            add('ship_queue', t['name'])
        if t['can_default']:
            add('ship_template_default', t['name'])
    for sc in sy['constructions']:
        if sc['index'] is not None:
            if sc['can_cancel']:
                add('ship_cancel', sc['index'])
            for move, flag in (('up', 'can_move_up'), ('down', 'can_move_down'),
                               ('top', 'can_move_top'), ('bottom', 'can_move_bottom')):
                if sc[flag]:
                    add('ship_move', sc['index'], move)
    for q in sy['fleet_queue']:
        if q['valid']:
            add('ship_queue_fleet', q['template'], q['fleet'])
    st = sy.get('state') or {}
    if st.get('can_pause') and not st.get('paused'):
        add('shipyard_pause')
    if st.get('can_resume') and st.get('paused'):
        add('shipyard_resume')
    for i, level in enumerate(SUPPLY_LEVEL_CAP):
        if st.get('levels_valid') and i < len(st['levels_valid']) and st['levels_valid'][i]:
            add('shipyard_supply_level', level)
    for f in d['fleets']:
        if f['id'] != st.get('default_fleet_id'):
            add('shipyard_default_fleet', f['id'])

    for fleet_id, ships in d['ships'].items():
        for s in ships:
            if s['can_assign_flagship'] and not s['flagship']:
                add('ship_flagship', fleet_id, s['name'])
            if s['flagship'] and s['can_unassign_flagship']:
                add('ship_unflagship', fleet_id, s['name'])
            if s['can_repair']:
                add('ship_repair', fleet_id, s['name'])
            if s['can_decommission']:
                add('ship_decommission', fleet_id, s['name'])
            if s['can_retrofit']:
                add('ship_retrofit', fleet_id, s['name'])
            if s['can_cancel_retrofit']:
                add('ship_cancel_retrofit', fleet_id, s['name'])

    if disc and not disc.get('error'):
        fronts = disc['fronts']
        front_ids = [front['id'] for front in fronts]
        fleets = [fleet['id'] for fleet in disc['fleets'] if fleet['available']]
        for army in d['armies']:
            current = (army['current_front'] or {}).get('id')
            target = (army['target_front'] or {}).get('id')
            in_transit = (army['traveling'] or army['awaiting_transport']
                          or army['being_transported'])
            if in_transit:
                targets = ([target] if target in front_ids else
                           [fid for fid in front_ids if fid != current] if not target else [])
                for front in targets:
                    add('deploy_status', army['id'], front)
            if (not army['mobilized'] or not army['can_deploy'] or in_transit
                    or target and target != current):
                continue
            for front in fronts:
                if front['id'] == current:
                    continue
                for fleet in fleets:
                    add('deploy_preview', army['id'], front['id'], fleet)
                    add('deploy_front', army['id'], front['id'], fleet)


# ---------------------------------------------------------------------------
# execute helpers
# ---------------------------------------------------------------------------

def _result(kind, called, verified, before=None, after=None, **extra):
    out = {'kind': kind, 'called': bool(called),
           'verified': None if verified is None else bool(verified),
           'before': before, 'after': after}
    out.update(extra)
    return out


def _marker(rows, name):
    return sum(1 for r in rows if r == name + '|1') == 1


def _army(d, ident):
    return next((a for a in d['armies'] if a['id'] == ident), None)


def _fleet(d, ident):
    return next((f for f in d['fleets'] if f['id'] == ident), None)


def _officer(d, ident):
    for key in ('assigned_generals', 'assigned_admirals', 'unassigned_generals',
                'unassigned_admirals', 'generals_offer', 'admirals_offer'):
        for c in d['officers'][key]:
            if c['id'] == ident:
                return c
    return None


def _officer_lists(d, ident):
    return [k for k in ('assigned_generals', 'assigned_admirals', 'unassigned_generals',
                        'unassigned_admirals', 'generals_offer', 'admirals_offer')
            if any(c['id'] == ident for c in d['officers'][k])]


def _group_selected(d, army, group):
    for g in d['groups']:
        if g['army'] == army and g['group'] == group:
            return g['selected_unit']
    return None


def _unit(d, army, group, unit_type):
    return next((u for u in d['units'] if u['army'] == army and u['group'] == group
                 and u['unit_type'] == unit_type), None)


def _unit_sig(d, army, group):
    g = next((x for x in d['groups'] if x['army'] == army and x['group'] == group), None)
    rows = [u for u in d['units'] if u['army'] == army and u['group'] == group]
    sig = [g['can_upgrade'] if g else None]
    for u in sorted(rows, key=lambda x: x['unit_type']):
        sig.append((u['unit_type'], u['can_upgrade_regular'], u['can_upgrade_conscript'],
                    u['upgrading_regular'], u['upgrading_conscript'], u['regulars'], u['conscripts'],
                    u['expected_regulars'], u['expected_conscripts']))
    return sig


def _run_exec(b, tag, date, name, cond, command, prefix='', suffix=''):
    """One guarded Execute(command) in the seat context (optionally inside given models)."""
    st = state(name, cond, [emit(name + '|', atom('1')), 'Execute(' + command + ')'], .1)
    body = prefix + st + suffix
    rows = b.run(context(actor(tag), body), guard=gate(tag, date), delay=.8, timeout=18)
    return _marker(rows, name), rows


def _executor(kind):
    registry = {}
    def deco(fn):
        registry[kind] = fn
        return fn
    return deco, registry


# ---------------------------------------------------------------------------
# formation level
# ---------------------------------------------------------------------------

def _disband_formation(b, tag, date, args):
    service, ident = str(args[0]), str(args[1])
    source = 'Country.GetMilitaryFormationsArmy' if service == 'army' else 'Country.GetMilitaryFormationsFleet'
    before = read(b, tag, date)
    row = _army(before, ident) if service == 'army' else _fleet(before, ident)
    if row is None:
        return _result('disband_formation', False, False, detail='formation not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', ident), 'IsValid(' + MF + 'Disband)',
                'Not(ShouldAskConfirmation(' + MF + 'Disband))')
    st = state('mi_disb', cond, [emit('mi_disb|', atom('1')), 'Execute(' + MF + 'Disband)'], .1)
    rows = b.run(context(actor(tag), model(source, st)), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_disb')
    after = read(b, tag, date)
    gone = (_army(after, ident) if service == 'army' else _fleet(after, ident)) is None
    return _result('disband_formation', called, called and gone, {'present': True, 'name': row['name']},
                   {'present': not gone}, service=service, formation=ident)


def _deploy_front(b, tag, date, args):
    army, front, fleet = (str(x) for x in args[:3])
    try:
        out = Deployment(b, tag, date).commit(army, front, fleet)
    except ValueError as exc:
        return _result('deploy_front', False, False, detail=str(exc))
    return _result('deploy_front', bool(out.get('submitted')), bool(out.get('arrived')),
                   out.get('before'), out.get('status'), deployment=out,
                   verdict=out.get('verdict'))


def _deploy_preview(b, tag, date, args):
    army, front, fleet = (str(x) for x in args[:3])
    try:
        out = Deployment(b, tag, date).preview(army, front, fleet)
    except ValueError as exc:
        return _result('deploy_preview', False, None, detail=str(exc))
    return _result('deploy_preview', False, None, out.get('before'), None,
                   ready=bool(out.get('ready')), deployment=out)


def _deploy_status(b, tag, date, args):
    army = str(args[0])
    front = str(args[1]) if len(args) > 1 and args[1] not in ('', '-') else None
    try:
        out = Deployment(b, tag, date).status(army, front)
    except ValueError as exc:
        return _result('deploy_status', False, None, detail=str(exc))
    return _result('deploy_status', False, None, None, out,
                   verdict=out.get('verdict'), arrived=out.get('arrived'))


# ---------------------------------------------------------------------------
# mobilisation
# ---------------------------------------------------------------------------

def _mob_option(b, tag, date, args):
    army, group, option = (str(x) for x in args[:3])
    before = read(b, tag, date)
    row = next((m for m in before['mobilization']
                if m['army'] == army and m['group'] == group and m['option'] == option), None)
    if row is None:
        return _result('mob_option', False, False, detail='option not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army),
                eq('MobilizationOptionGroup.GetNameNoFormatting', group),
                eq('MobilizationOption.GetNameNoFormatting', option),
                'IsValid(MobilizationOption.Toggle(MilitaryFormation.AccessSelf))')
    st = state('mi_mo', cond, [emit('mi_mo|', atom('1')),
                                'Execute(MobilizationOption.Toggle(MilitaryFormation.AccessSelf))'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('GetMobilizationOptionGroups',
                       model('MobilizationOptionGroup.GetMobilizationOptions', st)))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_mo')
    after = read(b, tag, date)
    arow = next((m for m in after['mobilization']
                 if m['army'] == army and m['group'] == group and m['option'] == option), None)
    verified = called and arow is not None and arow['activated'] != row['activated']
    return _result('mob_option', called, verified, {'activated': row['activated']},
                   {'activated': arow['activated'] if arow else None},
                   army=army, group=group, option=option)


def _mob_all(b, tag, date, args):
    return _mob_all_do(b, tag, date, 'mob_all', 'Country.MobilizeAllArmies', True)


def _demob_all(b, tag, date, args):
    return _mob_all_do(b, tag, date, 'demob_all', 'Country.DemobilizeAllArmies', False)


def _mob_all_do(b, tag, date, kind, command, upward):
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, 'IsValid(' + command + ')')
    st = state('mi_mass', cond, [emit('mi_mass|', atom('1')), 'Execute(' + command + ')'], .1)
    rows = b.run(context(actor(tag), st), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_mass')
    after = read(b, tag, date)
    bcount = sum(1 for a in before['armies'] if a['mobilized'])
    acount = sum(1 for a in after['armies'] if a['mobilized'])
    changed = acount > bcount if upward else acount < bcount
    return _result(kind, called, called and changed,
                   {'mobilized': bcount, 'armies': len(before['armies'])},
                   {'mobilized': acount, 'armies': len(after['armies'])})


def _raise_conscripts(b, tag, date, args):
    army = str(args[0])
    before = read(b, tag, date)
    row = _army(before, army)
    if row is None:
        return _result('raise_conscripts', False, False, detail='army not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army), 'IsValid(' + MF + 'RaiseConscripts)')
    st = state('mi_rc', cond, [emit('mi_rc|', atom('1')), 'Execute(' + MF + 'RaiseConscripts)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsArmy', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_rc')
    after = read(b, tag, date)
    a = _army(after, army)
    verified = called and a is not None and (
        (a['has_raised_conscripts'] and not row['has_raised_conscripts'])
        or a['conscripts'] > row['conscripts'])
    return _result('raise_conscripts', called, verified,
                   {'has_raised_conscripts': row['has_raised_conscripts'], 'conscripts': row['conscripts']},
                   {'has_raised_conscripts': a['has_raised_conscripts'] if a else None,
                    'conscripts': a['conscripts'] if a else None}, army=army)


def _supply_priority(b, tag, date, args):
    army, level = str(args[0]), str(args[1])
    if level not in SUPPLY_LEVELS:
        raise ValueError('unknown supply priority level')
    before = read(b, tag, date)
    row = next((s for s in before['supply'] if s['army'] == army and s['level'] == level), None)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army),
                'Not(' + MF + "IsSupplyPrioritySelected('" + level + "'))",
                'IsValid(' + MF + "SelectSupplyPriority('" + level + "'))")
    st = state('mi_sp', cond, [emit('mi_sp|', atom('1')),
                                'Execute(' + MF + "SelectSupplyPriority('" + level + "'))"], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsArmy', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_sp')
    after = read(b, tag, date)
    arow = next((s for s in after['supply'] if s['army'] == army and s['level'] == level), None)
    return _result('supply_priority', called, called and arow is not None and arow['selected'],
                   {'selected': row['selected'] if row else None},
                   {'selected': arow['selected'] if arow else None}, army=army, level=level)


def _borrow_setting(b, tag, date, args):
    army, setting = str(args[0]), str(args[1])
    before = read(b, tag, date)
    row = next((x for x in before['borrow'] if x['army'] == army and x['setting'] == setting), None)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army),
                eq('MilitaryFormationBorrowSetting.GetName', setting),
                'Not(MilitaryFormationBorrowSetting.IsSelected)',
                'IsValid(MilitaryFormationBorrowSetting.GetBorrowingCommand)')
    st = state('mi_bs', cond, [emit('mi_bs|', atom('1')),
                                'MilitaryFormationBorrowSetting.OnClicked'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetBorrowSettings', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_bs')
    after = read(b, tag, date)
    arow = next((x for x in after['borrow'] if x['army'] == army and x['setting'] == setting), None)
    return _result('borrow_setting', called, called and arow is not None and arow['selected'],
                   {'selected': row['selected'] if row else None},
                   {'selected': arow['selected'] if arow else None}, army=army, setting=setting)


# ---------------------------------------------------------------------------
# commanders
# ---------------------------------------------------------------------------

def _commander_recruit(b, tag, date, args):
    char, formation, service = str(args[0]), str(args[1]), str(args[2])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('Character.GetIDString', char), eq(MF + 'GetIDString', formation),
                'IsValid(Character.GetRecruitCommand(MilitaryFormation.Self))')
    st = state('mi_cr', cond, [emit('mi_cr|', atom('1')),
                                'Execute(Character.GetRecruitCommand(MilitaryFormation.Self))'], .1)
    if service == 'army':
        body = model('Country.AccessGeneralsOffer',
                     model('Character.AccessCountry.GetMilitaryFormationsArmy', st))
        row = _army(before, formation)
    else:
        body = model('Country.AccessAdmiralsOffer',
                     model('Character.AccessCountry.GetMilitaryFormationsFleet', st))
        row = _fleet(before, formation)
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_cr')
    after = read(b, tag, date)
    a = _army(after, formation) if service == 'army' else _fleet(after, formation)
    verified = called and a is not None and a['has_commander']
    return _result('commander_recruit', called, verified,
                   {'has_commander': row['has_commander'] if row else None},
                   {'has_commander': a['has_commander'] if a else None},
                   character=char, formation=formation, service=service)


def _commander_assign(b, tag, date, args):
    char, formation, service = str(args[0]), str(args[1]), str(args[2])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('Character.GetIDString', char), eq(MF + 'GetIDString', formation),
                'IsValid(Character.AssignToFormation(MilitaryFormation.Self))')
    st = state('mi_ca', cond, [emit('mi_ca|', atom('1')),
                                'Execute(Character.AssignToFormation(MilitaryFormation.Self))'], .1)
    if service == 'army':
        body = model('Country.AccessGenerals', model('Country.GetMilitaryFormationsArmy', st))
    else:
        body = model('Country.AccessAdmirals', model('Country.GetMilitaryFormationsFleet', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ca')
    after = read(b, tag, date)
    officer = _officer(after, char)
    verified = called and officer is not None and officer['formation_id'] == formation
    return _result('commander_assign', called, verified,
                   {'formation_id': (_officer(before, char) or {}).get('formation_id')},
                   {'formation_id': officer['formation_id'] if officer else None},
                   character=char, formation=formation, service=service)


def _commander_unassign(b, tag, date, args):
    char = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('Character.GetIDString', char), 'IsValid(Character.UnassignFromFormation)')
    body = ''
    for name, src in (('mi_cu_g', 'Country.GetAssignedGenerals'),
                      ('mi_cu_a', 'Country.GetAssignedAdmirals')):
        body += model(src, state(name, cond,
                                 [emit(name + '|', atom('1')), 'Execute(Character.UnassignFromFormation)'], .1))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_cu_g') or _marker(rows, 'mi_cu_a')
    after = read(b, tag, date)
    officer = _officer(after, char)
    verified = called and officer is not None and not officer['has_formation']
    return _result('commander_unassign', called, verified,
                   {'has_formation': (_officer(before, char) or {}).get('has_formation')},
                   {'has_formation': officer['has_formation'] if officer else None}, character=char)


def _commander_promote(b, tag, date, args):
    char = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('Character.GetIDString', char), 'IsValid(Character.GetPromoteCommand)')
    body = ''
    for name, src in (('mi_cp_g', 'Country.AccessGenerals'), ('mi_cp_a', 'Country.AccessAdmirals')):
        # Promotion refreshes the character context. Emit the dispatch marker one tick
        # earlier so it survives that refresh, then execute from a fresh state.
        marked = state(name + '_mark', cond, [emit(name + '|', atom('1'))], .05)
        command = state(name + '_do', cond, ['Execute(Character.GetPromoteCommand)'], .12)
        body += model(src, marked + command)
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_cp_g') or _marker(rows, 'mi_cp_a')
    after = read(b, tag, date)
    b_rank = (_officer(before, char) or {}).get('rank')
    a_rank = (_officer(after, char) or {}).get('rank')
    changed = a_rank != b_rank
    # Promotion refreshes the command context and can discard scripted-GUI output rows.
    # A paused-state rank change during this executor's own batch proves dispatch too.
    called = called or changed
    return _result('commander_promote', called, called and a_rank != b_rank,
                   {'rank': b_rank}, {'rank': a_rank}, character=char)


def _commander_recruit_reserve(b, tag, date, args):
    char = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('Character.GetIDString', char),
                'IsValid(Character.GetRecruitCommandNoFormation)')
    body = ''
    for name, src in (('mi_rr_g', 'Country.AccessGeneralsOffer'),
                      ('mi_rr_a', 'Country.AccessAdmiralsOffer')):
        body += model(src, state(name, cond, [emit(name + '|', atom('1')),
                                              'Execute(Character.GetRecruitCommandNoFormation)'], .1))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_rr_g') or _marker(rows, 'mi_rr_a')
    after = read(b, tag, date)
    lists = _officer_lists(after, char)
    pooled = any(k in ('assigned_generals', 'assigned_admirals', 'unassigned_generals',
                       'unassigned_admirals') for k in lists)
    return _result('commander_recruit_reserve', called, called and pooled,
                   {'lists': _officer_lists(before, char)}, {'lists': lists}, character=char)


# ---------------------------------------------------------------------------
# unit types / recruitment
# ---------------------------------------------------------------------------

def _unit_type_default(b, tag, date, args):
    army, group, unit = str(args[0]), str(args[1]), str(args[2])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army), eq('CombatUnitGroup.GetIDString', group),
                eq('CombatUnitType.GetNameNoFormatting', unit),
                'IsValid(' + MF + 'GetSetDefaultUnitTypeCommand(CombatUnitType.Self))')
    st = state('mi_ud', cond, [emit('mi_ud|', atom('1')),
                                'Execute(' + MF + 'GetSetDefaultUnitTypeCommand(CombatUnitType.Self))'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetEligibleGroups',
                       model('MilitaryFormation.GetEligibleTypesByGroup(CombatUnitGroup.Self)', st)))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ud')
    after = read(b, tag, date)
    sel = _group_selected(after, army, group)
    return _result('unit_type_default', called, called and sel == unit,
                   {'selected': _group_selected(before, army, group)}, {'selected': sel},
                   army=army, group=group, unit_type=unit)


def _unit_group_upgrade(b, tag, date, args):
    army, group = str(args[0]), str(args[1])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army), eq('CombatUnitGroup.GetIDString', group),
                'IsValid(' + MF + 'GetUpgradeUnitGroupCommand(CombatUnitGroup.Self))')
    st = state('mi_ug', cond, [emit('mi_ug|', atom('1')),
                                'Execute(' + MF + 'GetUpgradeUnitGroupCommand(CombatUnitGroup.Self))'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetEligibleGroups', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ug')
    after = read(b, tag, date)
    b_sig, a_sig = _unit_sig(before, army, group), _unit_sig(after, army, group)
    return _result('unit_group_upgrade', called, called and a_sig != b_sig,
                   b_sig, a_sig, army=army, group=group)


def _unit_type_upgrade(b, tag, date, args):
    army, group, unit, service = str(args[0]), str(args[1]), str(args[2]), str(args[3])
    before = read(b, tag, date)
    g = gate(tag, date)
    cmd = (MF + 'GetUpgradeRegularUnitTypeCommand(CombatUnitType.Self)' if service == 'regular'
           else MF + 'GetUpgradeConscriptUnitTypeCommand(CombatUnitType.Self)')
    cond = and_(g, eq(MF + 'GetIDString', army), eq('CombatUnitGroup.GetIDString', group),
                eq('CombatUnitType.GetNameNoFormatting', unit), 'IsValid(' + cmd + ')')
    st = state('mi_ut', cond, [emit('mi_ut|', atom('1')), 'Execute(' + cmd + ')'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetEligibleGroups',
                       model('MilitaryFormation.GetEligibleTypesByGroup(CombatUnitGroup.Self)', st)))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ut')
    after = read(b, tag, date)
    b_sig, a_sig = _unit_sig(before, army, group), _unit_sig(after, army, group)
    return _result('unit_type_upgrade', called, called and a_sig != b_sig, b_sig, a_sig,
                   army=army, group=group, unit_type=unit, service=service)


def _unit_type_disband(b, tag, date, args):
    army, group, unit, service = str(args[0]), str(args[1]), str(args[2]), str(args[3])
    before = read(b, tag, date)
    row = _unit(before, army, group, unit)
    g = gate(tag, date)
    cmd = (MF + 'GetDisbandUnitTypeRegularCommand(CombatUnitType.Self)' if service == 'regular'
           else MF + 'GetDisbandUnitTypeConscriptCommand(CombatUnitType.Self)')
    cond = and_(g, eq(MF + 'GetIDString', army), eq('CombatUnitGroup.GetIDString', group),
                eq('CombatUnitType.GetNameNoFormatting', unit), 'IsValid(' + cmd + ')')
    st = state('mi_ud2', cond, [emit('mi_ud2|', atom('1')), 'Execute(' + cmd + ')'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetEligibleGroups',
                       model('MilitaryFormation.GetEligibleTypesByGroup(CombatUnitGroup.Self)', st)))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ud2')
    after = read(b, tag, date)
    arow = _unit(after, army, group, unit)
    bcount = (row['regulars'] if service == 'regular' else row['conscripts']) if row else None
    acount = (arow['regulars'] if service == 'regular' else arow['conscripts']) if arow else None
    verified = called and bcount is not None and acount is not None and acount < bcount
    return _result('unit_type_disband', called, verified, {'count': bcount}, {'count': acount},
                   army=army, group=group, unit_type=unit, service=service)


def _recruit_unit(b, tag, date, args):
    state_id, building, army, unit = (str(x) for x in args[:4])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', army), eq('State.GetIDString', state_id),
                eq('Building.GetIDString', building),
                eq('CombatUnitType.GetNameNoFormatting', unit),
                'IsValid(Building.QueueMilitaryConstruction(MilitaryFormation.Self, CombatUnitType.Self))')
    st = state('mi_rq', cond, [emit('mi_rq|', atom('1')),
                                'Execute(Building.QueueMilitaryConstruction(MilitaryFormation.Self, CombatUnitType.Self))'], .1)
    body = model('Country.GetMilitaryFormationsArmy',
                 model('Country.AccessStates',
                       model('State.AccessBuildings',
                             model('Building.GetCombatUnitTypes', st))))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_rq')
    after = read(b, tag, date)
    b_row = next((u for u in before['units'] if u['army'] == army and u['unit_type'] == unit), None)
    a_row = next((u for u in after['units'] if u['army'] == army and u['unit_type'] == unit), None)
    b_exp = b_row['expected_regulars'] if b_row else None
    a_exp = a_row['expected_regulars'] if a_row else None
    verified = called and b_exp is not None and a_exp is not None and a_exp > b_exp
    return _result('recruit_unit', called, verified, {'expected_regulars': b_exp}, {'expected_regulars': a_exp},
                   state_id=state_id, building=building, army=army, unit_type=unit)


# ---------------------------------------------------------------------------
# naval missions
# ---------------------------------------------------------------------------

def _naval_mission_create(b, tag, date, args):
    fleet, mission = str(args[0]), str(args[1])
    before = read(b, tag, date)
    f = _fleet(before, fleet)
    if f is None:
        return _result('naval_mission_create', False, False, detail='fleet not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet), eq(NM + 'GetNameNoFormatting', mission),
                'IsValid(' + MF + 'CreateNavalMission(NavalMissionType.AccessSelf))')
    st = state('mi_nmc', cond, [emit('mi_nmc|', atom('1')),
                                 'Execute(' + MF + 'CreateNavalMission(NavalMissionType.AccessSelf))'], .1)
    body = model('Country.GetMilitaryFormationsFleet',
                 model('MilitaryFormation.GetPotentialMissionsTypes', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_nmc')
    after = read(b, tag, date)
    a = _fleet(after, fleet)
    verified = called and a is not None and a['has_mission'] and a['mission_type'] == mission
    return _result('naval_mission_create', called, verified,
                   {'has_mission': f['has_mission'], 'mission_type': f['mission_type']},
                   {'has_mission': a['has_mission'] if a else None,
                    'mission_type': a['mission_type'] if a else None}, fleet=fleet, mission=mission)


def _naval_mission_change(b, tag, date, args):
    fleet, mission = str(args[0]), str(args[1])
    before = read(b, tag, date)
    f = _fleet(before, fleet)
    if f is None:
        return _result('naval_mission_change', False, False, detail='fleet not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet), eq(NM + 'GetNameNoFormatting', mission),
                'IsValid(' + MF + 'CreateNavalMissionWithPreviousArea(NavalMissionType.AccessSelf))')
    st = state('mi_nmch', cond, [emit('mi_nmch|', atom('1')),
                                  'Execute(' + MF + 'CreateNavalMissionWithPreviousArea(NavalMissionType.AccessSelf))'], .1)
    body = model('Country.GetMilitaryFormationsFleet',
                 model('MilitaryFormation.GetPotentialMissionsTypes', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_nmch')
    after = read(b, tag, date)
    a = _fleet(after, fleet)
    verified = called and a is not None and a['has_mission'] and a['mission_type'] == mission
    return _result('naval_mission_change', called, verified,
                   {'has_mission': f['has_mission'], 'mission_type': f['mission_type']},
                   {'has_mission': a['has_mission'] if a else None,
                    'mission_type': a['mission_type'] if a else None}, fleet=fleet, mission=mission)


def _naval_mission_stop(b, tag, date, args):
    fleet = str(args[0])
    before = read(b, tag, date)
    f = _fleet(before, fleet)
    if f is None or not f['has_mission']:
        return _result('naval_mission_stop', False, False, detail='fleet has no mission')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet), MF + 'HasNavalMission',
                'IsValid(' + MF + 'RemoveNavalMission)')
    st = state('mi_nmst', cond, [emit('mi_nmst|', atom('1')),
                                  'Execute(' + MF + 'RemoveNavalMission)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsFleet', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_nmst')
    after = read(b, tag, date)
    a = _fleet(after, fleet)
    verified = called and a is not None and not a['has_mission']
    return _result('naval_mission_stop', called, verified,
                   {'has_mission': f['has_mission'], 'mission_type': f['mission_type']},
                   {'has_mission': a['has_mission'] if a else None,
                    'mission_type': a['mission_type'] if a else None}, fleet=fleet)


MARKERS = 'map_markers.gui'
MARKER_BUTTON_ANCHOR = (
    '\tname = "sea_node_movement_marker"\n'
    '\tlayer = layer_map_markers\n'
    '\tallow_outside = yes\n'
    '\tmax_update_rate = 8\n'
    '\tcontainer = {\n'
    '\t\tparentanchor = center\n'
    '\t\tresizeparent = yes\n'
    '\t\tonmousehierarchyenter = "[GetVariableSystem.Set(Concatenate(\'sea_node_movement_marker_highlight\', SeaNodeMovementMarker.GetSeaNode.GetID), \'true\')]"\n'
    '\t\tonmousehierarchyleave = "[GetVariableSystem.Clear(Concatenate(\'sea_node_movement_marker_highlight\', SeaNodeMovementMarker.GetSeaNode.GetID))]"\n'
    '\t\tallow_outside = yes\n'
    '\t\ttooltip_enabled = "[Not(RightClickMenuManager.IsSelectNavalMissionTypeForSeaNodeOpen)]"\n'
    '\t\ttooltip = "SEA_NODE_MOVEMENT_MARKER_TOOLTIP"\n'
    '\n'
    '\t\ttooltipwidget = {\n'
    '\t\t\tRegularTooltip_SeaNodeMovementMarker = {}\n'
    '\t\t}\n'
    '\n'
    '\t\tmovement_marker_hover_vfx = {\n'
    '\t\t\tvisible = "[And(GetVariableSystem.Exists(Concatenate(\'sea_node_movement_marker_highlight\', SeaNodeMovementMarker.GetSeaNode.GetID)), SeaNodeMovementMarker.CanDeploySelectedFormationsToSeaNode)]"\n'
    '\t\t}\n'
    '\n'
    '\t\tmovement_marker_click_vfx = {}\n'
    '\n'
    '\t\t### Green circle highlight with existing naval mission and valid sea region addition\n'
    '\t\tbutton = {\n'
    '\t\t\tvisible = "[SeaNodeMovementMarker.GetSeaNode.WouldAddSeaRegionToSelectedFleetMissions]"\n'
    '\t\t\tsize = { 250% 250% }\n'
    '\t\t\talpha = 0.8\n'
    '\t\t\tonclick = "[InformationPanelBar.OpenSeaRegionPanelTab(SeaNodeMovementMarker.GetSeaNode.Self, \'navy\')]"\n'
    '\t\t\tonrightclick = "[SeaNodeMovementMarker.GetSeaNode.OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)]"'
)
MARKER_LATCH = 'mi_nar_action_fired'


def _patched_panel(name, anchor, body):
    from . import config
    src = (config.GAME / 'gui' / name).read_text('utf-8-sig')
    if src.count(anchor) != 1:
        raise RuntimeError('panel anchor not unique: ' + name)
    return src.replace(anchor, anchor + '\n' + body, 1)


def _fleets_state(b, tag, date):
    """Read all fleets, their checked state, and exact mission sea-region lists."""
    g = gate(tag, date)
    fields = cat(
        MF + 'GetIDString', MF + 'GetNameNoFormatting',
        S(MF + 'IsArmy'), S(MF + 'IsFleet'),
        S(MF + 'IsSelected'), S(MF + 'IsChecked'), S(MF + 'HasNavalMission'),
        'Select_CString(' + MF + 'HasNavalMission,' +
        MF + 'GetNavalMission.GetType.GetNameNoFormatting,\'-\')',
        'Select_CString(' + MF + 'HasNavalMission,ToString_int32(' +
        MF + 'GetNavalMission.GetNumSeaRegions),\'-\')',
        'ToString_int32(' + MF + 'GetNumShips)',
    )
    fleet = state('mi_nar_fleet', g, [emit('mi_nar_fleet|', fields)], .13)
    fleet += model('MilitaryFormation.GetNavalMissionSeaRegions',
                   state('mi_nar_region', g, [emit('mi_nar_region|', cat(
                       MF + 'GetIDString', 'StateRegion.GetNameNoFormatting'))], .12))
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsFleet', fleet)),
                 guard=g, delay=1.0, timeout=22)
    out = {'fleets': [], 'regions': {}, 'errors': []}
    for row in rows:
        text = str(row)
        values = text.split('|')
        if text.startswith('mi_nar_fleet|') and len(values) == 11:
            try:
                num_regions = None if values[9] == '-' else int(values[9])
                ships = int(values[10])
            except ValueError:
                out['errors'].append(text)
                continue
            out['fleets'].append({
                'id': values[1], 'name': values[2],
                'is_army': values[3] == '1', 'is_fleet': values[4] == '1',
                'selected': values[5] == '1', 'checked': values[6] == '1',
                'has_mission': values[7] == '1',
                'mission_type': None if values[8] == '-' else values[8],
                'num_sea_regions': num_regions, 'ships': ships,
            })
        elif text.startswith('mi_nar_region|'):
            rest = text[len('mi_nar_region|'):]
            ident, sep, name = rest.partition('|')
            if sep and ident:
                out['regions'].setdefault(ident, []).append(name)
        elif text:
            out['errors'].append(text)
    return out


def _unique_fleet(snapshot, ident):
    matches = [row for row in snapshot['fleets'] if row['id'] == str(ident)]
    return matches[0] if len(matches) == 1 else None


def _regions(snapshot, fleet):
    return list(snapshot.get('regions', {}).get(str(fleet), ()))


def _checked_ids(snapshot):
    return sorted(row['id'] for row in snapshot['fleets'] if row['checked'])


def _mission_view(fleet, regions):
    return {
        'name': fleet['name'],
        'mission_type': fleet['mission_type'],
        'num_sea_regions': fleet['num_sea_regions'],
        'regions': list(regions),
    }


def _mission_delta(before_regions, after_regions):
    before_counts = Counter(before_regions)
    after_counts = Counter(after_regions)
    added = sorted((after_counts - before_counts).elements())
    removed = sorted((before_counts - after_counts).elements())
    unique = all(count == 1 for count in before_counts.values()) and \
        all(count == 1 for count in after_counts.values())
    return added, removed, unique


def _other_fleets_unchanged(before, after, fleet):
    if before.get('errors') or after.get('errors'):
        return False
    before_ids = [row['id'] for row in before['fleets']]
    after_ids = [row['id'] for row in after['fleets']]
    if len(before_ids) != len(set(before_ids)) or len(after_ids) != len(set(after_ids)):
        return False
    if set(before_ids) != set(after_ids):
        return False
    after_by_id = {row['id']: row for row in after['fleets']}
    for row in before['fleets']:
        if row['id'] == str(fleet):
            continue
        other = after_by_id[row['id']]
        if (other['name'], other['is_army'], other['is_fleet'], other['has_mission'],
                other['mission_type'], other['num_sea_regions'], other['ships']) != (
                row['name'], row['is_army'], row['is_fleet'], row['has_mission'],
                row['mission_type'], row['num_sea_regions'], row['ships']):
            return False
        if Counter(_regions(before, row['id'])) != Counter(_regions(after, row['id'])):
            return False
    return True


def _marker_aux(b, tag, guard):
    body = state('mi_nar_aux', guard, [
        "GetVariableSystem.Clear('" + MARKER_LATCH + "')",
        'RightClickMenuManager.Close',
    ], .12)
    b.run(context(actor(tag), body), guard=guard, delay=.50, timeout=15, report=False)


def _marker_observe_panel(guard, region=None):
    hit = guard if region is None else and_(guard, eq(
        'SeaNodeMovementMarker.GetSeaNode.GetStateRegion.GetNameNoFormatting', region))
    fields = cat(
        'SeaNodeMovementMarker.GetSeaNode.GetStateRegion.GetNameNoFormatting',
        'SeaNodeMovementMarker.GetSeaNode.GetID',
        S('SeaNodeMovementMarker.GetSeaNode.WouldAddSeaRegionToSelectedFleetMissions'),
        S('SeaNodeMovementMarker.GetSeaNode.WouldRemoveSeaRegionFromSelectedFleetMissions'),
        S('SeaNodeMovementMarker.GetSeaNode.WouldSelectNewMissionForSelectedFleets'),
        S('SeaNodeMovementMarker.GetSeaNode.WouldCancelSelectedFleetMissions'),
        S('SeaNodeMovementMarker.GetSeaNode.IsSelectionEditingNavalMission'),
        S('SeaNodeMovementMarker.HasActiveSupplyNetwork'),
        S('SeaNodeMovementMarker.HasCheckedMilitaryPanelFleets'),
    )
    body = state('mi_nar_obs', hit, [emit('mi_nar_obs|', fields)], .13)
    return _patched_panel(MARKERS, MARKER_BUTTON_ANCHOR, body)


def _parse_marker_observations(rows):
    out = []
    for row in rows:
        text = str(row)
        if not text.startswith('mi_nar_obs|'):
            continue
        values = text.split('|')
        if len(values) == 10:
            out.append({
                'region': values[1], 'node_id': values[2],
                'would_add': values[3] == '1',
                'would_remove': values[4] == '1',
                'would_select_new': values[5] == '1',
                'would_cancel': values[6] == '1',
                'is_selection_editing': values[7] == '1',
                'has_active_supply_network': values[8] == '1',
                'has_checked_fleets': values[9] == '1',
            })
    return out


def _marker_add_candidates(observations, region=None):
    return [
        row for row in observations
        if (region is None or row['region'] == region)
        and row['would_add'] and row['node_id']
    ]


def _unique_marker_regions(observations, existing=()):
    grouped = {}
    for row in observations:
        region = row.get('region')
        if region:
            grouped.setdefault(region, []).append(row)
    out = []
    excluded = set(existing)
    for region, rows in grouped.items():
        if region in excluded or len(rows) != 1:
            continue
        row = rows[0]
        if row['would_add'] and row['node_id']:
            out.append(region)
    return out


def _marker_action_panel(guard, region, node_id):
    node_match = eq(
        "Concatenate('',SeaNodeMovementMarker.GetSeaNode.GetID)", node_id)
    hit = and_(
        guard,
        eq('SeaNodeMovementMarker.GetSeaNode.GetStateRegion.GetNameNoFormatting', region),
        node_match,
        'SeaNodeMovementMarker.GetSeaNode.WouldAddSeaRegionToSelectedFleetMissions',
        'Not(GetVariableSystem.Exists(\'' + MARKER_LATCH + '\'))',
    )
    fields = cat(
        atom(region),
        'SeaNodeMovementMarker.GetSeaNode.GetID',
        S('SeaNodeMovementMarker.GetSeaNode.WouldAddSeaRegionToSelectedFleetMissions'),
        S('SeaNodeMovementMarker.GetSeaNode.IsSelectionEditingNavalMission'),
        atom('OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)'),
    )
    body = state('mi_nar_act', hit, [
        emit('mi_nar_act|', fields),
        "GetVariableSystem.Set('" + MARKER_LATCH + "','true')",
        'SeaNodeMovementMarker.GetSeaNode.OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)',
    ], .16)
    return _patched_panel(MARKERS, MARKER_BUTTON_ANCHOR, body)


def _parse_marker_actions(rows):
    out = []
    for row in rows:
        text = str(row)
        if not text.startswith('mi_nar_act|'):
            continue
        values = text.split('|')
        if len(values) == 6:
            out.append({
                'region': values[1], 'node_id': values[2],
                'would_add_at_call': values[3] == '1',
                'is_selection_editing': values[4] == '1',
                'callback': values[5],
            })
    return out


def _observe_markers(b, tag, guard, region=None):
    rows = b.run(
        context(actor(tag), ''), guard=guard, delay=1.25, timeout=26,
        panels={MARKERS: _marker_observe_panel(guard, region)},
    )
    return _parse_marker_observations(rows)


def _select_marker_fleet(b, tag, date, fleet):
    from .formation_selection import observe as observe_formation
    return observe_formation(b, tag, date, 'fleet:' + str(fleet), select=True)


def _toggle_marker_fleet_checked(b, tag, guard, fleet):
    toggle = model('Country.GetMilitaryFormationsFleet', state(
        'mi_nar_check',
        and_(guard, eq(MF + 'GetIDString', fleet), 'Not(' + MF + 'IsChecked)'),
        ['MilitaryFormation.ToggleChecked'], .18))
    b.run(context(actor(tag), toggle), guard=guard, delay=.85, timeout=20, report=False)


def _ensure_only_checked_fleet(b, tag, date, guard, fleet, snapshot, *, confirm=False):
    if snapshot.get('errors'):
        return snapshot, None, 'fleet state scan contained malformed rows'
    foreign = [ident for ident in _checked_ids(snapshot) if ident != fleet]
    if foreign:
        return snapshot, _unique_fleet(snapshot, fleet), 'another fleet is checked'
    row = _unique_fleet(snapshot, fleet)
    if row is None:
        return snapshot, None, 'requested fleet is missing'
    toggled = False
    if not row['checked']:
        _toggle_marker_fleet_checked(b, tag, guard, fleet)
        toggled = True
    if toggled or confirm:
        snapshot = _fleets_state(b, tag, date)
        row = _unique_fleet(snapshot, fleet)
    if _checked_ids(snapshot) != [fleet] or row is None or not row['checked']:
        return snapshot, row, 'target fleet is not the only checked formation'
    return snapshot, row, None


def _uncheck_fleets(b, tag, guard, fleet_ids):
    body = ''
    for index, ident in enumerate(sorted(set(str(value) for value in fleet_ids))):
        body += model('Country.GetMilitaryFormationsFleet', state(
            'mi_nar_uncheck_' + str(index),
            and_(guard, eq(MF + 'GetIDString', ident), MF + 'IsChecked'),
            ['MilitaryFormation.ToggleChecked'], .14))
    if body:
        b.run(context(actor(tag), body), guard=guard, delay=.75, timeout=18, report=False)


def _deselect_fleet(b, tag, guard, fleet):
    body = model('Country.GetMilitaryFormationsFleet', state(
        'mi_nar_deselect',
        and_(guard, eq(MF + 'GetIDString', fleet), MF + 'IsSelected'),
        ['MilitaryFormation.Deselect'], .14))
    b.run(context(actor(tag), body), guard=guard, delay=.75, timeout=18, report=False)


def _has_naval_area_room(fleet):
    count, capacity = fleet.get('num_sea_regions'), fleet.get('max_sea_regions')
    return bool(
        fleet.get('has_mission') and count is not None and capacity is not None
        and count < capacity
    )


def _scan_naval_areas(b, tag, date, d):
    eligible = [
        fleet for fleet in d['fleets']
        if _has_naval_area_room(fleet)
        and fleet['num_sea_regions'] == len(d['mission_regions'].get(fleet['id'], ()))
    ]
    if not eligible:
        return []

    baseline = _fleets_state(b, tag, date)
    if baseline.get('errors'):
        return []
    ids = [row['id'] for row in baseline['fleets']]
    if len(ids) != len(set(ids)):
        return []
    checked_before = _checked_ids(baseline)
    selected_before = sorted(row['id'] for row in baseline['fleets'] if row['selected'])
    if len(checked_before) > 1 or len(selected_before) > 1:
        return []
    if checked_before and selected_before and checked_before != selected_before:
        return []

    focused = (checked_before or selected_before or [None])[0]
    eligible_ids = {fleet['id'] for fleet in eligible}
    if focused is not None and focused not in eligible_ids:
        return []
    targets = [fleet for fleet in eligible if focused is None or fleet['id'] == focused]
    guard = gate(tag, date)
    out = []
    for fleet in targets:
        ident = fleet['id']
        added_selection = ident not in selected_before
        added_check = ident not in checked_before
        try:
            selection = _select_marker_fleet(b, tag, date, ident)
            if selection.get('selected') != ['fleet:' + ident]:
                continue
            current = _fleets_state(b, tag, date)
            row = _unique_fleet(current, ident)
            if current.get('errors') or row is None or not row['is_fleet'] \
                    or row['is_army'] or not row['has_mission'] \
                    or row['selected'] is not True \
                    or row['checked'] != (ident in checked_before):
                continue
            checked, row, error = _ensure_only_checked_fleet(
                b, tag, date, guard, ident, current)
            if error or row is None or checked.get('errors'):
                continue
            existing = _regions(checked, ident)
            if (not row['selected'] or row['mission_type'] != fleet['mission_type']
                    or row['num_sea_regions'] != len(existing)
                    or Counter(existing) != Counter(d['mission_regions'].get(ident, ()))):
                continue
            observations = _observe_markers(b, tag, guard)
            for region in _unique_marker_regions(observations, existing):
                out.append((ident, region))
        finally:
            try:
                if added_check:
                    _uncheck_fleets(b, tag, guard, [ident])
            finally:
                if added_selection:
                    _deselect_fleet(b, tag, guard, ident)
    return out


def _naval_mission_area(b, tag, date, args):
    """Add one exact sea region to one fleet's existing mission.

    The 1.15.3 interaction is the green ``sea_node_movement_marker`` button backed by
    ``OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)``.  Success requires the same
    fleet and mission, exactly one new target region, and no change to any other fleet.
    """
    fleet, region = str(args[0]), str(args[1])
    before = _fleets_state(b, tag, date)
    f = _unique_fleet(before, fleet)
    before_regions = _regions(before, fleet)
    if before.get('errors'):
        return _result(
            'naval_mission_area', False, False, None, None,
            fleet=fleet, region=region, added=False, already_present=False,
            errors=before['errors'],
            detail='fleet or mission scan contained malformed rows',
        )
    if f is None or not f['is_fleet'] or f['is_army'] or not f['has_mission']:
        return _result(
            'naval_mission_area', False, False, None, None,
            fleet=fleet, region=region, added=False, already_present=False,
            detail='fleet not in scan or has no naval mission',
        )
    mission_type = f['mission_type']
    if region in before_regions:
        view = _mission_view(f, before_regions)
        return _result(
            'naval_mission_area', False, True, view, view,
            fleet=fleet, region=region, mission_type=mission_type,
            added=False, already_present=True,
            added_regions=[], removed_regions=[], exact_region_added=False,
            detail='sea region already enumerated in mission',
        )
    checked_before = _checked_ids(before)
    foreign_checked = [ident for ident in checked_before if ident != fleet]
    if foreign_checked:
        view = _mission_view(f, before_regions)
        return _result(
            'naval_mission_area', False, False, view, None,
            fleet=fleet, region=region, mission_type=mission_type,
            added=False, already_present=False, checked_before=checked_before,
            detail='another fleet is checked; refusing a multi-fleet mission change',
        )
    added_selection = f['selected'] is not True
    selection = _select_marker_fleet(b, tag, date, fleet)
    if selection.get('selected') != ['fleet:' + fleet]:
        if added_selection:
            try:
                _deselect_fleet(b, tag, gate(tag, date), fleet)
            except Exception:
                pass
        view = _mission_view(f, before_regions)
        return _result(
            'naval_mission_area', False, False, view, None,
            fleet=fleet, region=region, mission_type=mission_type,
            selection=selection, added=False, already_present=False,
            detail='formation selection is not the unique requested fleet',
        )
    g = gate(tag, date)
    called, checked_at_call = False, []
    try:
        current = _fleets_state(b, tag, date)
        cf = _unique_fleet(current, fleet)
        if cf is None or not cf['has_mission'] or cf['mission_type'] != mission_type \
                or cf['selected'] is not True:
            return _result(
                'naval_mission_area', False, False,
                _mission_view(f, before_regions), None,
                fleet=fleet, region=region, mission_type=mission_type,
                selection=selection, added=False, already_present=False,
                detail='formation panel lost the requested fleet or mission',
            )
        if any(ident != fleet for ident in _checked_ids(current)):
            return _result(
                'naval_mission_area', False, False,
                _mission_view(f, before_regions), None,
                fleet=fleet, region=region, mission_type=mission_type,
                selection=selection, checked_before=_checked_ids(current),
                added=False, already_present=False,
                detail='another fleet became checked; refusing a multi-fleet mission change',
            )
        checked_snapshot, cf, check_error = _ensure_only_checked_fleet(
            b, tag, date, g, fleet, current, confirm=True)
        checked_at_call = _checked_ids(checked_snapshot)
        if check_error or cf is None or checked_at_call != [fleet] or not cf['checked']:
            view = _mission_view(f, before_regions)
            return _result(
                'naval_mission_area', False, False, view, None,
                fleet=fleet, region=region, mission_type=mission_type,
                selection=selection, checked_before=checked_before,
                checked_at_call=checked_at_call, added=False, already_present=False,
                detail='target fleet is not the only checked formation',
            )
        _marker_aux(b, tag, g)
        observations = _observe_markers(b, tag, g, region)
        candidates = _marker_add_candidates(observations, region)
        if not candidates:
            view = _mission_view(f, before_regions)
            return _result(
                'naval_mission_area', False, False,
                view, _mission_view(cf, _regions(checked_snapshot, fleet)),
                fleet=fleet, region=region, mission_type=mission_type,
                selection=selection, checked_before=checked_before,
                checked_at_call=checked_at_call, observations=observations,
                added=False, already_present=False,
                detail='no sea_node_movement_marker offers this region',
            )
        if len(candidates) != 1:
            view = _mission_view(f, before_regions)
            return _result(
                'naval_mission_area', False, False,
                view, _mission_view(cf, _regions(checked_snapshot, fleet)),
                fleet=fleet, region=region, mission_type=mission_type,
                selection=selection, checked_before=checked_before,
                checked_at_call=checked_at_call, observations=observations,
                added=False, already_present=False,
                detail='multiple sea_node_movement_markers offer this region',
            )
        node_id = candidates[0]['node_id']
        _marker_aux(b, tag, g)
        rows = b.run(
            context(actor(tag), ''), guard=g, delay=1.35, timeout=28,
            panels={MARKERS: _marker_action_panel(g, region, node_id)},
        )
        actions = _parse_marker_actions(rows)
        called = any(
            row['region'] == region and row['node_id'] == str(node_id)
            and row['would_add_at_call']
            and row['callback'] == 'OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)'
            for row in actions
        )
        time.sleep(.45)
        after = _fleets_state(b, tag, date)
        af = _unique_fleet(after, fleet)
        after_regions = _regions(after, fleet)
        added_regions, removed_regions, unique_regions = _mission_delta(
            before_regions, after_regions)
        exact_added = (
            added_regions == [region] and not removed_regions and unique_regions
        )
        same = bool(
            af is not None and af['name'] == f['name']
            and af['is_fleet'] and not af['is_army']
            and af['has_mission'] and af['mission_type'] == mission_type
            and af['ships'] == f['ships']
        )
        other_unchanged = _other_fleets_unchanged(before, after, fleet)
        verified = bool(called and same and exact_added and other_unchanged)
        detail = None
        if not called:
            detail = 'OnSelectedFleetsRightClick callback row missing'
        elif not same:
            detail = 'fleet identity, ships, or mission type changed'
        elif not exact_added:
            detail = 'mission sea regions did not add exactly the requested region'
        elif not other_unchanged:
            detail = 'another fleet mission changed'
        after_view = (
            _mission_view(af, after_regions) if af is not None
            else {'mission_type': None, 'num_sea_regions': None, 'regions': after_regions}
        )
        return _result(
            'naval_mission_area', called, verified,
            _mission_view(f, before_regions), after_view,
            fleet=fleet, region=region, mission_type=mission_type,
            selection=selection, checked_before=checked_before,
            checked_at_call=checked_at_call, checked_after=_checked_ids(after),
            observations=observations, actions=actions, target_node_id=node_id,
            added=verified, already_present=False,
            added_regions=added_regions, removed_regions=removed_regions,
            exact_region_added=exact_added, same_fleet_same_mission=same,
            other_fleets_unchanged=other_unchanged, detail=detail,
        )
    finally:
        try:
            _marker_aux(b, tag, g)
        except Exception:
            pass
        try:
            cleanup = _fleets_state(b, tag, date)
            _uncheck_fleets(b, tag, g, _checked_ids(cleanup))
        except Exception:
            pass
        try:
            if added_selection:
                _deselect_fleet(b, tag, g, fleet)
        except Exception:
            pass
        try:
            close = state(
                'mi_nar_close',
                and_(g, "InformationPanelBar.IsPanelOpen('military')"),
                ['InformationPanelBar.ClosePanel'], .20,
            )
            b.run(context(actor(tag), close), guard=g, delay=.65, timeout=15, report=False)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# shipyard
# ---------------------------------------------------------------------------

def _ship_queue(b, tag, date, args):
    template = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('ShipTemplate.GetNameNoFormatting', template),
                'IsValid(ShipTemplate.QueueConstruction)',
                'Not(ShouldAskConfirmation(ShipTemplate.QueueConstruction))')
    st = state('mi_sq', cond, [emit('mi_sq|', atom('1')),
                                 'Execute(ShipTemplate.QueueConstruction)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetShipList.GetShipTemplates', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_sq')
    after = read(b, tag, date)
    b_n = sum(1 for c in before['shipyard']['constructions'] if c['template'] == template)
    a_n = sum(1 for c in after['shipyard']['constructions'] if c['template'] == template)
    return _result('ship_queue', called, called and a_n > b_n,
                   {'queued': b_n}, {'queued': a_n}, template=template)


def _ship_queue_fleet(b, tag, date, args):
    template, fleet = str(args[0]), str(args[1])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('ShipTemplate.GetNameNoFormatting', template), eq(MF + 'GetIDString', fleet),
                'IsValid(ShipTemplate.QueueConstructionForFleet(MilitaryFormation.Self))')
    st = state('mi_sqf', cond, [emit('mi_sqf|', atom('1')),
                                  'Execute(ShipTemplate.QueueConstructionForFleet(MilitaryFormation.Self))'], .1)
    body = model('Country.GetShipList.GetShipTemplates',
                 model('Country.GetMilitaryFormationsFleet', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_sqf')
    after = read(b, tag, date)
    b_n = sum(1 for c in before['shipyard']['constructions'] if c['template'] == template)
    a_n = sum(1 for c in after['shipyard']['constructions'] if c['template'] == template)
    return _result('ship_queue_fleet', called, called and a_n > b_n,
                   {'queued': b_n}, {'queued': a_n}, template=template, fleet=fleet)


def _ship_cancel(b, tag, date, args):
    index = int(args[0])
    before = read(b, tag, date)
    row = next((c for c in before['shipyard']['constructions'] if c['index'] == index), None)
    if row is None:
        return _result('ship_cancel', False, False, detail='construction not in scan')
    g = gate(tag, date)
    parts = [g, "EqualTo_int32(ShipConstruction.GetIndex,'(int32)" + str(index) + "')"]
    if row.get('fleet_id'):
        parts.append(eq('ShipConstruction.GetFleet.GetIDString', row['fleet_id']))
    parts.append(
                'IsValid(ShipConstruction.Cancel)')
    cond = and_(*parts)
    st = state('mi_sc', cond, [emit('mi_sc|', atom('1')), 'Execute(ShipConstruction.Cancel)'], .1)
    rows = b.run(context(actor(tag), model(
                 'Country.GetShipList.GetShipConstructions', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_sc')
    after = read(b, tag, date)
    # GetIndex is recomputed when another queue item is cancelled, so compare the stable
    # construction attributes instead of requiring the old index number to stay absent.
    signature = (row['template'], row['fleet_id'], row['progress_milli'],
                 row['is_repair'], row['is_retrofit'])
    def same(c):
        return ((c['template'], c['fleet_id'], c['progress_milli'],
                 c['is_repair'], c['is_retrofit']) == signature)
    before_n = sum(1 for c in before['shipyard']['constructions'] if same(c))
    after_n = sum(1 for c in after['shipyard']['constructions'] if same(c))
    gone = after_n < before_n
    return _result('ship_cancel', called, called and gone, {'present': True},
                   {'present': not gone, 'matching_before': before_n,
                    'matching_after': after_n}, index=index, template=row['template'])


def _ship_move(b, tag, date, args):
    index, move = int(args[0]), str(args[1])
    methods = {'up': 'MoveUp', 'down': 'MoveDown', 'top': 'MoveToTop', 'bottom': 'MoveToBottom'}
    if move not in methods:
        raise ValueError('unknown ship queue move')
    before = read(b, tag, date)
    row = next((c for c in before['shipyard']['constructions'] if c['index'] == index), None)
    if row is None:
        return _result('ship_move', False, False, detail='construction not in scan')
    g = gate(tag, date)
    parts = [g, "EqualTo_int32(ShipConstruction.GetIndex,'(int32)" + str(index) + "')"]
    if row.get('fleet_id'):
        parts.append(eq('ShipConstruction.GetFleet.GetIDString', row['fleet_id']))
    parts.append('IsValid(ShipConstruction.' + methods[move] + ')')
    cond = and_(*parts)
    st = state('mi_sm', cond, [emit('mi_sm|', atom('1')),
                                 'Execute(ShipConstruction.' + methods[move] + ')'], .1)
    rows = b.run(context(actor(tag), model(
                 'Country.GetShipList.GetShipConstructions', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_sm')
    after = read(b, tag, date)
    arow = None
    limitation = None
    matches = [c for c in after['shipyard']['constructions']
               if (c['template'], c['fleet_id'], c['progress_milli'],
                   c['is_repair'], c['is_retrofit'])
               == (row['template'], row['fleet_id'], row['progress_milli'],
                   row['is_repair'], row['is_retrofit'])]
    if len(matches) == 1:
        arow = matches[0]
        lower = move in ('up', 'top')
        verified = called and arow['place'] != row['place'] and (
            arow['place'] < row['place'] if lower else arow['place'] > row['place'])
    elif len(matches) > 1:
        verified = None
        limitation = 'queue reindexed; identical construction rows make target identity ambiguous'
    else:
        verified = False
    return _result('ship_move', called, verified, {'place': row['place']},
                   {'place': arow['place'] if arow else None}, index=index, move=move,
                   limitation=limitation)


def _shipyard_pause(b, tag, date, args):
    return _shipyard_pause_do(b, tag, date, 'shipyard_pause', 'Country.PauseShipConstruction', True)


def _shipyard_resume(b, tag, date, args):
    return _shipyard_pause_do(b, tag, date, 'shipyard_resume', 'Country.ResumeShipConstruction', False)


def _shipyard_pause_do(b, tag, date, kind, command, want_paused):
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, 'IsValid(' + command + ')')
    st = state('mi_syp', cond, [emit('mi_syp|', atom('1')), 'Execute(' + command + ')'], .1)
    rows = b.run(context(actor(tag), st), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_syp')
    after = read(b, tag, date)
    paused = after['shipyard'].get('state', {}).get('paused')
    return _result(kind, called, called and paused is want_paused,
                   {'paused': before['shipyard'].get('state', {}).get('paused')},
                   {'paused': paused})


def _shipyard_supply_level(b, tag, date, args):
    level = str(args[0])
    cap = SUPPLY_LEVEL_CAP.get(level)
    if cap is None:
        raise ValueError('unknown supply-ship construction level')
    before = read(b, tag, date)
    cmd = 'Country.SetSupplyShipConstructionLevel' + cap
    g = gate(tag, date)
    cond = and_(g, 'IsValid(' + cmd + ')')
    st = state('mi_syl', cond, [emit('mi_syl|', atom('1')), 'Execute(' + cmd + ')'], .1)
    rows = b.run(context(actor(tag), st), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_syl')
    after = read(b, tag, date)
    return _result('shipyard_supply_level', called, None,
                   {'supply_ships': before['shipyard'].get('state', {}).get('supply_ships')},
                   {'supply_ships': after['shipyard'].get('state', {}).get('supply_ships')},
                   level=level, note='no scalar setter getter exported; command dispatched only')


def _shipyard_default_fleet(b, tag, date, args):
    fleet = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet),
                'IsValid(Country.SetDefaultConstructionFleet(MilitaryFormation.Self))')
    st = state('mi_syd', cond, [emit('mi_syd|', atom('1')),
                                  'Execute(Country.SetDefaultConstructionFleet(MilitaryFormation.Self))'], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsFleet', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_syd')
    after = read(b, tag, date)
    inst = after['shipyard'].get('state', {})
    return _result('shipyard_default_fleet', called, called and inst.get('default_fleet_id') == fleet,
                   {'default_fleet_id': before['shipyard'].get('state', {}).get('default_fleet_id')},
                   {'default_fleet_id': inst.get('default_fleet_id')}, fleet=fleet)


def _ship_template_default(b, tag, date, args):
    template = str(args[0])
    before = read(b, tag, date)
    g = gate(tag, date)
    cond = and_(g, eq('ShipTemplate.GetNameNoFormatting', template),
                'IsValid(ShipTemplate.SetAsDefaultForCountry)')
    st = state('mi_std', cond, [emit('mi_std|', atom('1')),
                                  'Execute(ShipTemplate.SetAsDefaultForCountry)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetShipList.GetShipTemplates', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_std')
    after = read(b, tag, date)
    return _result('ship_template_default', called, None, None, None, template=template,
                   note='default template has no direct scalar getter in this data set')


# ---------------------------------------------------------------------------
# ships
# ---------------------------------------------------------------------------

def _ship_do(b, tag, date, kind, fleet, ship, command, extra=None):
    before = read(b, tag, date)
    g = gate(tag, date)
    parts = [g, eq(MF + 'GetIDString', fleet), eq('Ship.GetNameNoFormatting', ship)]
    if extra:
        parts.append(extra)
    parts.append('IsValid(' + command + ')')
    cond = and_(*parts)
    st = state('mi_ship', cond, [emit('mi_ship|', atom('1')), 'Execute(' + command + ')'], .1)
    body = model('Country.GetMilitaryFormationsFleet',
                 model(MF + 'GetShipList.GetShips', st))
    rows = b.run(context(actor(tag), body), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_ship')
    after = read(b, tag, date)
    return kind, called, before, after


def _ship_row(d, fleet, ship):
    return next((s for s in d['ships'].get(fleet, []) if s['name'] == ship), None)


def _ship_flagship(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_flagship', fleet, ship, 'Ship.AssignAsFlagship')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is not None and after_row['flagship'],
                   {'flagship': (_ship_row(before, fleet, ship) or {}).get('flagship')},
                   {'flagship': after_row['flagship'] if after_row else None}, fleet=fleet, ship=ship)


def _ship_unflagship(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_unflagship', fleet, ship,
                                           'Ship.UnassignAsFlagship')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is not None and not after_row['flagship'],
                   {'flagship': (_ship_row(before, fleet, ship) or {}).get('flagship')},
                   {'flagship': after_row['flagship'] if after_row else None}, fleet=fleet, ship=ship)


def _ship_repair(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_repair', fleet, ship, 'Ship.Repair')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is not None and not after_row['can_repair'],
                   {'can_repair': (_ship_row(before, fleet, ship) or {}).get('can_repair')},
                   {'can_repair': after_row['can_repair'] if after_row else None}, fleet=fleet, ship=ship)


def _ship_decommission(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_decommission', fleet, ship,
                                           'Ship.Decommission')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is None,
                   {'present': _ship_row(before, fleet, ship) is not None},
                   {'present': after_row is not None}, fleet=fleet, ship=ship)


def _ship_retrofit(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_retrofit', fleet, ship, 'Ship.Retrofit')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is not None and after_row['to_retrofit'],
                   {'to_retrofit': (_ship_row(before, fleet, ship) or {}).get('to_retrofit')},
                   {'to_retrofit': after_row['to_retrofit'] if after_row else None},
                   fleet=fleet, ship=ship)


def _ship_cancel_retrofit(b, tag, date, args):
    fleet, ship = str(args[0]), str(args[1])
    kind, called, before, after = _ship_do(b, tag, date, 'ship_cancel_retrofit', fleet, ship,
                                           'Ship.CancelRetrofit')
    after_row = _ship_row(after, fleet, ship)
    return _result(kind, called, called and after_row is not None and not after_row['to_retrofit'],
                   {'to_retrofit': (_ship_row(before, fleet, ship) or {}).get('to_retrofit')},
                   {'to_retrofit': after_row['to_retrofit'] if after_row else None},
                   fleet=fleet, ship=ship)


def _fleet_recall(b, tag, date, args):
    fleet = str(args[0])
    before = read(b, tag, date)
    f = _fleet(before, fleet)
    if f is None:
        return _result('fleet_recall', False, False, detail='fleet not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet), 'IsValid(' + MF + 'RecallForRepairs)')
    st = state('mi_fr', cond, [emit('mi_fr|', atom('1')),
                                 'Execute(' + MF + 'RecallForRepairs)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsFleet', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_fr')
    after = read(b, tag, date)
    a = _fleet(after, fleet)
    return _result('fleet_recall', called, called and a is not None and a['recalled_for_repairs'],
                   {'recalled': f['recalled_for_repairs']},
                   {'recalled': a['recalled_for_repairs'] if a else None}, fleet=fleet)


def _fleet_replace_lost(b, tag, date, args):
    fleet = str(args[0])
    before = read(b, tag, date)
    f = _fleet(before, fleet)
    if f is None:
        return _result('fleet_replace_lost', False, False, detail='fleet not in scan')
    g = gate(tag, date)
    cond = and_(g, eq(MF + 'GetIDString', fleet), 'IsValid(' + MF + 'ToggleReplaceLostShips)')
    st = state('mi_frl', cond, [emit('mi_frl|', atom('1')),
                                  'Execute(' + MF + 'ToggleReplaceLostShips)'], .1)
    rows = b.run(context(actor(tag), model('Country.GetMilitaryFormationsFleet', st)),
                 guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_frl')
    after = read(b, tag, date)
    a = _fleet(after, fleet)
    return _result('fleet_replace_lost', called, called and a is not None
                   and a['replaces_lost'] != f['replaces_lost'],
                   {'replaces_lost': f['replaces_lost']},
                   {'replaces_lost': a['replaces_lost'] if a else None}, fleet=fleet)


# ---------------------------------------------------------------------------
# clock
# ---------------------------------------------------------------------------

def _game_speed(b, tag, date, args):
    speed = int(args[0])
    if speed not in range(0, 5):
        raise ValueError('game speed must be 0..4')
    before = read(b, tag, date)
    g = gate(tag, date)
    cmd = "TimeKeeper.SetGameSpeed('(int32)" + str(speed) + "')"
    cond = and_(g, 'TimeKeeper.CanSetGameSpeed',
                "Not(EqualTo_int32(TimeKeeper.GetGameSpeed,'(int32)" + str(speed) + "'))")
    st = state('mi_spd', cond, [emit('mi_spd|', atom('1')), cmd], .1)
    rows = b.run(context(actor(tag), st), guard=g, delay=.8, timeout=18)
    called = _marker(rows, 'mi_spd')
    after = read(b, tag, date)
    if not called:
        verified = False
    elif before['head'].get('paused') or after['head'].get('paused'):
        # GetGameSpeed reports the effective paused speed (0), not the selected speed.
        verified = None
    else:
        verified = after['head'].get('speed') == speed
    return _result('game_speed', called, verified,
                   {'speed': before['head'].get('speed'), 'paused': before['head'].get('paused')},
                   {'speed': after['head'].get('speed'), 'paused': after['head'].get('paused')},
                   speed=speed, limitation=(
                       'paused: GetGameSpeed reports effective speed 0, target not observable'
                       if called and verified is None else None))


# ---------------------------------------------------------------------------
# public dispatch
# ---------------------------------------------------------------------------

_EXEC = {
    'disband_formation': _disband_formation,
    'deploy_front': _deploy_front, 'deploy_preview': _deploy_preview, 'deploy_status': _deploy_status,
    'mob_option': _mob_option, 'mob_all': _mob_all, 'demob_all': _demob_all,
    'raise_conscripts': _raise_conscripts, 'supply_priority': _supply_priority,
    'borrow_setting': _borrow_setting,
    'commander_recruit': _commander_recruit, 'commander_assign': _commander_assign,
    'commander_unassign': _commander_unassign, 'commander_promote': _commander_promote,
    'commander_recruit_reserve': _commander_recruit_reserve,
    'unit_type_default': _unit_type_default, 'unit_group_upgrade': _unit_group_upgrade,
    'unit_type_upgrade': _unit_type_upgrade, 'unit_type_disband': _unit_type_disband,
    'recruit_unit': _recruit_unit,
    'naval_mission_create': _naval_mission_create, 'naval_mission_change': _naval_mission_change,
    'naval_mission_stop': _naval_mission_stop, 'naval_mission_area': _naval_mission_area,
    'ship_queue': _ship_queue, 'ship_queue_fleet': _ship_queue_fleet,
    'ship_cancel': _ship_cancel, 'ship_move': _ship_move,
    'shipyard_pause': _shipyard_pause, 'shipyard_resume': _shipyard_resume,
    'shipyard_supply_level': _shipyard_supply_level,
    'shipyard_default_fleet': _shipyard_default_fleet,
    'ship_template_default': _ship_template_default,
    'ship_flagship': _ship_flagship, 'ship_unflagship': _ship_unflagship,
    'ship_repair': _ship_repair, 'ship_decommission': _ship_decommission,
    'ship_retrofit': _ship_retrofit, 'ship_cancel_retrofit': _ship_cancel_retrofit,
    'fleet_recall': _fleet_recall, 'fleet_replace_lost': _fleet_replace_lost,
    'game_speed': _game_speed,
}

assert set(_EXEC) == set(KINDS), 'military control kind table drift'


def execute(b, tag, date, action):
    fn = _EXEC.get(action.kind)
    if fn is None:
        raise ValueError('unknown military control ' + action.kind)
    return fn(b, tag, date, action.args)


def group(action):
    kind, args = action.kind, action.args
    if kind == 'disband_formation':
        return ('disband', args[0], args[1])
    if kind in ('deploy_front', 'deploy_preview'):
        return ('deploy_front', args[0])
    if kind == 'deploy_status':
        return None
    if kind == 'mob_option':
        return ('mob_option', args[0], args[1])
    if kind in ('mob_all', 'demob_all'):
        return ('mob_all',)
    if kind == 'raise_conscripts':
        return ('raise_conscripts', args[0])
    if kind == 'supply_priority':
        return ('supply_priority', args[0])
    if kind == 'borrow_setting':
        return ('borrow_setting', args[0], args[1])
    if kind in ('commander_recruit', 'commander_assign', 'commander_unassign',
                'commander_promote', 'commander_recruit_reserve'):
        return ('commander', args[0])
    if kind == 'unit_type_default':
        return ('unit_type_default', args[0], args[1])
    if kind in ('unit_group_upgrade', 'unit_type_upgrade', 'unit_type_disband'):
        return ('unit_upgrade', args[0], args[1])
    if kind == 'recruit_unit':
        return ('recruit_unit', args[0], args[1])
    if kind in ('naval_mission_create', 'naval_mission_change', 'naval_mission_stop',
                'naval_mission_area'):
        return ('naval_mission', args[0])
    if kind in ('ship_queue', 'ship_queue_fleet'):
        return ('ship_queue', args[0])
    if kind in ('ship_cancel', 'ship_move'):
        return ('ship_construction', args[0])
    if kind in ('shipyard_pause', 'shipyard_resume'):
        return ('shipyard_pause',)
    if kind == 'shipyard_supply_level':
        return ('shipyard_supply',)
    if kind == 'shipyard_default_fleet':
        return ('shipyard_default_fleet',)
    if kind == 'ship_template_default':
        return ('ship_template_default', args[0])
    if kind in ('ship_flagship', 'ship_unflagship'):
        return ('ship_flagship', args[0])
    if kind in ('ship_repair', 'ship_decommission', 'ship_retrofit', 'ship_cancel_retrofit'):
        return ('ship', args[0], args[1])
    if kind == 'fleet_recall':
        return ('fleet_recall', args[0])
    if kind == 'fleet_replace_lost':
        return ('fleet_replace_lost', args[0])
    if kind == 'game_speed':
        return ('game_speed',)
    return None
