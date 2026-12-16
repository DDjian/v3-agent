"""Offline referee. Compare submitted choices with immutable saves and event ballots."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import re

from .saves import filename, verify
from .director import load_seats, validate, TAGS
from .intel import Turn, _section, _records, _block, _field


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


from .config import GOODS, CATALOGUE
INST, POLICY, RESEARCH = (CATALOGUE[k] for k in ('institution', 'law', 'research'))
GROUPS = {'军队': 'ig_armed_forces', '知识分子': 'ig_intelligentsia', '实业家': 'ig_industrialists',
          '乡村民众': 'ig_rural_folk', '工会': 'ig_trade_unions', '地主': 'ig_landowners', '容克': 'ig_landowners',
          '小市民': 'ig_petty_bourgeoisie', '小资产阶级': 'ig_petty_bourgeoisie',
          '天主教会': 'ig_devout', '福音派教会': 'ig_devout', '圣公会': 'ig_devout'}


def number(rec, key, default=0):
    m = re.search(r'(?m)^\t' + key + r'=(-?[\d.]+)$', rec)
    return float(m[1]) if m else default


def flags(row):
    found = re.search(r'(?m)^\tflags=\{([^}]*)\}', row)
    return set(found[1].split()) if found else set()


def modifiers(row, key='timed_modifiers'):
    # A save can contain hour ticks on the end of a date, e.g. 1836.12.31.6.
    return [(m, float(n or 1), '.'.join(day.split('.')[:3])) for m, n, day in re.findall(
        r'\bmodifier=(\w+)\s+(?:multiplier=(-?[\d.]+)\s+)?start_date=([\d.]+)', _block(row, key))]


def project_list(country, key):
    return re.findall(r'(?m)^\t{4}type=building_(\w+)\s+state=(\d+)\s', _block(country, key))


def event_records(data):
    # Delayed events have not reached the player. Keep multiplicity and the actual saved scopes.
    events = defaultdict(list)
    section = _block(_section(data, b'events', b'pacts'), 'generic_events')
    for item in re.findall(r'(?ms)^\t\t\d+=\{\n(.*?)^\t\t\}', section):
        m = re.search(r'event="([^"]+)"\s+scope=\{\s+root=\{\s+type=ctry\s+identity=(\d+)', item)
        if m:
            events[m[1], m[2]].append({name: (kind, int(identity)) for name, kind, identity in
                                       re.findall(r'(\w+)=\{\s+type=(\w+)\s+identity=(\d+)', item)})
    return events


class Snapshot:
    def __init__(self, path):
        b = path.read_bytes()
        self.sha = hashlib.sha256(b).hexdigest()
        self.size = len(b)
        self.t = Turn(b)
        self.date = self.t.date
        self.ids = {t: i for t, (i, _) in self.t.seats().items()}
        self.tags = {i: t for t, i in self.ids.items()}
        if {i for i, v in self.t.ai.items() if not v} != set(self.ids.values()):
            raise ValueError('unexpected AI set')
        self.own = {t: json.loads(self.t.packet(t, self.date)) for t in TAGS}
        self.countries = {t: x[1] for t, x in self.t._countries.items()}
        self.queue = {t: project_list(c, 'government_queue') for t, c in self.countries.items()}
        self.q = {t: Counter(q) for t, q in self.queue.items()}
        self.private = {t: Counter(project_list(c, 'private_queue')) for t, c in self.countries.items()}
        self.pacts = set(re.findall(r'first=(\d+)\s+second=(\d+)\s+}\s+action=(\w+)\s+start_date=(\S+)',
                                    _section(b, b'pacts', b'relations')))
        self.government = {t: [] for t in TAGS}
        self.igs, self.ig_parties = {}, {}
        for gid, r in _records(_section(b, b'interest_groups', b'country_rankings'), 'name='):
            t = self.tags.get(number(r, 'country'))
            if t:
                kind = _field(r, 'definition')
                self.igs[t, gid] = (kind, modifiers(r), number(r, 'leader', None))
                self.ig_parties[t, gid] = number(r, 'party', None)
                if '\n\tin_government=yes' in r:
                    self.government[t].append(kind)
        self.parties, self.lobbies = {}, {}
        for table, start, end, field in ((self.parties, b'parties', b'ship_manager', 'definition'),
                                         (self.lobbies, b'political_lobbies', b'casualties', 'type')):
            for oid, r in _records(_section(b, start, end), 'country='):
                t = self.tags.get(number(r, 'country'))
                members = re.search(r'(?m)^\tmembers=\{([^}]*)\}', r)
                if t and members:
                    table[t, oid] = (_field(r, field), set(map(int, members[1].split())))
        self.events = event_records(b)
        self.enacting, self.free_trade = {}, set()
        for lid, r in _records(_section(b, b'laws', b'institutions'), 'law='):
            if '\n\tlaw=law_free_trade\n' in r and '\n\tactive=yes\n' in r:
                self.free_trade.add(number(r, 'country'))
            if '\n\tenactment_start_date=' in r and (tag := self.tags.get(number(r, 'country'))):
                self.enacting[tag] = (lid, _field(r, 'law'), _field(r, 'enactment_start_date'))
        self.amendments = {}
        for aid, r in _records(_section(b, b'amendment_manager', b'ship_templates_manager'),
                               'type=amendment_generic_sponsor_polstr_increase\n'):
            self.amendments[aid] = (int(_field(r, 'law')), int(_field(r, 'sponsor')), number(r, 'cooldown'))
        self.charles_x = bool(re.search(r'\n\t{3}flag=charles_x_body_done\s+data=\{\s+type=boolean\s+identity=1\s+\}',
                                       _section(b, b'variables', b'provinces')))
        self.movements = {}
        for mid, r in _records(_section(b, b'political_movement_manager', b'political_lobbies'), 'pops='):
            t = self.tags.get(number(r, 'country'))
            if t and (kind := re.search(r'(?m)^\t\ttype=(movement_\w+)$', _block(r, 'identity'))):
                self.movements[t, mid] = (kind[1], modifiers(r))
        self.tech, self.acquired, self.spreading = {}, {}, {}
        for _, r in _records(_section(b, b'technology', b'events'), 'country='):
            t = self.tags.get(int(_field(r, 'country')))
            if t:
                self.tech[t] = {n: float(v) for n, v in re.findall(r'technology=(\w+)\s+progress=([\d.]+)', r)}
                acquired = re.search(r'(?m)^\tacquired_technologies=\{([^}]*)\}', r)
                self.acquired[t] = set(acquired[1].split()) if acquired else set()
                spreading = re.search(r'(?m)^\tcurrently_spreading_technologies=\{([^}]*)\}', r)
                self.spreading[t] = set(spreading[1].split()) if spreading else set()
        self.inst = {}
        for _, r in _records(_section(b, b'institutions', b'cultural_communities'), 'institution='):
            t = self.tags.get(int(_field(r, 'country')))
            if t:
                self.inst[t, _field(r, 'institution')] = [int(number(r, 'investment')), int(number(r, 'target')), number(r, 'growth')]
        self.bld, self.levels = {}, Counter()
        for bid, r in _records(_section(b, b'building_manager', b'building_ownership_manager'), 'building='):
            sid = int(_field(r, 'state'))
            if sid not in self.t._states:
                continue
            tag = self.tags[self.t._states[sid][0]]
            kind = _field(r, 'building')[9:]
            self.levels[tag, kind, str(sid)] += int(number(r, 'levels'))
            pm = re.search(r'(?m)^\tproduction_methods=\{(.*?)\}', r)
            if pm:
                self.bld[tag, bid] = (kind, sid, re.findall(r'"([^"]+)"', pm[1]))
        self.mods = {t: modifiers(c) + modifiers(c, 'timed_enactment_modifiers') for t, c in self.countries.items()}
        self.journals, self.suez = defaultdict(list), defaultdict(list)
        for _, r in _records(_section(b, b'journal_entry_manager', b'tutorial_manager'),
                             'type=je_(?:government_petition|suez_canal)\n'):
            t = self.tags.get(number(r, 'country'))
            if t and '\n\tactive=yes' in r:
                if _field(r, 'type') == 'je_suez_canal':
                    self.suez[t].append('.'.join(_field(r, 'date_added').split('.')[:3]))
                else:
                    self.journals[t].extend(modifiers(r))
        self.state_mods, self.paused, self.sinai = {}, {}, set()
        for sid, r in _records(_section(b, b'states', b'interest_groups'), '(?:capital|country)='):
            if _field(r, 'region') == 'STATE_SINAI':
                self.sinai.add(int(_field(r, 'country')))
            if sid in self.t._states:
                self.state_mods[sid] = modifiers(r)
                if sid in self.t.colonies:
                    self.paused[sid] = '\n\tcolonization_paused=yes' in r or 'colonization_paused' in flags(r)
        self.relations = {}
        for _, row in _records(_section(b, b'relations', b'diplomatic_plays'), 'first='):
            pair = frozenset(map(int, re.findall(r'(?m)^\t\tcountry=(\d+)$', row)))
            if len(pair) == 2 and pair.intersection(self.tags):
                self.relations[pair] = number(row, 'relations')
        self.armies, self.generals, self.leaders, self.agitators = {}, {}, {}, {}
        self.general_igs = {}
        for fid, r in _records(_section(b, b'military_formation_manager', b'parties'), 'country='):
            tag = self.tags.get(number(r, 'country'))
            if tag and '\n\ttype=army\n' in r and 'dead' not in flags(r) and '\n\tdead=yes' not in r:
                self.armies[tag, fid] = 'is_mobilized' in flags(r)
        for gid, r in _records(_section(b, b'character_manager', b'market_manager'), 'first_name='):
            tag = self.tags.get(number(r, 'country'))
            if not tag or 'dead' in flags(r) or '\n\tdeath_date=' in r:
                continue
            if re.search(r'(?m)^\tcharacter_roles=\{[^}]*\bcharacter_role_ig_leader\b', r):
                self.leaders[tag, gid] = (number(r, 'interest_group', None), modifiers(r))
            if re.search(r'(?m)^\tcharacter_roles=\{[^}]*\bcharacter_role_agitator\b', r):
                self.agitators[tag, gid] = modifiers(r)
            if not re.search(r'(?m)^\tcharacter_roles=\{[^}]*\bcharacter_role_general\b', r):
                continue
            rank = re.search(r'(?m)^\trank=commander_rank_(\d+)$', r)
            self.generals[tag, gid] = (number(r, 'formation', None), int(rank[1]) if rank else None)
            self.general_igs[tag, gid] = number(r, 'interest_group', None)

    def tariff(self, tag, good, side):
        block = _block(self.countries[tag], side + '_tariffs')
        values = dict(re.findall(r'\n\t\t(\d+)=\{\s+level=(\w+)', block))
        return values.get(str(GOODS.index(good)), 'no_tariffs_or_subventions')


def proof(x, y, ok, field, *, already=False):
    return {'field': field, 'before': x, 'after': y,
            'status': 'verified' if ok else 'already_targeted' if already else 'review'}


def control_receipt(rows, index, action, entry):
    found = [c for c in rows if c.get('index') == index]
    if len(found) != 1:
        raise ValueError('missing control receipt')
    c = found[0]
    if (c.get('kind') != action.kind or c.get('args') != list(action.args)
            or c.get('called') != entry.get('called')
            or c.get('verified') != entry.get('verified')):
        raise ValueError('control receipt mismatch')
    return {'kind': c['kind'], 'called': c['called'], 'verified': c['verified'],
            'before': c.get('before'), 'after': c.get('after')}


def priority(before, after, t, args):
    pos, kind, sid, region = args
    old, new = before.queue[t], after.queue[t]
    project = kind, str(sid)
    x, y = ([i for i, item in enumerate(q, 1) if item == project] for q in (old, new))
    owned = all(s.t._states.get(sid) == (s.ids[t], region) for s in (before, after))
    # A project can reach the front just because its predecessors finished. Require a surviving
    # predecessor behind it, with no new copy of that predecessor replacing a completed one.
    overtook = any(item in new[1:] and old.count(item) == new.count(item)
                   and before.levels[t, *item] == after.levels[t, *item] for item in old[:pos - 1])
    levels = [s.levels[t, *project] for s in (before, after)]
    ok = owned and pos > 1 and x == [pos] and y == [1] and overtook and levels[0] == levels[1]
    row = {**proof(x, y, ok, 'government_queue.positions'), 'state_id': sid, 'levels': levels}
    if owned and len(y) < len(x) and levels[1] > levels[0]:
        row['completion'] = proof(*levels, True, f'state.{sid}.building_{kind}.levels')
    return row


# Vanilla 1.15.3. Only use displayed indices where scripts have no earlier conditional option.
# Verify a named, dated consequence. Other consequences of the option remain outside that claim.
MODIFIERS = {
    ('production_tech_events.601', 0): ('atmospheric_engine_mining', 1),
    ('dt_society_events.3', 0): ('new_academia', 1),
    ('dan_society_tech_events.1', 0): ('horizontal_filing_cabinets_modifier', 1),
    ('agitators_law_events.15', 0): ('modifier_newspaper_endorsed_proposal', 3),
    ('agitators_law_events.15', 1): ('modifier_newspaper_endorsed_proposal', 2),
    ('agitators_law_events.5', 0): ('modifier_documents_over_people_country', 1),
    ('agitators_law_events.5', 1): ('modifier_people_over_documents_country', 1),
    ('urbanization_events.6', 0): ('modifier_listened_to_advice', 1),
    ('urbanization_events.6', 2): ('modifier_army_bases', 1),
    ('tax.6', 0): ('temporary_embarrassment', 0.5),
    ('tax.6', 1): ('temporary_embarrassment', 1),
    ('tax.3', 0): ('death_and_taxes_mod', 1),
    ('tax.3', 1): ('death_and_taxes_mod', -1),
    ('generic_laws.1', 0): ('rising_support_for_law_major', 1),
    ('generic_laws.1', 1): ('rising_support_for_law_minor', 1),
    ('agitator_legal_events.8', 0): ('failed_law_abandoned', 2),
    ('agitator_legal_events.8', 1): ('failed_law_ram', 1),
    ('agitator_legal_events.8', 2): ('modifier_corruption_is_very_good', 1),
    ('government_petition_events.1', 0): ('modifier_active_government_petition', 1),
    ('ig_leaders.3', 1): ('ig_national_dividends', 1),
    ('agitators_law_events.4', 0): ('modifier_bill_stalled', 1),
    ('agitators_law_events.4', 1): ('modifier_bill_pushed_forwards', 1),
    ('generic_laws.9', 0): ('forceful_approach', 1),
    ('generic_laws.9', 2): ('displeased_establishment', 1),
    ('election_neutral.8', 1): ('changing_policies_electoral_support', 1),
}


def marker_proof(day, *markers):
    """The claim stops at the listed dated modifiers, even for a multi-effect option."""
    x, y = {}, {}
    ok = bool(markers)
    for target, name, scale, old, new in markers:
        field = f'{target}.{name}'
        x[field], y[field] = ([[n, d] for m, n, d in rows if m == name] for rows in (old, new))
        if any(d == day for _, d in x[field]) or [n for n, d in y[field] if d == day] != [scale]:
            ok = False
    return {**proof(x, y, ok, ' + '.join(x)), 'claim': 'dated_modifiers_only'}


# Visible menu sizes. Cholera and the mutually exclusive lobby buttons need additional checks.
MENU_SIZES = {
    'movement_events.13': (2,), 'generic_laws.5': (2,), 'generic_laws.8': (2, 3),
    'generic_laws.11': (2, 3), 'agitators_law_events.14': (2,), 'natural_borders.1': (2,),
    'lobby_events.51': (2,), 'election_neutral.6': (2, 3), 'agitators_election_events.1': (2,),
    'government_conflicts.6': (3,), 'industrial_accident_events.2': (1, 2), 'generals.1': (2,),
    'cholera.1': (2, 3), 'urbanization_events.2': (2,), 'exiles_events.6': (2,),
    'historical_agitators.14': (2,), 'agitators_election_events.34': (2, 3), 'lobby_events.5': (2,),
    'agitator_legal_events.21': (2,), 'egyptian_crisis_events.4': (2,),
}


def new_flag(before, after, t, name):
    old, new = (_block(s.countries[t], 'variables') for s in (before, after))
    flag = '\n\t\t\t\tflag=' + name + '\n'
    return flag not in old and new.count(flag) == 1 and bool(re.search(
        re.escape(flag) + r'\s*data=\{\s+type=boolean\s+identity=1\s+\}', new))


def scoped_effect(before, after, t, key, idx, day, seat, month_seat=None):
    # Pending month-start events have serialized scopes. A live ballot instead has the
    # chosen tooltip and visible menu. Never guess a target by scanning for a changed IG.
    def review(reason):
        return {**proof(None, None, False, 'event_effect'), 'reason': reason}

    if (before.ids[t] != after.ids[t] or not day_key(before.date) <= day_key(day) < day_key(after.date)
            or type(idx) is not int or idx < 0):
        return review('invalid_seat_day_or_option')
    records = before.events.get((key, str(before.ids[t])), [])
    scope = records[0] if day == before.date and len(records) == 1 else {}
    if day == before.date and records and scope.get('root') != ('ctry', before.ids[t]):
        return review('ambiguous_saved_event_scope')

    indices, tooltip = [], ''
    if seat:
        offers = [e for e in seat.status['events'] if e['id'] == key]
        indices = sorted(a.args[1] for a in seat.choices if a.kind == 'event' and a.args[0] == key)
        if (seat.tag, seat.date) != (t, day) or len(offers) != 1 or indices.count(idx) != 1:
            return review('ambiguous_offer')
        tooltip = offers[0].get('effects', {}).get(str(idx), '')
    if key in MENU_SIZES and (len(indices) not in MENU_SIZES[key] or indices != list(range(len(indices)))):
        return review('unresolved_visible_options')

    def target(name, typ):
        kind, obj = scope.get(name, (None, None))
        return obj if kind == typ else None

    def displayed_group(label):
        matches = [kind for name, kind in GROUPS.items() for _ in
                   re.finditer(r'•\s*' + name + '(?:获得)?' + label, tooltip)]
        return matches[0] if len(matches) == 1 else None

    def group(gid, definition, modifier, scale=1):
        old, new = (s.igs.get((t, gid)) for s in (before, after))
        if old and new and old[0] == new[0] == definition:
            return f'{t}.ig.{gid}.{definition}', modifier, scale, old[1], new[1]

    def unique_group(definition):
        ids = [[i for (tag, i), row in s.igs.items() if tag == t and row[0] == definition]
               for s in (before, after)]
        return ids[0][0] if len(ids[0]) == 1 and ids[0] == ids[1] else None

    def state_marker(sid, modifier, scale=1):
        owner = before.t._states.get(sid)
        recipients = [i for i, rows in after.state_mods.items() if after.t._states.get(i, (None,))[0] == after.ids[t]
                      for m, _, d in rows if m == modifier and d == day]
        if (owner and owner[0] == before.ids[t] and after.t._states.get(sid) == owner and recipients == [sid]
                and sid in before.state_mods and sid in after.state_mods):
            return f'{t}.state.{sid}.{owner[1]}', modifier, scale, before.state_mods[sid], after.state_mods[sid]

    country = {('character_events.5', 0): 'modifier_statue_of_ruler',
               ('election_neutral.6', 1): 'high_distribution_news_cycle',
               ('exiles_events.6', 0): 'modifier_rich_politics', ('exiles_events.6', 1): 'modifier_rich_politics_rejected',
               ('agitators_election_events.34', 1): 'modifier_freedom_of_speech_propaganda',
               ('government_conflicts.6', 2): 'government_conflict', ('lobby_events.51', 1): 'lobbyists_unchecked',
               ('discrimination_events.3', 0): 'linguistic_discrimination', ('discrimination_events.3', 1): 'linguistic_freedom',
               ('dt_society_events.1', 0): 'synthesis_modifier', ('ig_leaders.4', 1): 'ig_diplomatic_tour'}
    if t == 'GBR':
        country['historical_agitators.14', 1] = 'modifier_dickensian_reading_campaign'
    if (key, idx) in country:
        other = {v for (k, i), v in country.items() if k == key and i != idx}
        if key in MENU_SIZES and any(m in other and d == day for m, _, d in modifiers(after.countries[t])):
            return review('conflicting_country_modifier')
        return marker_proof(day, (t, country[key, idx], 1, modifiers(before.countries[t]), modifiers(after.countries[t])))

    if key == 'urbanization_events.2' and idx == 1:
        state = state_marker(target('urbanization_state', 'state'), 'luxurious_parties')
        return marker_proof(day, state) if state else review('missing_or_wrong_urbanization_state')
    if key in ('agitators_election_events.31', 'agitators_election_events.34') and idx == 0:
        return review('party_momentum_monthly_stock_only')
    if key == 'lobby_events.5' and idx == 0:
        # .a and .b are mutually exclusive. A membership list has no date of joining.
        return review('lobby_membership_not_dated')
    if key == 'egyptian_crisis_events.4' and idx == 0:
        # Grace periods date a tier increase, not a specific grant. Weekly growth and decay still run.
        return review('near_east_involvement_grant_not_isolated')

    if key == 'movement_events.13':
        # The state marker is shared, at double strength only in option .a.
        sid, mid = target('relevant_state', 'state'), target('relevant_movement', 'political_movement')
        state = state_marker(sid, 'modifier_movement_organizing_people', (2, 1)[idx])
        old, new = (s.movements.get((t, mid)) for s in (before, after))
        if not state or not old or not new or old[0] != new[0]:
            return review('organizing_scopes_not_owned')
        marker = 'modifier_movement_organizing_people_in_state'
        if idx == 1:
            if any(m == marker and d == day for m, _, d in new[1]):
                return review('conflicting_organizing_option')
            return marker_proof(day, state)
        return marker_proof(day, state, (f'{t}.movement.{mid}.{old[0]}', marker, 1, old[1], new[1]))

    if key == 'urbanization_events.4' and idx in (0, 1):
        opp, ind = target('opposing_ig', 'ig'), target('industrialist_ig', 'ig')
        definition = before.igs.get((t, opp), (None,))[0]
        if not definition or definition == 'ig_industrialists' or ind != unique_group('ig_industrialists'):
            return review('missing_or_wrong_urbanization_scope')
        if idx == 0:
            markers = [group(opp, definition, 'modifier_ig_happy_urbanization', 2),
                       group(ind, 'ig_industrialists', 'modifier_ig_happy_urbanization_bad', 2)]
        else:
            markers = [group(opp, definition, 'modifier_ignored_ig_urbanization')]
        return marker_proof(day, *markers) if all(markers) else review('changed_group')

    if key == 'french_pretenders_pulse.12' and t == 'FRA':
        # .a is conditional. .b (devout modifier) is always the penultimate visible option.
        devout = target('devout_ig', 'ig')
        if (indices not in ([0, 1], [0, 1, 2]) or idx != indices[-2]
                or displayed_group('资助天主教会') != 'ig_devout' or devout != unique_group('ig_devout')):
            return review('conditional_choice_or_devout_scope_unresolved')
        mark = group(devout, 'ig_devout', 'modifier_legitimist_devout_modifier')
        return marker_proof(day, mark) if mark else review('missing_devout_group')

    if key == 'french_pretenders_pulse.13' and t == 'FRA' and idx == 0:
        gid, cid = target('relevant_interest_group', 'ig'), target('partisan_character', 'com')
        old, new = (s.leaders.get((t, cid)) for s in (before, after))
        if (not old or not new or old[0] != gid or new[0] != gid or gid is None
                or any(s.igs.get((t, gid), (None, None, None))[2] != cid for s in (before, after))):
            return review('partisan_not_the_scoped_group_leader')
        return marker_proof(day, (f'{t}.character.{cid}', 'modifier_reasonable_monarchist_partisan', 1, old[1], new[1]))

    if key == 'french_pretenders_pulse.18' and t == 'FRA' and idx in (0, 1):
        # The global flag is shared by both options and carries no owner or date.
        return {**proof(before.charles_x, after.charles_x, False, 'global.charles_x_body_done'),
                'shared_effect': True, 'reason': 'shared_undated_flag_population_conversion_not_isolated'}
    if key == 'generic_laws.9' and idx == 1:
        return {**review('population_conversion_not_isolated'), 'state_id': target('minority_state_scope', 'state'),
                'culture_id': target('non_accepted_culture_scope', 'cul')}

    groups = {('1848.10', 1): ('倾听我们的意见', 'we_are_listened_to', 'disgruntled_ig'),
              ('lobby_events.5', 1): ('游说团未能获取支持', 'modifier_lobby_attempt_failed', 'relevant_ig'),
              ('lobby_events.51', 0): ('有问题的游说者人脉', 'lobby_member_approval_lost', 'relevant_lobby_member'),
              ('natural_borders.1', 1): ('拒绝法国的自然疆界', 'no_natural_borders', None),
              ('agitators_election_events.1', 1): ('有威望的支持', 'modifier_prestigious_endorsement', None),
              ('government_conflicts.6', 0): ('在政府不受欢迎', 'disfavored_in_government', 'petty_bourgeoisie_ig'),
              ('government_conflicts.6', 1): ('在政府不受欢迎', 'disfavored_in_government', 'intelligentsia_ig'),
              ('generals.1', 0): ('晋升著名将领', 'low_rank_general_ig_opinion_add', 'low_rank_general_ig'),
              ('industrial_accident_events.2', 1): ('获得支持', 'ig_gaining_support', None),
              ('generic_laws.11', 0): ('派系分裂', 'party_fragmentation', 'dissenters_ig_scope'),
              ('generic_laws.11', 1): ('派系分裂', 'party_fragmentation_minor', 'dissenters_ig_scope'),
              ('generic_laws.11', 2): ('派系分裂', 'party_fragmentation_minor', 'dissenters_ig_scope'),
              ('ig_leaders.4', 0): ('民众支持', 'ig_popular_support', 'charismatic_ig'),
              ('generic_laws.12', 0): ('不正当手段', 'dishonest_methods', 'underhanded_ig_scope'),
              ('generic_laws.3', 0): ('不受欢迎的妥协', 'unpopular_compromises', 'opposition_demands_supporting_ig_scope'),
              ('generic_laws.3', 1): ('坚定的信念', 'steadfast_conviction', 'opposition_demands_supporting_ig_scope')}
    marks = []
    if (key, idx) in groups:
        label, modifier, ref = groups[key, idx]
        definition = displayed_group(label)
        gid = unique_group(definition)
        if gid is None or (scope and ref and target(ref, 'ig') != gid):
            return review('group_not_resolved_from_selected_option')
        if key in MENU_SIZES:
            recipients = [i for (tag, i), (_, rows, _) in after.igs.items() if tag == t
                          for m, _, d in rows if m == modifier and d == day]
            if recipients != [gid]:
                return review('missing_or_ambiguous_group_marker')
        marks.append(group(gid, definition, modifier))
        if key == 'lobby_events.51':
            common = [{i for (tag, i), (_, members) in s.lobbies.items() if tag == t and gid in members}
                      for s in (before, after)]
            if len(common[0]) != 1 or common[0] != common[1]:
                return review('no_stable_lobby_membership')
        if key == 'natural_borders.1':
            if (t != 'FRA' or any(definition not in s.government[t] for s in (before, after))
                    or not new_flag(before, after, t, 'reject_natural_borders')
                    or any(m == 'france_natural_borders_pursuit' and d == day for m, _, d in modifiers(after.countries[t]))):
                return review('french_rejection_not_confirmed')
            return {**marker_proof(day, *marks), 'new_country_flag': 'reject_natural_borders'}
        if key == 'government_conflicts.6':
            governing = ('ig_petty_bourgeoisie', 'ig_intelligentsia')
            if definition != governing[idx] or any(not set(governing).issubset(s.government[t]) for s in (before, after)):
                return review('wrong_government_faction')
        if key == 'agitators_election_events.1':
            # Only the selected party's random member gets this modifier. Momentum is a separate stock.
            parties = [[i for (tag, i), (kind, members) in s.parties.items() if tag == t and kind == 'liberal_party'
                        and gid in members and s.ig_parties[t, gid] == i] for s in (before, after)]
            if (t != 'GBR' or any(s.ids[t] in s.free_trade for s in (before, after))
                    or not re.search(r'•\s*辉格党(?:（）将获得)?\+20%声势', tooltip)
                    or len(parties[0]) != 1 or parties[0] != parties[1]
                    or (scope and target('agitator_party_scope', 'party') != parties[0][0])):
                return review('unresolved_endorsement_party')
            return {**marker_proof(day, *marks), 'party_id': parties[0][0]}
        if key == 'generals.1':
            # Bind the Chinese name to the country's archived month-start commander ID, never to a save-wide name.
            names = re.findall(r'•\s*([^•\n]+?)被晋升为', tooltip)
            if len(names) != 1 or not month_seat or (month_seat.tag, month_seat.date) != (t, before.date):
                return review('missing_commander_roster')
            ids = [visible_id(a.args[0], general=True) for a in month_seat.choices
                   if a.kind == 'promote' and a.args[1] == names[0]]
            roster = month_seat.status.get('military', {}).get('generals', [])
            if sum(name == names[0] for name, _ in roster) != 1:
                return review('ambiguous_commander_name')
            cid = ids[0] if len(ids) == 1 else None
            old, new = (s.generals.get((t, cid)) for s in (before, after))
            if (not old or not new or old[1] is None or new[1] != old[1] + 1
                    or any(s.general_igs.get((t, cid)) != gid for s in (before, after))
                    or (scope and target('low_rank_general', 'com') != cid)):
                return review('wrong_general_group_or_rank')
            return {**marker_proof(day, *marks), 'general_id': cid, 'monthly_rank': [old[1], new[1]]}
        if key == 'industrial_accident_events.2' and definition != 'ig_trade_unions':
            return review('wrong_accident_beneficiary')
        if not key.startswith('generic_laws.') and key != 'industrial_accident_events.2':
            return marker_proof(day, *marks)

    laws = {('generic_laws.12', 0): ('underhanded_tactics', 1), ('generic_laws.12', 1): ('by_the_book', 1),
            ('generic_laws.5', 0): ('mired_in_bureaucracy', 1), ('generic_laws.5', 1): ('mired_in_bureaucracy_minor', 1),
            ('generic_laws.8', 0): ('poorly_formulated_law', 1), ('generic_laws.8', 1): ('poorly_formulated_law_minor', 1),
            ('generic_laws.8', 2): ('modifier_rewritten_law', 1),
            ('generic_laws.11', 0): ('political_discord', 1), ('generic_laws.11', 1): ('political_discord_minor', 1),
            ('generic_laws.11', 2): ('modifier_half_written_bill', 1),
            ('agitators_law_events.14', 0): ('modifier_banquets_endorsed_proposal', 1),
            ('agitators_law_events.14', 1): ('modifier_banquets_endorsed_proposal', 2),
            ('agitator_legal_events.21', 0): ('successful_law_focus', 1),
            ('agitator_legal_events.21', 1): ('successful_law_ram', 1),
            ('generic_laws.3', 0): ('cross_bench_support', 1), ('generic_laws.3', 1): ('political_advances_spurned', 1),
            ('agitator_legal_events.3', 0): ('modifier_sick_leave', 2), ('agitator_legal_events.3', 1): ('modifier_sick_leave', 1)}
    if (key, idx) in laws:
        law = before.enacting.get(t)
        record = after.own[t].get('legislation', {})
        checkpoint = record.get('enactment_last_checkpoint_or_stop_date', '')
        results = ('debate',) if key in ('generic_laws.3', 'generic_laws.12') else ('stall',)
        if key == 'agitators_law_events.14':
            results = ('advance', 'debate')
        if key == 'agitator_legal_events.21':
            # The two middle_meeter targets can coincide. Only claim the unique enactment marker.
            results = ('advance',)
        if (not law or law != after.enacting.get(t) or (scope and target('current_law_scope', 'pol') != law[0])
                or record.get('enactment_last_checkpoint_result') not in results or '.'.join(checkpoint.split('.')[:3]) != day):
            return review('law_or_checkpoint_mismatch')
        old, new = (modifiers(s.countries[t], 'timed_enactment_modifiers') for s in (before, after))
        marks.append((f'{t}.law.{law[0]}.{law[1]}', *laws[key, idx], old, new))
        if key in MENU_SIZES:
            alternatives = {name for (event, _), (name, _) in laws.items() if event == key}
            if [(m, n) for m, n, d in new if d == day and m in alternatives] != [laws[key, idx]]:
                return review('conflicting_or_missing_law_modifier')
            if any(s.own[t].get('legislation', {}).get('enactment_start_date') != law[2] for s in (before, after)):
                return review('missing_enactment_record')
            setbacks = [int(s.own[t]['legislation'].get('setback_count', 0)) for s in (before, after)]
            if setbacks[1] - setbacks[0] != int(idx == 2):
                return review('wrong_setback_delta')
        if key == 'agitators_law_events.14':
            capitals = [number(s.countries[t], 'capital', None) for s in (before, after)]
            sid = int(capitals[0]) if capitals[0] and capitals[0] == capitals[1] else None
            state = state_marker(sid, 'modifier_political_banquets')
            if not state or (scope and target('capital_scope', 'state') != sid):
                return review('banquet_capital_not_confirmed')
            marks.append(state)
        if key == 'agitator_legal_events.3':
            people = [[i for tag, i in s.agitators if tag == t] for s in (before, after)]
            if len(people[0]) != 1 or people[0] != people[1]:
                return review('ambiguous_agitator')
            cid = people[0][0]
            if scope and target('supporting_agitator', 'com') != cid:
                return review('wrong_agitator_scope')
            modifier = ('unfortunate_accident', 'totally_unfortunate_accident')[idx]
            marks.append((f'{t}.character.{cid}', modifier, 1, before.agitators[t, cid], after.agitators[t, cid]))
        row = marker_proof(day, *marks)
        if key in MENU_SIZES:
            row['setbacks'] = setbacks
        if (key, idx) == ('generic_laws.3', 0):
            # The amendment has no creation date. Keep its monthly appearance separate.
            row['new_amendments'] = [{'id': aid, 'law': lid, 'sponsor': sponsor} for aid, (lid, sponsor, cooldown)
                                     in after.amendments.items() if aid not in before.amendments and lid == law[0]
                                     and cooldown == 60 and (t, sponsor) in after.igs]
        return row

    # Resolve the selected help text independently of which objects gained markers.
    names = {'state': {'吉耶讷': 'GUYENNE', '朗格多克': 'LANGUEDOC', '威尔士': 'WALES',
                       '下施莱辛': 'LOWER_SILESIA', '法兰西岛': 'ILE_DE_FRANCE'},
             'movement': {'废奴运动': 'movement_anti_slavery', '农民运动': 'movement_land_reform'}}
    objects = {
        ('industrial_accident_events.2', 1): [('state', '染料厂事故', 'modifier_state_dyeworks_accident', 1)],
        ('cholera.1', 0): [('state', '霍乱爆发', 'cholera_modifier', 1)],
        ('cholera.1', 1): [('state', '霍乱爆发', 'cholera_modifier', 1)],
        ('movement_events.3', 0): [('state', '政治联盟活动', 'modifier_state_political_union_influence', 1),
                                   ('movement', '政治联盟组织', 'modifier_movement_political_union_influence', 1)],
        ('movement_events.14', 0): [('state', '学生抗议', 'modifier_movement_student_protests', 2),
                                    ('movement', '有影响力的学生抗议', 'modifier_movement_student_protests_support', 1)],
        ('utopian.1', 0): [('state', '乌托邦社区', 'modifier_utopian_commune', 1)],
        ('utopian.1', 1): [('state', '乌托邦社区', 'modifier_utopian_commune', 0.5)],
        ('exiles_events.8', 0): [('movement', '流行的流亡宣言', 'modifier_foreign_manifesto', 1)],
        ('exiles_events.8', 1): [('movement', '审查流亡宣言', 'modifier_censored_foreign_manifesto', 1)],
    }
    for kind, label, modifier, scale in objects.get((key, idx), []):
        matches = [code for name, code in names[kind].items()
                   for _ in re.finditer(r'•\s*' + name + '(?:获得)?' + label, tooltip)]
        if len(matches) != 1:
            return review('unmapped_state_or_movement_in_ballot')
        code = matches[0]
        if kind == 'state':
            pairs = [{i: s.state_mods[i] for i, owner in s.t._states.items() if owner == (s.ids[t], code) and i in s.state_mods}
                     for s in (before, after)]
        else:
            pairs = [{i: mods for (tag, i), (typ, mods) in s.movements.items() if tag == t and typ == code}
                     for s in (before, after)]
        if len(pairs[0]) != 1 or pairs[0].keys() != pairs[1].keys():
            return review('ambiguous_state_or_movement')
        obj = next(iter(pairs[0]))
        ref = {'industrial_accident_events.2': 'dyeworks_state', 'cholera.1': 'cholera_state'}.get(key)
        if ref and (not state_marker(obj, modifier, scale) or (scope and target(ref, 'state') != obj)):
            return review('wrong_or_ambiguous_state')
        marks.append((f'{t}.{kind}.{obj}.{code}', modifier, scale, pairs[0][obj], pairs[1][obj]))
    if key == 'cholera.1' and idx in (0, 1):
        # The outbreak and john_snow flag are shared. Resolve both conditional tech buttons,
        # then require the exact grant with neither ordinary research nor diffusion on that tech.
        techs = ('modern_sewerage', 'pharmaceuticals')
        tech, other = techs[idx], techs[1 - idx]
        label = ('现代排水系统', '药物')[idx]
        if (t == 'GBR' or indices != [0, 1] or not {'urban_planning', 'medical_degrees'} <= before.acquired[t]
                or not re.search(r'获得3\.50K' + label + '科技的进度', tooltip)
                or not new_flag(before, after, t, 'john_snow')
                or before.own[t].get('research') != after.own[t].get('research') or before.spreading[t] != after.spreading[t]
                or any(tech in s.spreading[t] or tech in s.acquired[t] or s.own[t].get('research') == tech
                       for s in (before, after))):
            return review('cholera_technology_not_isolated')
        x, y = (s.tech[t].get(tech, 0) for s in (before, after))
        if (y - x != 3500 or before.tech[t].get(other, 0) != after.tech[t].get(other, 0)
                or (other in before.acquired[t]) != (other in after.acquired[t])):
            return review('wrong_or_ambiguous_technology_grant')
        return {**marker_proof(day, *marks), 'claim': 'dated_modifier_and_technology_progress',
                'technology': tech, 'monthly_progress': [x, y]}
    if marks:
        return marker_proof(day, *marks)
    return review('no_option_specific_marker')


def event_effect(before, after, t, key, idx, day, *, seat=None, month_seat=None):
    marker = MODIFIERS.get((key, idx))
    if marker:
        name, scale = marker
        def dated(s):
            rows = s.journals[t] if key == 'government_petition_events.1' else s.mods[t]
            return [[n, d] for m, n, d in rows if m == name]
        x, y = dated(before), dated(after)
        return proof(x, y, [scale, day] not in x and y.count([scale, day]) == 1, name)
    if key == 'canal_events.100' and idx in (0, 1) and len(before.sinai) == 1 and before.sinai == after.sinai:
        cid = before.ids[t]
        if cid not in before.sinai:
            pair = frozenset(before.sinai | {cid})
            x, y = ([s.suez[t], '\n\t\t\t\tflag=suez_canal_purchase\n' in s.countries[t], s.relations.get(pair)]
                    for s in (before, after))
            ok = (not x[0] and y[0] == [day] and not x[1] and y[1] and None not in (x[2], y[2])
                  and y[2] - x[2] == (10 if idx == 0 else -20))
            return proof(x, y, ok, 'je_suez_canal.purchase_and_relations')
    if key == 'production_tech_events.601' and idx > 0:
        have = before.acquired[t]
        # If railways is hidden then the second visible button is the boiler option.
        options = []
        if 'railways' not in have and 'mechanical_tools' in have:
            options.append('railways')
        if 'watertube_boiler' not in have:
            options.append('watertube_boiler')
        if idx <= len(options) and day == before.date:
            tech = options[idx - 1]
            x, y = (s.tech[t].get(tech, 0) for s in (before, after))
            return proof(x, y, y - x >= 3500, tech + '.progress')
    if key == 'unable_to_enact.1' and idx == 0:
        def enactment(s):
            law = s.own[t].get('legislation', {})
            return [s.own[t].get('law'), law.get('enactment_start_date'), int(law.get('setback_count', 0)),
                    modifiers(s.countries[t], 'timed_enactment_modifiers')]
        x, y = enactment(before), enactment(after)
        ok = bool(x[0] and x[1] and x[:2] == y[:2] and y[2] == x[2] + 1 and x[3] and not y[3])
        return proof(x, y, ok, 'law.setback_count_and_enactment_modifiers')
    if key == 'algeria_events.5' and idx in (0, 1):
        records = before.events.get((key, str(before.ids[t])), [])
        scope = records[0] if len(records) == 1 and day == before.date else {}
        state, sid = scope.get('algerian_raided_state_scope', (None, None))
        country, other = scope.get('algerian_raider_scope', (None, None))
        if state == 'state' and country == 'ctry' and all(
                s.t._states.get(sid, (None,))[0] == s.ids[t] for s in (before, after)):
            pair = frozenset((before.ids[t], other))
            x, y = ([('algerian_state_raided', 1, day) in s.state_mods[sid], s.relations.get(pair)]
                    for s in (before, after))
            # Both options have these consequences. They cannot prove which button was clicked.
            return {**proof(x, y, not x[0] and y[0] and None not in (x[1], y[1]) and y[1] == x[1] - 20,
                            f'state.{sid}.algerian_state_raided_and_relations'), 'shared_effect': True}
    return scoped_effect(before, after, t, key, idx, day, seat, month_seat)


def event_proof(before, after, t, a, *, day=None, receipt=None, issued=None, census=None, seat=None, month_seat=None):
    key = a.args[0]
    ident = key, str(before.ids[t])
    x, y = (len(s.events.get(ident, [])) for s in (before, after))
    if a.kind == 'allow_expiry':
        removal = dict(proof(x, y, False, 'event_pending'), status='deferred')
        effect = proof(None, None, False, 'event_effect')
    else:
        if day is None:
            removed = x == 1 and y == 0
            if census is not None:
                removed = removed and not any(e['seat'] == t and e['id'] == key for e in census['events'])
            removal = proof(x, y, False, 'event_pending')
        else:
            # A month-end absence alone cannot show that an interrupt was ever displayed or handled.
            removed = bool(issued and receipt and receipt.get('removed') is True and y == 0)
            removal = proof(1, y, False, 'live_event_ballot_and_next_save')
            removal['receipt'] = receipt.get('removed') if receipt else None
        if removed:
            removal['status'] = 'removed'
        effect = event_effect(before, after, t, key, a.args[1], day or before.date, seat=seat, month_seat=month_seat)
    ok = removal['status'] == 'removed' and effect['status'] == 'verified'
    return {**effect, 'status': 'verified' if ok else 'review', 'removal': removal, 'effect': effect}


def visible_id(value, *, general=False):
    match = re.fullmatch(r'(\d+)(?:_units)?' if general else r'(\d+)', str(value))
    return int(match[1]) if match else None


def compare(before, after, t, a, *, census=None, cabinet_options=None, seat=None):
    k, v = a.kind, a.args
    cid = str(before.ids[t])
    if k == 'priority':
        return priority(before, after, t, v)
    if k == 'build':
        kind, sid = v[0], str(v[1])
        x, y = ([s.q[t][kind, sid], s.levels[t, kind, sid]] for s in (before, after))
        owned = all(s.t._states.get(int(sid)) == (s.ids[t], v[2]) for s in (before, after))
        # An independently funded completion is not proof of a new government order.
        queued = y[0] > x[0]
        done = sum(y) > sum(x) and before.private[t][kind, sid] == after.private[t][kind, sid] == 0
        return proof(x, y, owned and (queued or done), 'government_queue_and_levels')
    if k in ('tax', 'civil', 'milpay', 'research', 'law'):
        field = {'tax': 'tax_level', 'civil': 'salaries', 'milpay': 'mil_salaries'}.get(k, k)
        x, y = (s.own[t][field] for s in (before, after))
        target = POLICY.get(v[0]) if k == 'law' else RESEARCH.get(v[-1]) if k == 'research' else v[0]
        changed = x != y and target is not None and y == target
        if k == 'law':
            changed = changed and after.own[t].get('legislation', {}).get('enactment_start_date', '').split('.')[:3] == before.date.split('.')
        return proof(x, y, changed, field, already=target is not None and x == y == target)
    if k == 'tariff':
        good, suffix = v
        side, level = re.fullmatch(r'(Import|Export)Tariffs(None|Low|High|Max)', suffix).groups()
        x, y = (s.tariff(t, good, side.lower()) for s in (before, after))
        expected = {'None': 'no_tariffs_or_subventions', 'Low': 'low_tariffs', 'High': 'high_tariffs', 'Max': 'max_tariffs'}[level]
        return proof(x, y, x != y and y == expected, side.lower() + '_tariffs.' + good, already=x == y == expected)
    if k.removeprefix('stop_') in ('improve', 'damage', 'rivalry', 'embargo'):
        base = k.removeprefix('stop_')
        kind = {'improve': 'increase_relations', 'damage': 'damage_relations'}.get(base, base)
        if len(v) == 1:
            target = str(before.ids[v[0]])  # Legacy menus only contained the three seats.
        else:
            other, target_id, region, _ = v
            if (before.t.partners.get(other) != (target_id, region) or
                    after.t._public_ids.get(target_id) != other):
                return proof(None, None, False, kind + '.target_identity')
            target = str(target_id)
        x, y = (sorted(d for f, g, h, d in s.pacts if (f, g, h) == (cid, target, kind)) for s in (before, after))
        return proof(x, y, (bool(x) and not y) if k.startswith('stop_') else not x and before.date in y, kind)
    if k == 'reform':
        x, y = (sorted(s.government[t]) for s in (before, after))
        # Older ballots did not store predicted IG lists. Only report the observed change there.
        target = (cabinet_options or {}).get(str(v[0]))
        if target:
            expected = sorted(GROUPS.get(name, '?') for name in target)
            return {**proof(x, y, bool(x and x != y and y == expected), 'interest_groups.in_government'),
                    'expected': expected}
        return {**proof(x, y, bool(x and y and x != y), 'interest_groups.in_government'), 'change_only': True}
    if k == 'institution':
        key = INST.get(v[0])
        x, y = (s.inst.get((t, key)) for s in (before, after))
        new = bool(x and y and v[1] not in x[:2] and v[1] in y[:2])
        existing = bool(x and y and v[1] in x[:2] and v[1] in y[:2])
        return proof(x, y, new, key or 'institution', already=existing)
    if k in ('event', 'allow_expiry'):
        return event_proof(before, after, t, a, census=census, seat=seat)
    if k == 'pm':
        bid, group, old, new, kind, region = v[:6]
        x, y = (s.bld.get((t, int(bid))) for s in (before, after))
        same = bool(x and y and x[:2] == y[:2] and x[0] == kind and before.t._states[x[1]][1] == region)
        p, q = (row[2] if row else [] for row in (x, y))
        return proof(p, q, same and old in p and new not in p and old not in q and new in q, f'building.{bid}.{group}')
    if k == 'colonize':
        region = v[0].removeprefix('STATE_')
        x, y = (sorted(i for i, data in s.t.colonies.items() if data == (s.ids[t], region)) for s in (before, after))
        return proof(x, y, not x and len(y) == 1, 'colonies.' + region, already=len(x) == 1 and x == y)
    if k in ('pause_colony', 'resume_colony'):
        sid, region = v
        x, y = (s.paused.get(sid) if s.t.colonies.get(sid) == (s.ids[t], region) else None for s in (before, after))
        target = k == 'pause_colony'
        return proof(x, y, x is not None and x != y and y is target, f'colony.{sid}.paused')
    if k in ('mobilize', 'demobilize'):
        fid = visible_id(v[0])
        x, y = (s.armies.get((t, fid)) for s in (before, after))
        target = k == 'mobilize'
        return proof(x, y, x is not None and x != y and y is target, f'formation.{fid}.is_mobilized',
                     already=x is target and y is target)
    if k in ('assign', 'promote'):
        gid = visible_id(v[0], general=True)
        x, y = (s.generals.get((t, gid)) for s in (before, after))
        real = bool(x and y)
        if k == 'promote':
            a0, a1 = (row[1] if row else None for row in (x, y))
            return proof(a0, a1, real and a0 is not None and a1 == a0 + 1, f'character.{gid}.rank')
        fid = visible_id(v[1])
        live = real and all((t, fid) in s.armies for s in (before, after))
        a0, a1 = (row[0] if row else None for row in (x, y))
        return proof(a0, a1, live and a0 != a1 and a1 == fid, f'character.{gid}.formation',
                     already=live and a0 == a1 == fid)
    return proof(None, None, False, k)


def day_key(raw):
    return date(*map(int, raw.split('.')))


def interrupts(folder, src, dst):
    rows = []
    # Scan tickets, not just receipts. A missing live receipt must leave a visible review.
    for ticket in sorted((folder / 'interrupts').glob('*')):
        if not ticket.is_dir():
            continue
        issued, receipt = (read(ticket / name) if (ticket / name).is_file() else None
                           for name in ('issued.json', 'receipt.json'))
        seats = load_seats(ticket)
        if len(seats) != 1:
            raise ValueError('invalid interrupt seat count ' + ticket.name)
        tag, seat = next(iter(seats.items()))
        if tag not in TAGS or seat.tag != tag or not day_key(src.date) <= day_key(seat.date) < day_key(dst.date):
            raise ValueError('invalid interrupt seat or day ' + ticket.name)
        if read(ticket / f'{tag}.json') != seat.packet() or seat.status.get('as_of') != src.date:
            raise ValueError('invalid interrupt packet ' + ticket.name)
        vote = read(ticket / f'{tag}.decision.json')
        picked = seat.select(vote['picks'])
        if (len(picked) != 1 or picked[0].kind not in ('event', 'allow_expiry') or
                (vote['seat'], vote['date'], vote['chosen']) != (tag, seat.date, [picked[0].description()])):
            raise ValueError('invalid interrupt vote ' + ticket.name)
        a = picked[0]
        matched = [e for e in seat.status['events'] if e['id'] == a.args[0]]
        if len(matched) != 1:
            raise ValueError('ambiguous interrupt ' + ticket.name)
        for record in (issued, receipt):
            if record is not None and (record['seat'], record['date'], record['choice']) != (tag, seat.date, a.description()):
                raise ValueError('invalid interrupt receipt ' + ticket.name)
        if receipt and receipt.get('days_left', matched[0]['days']) != matched[0]['days']:
            raise ValueError('interrupt deadline mismatch ' + ticket.name)
        if receipt and ('event' in receipt or 'position' in matched[0]) and receipt.get('event') != matched[0]:
            raise ValueError('interrupt instance mismatch ' + ticket.name)
        roster = load_seats(folder)[tag] if a.args[0] == 'generals.1' else None
        evidence = event_proof(src, dst, tag, a, day=seat.date, receipt=receipt, issued=issued, seat=seat, month_seat=roster)
        rows.append({'ticket': ticket.name, 'date': seat.date, 'tag': tag, 'choice': a.description(),
                     'issued': issued is not None, 'receipt_present': receipt is not None, **evidence})
    return rows


def reject_reused_effects(rows, start):
    # One dated consequence cannot independently prove two ballots for the same country/event/day.
    tickets = defaultdict(list)
    for row in rows:
        if row['choice'][0] == 'event':
            tickets[row['tag'], row.get('date', start), row['choice'][1]].append(row)
    for same in tickets.values():
        if len(same) > 1:
            for row in same:
                for item in (row, row.get('effect', {})):
                    item.update(status='review', reason='ambiguous_same_day_ballots')


def audit(p, src, dst):
    seats = load_seats(p)
    orders = read(p / 'orders.json')
    if orders != read(p / 'submitted.json') or orders['turn'] != p.name:
        raise ValueError('submitted order mismatch')
    actions = validate(seats, orders['picks'], src.date)
    cp = read(p / 'checkpoint.json')
    start = day_key(src.date)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    for s in (src, dst):
        verify(s.t, s.date)
    if (start.day != 1 or day_key(dst.date) != end or p.name.split('-')[0] != src.date
            or src.ids != dst.ids or cp['sha256'].lower() != dst.sha or cp['source_sha256'].lower() != src.sha
            or cp['date'] != dst.date or cp['bytes'] != dst.size
            or cp['seats'] != {t: [i, False] for t, i in dst.ids.items()}):
        raise ValueError('invalid chain')
    dispatch = read(p / 'dispatch.json')
    result = read(p / 'result.json')
    if (result['before'], result['after'], result['dispatch']) != (src.date, dst.date, dispatch) or set(dispatch) - set(TAGS):
        raise ValueError('invalid receipt')
    applied = read(p / 'applied.json') if (p / 'applied.json').is_file() else None
    if applied and applied['date'] != src.date:
        raise ValueError('invalid application date')
    from . import controls
    checks = []
    for tag, aa in actions.items():
        record = read(p / (tag + '.decision.json'))
        if (record['seat'] != tag or record['date'] != src.date or record['picks'] != orders['picks'][tag]
                or record['chosen'] != [a.description() for a in aa] or read(p / (tag + '.json')) != seats[tag].packet()):
            raise ValueError('wrong agent record')
        controls_path = p / (tag + '.controls.json')
        control_rows = read(controls_path) if controls_path.is_file() else []
        for i, (a, entry) in enumerate(zip(aa, dispatch.get(tag, []), strict=True)):
            if entry['choice'] != a.description():
                raise ValueError('dispatch mismatch')
            row = compare(src, dst, tag, a, census=applied.get('queue_after') if applied else None,
                          cabinet_options=seats[tag].status.get('cabinet_options'), seat=seats[tag])
            stance_path=p/(tag+'.stance.json')
            if a.kind=='play_stance' and stance_path.is_file():
                from . import play_stance
                if play_stance.verified(read(stance_path),tag,src.ids[tag],src.date,a.args):
                    prior=play_stance.current(a.args[6])
                    posture={'on_the_fence':'观望','lean_initiator':'倾向发起方','lean_target':'倾向目标方'}
                    row=proof(posture.get(prior,'未表态'),posture[a.args[8]],True,'live.diplomatic_play.stance')
                    row.update(source=stance_path.name,day=src.date)
            queue_path=p/(tag+'.queue.json')
            if a.kind=='priority' and queue_path.is_file():
                from .queue_evidence import moved
                live=read(queue_path)
                if (moved(live,tag,src.ids[tag],src.date,a.args) and row['before']==[a.args[0]]
                    and src.t._states.get(a.args[2])==(src.ids[tag],a.args[3])):
                    row['live_queue']={'before':a.args[0],'after':1,'source':queue_path.name}
                    row['status']='verified'
            if controls.is_custom(a.kind):
                row['control'] = control_receipt(control_rows, i, a, entry)
                if entry.get('called') is True and row['control']['verified'] is True:
                    row['status'] = 'verified'
            if entry.get('called') is not True:
                row['status'] = 'review'
            checks.append({'tag': tag, 'choice': a.description(), 'called': entry.get('called'), **row})
    ballots = interrupts(p, src, dst)
    reject_reused_effects(checks + ballots, src.date)
    return {'round': p.name, 'before': src.date, 'after': dst.date, 'sha256': dst.sha, 'ids': dst.ids,
            'counts': dict(Counter(x['status'] for x in checks)), 'receipts': checks,
            'interrupt_counts': dict(Counter(x['status'] for x in ballots)), 'interrupts': ballots}


def audit_rounds(rounds):
    prev = None
    for p in sorted(rounds, key=lambda p: day_key(p.name.split('-')[0])):
        y, m, d = map(int, p.name.split('-')[0].split('.'))
        if d != 1:
            raise ValueError('not a first-of-month round')
        src = prev if prev and prev.date == f'{y}.{m}.1' else Snapshot(filename(y, m))
        dst = Snapshot(filename(y + (m == 12), m % 12 + 1))
        yield p, audit(p, src, dst)
        prev = dst
