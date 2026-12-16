"""Sea transport deployment experiment (referee-only, not wired into monthly orders).

The caller supplies the seat, date, army ID, front ID and fleet ID.  `discover`
and `status` only read.  `preview` walks the real GUI path and restores it.
`commit` is the explicit switch that runs Execute(TransportPlannerPopup.StartTransport)
once.  Arrival is only reported from GetCurrentFront, never from a sent flag.
"""

from datetime import date as Date

from . import navigation as nav
from .actions import eq, local
from .engine import actor, and_, context, emit, model, state
from .front_desk import INDEX, _flags, _id
from .staff import columns

MF = 'MilitaryFormation.'
PLANNER = 'TransportPlannerPopup.'
PLANNER_ANCHOR = 'name = "transport_planner_popup"'
TOOLTIP_PREFIX = '\x15tooltippable_name \x15tooltip:'
TOOLTIP_SUFFIX = '\x15!\x15!'


def _clean_target_name(text):
    """Unwrap the game's tooltip markup around TransportPlannerPopup.GetTargetName."""
    if text.startswith(TOOLTIP_PREFIX) and text.endswith(TOOLTIP_SUFFIX):
        brief, _, label = text[len(TOOLTIP_PREFIX):-len(TOOLTIP_SUFFIX)].partition(' ')
        if brief and label:
            return label
    return text


def _concat(parts):
    """The game has binary Concatenate, Concatenate3 and Concatenate4 (but no Concatenate2)."""
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return 'Concatenate(' + parts[0] + ',' + parts[1] + ')'
    if len(parts) <= 4:
        return 'Concatenate' + str(len(parts)) + '(' + ','.join(parts) + ')'
    mid = len(parts) // 2
    return 'Concatenate(' + _concat(parts[:mid]) + ',' + _concat(parts[mid:]) + ')'


def _bits(*tests):
    return _concat(["Select_CString(" + test + ",'1','0')" for test in tests])


def _pick(condition, expr):
    return 'Select_CString(' + condition + ',' + expr + ",'-')"


def _row(key, gate, *fields):
    expr = fields[0] if len(fields) == 1 else columns(*fields)
    return state('dp_' + key, gate, [emit(key + '|', expr)], .14)


def _date(text):
    y, m, d = map(int, text.split('.'))
    Date(y, m, d)
    if not 1836 <= y <= 1937 or text != f'{y}.{m}.{d}':
        raise ValueError('日期应为 年.月.日，例如 1836.5.6')
    return y, m, d


def _army_state_code(gate, army):
    cur = MF + 'GetCurrentFront.'
    tgt = MF + 'GetTargetFront.'
    guard = and_(gate, eq(MF + 'GetIDString', army))
    body = _row('ast1', guard, MF + 'GetIDString', MF + 'GetNameNoFormatting',
                _bits(MF + 'IsMobilized', MF + 'CanDeployToFront', MF + 'IsTraveling',
                      MF + 'IsAwaitingTransport', MF + 'IsBeingTransported',
                      cur + 'IsValid', tgt + 'IsValid'))
    body += _row('ast2', guard,
                 _pick(cur + 'IsValid', 'ToString_uint32(' + cur + 'GetID)'),
                 _pick(cur + 'IsValid', cur + 'GetNameNoFormatting'),
                 _pick(tgt + 'IsValid', 'ToString_uint32(' + tgt + 'GetID)'),
                 _pick(tgt + 'IsValid', tgt + 'GetNameNoFormatting'))
    body += _row('ast3', guard,
                 _pick(MF + 'IsTraveling', 'ToString_int32(' + MF + 'GetTravelDaysLeft)'),
                 _pick(MF + 'IsTraveling', MF + 'GetTravelTimeLeftLabel'))
    return model('Country.GetMilitaryFormationsArmy', body)


def _read_army_state(rows):
    if not rows['ast1'] or not rows['ast2'] or not rows['ast3']:
        raise ValueError('未读到指定军团的当前状态')
    (ident, name, flags), = rows['ast1']
    extra, = rows['ast2']
    days, label = rows['ast3'][0]
    mobilized, can_deploy, traveling, awaiting, being, cur_valid, tgt_valid = _flags(flags, 7)
    cur_id, cur_name, tgt_id, tgt_name = extra
    return dict(
        id=_id(ident), name=name,
        mobilized=mobilized, can_deploy=can_deploy,
        traveling=traveling, awaiting_transport=awaiting, being_transported=being,
        current_front=None if cur_id == '-' else dict(id=_id(cur_id), name=cur_name),
        target_front=None if tgt_id == '-' else dict(id=_id(tgt_id), name=tgt_name),
        travel_days_left=None if days == '-' else int(days),
        travel_time_left=None if label == '-' else label,
    )


def _panel_code(gate, front, war):
    pref = 'MapListOption.GetFrontData.GetFront.'
    route = 'MapListOption.GetMilitaryFormationData.'
    shown = and_(gate, 'PdxGuiWidget.IsVisible')
    item = _row('seen', shown, INDEX, 'ToString_uint32(' + pref + 'GetID)')
    item += _row('opt', and_(shown, nav._front_guard(pref, front, war)), INDEX,
                 _bits('MapListOption.CanClick', route + 'CanTravelTo', route + 'RequiresNavalTransport'))
    return {nav.LIST: nav._patch(nav.LIST, nav.DEPLOY, model('MapListPanel.AccessValidOptions', item))}


def _read_panel(rows, front):
    matches = [(row[0], row[1]) for row in rows['seen'] if row[1] == front]
    if len(matches) != 1:
        raise ValueError('部署面板没有唯一指定的战线选项')
    index = matches[0][0]
    if len(rows['opt']) != 1 or rows['opt'][0][0] != index:
        raise ValueError('部署面板选项回读不一致')
    enabled, travel, sea = _flags(rows['opt'][0][1], 3)
    return dict(index=int(index), enabled=enabled, can_travel=travel, requires_naval_transport=sea)


def _planner_code(gate):
    p = PLANNER
    army = p + 'GetArmyFormation.'
    fleet = p + 'GetSelectedFleet.'
    boats = p + 'GetFleetsForTransport'
    shown = and_(gate, 'PdxGuiWidget.IsVisible', nav._own(army, 'army'))
    body = _row('planner', shown, army + 'GetIDString',
                _bits(p + 'HasFrontTarget', p + 'HasSelectedFleet'),
                'ToString_int32(GetDataModelSize(' + boats + '))', p + 'GetTargetName')
    body += _row('chosen', and_(shown, p + 'HasSelectedFleet', nav._own(fleet, 'fleet')),
                 fleet + 'GetIDString',
                 _bits(p + 'ShouldReturnToHomeHQ', p + 'ShouldStayAtDestination',
                       'IsValid(' + p + 'StartTransport)', 'ShouldAskConfirmation(' + p + 'StartTransport)'))
    cmd = p + 'GetTransportCommand(MilitaryFormation.Self)'
    item = _row('cand', and_(shown, nav._own(MF, 'fleet')), MF + 'GetIDString',
                _bits(p + 'CanFleetTransport(MilitaryFormation.Self)', 'IsValid(' + cmd + ')'),
                'GetDesc(' + cmd + ')')
    return {nav.PLANNER: nav._patch(nav.PLANNER, PLANNER_ANCHOR, body + model(boats, item))}


def _read_planner(rows, roster, army):
    if not rows['planner']:
        raise ValueError('未读到本席已打开的海运规划器')
    (aid, flags, count, *name), = rows['planner']
    has_front, has_fleet = _flags(flags, 2)
    if aid != army or roster['units'].get(aid, {}).get('kind') != 'army':
        raise ValueError('海运规划器军团与指定对象不符')
    choices = {}
    for fid, mask, *desc in rows['cand']:
        if fid in choices or roster['units'].get(fid, {}).get('kind') != 'fleet':
            raise ValueError('承运舰队身份不符')
        able, valid = _flags(mask, 2)
        choices[fid] = dict(can_transport=able, valid=valid, description='|'.join(desc))
    if len(choices) != int(count) or len(rows['chosen']) != int(has_fleet):
        raise ValueError('承运舰队回读不完整')
    out = dict(army=aid, has_front_target=has_front,
               target_name=_clean_target_name('|'.join(name)),
               candidates=choices, selected_fleet=None)
    if has_fleet:
        (fid, mask), = rows['chosen']
        if fid not in choices:
            raise ValueError('已选舰队不在候选中')
        home, stay, valid, confirm = _flags(mask, 4)
        out.update(selected_fleet=fid, return_home=home, stay=stay,
                   start_valid=valid, confirmation=confirm)
    return out


def _verdict(st, front=None):
    if (front and st['current_front'] and st['current_front']['id'] == front
            and not st['being_transported'] and not st['traveling']
            and not st['awaiting_transport']):
        return 'arrived'
    if st['being_transported'] or st['traveling']:
        return 'in_transit'
    if st['awaiting_transport']:
        return 'awaiting_transport'
    if st['current_front']:
        return 'other_front' if front else 'on_front'
    return 'idle'


class Deployment:
    """One paused seat and date. `commit` is the only method that sends a command."""

    def __init__(self, bridge, tag, date):
        self.bridge = bridge
        self.tag = tag
        self.date = date
        self.year, self.month, self.day = _date(date)
        self._seat = None

    def _gate(self):
        gate = and_(local(self.tag, self.year, self.month),
                    eq('GetPlayer.GetTagName', self.tag),
                    eq('TimeKeeper.GetCurrentDate.GetString',
                       f'{self.month}月 {self.day}, {self.year}'))
        return gate if self._seat is None else and_(gate, eq('GetPlayer.GetIDString', self._seat))

    def _read(self, extra='', panels=None):
        gate = self._gate()
        lines = self.bridge.run(context(actor(self.tag), nav._roster(gate) + extra),
                                guard=gate, delay=.78, panels=panels)
        rows = nav._rows(lines)
        snap = nav._read_roster(rows)
        if self._seat is None:
            self._seat = snap['seat']
        elif snap['seat'] != self._seat:
            raise ValueError('本席席位已变')
        return snap, rows

    def discover(self):
        """Read this seat's armies, fleets and war fronts (no GUI change)."""
        snap, _ = self._read()

        def units(kind):
            return [dict(id=ident, name=unit['name'], available=unit['available'])
                    for ident, unit in sorted(snap['units'].items(), key=lambda item: int(item[0]))
                    if unit['kind'] == kind]

        return dict(tag=self.tag, date=self.date, seat=snap['seat'],
                    armies=units('army'), fleets=units('fleet'),
                    fronts=[dict(id=ident, **front) for ident, front in
                            sorted(snap['fronts'].items(), key=lambda item: int(item[0]))],
                    interaction=snap['interaction'])

    def status(self, army, front=None):
        """Read one army's live state; `arrived` requires GetCurrentFront to equal front."""
        army = _id(str(army))
        front = _id(str(front)) if front is not None else None
        _, rows = self._read(extra=_army_state_code(self._gate(), army))
        state_out = _read_army_state(rows)
        if state_out['id'] != army:
            raise ValueError('军团状态回执与请求不符')
        state_out['verdict'] = _verdict(state_out, front)
        state_out['arrived'] = state_out['verdict'] == 'arrived'
        return state_out

    def preview(self, army, front, fleet):
        """Walk the real path through fleet selection, then close; never raises StartTransport."""
        return self._run(army, front, fleet, False)

    def commit(self, army, front, fleet):
        """Explicit order: one OnSelectedFleet readback, then Execute(StartTransport)."""
        return self._run(army, front, fleet, True)

    def _check(self, snap, army, front, fleet):
        if snap['interaction'] or snap['selected'] or snap['checked']:
            raise ValueError('已有地图交互、选中或勾选，未改变现场')
        if snap['units'].get(army, {}).get('kind') != 'army':
            raise ValueError('军团不在本席编制中')
        if front not in snap['fronts']:
            raise ValueError('战线不在本席参战列表或已消失')
        if sum(f['name'] == snap['fronts'][front]['name'] for f in snap['fronts'].values()) != 1:
            raise ValueError('同名战线不唯一，无法按名称核实目标')
        if snap['units'].get(fleet, {}).get('kind') != 'fleet':
            raise ValueError('舰队不在本席编制中')
        if not snap['units'][fleet]['available']:
            raise ValueError('舰队已有任务，不可承运')
        return snap['fronts'][front]

    def _run(self, army, front, fleet, execute):
        army, front, fleet = (_id(str(value)) for value in (army, front, fleet))
        snap, rows = self._read(extra=_army_state_code(self._gate(), army))
        info = self._check(snap, army, front, fleet)
        start = _read_army_state(rows)
        if start['id'] != army:
            raise ValueError('军团状态回执不符')
        if start['traveling'] or start['awaiting_transport'] or start['being_transported']:
            raise ValueError('军团在途或等待运输，不能派遣')
        if not start['mobilized'] or not start['can_deploy']:
            raise ValueError('军团未动员或不可派往战线')

        gate = self._gate()
        result = dict(tag=self.tag, date=self.date, seat=snap['seat'], army=army, front=front,
                      fleet=fleet, front_name=info['name'], submitted=False, before=start)
        opened = None
        try:
            cond = and_(gate, nav._own(MF, 'army'), eq(MF + 'GetIDString', army),
                        MF + 'CanDeployToFront', MF + 'IsMobilized')
            body = state('dp_open', cond, [MF + 'OnDeployToFrontClicked'], .1)
            self.bridge.run(context(actor(self.tag), model('Country.GetMilitaryFormationsArmy', body)),
                            guard=gate, report=False, delay=.8)
            opened = 'list'

            snap2, rows2 = self._read(panels=_panel_code(gate, front, info))
            if not snap2['interaction']:
                raise ValueError('OnDeployToFrontClicked 后未打开部署面板')
            if snap2['fronts'].get(front) != snap['fronts'][front]:
                raise ValueError('战线信息在派军过程中已变化')
            route = _read_panel(rows2, front)
            result['route'] = route
            if not route['enabled']:
                raise ValueError('指定战线当前不可选择')
            if route['can_travel'] or not route['requires_naval_transport']:
                raise ValueError('本实验只做海运：战线可直达或不是唯一海运路线')

            pref = 'MapListOption.GetFrontData.GetFront.'
            click = and_(gate, 'PdxGuiWidget.IsVisible', nav._front_guard(pref, front, info),
                         'MapListOption.CanClick')
            body = model('MapListPanel.AccessValidOptions',
                         state('dp_click', click, ['MapListOption.OnClick'], .1))
            self.bridge.run(context(actor(self.tag), ''), guard=gate, report=False, delay=.9,
                            panels={nav.LIST: nav._patch(nav.LIST, nav.DEPLOY, body)})
            opened = 'planner'

            _, rows3 = self._read(panels=_planner_code(gate))
            plan = _read_planner(rows3, snap, army)
            result['planner'] = dict(target_name=plan['target_name'],
                                     candidates=len(plan['candidates']))
            if not plan['has_front_target'] or plan['target_name'] != info['name']:
                raise ValueError('海运规划器目标与指定战线不符')
            if plan['selected_fleet'] is not None:
                raise ValueError('规划器已有选中舰队，未改变现场')
            candidate = plan['candidates'].get(fleet)
            if not candidate or not candidate['can_transport'] or not candidate['valid']:
                raise ValueError('指定舰队不在可承运候选或不可用')

            cond = and_(gate, 'PdxGuiWidget.IsVisible', eq(MF + 'GetIDString', fleet),
                        eq(PLANNER + 'GetArmyFormation.GetIDString', army),
                        PLANNER + 'HasFrontTarget',
                        PLANNER + 'CanFleetTransport(MilitaryFormation.Self)',
                        'IsValid(' + PLANNER + 'GetTransportCommand(MilitaryFormation.Self))')
            body = model(PLANNER + 'GetFleetsForTransport',
                         state('dp_fleet', cond,
                               [PLANNER + 'OnSelectedFleet(MilitaryFormation.AccessSelf)'], .1))
            self.bridge.run(context(actor(self.tag), ''), guard=gate, report=False, delay=.8,
                            panels={nav.PLANNER: nav._patch(nav.PLANNER, PLANNER_ANCHOR, body)})

            _, rows4 = self._read(panels=_planner_code(gate))
            chosen = _read_planner(rows4, snap, army)
            if chosen['selected_fleet'] != fleet:
                raise ValueError('选中舰队回执不符')
            if not chosen['has_front_target']:
                raise ValueError('选中舰队后规划器失去战线目标')
            if chosen['army'] != army or chosen['target_name'] != info['name']:
                raise ValueError('选中后规划器目标不符')
            if not chosen['start_valid'] or chosen['confirmation']:
                raise ValueError('StartTransport 不可用或需要确认')
            result['selected'] = dict(fleet=fleet, start_valid=chosen['start_valid'],
                                      confirmation=chosen['confirmation'])

            if not execute:
                result['ready'] = True
                return result

            body = state('dp_start', and_(gate, 'PdxGuiWidget.IsVisible',
                                          PLANNER + 'HasSelectedFleet', PLANNER + 'HasFrontTarget',
                                          eq(PLANNER + 'GetArmyFormation.GetIDString', army),
                                          eq(PLANNER + 'GetSelectedFleet.GetIDString', fleet),
                                          'IsValid(' + PLANNER + 'StartTransport)',
                                          'Not(ShouldAskConfirmation(' + PLANNER + 'StartTransport))'),
                         ['Execute(' + PLANNER + 'StartTransport)'], .1)
            body += state('dp_hide', and_(gate, 'PdxGuiWidget.IsVisible',
                                          eq(PLANNER + 'GetArmyFormation.GetIDString', army)),
                          ['PopupManager.HideTransportPlannerPopup'], .35)
            self.bridge.run(context(actor(self.tag), ''), guard=gate, report=False, delay=1.0,
                            panels={nav.PLANNER: nav._patch(nav.PLANNER, PLANNER_ANCHOR, body)})
            opened = None

            snap5, rows5 = self._read(extra=_army_state_code(gate, army))
            after = _read_army_state(rows5)
            if after['id'] != army:
                raise ValueError('StartTransport 后军团回执与请求不符')
            if snap5['interaction']:
                raise ValueError('StartTransport 后仍有地图交互，需核对现场')
            if not (after['traveling'] or after['being_transported'] or after['awaiting_transport']):
                raise ValueError('StartTransport 后军团未进入运输状态')
            result['submitted'] = True
            result['status'] = after
            result['verdict'] = _verdict(after, front)
            result['arrived'] = result['verdict'] == 'arrived'
            return result
        finally:
            if opened:
                try:
                    result['closed'] = self._close(gate, army, front, info, opened)
                except Exception as exc:
                    result['closed'] = False
                    result['cleanup_error'] = str(exc)

    def _close(self, gate, army, front, info, stage):
        """Close only the interaction this call opened; return whether it verified gone."""
        if stage == 'planner':
            lines = self.bridge.run(context(actor(self.tag), ''), guard=gate, delay=.78,
                                    panels=_planner_code(gate))
            rows = nav._rows(lines)
            if not rows['planner'] or rows['planner'][0][0] != army:
                return False
            body = state('dp_hide2', and_(gate, 'PdxGuiWidget.IsVisible',
                                          eq(PLANNER + 'GetArmyFormation.GetIDString', army)),
                         ['PopupManager.HideTransportPlannerPopup'], .2)
            self.bridge.run(context(actor(self.tag), ''), guard=gate, report=False, delay=.85,
                            panels={nav.PLANNER: nav._patch(nav.PLANNER, PLANNER_ANCHOR, body)})
        else:
            lines = self.bridge.run(context(actor(self.tag), nav._roster(gate)),
                                    guard=gate, delay=.78, panels=_panel_code(gate, front, info))
            rows = nav._rows(lines)
            if not any(row[1] == front for row in rows['seen']):
                return False
            body = state('dp_close1', and_(gate, 'PdxGuiWidget.IsVisible',
                                           'MapListPanelManager.HasCurrentInteraction'),
                         ['MapListPanelManager.CloseCurrentPanel'], .1)
            body += state('dp_close2', and_(gate, 'MapListPanelManager.HasCurrentInteraction'),
                          ['MapListPanelManager.ResetActiveMapInteraction'], .15)
            self.bridge.run(context(actor(self.tag), body), guard=gate, report=False, delay=.75)
        snap, _ = self._read()
        if snap['interaction']:
            raise RuntimeError('清理后仍有地图交互')
        return True
