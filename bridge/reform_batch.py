"""Edit one retail reform draft. Closing the politics panel destroys it."""
from .actions import local
from .civic_controls import (REFORM_TAB, _close_reform_session, _eq, _government_read,
                             _reform_run, _rows)
from .engine import and_, atom, emit, model, stamp, state


def execute_draft(b, tag, y, m, orders):
    before = _government_read(b, tag, y, m)
    gate = and_(local(tag, y, m), REFORM_TAB, 'ReformGovernment.GetCountry.IsLocalPlayer',
                "GetVariableSystem.Exists('reform_government')",
                "GetVariableSystem.Exists('cc_ig_reform_ready')")
    key = atom('draft_' + stamp())
    phase = f'Not(GetVariableSystem.Exists({key}))'
    body = ''
    commit = None
    for i, action in orders.items():
        if action.kind == 'interest_group_commit':
            commit = i
            continue
        party = action.kind.startswith('party_')
        add = action.kind.endswith('_stage')
        entity = 'Party' if party else 'InterestGroup'
        source = ('All' if party else 'Independent') + ('Potential' if add else 'Staged')
        source += 'Parties' if party else 'InterestGroups'
        verb = ('Stage' if add else 'Unstage') + entity
        valid = ('Party.CanJoinGovernment' if add else 'Party.IsValid') if party else and_(
            'InterestGroup.GetCountry.IsLocalPlayer', 'Not(InterestGroup.GetParty.IsValid)',
            'Not(InterestGroup.IsInsurrectionary)')
        guard = and_(gate, phase, valid, _eq(entity + '.GetNameNoFormatting', action.args[0]))
        body += model('ReformGovernment.Get' + source, state('draft_edit_' + str(i), guard, [
            f"GetVariableSystem.Set({key},'{i}')", f'ReformGovernment.{verb}({entity}.AccessSelf)',
            emit('draft_edit|', atom(str(i)))], .16))
        phase = f"GetVariableSystem.HasValue({key},'{i}')"
    done = and_(gate, phase)
    for suffix, entity in [('Parties', 'Party'), ('InterestGroups', 'InterestGroup')]:
        body += model('ReformGovernment.GetAllStaged' + suffix, state('draft_' + entity, done,
            [emit('draft_' + entity + '|', entity + '.GetNameNoFormatting')], .20))
    body += state('draft_observe', done, [emit('draft_seen|', atom('1'))], .32)
    if commit is not None:
        cmd = 'ReformGovernment.Confirm'
        valid = and_(done, 'ReformGovernment.HasMadeAnyChanges', 'IsValid(' + cmd + ')',
                     'Not(ShouldAskConfirmation(' + cmd + '))')
        body += state('draft_submit', valid, [emit('draft_commit|', atom('1')),
                                               'Execute(' + cmd + ')'], .55)
    delay = 1.6 + .35 * len(orders)
    body += state('draft_cleanup', local(tag, y, m), [f'GetVariableSystem.Clear({key})'], delay)
    try:
        rows = _reform_run(b, tag, y, m, body, delay=delay, interactive=True) or []
    finally:
        _close_reform_session(b, tag, y, m)
    parties = sorted(set(_rows(rows, 'draft_Party|')))
    draft = sorted(set(_rows(rows, 'draft_InterestGroup|')))
    after = _government_read(b, tag, y, m)
    submitted = 'draft_commit|1' in rows
    persisted = submitted and before != after and draft == after
    results = {}
    for i, action in orders.items():
        if i == commit:
            called, verified = submitted, persisted
        else:
            called = 'draft_edit|' + str(i) in rows
            members = parties if action.kind.startswith('party_') else draft
            verified = called and 'draft_seen|1' in rows and (
                (action.args[0] in members) == action.kind.endswith('_stage'))
        results[i] = dict(called=called, verified=verified, before=before, draft=draft,
                          parties=parties, after=after, draft_only=not submitted, persisted=persisted)
    return results
