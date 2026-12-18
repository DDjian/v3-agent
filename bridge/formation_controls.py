"""Address a local formation by id, or revalidate a legacy UI selection."""
from __future__ import annotations

from .actions import Action, eq
from .formation_selection import SOURCES, addressed, observe, run_target
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import cat, gate

KINDS = frozenset({'formation_station'})

_COMMAND = 'State.GetStationSelectedFormationsCommand'
_VALID = 'IsValid(' + _COMMAND + ')'
_NO_SEA = 'Not(State.RequiresNavalTransportForSelectedFormations)'
_NO_CONFIRM = 'Not(ShouldAskConfirmation(' + _COMMAND + '))'
_LABEL = 'm5fs_target'
_SCAN = 'm5fs_scan'
_EXEC = 'm5fs_exec'


def formation_station(selection: str, state_id: str, state_name: str) -> Action:
    """Build the sole command supported by this control group."""
    return Action('formation_station',
                  (str(selection), str(state_id), str(state_name)))


def _bit(expr):
    return 'Select_CString(' + expr + ",'1','0')"


def _scan_body(g, selection_expr='GetSelectedFormationsList'):
    cond = and_(g, _VALID, _NO_SEA, _NO_CONFIRM)
    fields = cat(selection_expr, 'State.GetIDString',
                 'State.GetNameNoFormatting')
    return model('Country.AccessStates', state(
        _SCAN, cond, [emit(_SCAN + '|', fields)], .1))


def _rows(rows, label):
    out = []
    for row in rows or ():
        parts = str(row).split('|')
        if len(parts) < 4 or parts[0] != label:
            continue
        out.append((parts[1], parts[2], parts[3]))
    return out


def scan(b, turn, seat) -> None:
    g = gate(seat.tag, turn.date)
    targets = list(addressed(seat, objective=False))
    if targets:
        rows = []
        for target in targets:
            selected = observe(b, seat.tag, turn.date, target, select=True)
            if selected['ready']:
                rows.extend(run_target(b, seat.tag, g, target, _scan_body))
    else:
        rows = b.run(context(actor(seat.tag), _scan_body(g)), guard=g,
                     delay=.8, timeout=18)
    choices = sorted({row for row in _rows(rows, _SCAN) if row[0]})
    for selection, state_id, state_name in choices:
        seat.choices.append(formation_station(
            selection, state_id, state_name))


def _read_body(g, state_id, selection_expr='GetSelectedFormationsList'):
    cond = and_(g, eq('State.GetIDString', state_id))
    fields = cat(
        selection_expr,
        'State.GetIDString',
        'State.GetNameNoFormatting',
        _bit(_VALID),
        _bit(_NO_SEA),
        _bit(_NO_CONFIRM),
    )
    return model('Country.AccessStates', state(
        _LABEL, cond, [emit(_LABEL + '|', fields)], .1))


def _read(b, tag, date, state_id, target=None):
    g = gate(tag, date)
    if target:
        rows = run_target(b, tag, g, target, lambda match, expr: _read_body(match, state_id, expr))
    else:
        rows = b.run(context(actor(tag), _read_body(g, state_id)), guard=g,
                     delay=.8, timeout=18)
    for row in rows or ():
        parts = str(row).split('|')
        if len(parts) < 7 or parts[0] != _LABEL:
            continue
        return {
            'selection': parts[1],
            'state_id': parts[2],
            'state_name': parts[3],
            'valid': parts[4] == '1',
            'no_naval_transport': parts[5] == '1',
            'no_confirmation': parts[6] == '1',
        }
    return None


def _reject_reason(selection, state_id, state_name, before):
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
    if not before['no_naval_transport']:
        return 'naval_transport_required'
    if not before['no_confirmation']:
        return 'confirmation_required'
    return None


def _execute_body(g, selection, state_id, state_name, selection_expr='GetSelectedFormationsList'):
    cond = and_(
        g,
        eq(selection_expr, selection),
        eq('State.GetIDString', state_id),
        eq('State.GetNameNoFormatting', state_name),
        _VALID,
        _NO_SEA,
        _NO_CONFIRM,
    )
    return model('Country.AccessStates', state(
        _EXEC,
        cond,
        [emit(_EXEC + '|', atom('1')), 'Execute(' + _COMMAND + ')'],
        .1,
    ))


def _result(selection, state_id, state_name, called=False, before=None,
            rejected=None):
    return {
        'kind': 'formation_station',
        'selection': selection,
        'state_id': state_id,
        'state_name': state_name,
        'called': bool(called),
        # Arrival is not independently readable through this command surface.
        'verified': False,
        'before': before,
        'after': None,
        'rejected': rejected,
    }


def _execute(b, tag, date, args):
    selection, state_id, state_name = (str(args[i]) for i in range(3))
    target = selection if selection.partition(':')[0] in SOURCES and ':' in selection else None
    if target:
        picked = observe(b, tag, date, target, select=True)
        if not picked['ready']:
            return _result(selection, state_id, state_name, before=picked, rejected='selection_changed')
    before = _read(b, tag, date, state_id, target)
    rejected = _reject_reason(selection, state_id, state_name, before)
    if rejected:
        return _result(selection, state_id, state_name,
                       before=before, rejected=rejected)
    g = gate(tag, date)
    def script(match, expr='GetSelectedFormationsList'):
        return _execute_body(match, selection, state_id, state_name, expr)
    rows = (run_target(b, tag, g, target, script) if target else
            b.run(context(actor(tag), script(g)), guard=g, delay=.8, timeout=18))
    called = any(str(row) == _EXEC + '|1' for row in rows or ())
    result = _result(
        selection, state_id, state_name, called=called, before=before,
        rejected=None if called else 'precondition_changed')
    if called and target:
        after = observe(b, tag, date, target)
        result.update(after=after, movement_before=picked, arrived=None,
                      verified=picked['traveling'] is False and after['traveling'] is True)
    return result


_EXECUTORS = {'formation_station': _execute}


def execute(b, tag, date, action):
    fn = _EXECUTORS.get(action.kind)
    if fn is None:
        raise ValueError('unknown formation control ' + action.kind)
    return fn(b, tag, date, action.args)


def group(action):
    if action.kind == 'formation_station':
        return ('formation_station', str(action.args[0]))
    return None
