"""Commander order controls.

The live game exposes commander orders through
``Country.GetAssignedGenerals/Admirals -> Character.AccessOrders``.  This module
issues one native order selection and verifies it with a separate read of both
``Character.GetOrderType`` and ``Character.GetNextOrderType``.
"""
from __future__ import annotations

from .actions import Action, eq
from .engine import actor, and_, atom, context, emit, model, state
from .military_scans import gate, cat

KINDS = frozenset({'commander_order'})

_ORDER_EXEC = 'Execute(Character.SelectOrder(CommanderOrderType.Self))'
_VALID_ORDER = 'IsValid(Character.SelectOrder(CommanderOrderType.Self))'


def commander_order(char_id: str, order_name: str) -> Action:
    """Build the sole command action supported by this control group."""
    return Action('commander_order', (str(char_id), str(order_name)))


def _scan_body(g):
    body = ''
    for label, source in (('m5co_sg', 'Country.GetAssignedGenerals'),
                          ('m5co_sa', 'Country.GetAssignedAdmirals')):
        cond = and_(g, _VALID_ORDER)
        fields = cat(
            'Character.GetIDString',
            'CommanderOrderType.GetNameNoFormatting',
            'Character.GetOrderType.GetNameNoFormatting',
            'Character.GetNextOrderType.GetNameNoFormatting',
        )
        st = state(label, cond, [emit(label + '|', fields)], .1)
        body += model(source, model('Character.AccessOrders', st))
    return body


def _scan_rows(rows):
    orders = set()
    for row in rows or ():
        parts = str(row).split('|')
        if len(parts) < 5 or parts[0] not in ('m5co_sg', 'm5co_sa'):
            continue
        char_id, order, current, following = (parts[i] for i in range(1, 5))
        # A current order with no queued successor has nothing left to switch to.
        if order == current and following in ('', '-', order):
            continue
        orders.add((char_id, order))
    return sorted(orders)


def scan(b, turn, seat) -> None:
    g = gate(seat.tag, turn.date)
    rows = b.run(context(actor(seat.tag), _scan_body(g)), guard=g, delay=.8, timeout=18)
    for char_id, order_name in _scan_rows(rows):
        seat.choices.append(commander_order(char_id, order_name))


def _read_body(g, char_id):
    body = ''
    cond = and_(g, eq('Character.GetIDString', char_id))
    fields = cat(
        'Character.GetIDString',
        'Character.GetOrderType.GetNameNoFormatting',
        'Character.GetNextOrderType.GetNameNoFormatting',
    )
    for label, source in (('m5co_rg', 'Country.GetAssignedGenerals'),
                          ('m5co_ra', 'Country.GetAssignedAdmirals')):
        body += model(source, state(label, cond, [emit(label + '|', fields)], .1))
    return body


def _read_rows(rows):
    found = {}
    for row in rows or ():
        parts = str(row).split('|')
        if len(parts) < 4 or parts[0] not in ('m5co_rg', 'm5co_ra'):
            continue
        found[parts[1]] = {'current': parts[2], 'next': parts[3]}
    return found


def _read_orders(b, tag, date, char_id):
    g = gate(tag, date)
    rows = b.run(context(actor(tag), _read_body(g, char_id)), guard=g,
                 delay=.8, timeout=18)
    return _read_rows(rows).get(char_id)


def _execute_body(g, char_id, order_name):
    cond = and_(
        g,
        eq('Character.GetIDString', char_id),
        eq('CommanderOrderType.GetNameNoFormatting', order_name),
        _VALID_ORDER,
    )
    body = ''
    for label, source in (('m5co_xg', 'Country.GetAssignedGenerals'),
                          ('m5co_xa', 'Country.GetAssignedAdmirals')):
        calls = [emit(label + '|', atom('1')), _ORDER_EXEC]
        body += model(source, model('Character.AccessOrders',
                                    state(label, cond, calls, .1)))
    return body


def _marker(rows, label):
    return sum(1 for row in rows or () if row == label + '|1') == 1


def _execute(b, tag, date, args):
    char_id, order_name = str(args[0]), str(args[1])
    before = _read_orders(b, tag, date, char_id)
    g = gate(tag, date)
    rows = b.run(context(actor(tag), _execute_body(g, char_id, order_name)), guard=g,
                 delay=.8, timeout=18)
    called = _marker(rows, 'm5co_xg') or _marker(rows, 'm5co_xa')
    after = _read_orders(b, tag, date, char_id)
    changed = before != after
    selected = after is not None and order_name in (after['current'], after['next'])
    return {
        'kind': 'commander_order',
        'char_id': char_id,
        'order_name': order_name,
        'called': called,
        'before': before,
        'after': after,
        'verified': called and changed and selected,
    }


_EXEC = {'commander_order': _execute}


def execute(b, tag, date, action):
    fn = _EXEC.get(action.kind)
    if fn is None:
        raise ValueError('unknown command control ' + action.kind)
    return fn(b, tag, date, action.args)


def group(action):
    if action.kind == 'commander_order':
        return ('commander', str(action.args[0]))
    return None
