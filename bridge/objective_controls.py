"""Address a local formation by id, or revalidate a legacy UI selection."""
from __future__ import annotations

from .actions import Action, eq
from .formation_selection import SOURCES, addressed, observe, run_target
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import cat, gate

KINDS = frozenset({'strategic_objective'})

_COMMAND = 'SetStrategicObjectiveForSelectedFormations(State.Self)'
_HAS_SET = 'HasValidSelectedFormationsToSetStrategicObjective(State.Self)'
_HAS_CANCEL = 'HasValidSelectedFormationsToCancelStrategicObjective(State.Self)'
_VALID = 'IsValid(' + _COMMAND + ')'
_LABEL = 'm5obj_target'
_SCAN = 'm5obj_scan'
_EXEC = 'm5obj_exec'


def strategic_objective(selection: str, state_id: str, state_name: str,
                        desired: bool) -> Action:
    """Build the addressed strategic-objective command."""
    return Action('strategic_objective',
                  (str(selection), str(state_id), str(state_name), bool(desired)))


def _bit(expr):
    return 'Select_CString(' + expr + ",'1','0')"


def _states(label, guard, calls, delay):
    # A state can recur through several wars. Recheck uniqueness before dispatch.
    enemy = and_(guard, 'WarParticipant.GetCountry.IsAtWarWith(GetPlayer.Self)')
    # 1.15.3 rejects chaining the mutable AccessStates onto a const GetCountry.
    targets = context('WarParticipant.GetCountry',
                      model('Country.AccessStates', state(label, enemy, calls, delay)))
    return model('Country.AccessStates', state(label, guard, calls, delay)) + model(
        'Country.AccessWars', ''.join(model(side, targets) for side in
                                     ('War.AccessAttackers', 'War.AccessDefenders')))


def _scan_body(g, selection_expr='GetSelectedFormationsList'):
    visible = 'Or(' + _HAS_SET + ',' + _HAS_CANCEL + ')'
    cond = and_(g, visible, _VALID)
    fields = cat(
        selection_expr,
        'State.GetIDString',
        'State.GetNameNoFormatting',
        _bit(_HAS_SET),
        _bit(_HAS_CANCEL),
        _bit(_VALID),
    )
    return _states(
        _SCAN, cond, [emit(_SCAN + '|', fields)], .1)


def _rows(rows, label):
    out = []
    for row in rows or ():
        parts = str(row).split('|')
        if len(parts) < 7 or parts[0] != label:
            continue
        out.append((parts[1], parts[2], parts[3],
                    parts[4] == '1', parts[5] == '1', parts[6] == '1'))
    return out


def scan(b, turn, seat) -> None:
    g = gate(seat.tag, turn.date)
    targets = list(addressed(seat, objective=True))
    if targets:
        rows = []
        for target in targets:
            selected = observe(b, seat.tag, turn.date, target, select=True)
            if selected['ready']:
                rows.extend(run_target(b, seat.tag, g, target, _scan_body))
    else:
        rows = b.run(context(actor(seat.tag), _scan_body(g)), guard=g,
                     delay=.8, timeout=18)
    choices = set()
    for (selection, state_id, state_name,
         can_set, can_cancel, valid) in _rows(rows, _SCAN):
        if not selection or not valid:
            continue
        if can_set:
            choices.add((selection, state_id, state_name, True))
        if can_cancel:
            choices.add((selection, state_id, state_name, False))
    for choice in sorted(choices):
        seat.choices.append(strategic_objective(*choice))


def _read_body(g, state_id, selection_expr='GetSelectedFormationsList'):
    cond = and_(g, eq('State.GetIDString', state_id))
    fields = cat(
        selection_expr,
        'State.GetIDString',
        'State.GetNameNoFormatting',
        _bit(_HAS_SET),
        _bit(_HAS_CANCEL),
        _bit(_VALID),
    )
    return _states(
        _LABEL, cond, [emit(_LABEL + '|', fields)], .1)


def _read(b, tag, date, state_id, target=None):
    g = gate(tag, date)
    if target:
        rows = run_target(b, tag, g, target, lambda match, expr: _read_body(match, state_id, expr))
    else:
        rows = b.run(context(actor(tag), _read_body(g, state_id)), guard=g,
                     delay=.8, timeout=18)
    matches = _rows(rows, _LABEL)
    if len(matches) != 1:
        return None
    selection, actual_id, state_name, can_set, can_cancel, valid = matches[0]
    return {
        'selection': selection,
        'state_id': actual_id,
        'state_name': state_name,
        'can_set': can_set,
        'can_cancel': can_cancel,
        'valid': valid,
    }


def _reject_reason(selection, state_id, state_name, desired, before):
    if not selection:
        return 'empty_selection'
    if before is None:
        return 'inaccessible_state'
    if not before['selection']:
        return 'empty_selection'
    if before['selection'] != selection:
        return 'selection_changed'
    if (before['state_id'], before['state_name']) != (state_id, state_name):
        return 'state_changed'
    if not before['valid']:
        return 'invalid_command'
    if desired and not before['can_set']:
        return 'set_not_available'
    if not desired and not before['can_cancel']:
        return 'cancel_not_available'
    return None


def _execute_body(g, selection, state_id, state_name, desired, selection_expr='GetSelectedFormationsList'):
    cond = and_(
        g,
        eq(selection_expr, selection),
        eq('State.GetIDString', state_id),
        eq('State.GetNameNoFormatting', state_name),
        _HAS_SET if desired else _HAS_CANCEL,
        _VALID,
    )
    return _states(
        _EXEC,
        cond,
        [emit(_EXEC + '|', atom('1')), 'Execute(' + _COMMAND + ')'],
        .1,
    )


def _result(selection, state_id, state_name, desired, called=False, before=None,
            after=None, reverse_available=False, rejected=None):
    return {
        'kind': 'strategic_objective',
        'selection': selection,
        'state_id': state_id,
        'state_name': state_name,
        'desired': desired,
        'called': bool(called),
        'verified': bool(called and reverse_available and after is not None
                        and after['valid']),
        'reverse_available': bool(reverse_available),
        'before': before,
        'after': after,
        'rejected': rejected,
    }


def _execute(b, tag, date, args):
    selection, state_id, state_name = (str(args[i]) for i in range(3))
    desired = bool(args[3])
    target = selection if selection.partition(':')[0] in SOURCES and ':' in selection else None
    if target:
        picked = observe(b, tag, date, target, select=True)
        if not picked['ready']:
            return _result(selection, state_id, state_name, desired, before=picked, rejected='selection_changed')
    before = _read(b, tag, date, state_id, target)
    rejected = _reject_reason(selection, state_id, state_name, desired, before)
    if rejected:
        return _result(selection, state_id, state_name, desired,
                       before=before, rejected=rejected)
    g = gate(tag, date)
    def script(match, expr='GetSelectedFormationsList'):
        return _execute_body(match, selection, state_id, state_name, desired, expr)
    rows = (run_target(b, tag, g, target, script) if target else
            b.run(context(actor(tag), script(g)), guard=g, delay=.8, timeout=18))
    called = any(str(row) == _EXEC + '|1' for row in rows or ())
    ready = called and (not target or observe(b, tag, date, target, select=True)['ready'])
    after = _read(b, tag, date, state_id, target) if ready else None
    reverse_available = bool(
        after is not None
        and after['selection'] == selection
        and (after['state_id'], after['state_name']) == (state_id, state_name)
        and (after['can_cancel'] and not before['can_cancel'] if desired
             else after['can_set'] and not before['can_set'])
    )
    return _result(
        selection, state_id, state_name, desired, called=called, before=before,
        after=after, reverse_available=reverse_available,
        rejected=None if called else 'precondition_changed')


_EXECUTORS = {'strategic_objective': _execute}


def execute(b, tag, date, action):
    fn = _EXECUTORS.get(action.kind)
    if fn is None:
        raise ValueError('unknown objective control ' + action.kind)
    return fn(b, tag, date, action.args)


def group(action):
    if action.kind == 'strategic_objective':
        return ('strategic_objective', str(action.args[0]))
    return None
