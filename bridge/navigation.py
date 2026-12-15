"""Paused local navigation previews. Only change temporary GUI selection and the deploy list."""
from collections import defaultdict
from datetime import date as Date
import re

from . import config
from .actions import eq, local
from .engine import actor, and_, atom, context, emit, model, state
from .front_desk import INDEX, _bits, _flags, _id
from .staff import columns

MF = 'MilitaryFormation.'
SEL = 'GetSelectedFormation.'
FID = 'ToString_uint32(Front.GetID)'
SOURCES = {'army': 'Country.GetMilitaryFormationsArmy', 'fleet': 'Country.GetMilitaryFormationsFleet'}
INTERACTIONS = ('MapListPanelManager.HasCurrentInteraction', 'MapListPanelManager.IsVisible',
                'MapInteractions.HasAnyActiveMapInteraction', 'MapInteractions.HasSelectionEditNavalMissionInteraction')
IDLE = and_(*(f'Not({s})' for s in INTERACTIONS))
NONE = and_("EqualTo_int32(GetNumSelectedFormations,'(int32)0')",
            "EqualTo_int32(GetNumSelectedFleets,'(int32)0')", 'Not(GetSelectedFormation.IsValid)')
LIST = 'map_list_panel.gui'
MARKERS = 'map_markers.gui'
PLANNER = 'transport_planner.gui'
DEPLOY = 'name = "military_formation_deploy_map_list_panel"'


def _size(source):
    return f'ToString_int32(GetDataModelSize({source}))'


def _row(key, gate, *fields):
    expr = fields[0] if len(fields) == 1 else columns(*fields)
    return state('nav_' + key, gate, [emit(key + '|', expr)], .14)


def _rows(lines):
    result = defaultdict(list)
    for line in lines:
        key, *values = line.split('|')
        result[key].append(values)
    return result


def _patch(name, anchor, body):
    source = (config.GAME / 'gui' / name).read_text('utf-8-sig')
    if source.count(anchor) != 1:
        raise ValueError(f'{name} 缺少唯一的原版定位点 {anchor}')
    return source.replace(anchor, anchor + '\n' + body)


def _own(prefix, kind):
    return and_(prefix + 'IsValid', prefix + 'GetCountry.IsLocalPlayer', prefix + 'Is' + kind.title())


def _available(kind):
    if kind == 'fleet':
        return 'Not(MilitaryFormation.HasNavalMission)'
    return and_(MF+'IsMobilized', MF+'CanDeployToFront',
                *(f'Not({MF}{test})' for test in ('IsTraveling', 'IsAwaitingTransport', 'IsBeingTransported',
                                                   'GetCurrentFront.IsValid', 'GetTargetFront.IsValid')))


def _selected(kind, ident):
    return and_(_own(SEL, kind), SEL+'IsSelected', eq(SEL+'GetIDString', ident),
                "EqualTo_int32(GetNumSelectedFormations,'(int32)1')",
                f"EqualTo_int32(GetNumSelectedFleets,'(int32){int(kind == 'fleet')}')")


def _roster(gate):
    code = _row('head', gate, 'GetPlayer.GetIDString', 'ToString_int32(GetNumSelectedFormations)',
                'ToString_int32(GetNumSelectedFleets)', _bits(*INTERACTIONS, SEL+'IsValid'))
    code += _row('global_id', and_(gate, SEL+'IsValid', SEL+'GetCountry.IsLocalPlayer', SEL+'IsSelected'),
                 SEL+'GetIDString')
    code += _row('sizes', gate, *map(_size, (*SOURCES.values(), 'Country.AccessWars')))
    for kind, source in SOURCES.items():
        code += model(source, _row(kind, and_(gate, _own(MF, kind)), MF+'GetIDString',
                                    _bits(MF+'IsSelected', MF+'IsChecked', _available(kind)), MF+'GetNameNoFormatting'))
    play = 'War.GetDiplomaticPlay.'
    pair = (play+'GetInitiator.GetIDString', play+'GetTarget.GetIDString')
    participant = and_(gate, 'War.IsValid', 'War.IsParticipant(GetPlayer.Self)')
    war = _row('war', participant, *pair, 'War.GetStartDate', _size('War.AccessFronts'))
    line = _row('front', and_(participant, 'Front.IsValid'), *pair, FID, 'Front.GetNameNoFormatting')
    return code + model('Country.AccessWars', war + model('War.AccessFronts', line))


def _read_roster(rows):
    (seat, total, fleets, flags), = rows['head']
    *busy, selected_valid = _flags(flags, 5)
    sizes, = rows['sizes']
    units, selected, checked = {}, [], []
    for kind, n in zip(SOURCES, sizes[:2]):
        if len(rows[kind]) != int(n):
            raise ValueError('本席编制列表不完整')
        for ident, mask, label in rows[kind]:
            if _id(ident) in units:
                raise ValueError('重复编制 ID')
            chosen, marked, available = _flags(mask, 3)
            units[ident] = dict(kind=kind, name=label, available=available)
            if chosen:
                selected.append(ident)
            if marked:
                checked.append(ident)
    if (len(selected) != int(total) or sum(units[i]['kind'] == 'fleet' for i in selected) != int(fleets)
            or selected_valid != bool(rows['global_id']) or len(rows['global_id']) > 1
            or any(i not in selected for i, in rows['global_id'])
            or len(selected) == 1 and not selected_valid):
        raise ValueError('全局选中与本国编制不符')
    wars, fronts = {}, {}
    for a, b, start, count in rows['war']:
        if (_id(a), _id(b)) in wars or a == b or not start:
            raise ValueError('参战双方不唯一')
        wars[a, b] = [start, int(count)]
    for a, b, fid, label in rows['front']:
        if _id(fid) in fronts or (a, b) not in wars:
            raise ValueError('战线 ID 重复或战争已变化')
        fronts[fid] = dict(initiator=a, target=b, start=wars[a, b][0], name=label)
        wars[a, b][1] -= 1
    if len(wars) != int(sizes[2]) or any(n for _, n in wars.values()):
        raise ValueError('参战或战线列表不完整')
    return dict(seat=_id(seat), units=units, fronts=fronts, selected=sorted(selected), checked=sorted(checked),
                selected_count=int(total), selected_fleet_count=int(fleets),
                global_id=rows['global_id'][0][0] if selected_valid else None, interaction=any(busy))


def _change(b, tag, gate, kind, ident, action, condition):
    guard = and_(gate, _own(MF, kind), eq(MF+'GetIDString', ident), condition)
    body = state('nav_'+action, guard, [MF+action], .1)
    b.run(context(actor(tag), model(SOURCES[kind], body)), guard=gate, report=False)


def _front_guard(prefix, ident, war):
    play = prefix + 'AccessDiplomaticPlay.'
    return and_(prefix+'IsValid', eq('ToString_uint32('+prefix+'GetID)', ident),
                play+'IsValid', play+'HasEscalatedIntoWar', play+'GetWar.IsParticipant(GetPlayer.Self)',
                eq(play+'GetInitiator.GetIDString', war['initiator']), eq(play+'GetTarget.GetIDString', war['target']),
                eq(play+'GetWar.GetStartDate', war['start']))


def _route_code(gate, fid, war):
    exact = and_(gate, _front_guard('Front.', fid, war))
    cmd = 'Front.GetDeploySelectedFormationsCommand'
    command = _row('command', and_(exact, 'War.IsParticipant(GetPlayer.Self)'), FID,
                   _bits('IsValid('+cmd+')', 'ShouldAskConfirmation('+cmd+')'), 'GetDesc('+cmd+')')
    body = model('Country.AccessWars', model('War.AccessFronts', command))
    marker = _row('marker', exact, FID, _bits('FrontMovementMarker.CanDeploySelectedFormationsToFront',
                                            'FrontMovementMarker.RequiresNavalTransportForSelectedFormations'))
    shown = and_(gate, 'PdxGuiWidget.IsVisible', *INTERACTIONS[:2])
    lists = ('Valid', 'Failed', 'Invalid')
    sources = ['MapListPanel.Access'+key+'Options' for key in lists]
    panel = _row('lists', shown, *map(_size, sources))
    opt = 'MapListOption.GetFrontData.GetFront.'
    route = 'MapListOption.GetMilitaryFormationData.'
    for key, source in zip(lists, sources):
        match = and_(shown, _front_guard(opt, fid, war))
        item = _row('seen_'+key, shown, INDEX, 'ToString_uint32('+opt+'GetID)')
        item += _row('option_'+key, match, INDEX, _bits('MapListOption.CanClick', route+'CanTravelTo',
                                                       route+'RequiresNavalTransport'),
                     'ToString_int32(MapListOption.GetDestinationData.GetSupplyShipPredictionDelta)')
        item += _row('days_'+key, and_(match, route+'CanTravelTo'), INDEX, 'ToString_int32('+route+'GetTravelDays)')
        panel += model(source, item)
    return body, {LIST: _patch(LIST, DEPLOY, panel),
                  MARKERS: _patch(MARKERS, 'datacontext = "[FrontMovementMarker.GetFront]"', marker)}


def _read_route(rows, fid):
    (observed, bits, *desc), = rows['command']
    if observed != fid:
        raise ValueError('战线命令对象已变')
    valid, confirmation = _flags(bits, 2)
    out = dict(front=fid, valid=valid, confirmation=confirmation, description='|'.join(desc),
               marker=None, direct_preview=False)
    if rows['marker']:
        (observed, bits), = rows['marker']
        if observed != fid:
            raise ValueError('战线标记不符')
        direct, naval = _flags(bits, 2)
        out['marker'] = dict(can_deploy=direct, requires_naval_transport=naval)
    if not rows['lists']:
        return dict(out, route='panel_missing')
    counts, = rows['lists']
    keys = ('Valid', 'Failed', 'Invalid')
    out['counts'] = dict(zip(keys, map(int, counts), strict=True))
    matches = []
    for key, n in out['counts'].items():
        entries = rows['seen_'+key]
        if len(entries) != n or {i for i, _ in entries} != {str(i) for i in range(n)}:
            raise ValueError('战线列表回读不完整')
        matches.extend((key, i) for i, f in entries if f == fid)
    if not matches:
        return dict(out, route='target_missing' if any(out['counts'].values()) else 'empty')
    (key, slot), = matches
    (index, bits, delta), = rows['option_'+key]
    enabled, travel, sea = _flags(bits, 3)
    days = rows['days_'+key]
    if index != slot or len(days) != int(travel) or travel and (days[0][0] != slot or not days[0][1].isdecimal()):
        raise ValueError('路线行或行程与战线不符')
    path = ('conflict' if sea else 'land') if travel else ('sea' if sea else 'unreachable')
    if out['marker'] and (direct, naval) != (travel, sea):
        path = 'conflict'
    out['direct_preview'] = key == 'Valid' and path == 'land' and enabled and valid and not confirmation
    return dict(out, route=path, list=key, enabled=enabled, can_travel=travel, requires_naval_transport=sea,
                days=int(days[0][1]) if travel else None, supply_ship_delta=int(delta))


def _planner_code(gate):
    p = 'TransportPlannerPopup.'
    army = p+'GetArmyFormation.'
    fleet = p+'GetSelectedFleet.'
    target = p+'GetTargetState.'
    boats = p+'GetFleetsForTransport'
    shown = and_(gate, 'PdxGuiWidget.IsVisible', _own(army, 'army'))
    body = _row('planner', shown, army+'GetIDString', _bits(p+'HasFrontTarget', p+'HasSelectedFleet'),
                _size(boats), p+'GetTargetName')
    body += _row('target', and_(shown, 'Not('+p+'HasFrontTarget)', target+'IsValid'),
                 target+'GetIDString', target+'GetNameNoFormatting')
    body += _row('chosen', and_(shown, p+'HasSelectedFleet', _own(fleet, 'fleet')), fleet+'GetIDString',
                 _bits(p+'ShouldReturnToHomeHQ', p+'ShouldStayAtDestination', 'IsValid('+p+'StartTransport)',
                       'ShouldAskConfirmation('+p+'StartTransport)'))
    cmd = p+'GetTransportCommand(MilitaryFormation.Self)'
    item = _row('candidate', and_(shown, _own(MF, 'fleet')), MF+'GetIDString',
                _bits(p+'CanFleetTransport(MilitaryFormation.Self)', 'IsValid('+cmd+')'), 'GetDesc('+cmd+')')
    return {PLANNER: _patch(PLANNER, 'name = "transport_planner_popup"', body + model(boats, item))}


def _read_planner(rows, roster, army, front):
    if not rows['planner']:
        return dict(gap='未读到本席已打开的海运规划器')
    (aid, flags, count, *name), = rows['planner']
    is_front, selected = _flags(flags, 2)
    if roster['units'].get(aid, {}).get('kind') != 'army' or army and aid != army:
        raise ValueError('海运军团与指定对象不符')
    choices = {}
    for fid, mask, *desc in rows['candidate']:
        if fid in choices or roster['units'].get(fid, {}).get('kind') != 'fleet':
            raise ValueError('承运舰队身份不符')
        able, valid = _flags(mask, 2)
        choices[fid] = dict(can_transport=able, valid=valid, description='|'.join(desc))
    if len(choices) != int(count) or len(rows['chosen']) != int(selected):
        raise ValueError('承运舰队回读不完整')
    result = dict(army=aid, has_front_target=is_front, target_name='|'.join(name), candidates=choices,
                  selected_fleet=None, target_state=None, requested_front=front, front_verified=False)
    if selected:
        (fid, mask), = rows['chosen']
        if fid not in choices:
            raise ValueError('已选舰队不在候选中')
        home, stay, valid, confirm = _flags(mask, 4)
        result.update(selected_fleet=fid, return_home=home, stay=stay, start_valid=valid, confirmation=confirm)
    if is_front:
        result['gap'] = '规划器未导出战线 ID，不能凭名称核实目标战线'
    elif rows['target']:
        (sid, label), = rows['target']
        result['target_state'] = dict(id=_id(sid), name=label)
    else:
        result['gap'] = '规划器没有可回读的目标州对象'
    return result


def sea_region(key):
    """The region number, province key and runtime index are three different identifiers."""
    source = (config.GAME / 'map_data/state_regions/99_seas.txt').read_text('utf-8-sig')
    blocks = re.findall(r'(?m)^(STATE_\w+)\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}', re.sub(r'#[^\n]*', '', source))
    block, = [body for name, body in blocks if name == key]
    number, = re.findall(r'\bid\s*=\s*(\d+)', block)
    provinces, = re.findall(r'\bprovinces\s*=\s*\{([^}]*)\}', block)
    match = re.fullmatch(r'\s*"(x[0-9a-fA-F]{6})"\s*', provinces)
    if not match:
        raise ValueError('海区必须对应唯一省份')
    return dict(key=key, region_id=int(number), province=match[1])


def _sea_code(gate, sea):
    region = f"GetStateRegion({atom(sea['key'])})."
    lookup = _row('region', and_(gate, region+'IsValid'), 'ToString_int32('+region+'GetID)')
    node = 'SeaNodeMarker.GetProvince.'
    source = 'GetSelectedFleetsPotentialAndPossibleMissions'
    hit = and_(gate, node+'GetStateRegion.IsValid',
               eq('ToString_int32('+node+'GetStateRegion.GetID)', str(sea['region_id'])))
    body = _row('node', hit, 'ToString_int32('+node+'GetStateRegion.GetID)', node+'GetID',
                'ToString_int32('+node+'GetIndex)', _size(source))
    exact = and_(hit, eq(node+'GetID', sea['province']))
    body += _row('new_mission', exact, _bits(node+'WouldSelectNewMissionForSelectedFleets',
                                            node+'WouldAddSeaRegionToSelectedFleetMissions',
                                            node+'WouldRemoveSeaRegionFromSelectedFleetMissions',
                                            node+'WouldCancelSelectedFleetMissions'))
    cmd = node+'AssignSelectedFleetsToNewMissionInRegion(NavalMissionType.Self)'
    mission = _row('mission', exact, INDEX, 'NavalMissionType.GetNameNoFormatting',
                   _bits('IsValid('+cmd+')', 'ShouldAskConfirmation('+cmd+')'), 'GetDesc('+cmd+')')
    return lookup, {MARKERS: _patch(MARKERS, 'datacontext = "[SeaNodeMarker]"', body + model(source, mission))}


def _read_sea(rows, sea):
    info = dict(region_lookup=rows['region'] == [[str(sea['region_id'])]], missions=[])
    if not rows['node']:
        return dict(info, gap='未取得指定海区的 SeaNodeMarker.GetProvince 运行时对象，静态省份键不足以预演任务')
    (rid, province, index, size), = rows['node']
    if (int(rid), province) != (sea['region_id'], sea['province']):
        return dict(info, gap='地图标记的海区 ID 或省份键不匹配', observed_province=province)
    (flags,), = rows['new_mission']
    new, add, remove, cancel = _flags(flags, 4)
    info.update(province_index=int(index), select_new=new, add=add, remove=remove, cancel=cancel)
    if len(rows['mission']) != int(size) or {r[0] for r in rows['mission']} != {str(i) for i in range(int(size))}:
        raise ValueError('舰队任务候选不完整')
    for i, name, bits, *desc in sorted(rows['mission'], key=lambda r: int(r[0])):
        valid, confirm = _flags(bits, 2)
        info['missions'].append(dict(index=int(i), name=name, valid=valid, confirmation=confirm,
                                     description='|'.join(desc)))
    return info


def preview(b, tag, date, *, army=None, front=None, fleet=None, sea=None, planner=False):
    """No arguments lists IDs. Planner observes an existing popup. Other modes restore selection."""
    army, front, fleet = (_id(str(i)) if i is not None else None for i in (army, front, fleet))
    if (front and not army) or ((fleet is None) != (sea is None)) or fleet and (army or planner):
        raise ValueError('请指定军团及可选战线，或单独指定舰队与海区')
    y, m, d = map(int, date.split('.'))
    Date(y, m, d)
    if not 1836 <= y <= 1937 or date != f'{y}.{m}.{d}':
        raise ValueError('预演日期应为年.月.日，例如 1839.1.2')
    gate = and_(local(tag, y, m), eq('GetPlayer.GetTagName', tag),
                eq('TimeKeeper.GetCurrentDate.GetString', f'{m}月 {d}, {y}'))
    region = sea_region(sea) if fleet else None

    def read(extra='', panels=None):
        lines = b.run(context(actor(tag), _roster(gate) + extra), guard=gate, delay=.78, panels=panels)
        rows = _rows(lines)
        return _read_roster(rows), rows

    before, evidence = read(panels=_planner_code(gate) if planner else None)
    result = dict(tag=tag, date=date, submitted=False, before=before)
    if front and front not in before['fronts']:
        raise ValueError('指定战线不在本席参战列表中')
    if planner:
        return dict(result, planner=_read_planner(evidence, before, army, front))
    if army is None and fleet is None:
        return result
    kind, ident = ('army', army) if army else ('fleet', fleet)
    unit = before['units'].get(ident)
    if not unit or unit['kind'] != kind or not unit['available']:
        raise ValueError('需要本席可派遣的空闲已动员陆军或尚无任务的舰队')
    if before['interaction'] or before['selected'] or before['checked']:
        raise ValueError('已有选中、勾选或地图交互，未改变现场')
    gate = and_(gate, eq('GetPlayer.GetIDString', before['seat']))
    selected = _selected(kind, ident)
    available = and_(IDLE, _available(kind))
    result['observations'] = []

    def change(action, condition):
        _change(b, tag, gate, kind, ident, action, condition)

    def selection(snap):
        return {k: snap[k] for k in ('selected', 'checked', 'global_id', 'interaction',
                                     'selected_count', 'selected_fleet_count')}

    def observe(chosen, marked=None, code=('', None)):
        snap, rows = read(*code)
        expected = [ident] if chosen else []
        if (snap['selected'] != expected or snap['checked'] not in ([], [ident])
                or marked is not None and bool(snap['checked']) != marked
                or snap['units'].get(ident) != unit or snap['seat'] != before['seat']
                or front and snap['fronts'].get(front) != before['fronts'][front]):
            raise ValueError('选中、勾选、编制或参战信息与预演不符')
        obs = selection(snap)
        result['observations'].append(obs)
        return obs, rows

    opened = False
    try:
        if fleet:
            result['sea'] = region
            change('Check', and_(available, NONE, 'Not(MilitaryFormation.IsChecked)'))
            obs, rows = observe(False, True, _sea_code(and_(gate, NONE, IDLE), region))
            obs['sea'] = _read_sea(rows, region)
            change('ToggleChecked', and_(IDLE, NONE, MF+'IsChecked'))
            observe(False, False)
        change('Select', and_(available, NONE, 'Not(MilitaryFormation.IsChecked)'))
        obs, _ = observe(True)
        if fleet:
            for marked in (False, True):
                if bool(obs['checked']) != marked:
                    change('Check' if marked else 'ToggleChecked', and_(available, selected,
                           'Not(MilitaryFormation.IsChecked)' if marked else MF+'IsChecked'))
                exact = and_(gate, selected, IDLE, 'Not('+SEL+'HasNavalMission)',
                             SEL+'IsChecked' if marked else 'Not('+SEL+'IsChecked)')
                obs, rows = observe(True, marked, _sea_code(exact, region))
                obs['sea'] = _read_sea(rows, region)
        if front:
            route = _route_code(and_(gate, selected), front, before['fronts'][front])
            opened = True
            change('OnDeployToFrontClicked', and_(available, selected, MF+'IsSelected'))
            _, rows = observe(True, bool(obs['checked']), route)
            result['route'] = _read_route(rows, front)
    finally:
        try:
            if opened:
                # Close only our exact deploy list, never another interaction that replaced it.
                close = state('nav_close', and_(gate, selected, 'PdxGuiWidget.IsVisible', *INTERACTIONS[:2]),
                              ['MapListPanelManager.CloseCurrentPanel', 'MapListPanelManager.ResetActiveMapInteraction'])
                b.run('', guard=gate, report=False, panels={LIST: _patch(LIST, DEPLOY, close)})
        finally:
            change('Deselect', and_(selected, MF+'IsSelected'))
            change('ToggleChecked', and_(NONE, MF+'IsChecked'))
            after, _ = read()
            if after != before:
                raise RuntimeError('预演结束后编制、选择、地图交互或战线未恢复，需核对现场')
            result.update(restored=True, after=selection(after))
    return result
