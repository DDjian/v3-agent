"""Add a unique, fully specified secondary demand to a live diplomatic play."""
from collections import Counter
from . import config
from .actions import Action, eq, local_country
from .engine import and_, atom, context, emit, model, state
from .foreign_controls import PLAYS, _play_guard, _read_plays, _rows
from .military_scans import cat, gate
from .referee import allow_literal

KINDS = {'wargoal_add'}
PANEL = 'add_wargoal_panel.gui'
MARKER = 'datacontext = "[AddWarGoalPanel.AccessDiplomaticPlay]"'
CAN = 'DiplomaticPlay.CanAddWarGoal(GetPlayer.Self)'
TYPE = 'WarGoalType.GetNameNoFormatting'
NAME = 'WarGoalDraft.GetNameNoFormatting'
TARGET = 'WarGoalDraft.GetTarget.GetTagName'
COMMAND = 'AddWarGoalPanel.AccessDiplomaticPlay.AddWarGoal(WarGoalDraft.Self)'


def _panel(b, g, play, kind=None, request=None):
    guard = and_(g, _play_guard(play), CAN)
    opening = context(local_country(), model(PLAYS, state('m6_open_goal', guard,
        ['InformationPanelBar.OpenAddWarGoalPanel(DiplomaticPlay.Self,GetPlayer.Self)'], .08)))
    if kind is None:
        body = model('AddWarGoalPanel.AccessShownWarGoalTypes', state('m6_types', guard,
            [emit('goal_type|', TYPE)], .25))
    else:
        body = model('AddWarGoalPanel.AccessShownWarGoalTypes', state('m6_choose_type',
            and_(guard, eq(TYPE, kind), 'Not(AddWarGoalPanel.HasSelectedWarGoalType)'),
            ['AddWarGoalPanel.SetSelectedWarGoalType(WarGoalType.Self)'], .18))
        ready = and_(guard, 'AddWarGoalPanel.HasSelectedWarGoalType',
                     'Or(Not(WarGoalDraft.HoldsArticle),Not(WarGoalDraft.GetArticleType.RequiresAnyInput))',
                     'IsValid(' + COMMAND + ')', 'WarGoalDraft.GetTarget.IsValid')
        calls = [emit('goal_draft|', cat(TARGET, NAME))]
        if request:
            ready = and_(ready, eq(TARGET, request[0]), eq(NAME, request[1]))
            calls = [emit('goal_added|', atom('1')), 'Execute(' + COMMAND + ')']
        body += model('AddWarGoalPanel.AccessShownWarGoals', state('m6_draft', ready, calls, .28))
    source = (config.GAME/'gui'/PANEL).read_text(encoding='utf-8-sig')
    if source.count(MARKER) != 1:
        raise RuntimeError('Add war goal panel binding changed')
    close = state('m6_close_goal', g, ['InformationPanelBar.ClosePanel'], 1.12)
    return b.run(opening + close, guard=g, delay=1.5, timeout=20,
                 panels={PANEL: source.replace(MARKER, MARKER + '\n' + body)})


def _unique(rows, prefix):
    return [s for s,n in Counter(_rows(rows, prefix)).items() if n == 1 and allow_literal(s)]


def scan(b, turn, seat):
    plays = seat.status.get('foreign_controls', {}).get('diplomatic_plays', [])
    g = gate(seat.tag, turn.date)
    for play in plays:
        for kind in _unique(_panel(b, g, play), 'goal_type|'):
            for value in _unique(_panel(b, g, play, kind), 'goal_draft|'):
                target, sep, name = value.partition('|')
                if sep and target and name and '|' not in name:
                    seat.choices.append(Action('wargoal_add', (play['fingerprint'], kind, target, name)))


def _demands(b, g, play):
    visible = and_(g, _play_guard(play))
    body = state('m6_found', visible, [emit('play_found|', atom('1'))], .08)
    for side in ('Initiator', 'Target'):
        body += model('DiplomaticPlay.Get' + side + 'SecondaryWarGoals', state('m6_' + side,
            and_(visible, 'WarGoal.GetHolder.IsLocalPlayer'),
            [emit('demand|', cat('WarGoal.GetTarget.GetTagName', 'WarGoal.GetNameNoFormatting'))], .1))
    rows = b.run(context(local_country(), model(PLAYS, body)), guard=g, delay=.85, timeout=18)
    return sorted(_rows(rows, 'demand|')) if rows.count('play_found|1') == 1 else None


def execute(b, tag, date, action):
    fp, kind, target, name = action.args
    g = gate(tag, date)
    plays = [p for p in _read_plays(b, tag, *map(int, date.split('.')[:2])) if p['fingerprint'] == fp]
    if len(plays) != 1:
        return dict(called=False, verified=False, rejected='play_changed')
    play = plays[0]
    value = target + '|' + name
    before = _demands(b, g, play)
    if (before is None or kind not in _unique(_panel(b, g, play), 'goal_type|') or
            value not in _unique(_panel(b, g, play, kind), 'goal_draft|')):
        return dict(called=False, verified=False, rejected='draft_changed', before=before)
    rows = _panel(b, g, play, kind, (target, name))
    called = rows.count('goal_added|1') == 1
    after = _demands(b, g, play)
    return dict(called=called, before=before, after=after,
                verified=called and after is not None and after.count(value) == before.count(value)+1)


def group(action):
    return (action.kind, *action.args)
