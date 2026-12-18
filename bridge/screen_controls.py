"""Clear the recording surface without answering proposals or events."""
from . import config
from .actions import Action
from .engine import and_, atom, emit, model, state
from .event_identity import CATEGORIES
from .military_scans import gate

KINDS = {'screen_clear'}
PANELS = ('politics', 'budget', 'compact_building_browser', 'market', 'military',
          'diplomatic_overview', 'tech_tree', 'companies', 'society', 'pops_overview',
          'journal', 'power_bloc_panel', 'building_browser', 'pop_browser', 'treaty_draft_panel')


def _handlers(g, clear=False):
    # These handlers exist only on the game's HUD and toast roots, not astra.gui.
    feed = state('m6_feed', g, ['MessageFeedHandler.MarkAllForDelete'] if clear else
                 [emit('feed|', 'ToString_int32(GetDataModelSize(MessageFeedHandler.GetItems))')], .38)
    has = 'ToastMessageHandler.HasMessage'
    toast = (state('m6_dismiss', and_(g, has), ['ToastMessageHandler.DismissMessage'], .32)
             if clear else state('m6_toast', g, [emit('toast|', f"Select_CString({has},'1','0')")], .38))
    panels = {}
    for filename, marker, body in [('ingame_hud.gui', 'name = "message_feed_widget"', feed),
                                   ('notifications.gui', '\nnotifications_toasts = {', toast)]:
        source = (config.GAME / 'gui' / filename).read_text('utf-8-sig')
        if source.count(marker) != 1:
            raise RuntimeError('Unexpected HUD binding: ' + filename)
        panels[filename] = source.replace(marker, marker + '\n' + body)
    return panels


def snapshot(b, tag, date):
    g = gate(tag, date)
    body = ''
    for name in PANELS:
        body += state('hud_' + name, and_(g, f"InformationPanelBar.IsPanelOpen('{name}')"),
                      [emit('panel|', atom(name))], .12)
    rows = b.run(body, guard=g, delay=1.1, timeout=15, panels=_handlers(g))
    feed = [int(row[5:]) for row in rows if row.startswith('feed|') and row[5:].isdigit()]
    toast = [row[6:] == '1' for row in rows if row in ('toast|0', 'toast|1')]
    return {'panels': sorted(set(row[6:] for row in rows if row.startswith('panel|'))),
            'feed': feed[-1] if feed else None, 'toast': toast[-1] if toast else None}


def clear_screen(b, tag, date):
    g = gate(tag, date)
    before = snapshot(b, tag, date)
    body = state('m6_clear', g, ['InformationPanelBar.ClosePanel',
        'PopupManager.CloseGeneralInformationWindow',
        emit('hud_clear|', atom('1'))], .1)
    for category in CATEGORIES:
        body += model(f"AccessPlayer.GetEventsByCategory('{category}')", state(
            'hide_' + category, g, ['PopupManager.HideOpenEvent(Event.Self)'], .12))
    rows = b.run(body, guard=g, delay=1.35, timeout=15, panels=_handlers(g, clear=True))
    after = snapshot(b, tag, date)
    called = 'hud_clear|1' in rows
    return dict(called=called, before=before, after=after,
                verified=called and after == {'panels': [], 'feed': 0, 'toast': False},
                checked=['panels', 'feed', 'toast'])


def scan(b, turn, seat):
    seat.choices.append(Action('screen_clear', ()))


def execute(b, tag, date, action):
    return clear_screen(b, tag, date)


def group(action):
    return ('screen_clear',)
