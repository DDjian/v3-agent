"""Only visible queue fields. A definition key or a queue index alone is never an instance."""
import re

from .actions import combo, eq
from .engine import and_

CATEGORIES = ('none', 'enactment', 'negotiation', 'revolution')
INDEX = 'PdxGuiWidget.GetIndexInDataModel'
LOCATION = "Select_CString(Event.GetState.IsValid,ToString_int32(Event.GetState.GetID),'-')"
EXPIRY = 'TimeKeeper.GetCurrentDateWithDiff(Event.GetNumRemainingDays)'


def queue_expr(category):
    tail = combo(LOCATION, "'|'", EXPIRY, "'|'", 'Event.GetTitle')
    return combo('Event.GetKey', "'|'", 'ToString_int32(Event.GetNumRemainingDays)',
                 f"'|@{category}|'", f'ToString_int32({INDEX})', "'|'", tail)


def parse_event(value, clean):
    key, days, title = value.split('|', 2)
    if not re.fullmatch(r'[A-Za-z0-9_]+\.\d+', key):
        raise ValueError('invalid event key')
    row = {'id': key, 'days': int(days)}
    if title.partition('|')[0] in {'@' + cat for cat in CATEGORIES}:
        cat, pos, state, expiry, title = title.split('|', 4)
        if not pos.isdecimal() or not (state == '-' or state.isdecimal()):
            raise ValueError('invalid event position or state')
        row.update(category=cat[1:], position=int(pos), location=state, expiry=expiry)
    row['title'] = clean(title)
    return row


def identity(row):
    """Queue indices can shift after a removal. Compare the remaining instances as a multiset."""
    return tuple(row.get(k) for k in ('seat', 'id', 'category', 'days', 'location', 'expiry', 'title'))


def matches(row, *, window=False, watching=False):
    """The window's index is the option's index. Only use a queue position inside its own list."""
    parts = [eq('Event.GetKey', row['id'])]
    if watching and row.get('expiry'):
        parts.append(eq(EXPIRY, row['expiry']))
    else:
        parts.append(f"EqualTo_int32(Event.GetNumRemainingDays,'(int32){row['days']}')")
    if 'location' in row:
        parts.append(eq(LOCATION, row['location']))
    if window:
        parts.append(f"Event.HasCategory('{row['category']}')")
    elif 'position' in row:
        parts.append(f"EqualTo_int32({INDEX},'(int32){row['position']}')")
    return and_(*parts)
