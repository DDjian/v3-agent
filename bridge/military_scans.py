"""Read-only scans and parsers for the military control group.

Pure string builders and row parsers: no game I/O lives here.  ``military_controls``
runs one paused batch per seat from these pieces, and every execute path reads its
before/after evidence through the same parser.
"""
from __future__ import annotations

from .actions import eq, fixed_int, local
from .engine import actor, and_, atom, context, emit, model, state

MF = 'MilitaryFormation.'
NM = 'NavalMissionType.'


# --- literal builders (binary Concatenate plus Concatenate3/4 already exist) ---

def _concat(parts):
    if len(parts) == 1:
        return parts[0]
    if len(parts) == 2:
        return 'Concatenate(' + parts[0] + ',' + parts[1] + ')'
    if len(parts) <= 4:
        return 'Concatenate' + str(len(parts)) + '(' + ','.join(parts) + ')'
    mid = len(parts) // 2
    return 'Concatenate(' + _concat(parts[:mid]) + ',' + _concat(parts[mid:]) + ')'


def cat(*parts):
    args = []
    for i, part in enumerate(parts):
        if i:
            args.append("'|'")
        args.append(part)
    return _concat(args)


def S(expr):
    return "Select_CString(" + expr + ",'1','0')"


def pick(cond, expr):
    return 'Select_CString(' + cond + ',' + expr + ",'-')"


def milli(expr):
    return ('ToString_int32(FixedPointToInt(Multiply_CFixedPoint(' + expr +
            ",'(CFixedPoint)1000')))")


def gate(tag, date):
    """Paused, this seat is the local player, and the exact calendar day."""
    y, m, d = map(int, date.split('.'))
    return and_(local(tag, y, m), eq('GetPlayer.GetTagName', tag),
                eq('TimeKeeper.GetCurrentDate.GetString', f'{m}月 {d}, {y}'))


# --- shared field lists ---

def army_fields():
    cur = MF + 'GetCurrentFront.'
    tgt = MF + 'GetTargetFront.'
    return [
        MF + 'GetIDString', MF + 'GetNameNoFormatting',
        _concat([S(MF + 'IsMobilized'), S(MF + 'CanDeployToFront'), S(MF + 'IsTraveling'),
                 S(MF + 'IsAwaitingTransport'), S(MF + 'IsBeingTransported'),
                 S(MF + 'HasCommander'), S(MF + 'HasRaisedConscripts'),
                 S('IsValid(' + MF + 'RaiseConscripts)'), S('IsValid(' + MF + 'Disband)'),
                 S('ShouldAskConfirmation(' + MF + 'Disband)')]),
        pick(cur + 'IsValid', 'ToString_uint32(' + cur + 'GetID)'),
        pick(cur + 'IsValid', cur + 'GetNameNoFormatting'),
        pick(tgt + 'IsValid', 'ToString_uint32(' + tgt + 'GetID)'),
        pick(tgt + 'IsValid', tgt + 'GetNameNoFormatting'),
        pick(MF + 'IsTraveling', 'ToString_int32(' + MF + 'GetTravelDaysLeft)'),
        'ToString_int32(' + MF + 'GetNumRegulars)',
        'ToString_int32(' + MF + 'GetNumConscripts)',
        S(MF + 'CanAnyUnitBeUpgraded'),
    ]


def fleet_fields():
    return [
        MF + 'GetIDString', MF + 'GetNameNoFormatting',
        _concat([S(MF + 'HasNavalMission'), S(MF + 'HasTransportMission'), S(MF + 'IsTraveling'),
                 S(MF + 'IsBeingTransported'), S(MF + 'IsAwaitingTransport'), S(MF + 'IsSelected'),
                 S(MF + 'IsRecalledForRepairs'), S('IsValid(' + MF + 'RemoveNavalMission)'),
                 S('IsValid(' + MF + 'RecallForRepairs)'), S('IsValid(' + MF + 'Disband)'),
                 S('ShouldAskConfirmation(' + MF + 'Disband)'), S(MF + 'HasCommander')]),
        pick(MF + 'HasNavalMission', MF + 'GetNavalMission.GetType.GetNameNoFormatting'),
        pick(MF + 'HasNavalMission', 'ToString_int32(' + MF + 'GetNavalMission.GetNumSeaRegions)'),
        pick(MF + 'HasNavalMission', 'ToString_int32(' + MF + 'GetNavalMission.GetMaxSeaRegions)'),
        pick(MF + 'IsTraveling', 'ToString_int32(' + MF + 'GetTravelDaysLeft)'),
        'ToString_int32(' + MF + 'GetNumShips)',
        S(MF + 'ReplacesLostShips'), S('IsValid(' + MF + 'ToggleReplaceLostShips)'),
    ]


def head_body(g):
    return state('mso_head', g, [emit('mso_head|', cat(
        'GetPlayer.GetTagName', 'TimeKeeper.GetCurrentDate.GetString',
        'ToString_int32(TimeKeeper.GetGameSpeed)', S('TimeKeeper.IsPaused'),
        'ToString_int32(Country.GetNumBattalions)', 'ToString_int32(Country.GetNumShips)',
        S('Country.IsAtWar'), milli('Country.GetMobilizationRatio'),
        S('IsValid(Country.MobilizeAllArmies)'), S('IsValid(Country.DemobilizeAllArmies)')))], .08)


def _invasion_fields():
    return [
        'War.GetNameNoFormatting', 'Invasion.GetName',
        'Invasion.GetInvaderCountry.GetNameNoFormatting',
        'Invasion.GetInvadedCountry.GetNameNoFormatting',
        'Invasion.GetTargetState.GetNameNoFormatting',
        milli('Invasion.GetProgress'),
        'ToString_int32(Invasion.GetPreparationDaysLeftRaw)',
        _concat([S('Invasion.HasEnded'), S('Invasion.IsOnInvaderSide(Country.Self)'),
                 S('Invasion.IsValid')]),
    ]


def invasion_defense_body(g):
    """Defensive eligibility with both MilitaryFormation and Invasion in scope."""
    body = ''
    for formations, key, command in (
            ('GetMilitaryFormationsArmy', 'mso_wda', 'DeployArmyToDefend'),
            ('GetMilitaryFormationsFleet', 'mso_wdf', 'DeployFleetToDefend')):
        row = state(key, g, [emit(key + '|', cat(
            MF + 'GetIDString', *_invasion_fields(),
            S('IsValid(Invasion.' + command + '(' + MF + 'Self))')))], .12)
        body += model('AccessPlayer.' + formations, row)
    return body


def overview_body(g):
    """Armies, fleets (+ mission regions/types), wars, fronts, battles, invasions."""
    body = model('Country.GetMilitaryFormationsArmy',
                 state('mso_a', g, [emit('mso_a|', cat(*army_fields()))], .12))
    fleet = state('mso_f', g, [emit('mso_f|', cat(*fleet_fields()))], .12)
    fleet += model('MilitaryFormation.GetNavalMissionSeaRegions',
                   state('mso_fr', g, [emit('mso_fr|', cat(
                       MF + 'GetIDString', 'StateRegion.GetNameNoFormatting'))], .1))
    fleet += model('MilitaryFormation.GetPotentialMissionsTypes',
                   state('mso_ft', g, [emit('mso_ft|', cat(
                       MF + 'GetIDString', NM + 'GetNameNoFormatting',
                       S('IsValid(' + MF + 'CreateNavalMission(NavalMissionType.AccessSelf))'),
                       S('IsValid(' + MF + 'CreateNavalMissionWithPreviousArea(NavalMissionType.AccessSelf))')))], .1))
    body += model('Country.GetMilitaryFormationsFleet', fleet)
    war = state('mso_w', g, [emit('mso_w|', cat(
        'War.GetNameNoFormatting', fixed_int('War.GetWarSupport(Country.Self)'),
        'War.GetStartDate', 'ToString_int32(GetDataModelSize(War.AccessFronts))',
        'ToString_int32(GetDataModelSize(War.GetInvasions))'))], .12)
    front = state('mso_wf', g, [emit('mso_wf|', cat(
        'War.GetNameNoFormatting', 'ToString_uint32(Front.GetID)', 'Front.GetNameNoFormatting',
        'ToString_int32(Front.GetPlayerAdvantageRaw)',
        'ToString_int32(Front.GetPlayerSideNumUnitsAtFront)',
        'ToString_int32(Front.GetPlayerSideNumUnitsTraveling)'))], .12)
    invasion = state('mso_wi', g, [emit('mso_wi|', cat(
        *_invasion_fields(),
        'ToString_int32(Invasion.GetNumDefendingArmies)',
        'ToString_int32(Invasion.GetNumInvadingArmies)'))], .12)
    body += model('Country.AccessWars', war + model('War.AccessFronts', front) +
                  model('War.GetInvasions', invasion + invasion_defense_body(g)))
    battle = state('mso_b', g, [emit('mso_b|', cat(
        'War.GetNameNoFormatting', 'Battle.GetName', 'Battle.GetWinner.GetNameNoFormatting',
        'Battle.GetAttacker.GetNameNoFormatting', 'Battle.GetDefender.GetNameNoFormatting',
        fixed_int('Battle.GetAttackerTotalDead'), fixed_int('Battle.GetAttackerTotalWounded'),
        fixed_int('Battle.GetDefenderTotalDead'), fixed_int('Battle.GetDefenderTotalWounded'),
        'Battle.GetDateDesc'))], .14)
    body += model('Country.AccessWars', model('War.GetEndedBattles', battle))
    return body


def officers_body(g):
    """Assigned/unassigned generals & admirals, offers, and recruit pairings."""
    blocks = []
    for source, key in (('GetAssignedGenerals', 'ag'), ('GetAssignedAdmirals', 'aa'),
                        ('GetUnassignedGenerals', 'ug'), ('GetUnassignedAdmirals', 'ua'),
                        ('AccessGeneralsOffer', 'go'), ('AccessAdmiralsOffer', 'ao')):
        row = state('mso_' + key, g, [emit('mso_' + key + '|', cat(
            'Character.GetIDString', 'Character.GetFullNameNoFormatting',
            _concat([S('Character.IsGeneral'), S('Character.IsAdmiral'),
                     S('Character.HasMilitaryFormation')]),
            pick('Character.HasMilitaryFormation', 'Character.GetMilitaryFormation.GetIDString'),
            pick('Character.HasMilitaryFormation', 'Character.GetMilitaryFormation.GetNameNoFormatting'),
            S('IsValid(Character.GetPromoteCommand)'),
            S('IsValid(Character.UnassignFromFormation)'),
            S('IsValid(Character.GetRecruitCommandNoFormation)'),
            'ToString_int32(Character.GetCommandLimitRaw)',
            'Character.GetRankTitle'))], .1)
        blocks.append(model('Country.' + source, row))
    for source, key, form in (('AccessGeneralsOffer', 'grp', 'GetMilitaryFormationsArmy'),
                              ('AccessAdmiralsOffer', 'arp', 'GetMilitaryFormationsFleet')):
        pair = model('Character.AccessCountry.' + form,
                     state('mso_' + key, g, [emit('mso_' + key + '|', cat(
                         'Character.GetIDString', MF + 'GetIDString', MF + 'GetNameNoFormatting',
                         S('IsValid(Character.GetRecruitCommand(MilitaryFormation.Self))')))], .1))
        blocks.append(model('Country.' + source, pair))
    return ''.join(blocks)


def army_unit_scan(g):
    group = state('mso_ugp', g, [emit('mso_ugp|', cat(
        MF + 'GetIDString', 'CombatUnitGroup.GetIDString', 'CombatUnitGroup.GetName',
        S('IsValid(' + MF + 'GetUpgradeUnitGroupCommand(CombatUnitGroup.Self))'),
        pick(MF + 'HasSelectedUnitTypeForGroup(CombatUnitGroup.Self)',
             MF + 'GetSelectedUnitTypeForGroup(CombatUnitGroup.Self).GetNameNoFormatting')))], .12)
    unit = state('mso_au', g, [emit('mso_au|', cat(
        MF + 'GetIDString', 'CombatUnitGroup.GetIDString', 'CombatUnitGroup.GetName',
        'CombatUnitType.GetNameNoFormatting',
        S('IsValid(' + MF + 'GetSetDefaultUnitTypeCommand(CombatUnitType.Self))'),
        S('IsValid(' + MF + 'GetDisbandUnitTypeRegularCommand(CombatUnitType.Self))'),
        S('IsValid(' + MF + 'GetDisbandUnitTypeConscriptCommand(CombatUnitType.Self))'),
        S('IsValid(' + MF + 'GetUpgradeRegularUnitTypeCommand(CombatUnitType.Self))'),
        S('IsValid(' + MF + 'GetUpgradeConscriptUnitTypeCommand(CombatUnitType.Self))'),
        'ToString_int32(' + MF + 'GetNumRegularCombatUnitsOfType(CombatUnitType.Self))',
        'ToString_int32(' + MF + 'GetNumConscriptsCombatUnitsOfType(CombatUnitType.Self))',
        S(MF + 'IsRegularUnitTypeUpgrading(CombatUnitType.Self)'),
        S(MF + 'IsConscriptUnitTypeUpgrading(CombatUnitType.Self)'),
        'ToString_int32(' + MF + 'GetNumExpectedRegularCombatUnitsOfType(CombatUnitType.Self))',
        'ToString_int32(' + MF + 'GetNumExpectedConscriptsCombatUnitsOfType(CombatUnitType.Self))'))], .12)
    return model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetEligibleGroups', group +
                       model('MilitaryFormation.GetEligibleTypesByGroup(CombatUnitGroup.Self)', unit)))


def mobilization_body(g):
    option = state('mso_mo', g, [emit('mso_mo|', cat(
        MF + 'GetIDString', 'MobilizationOptionGroup.GetNameNoFormatting',
        'MobilizationOption.GetNameNoFormatting',
        S('MobilizationOption.IsActivated(MilitaryFormation.AccessSelf)'),
        S('IsValid(MobilizationOption.Toggle(MilitaryFormation.AccessSelf))'),
        S('ShouldAskConfirmation(MobilizationOption.Toggle(MilitaryFormation.AccessSelf))')))], .1)
    group = state('mso_mg', g, [emit('mso_mg|', cat(
        MF + 'GetIDString', 'MobilizationOptionGroup.GetNameNoFormatting'))], .1)
    return model('Country.GetMilitaryFormationsArmy',
                 model('GetMobilizationOptionGroups',
                       group + model('MobilizationOptionGroup.GetMobilizationOptions', option)))


def supply_priority_body(g):
    body = ''
    for level in ('low', 'medium', 'high'):
        ok = S('IsValid(' + MF + "SelectSupplyPriority('" + level + "'))")
        body += state('mso_sp_' + level, g, [emit('mso_sp|', cat(
            MF + 'GetIDString', atom(level),
            S(MF + "IsSupplyPrioritySelected('" + level + "')"), ok))], .1)
    return model('Country.GetMilitaryFormationsArmy', body)


def borrow_body(g):
    setting = state('mso_bs', g, [emit('mso_bs|', cat(
        MF + 'GetIDString', 'MilitaryFormationBorrowSetting.GetName',
        S('MilitaryFormationBorrowSetting.IsSelected'),
        S('IsValid(MilitaryFormationBorrowSetting.GetBorrowingCommand)')))], .1)
    return model('Country.GetMilitaryFormationsArmy',
                 model('MilitaryFormation.GetBorrowSettings', setting))


def shipyard_body(g):
    tpl = state('mso_st', g, [emit('mso_st|', cat(
        'ShipTemplate.GetNameNoFormatting',
        S('IsValid(ShipTemplate.QueueConstruction)'),
        S('ShouldAskConfirmation(ShipTemplate.QueueConstruction)'),
        S('IsValid(ShipTemplate.SetAsDefaultForCountry)'),
        atom('0'),
        S('ShipTemplate.IsCustom')))], .1)
    cons_expr = cat(
        'ToString_int32(ShipConstruction.GetIndex)',
        'ToString_int32(ShipConstruction.GetPlaceInQueue)',
        milli('ShipConstruction.GetProgress'), S('ShipConstruction.IsRepair'),
        S('ShipConstruction.IsRetrofit'), 'ShipConstruction.GetShipTemplate.GetNameNoFormatting',
        pick('ShipConstruction.GetFleet.IsValid',
             'ShipConstruction.GetFleet.GetNameNoFormatting'),
        S('IsValid(ShipConstruction.Cancel)'), S('IsValid(ShipConstruction.MoveUp)'),
        S('IsValid(ShipConstruction.MoveDown)'), S('IsValid(ShipConstruction.MoveToTop)'),
        S('IsValid(ShipConstruction.MoveToBottom)'),
        pick('ShipConstruction.GetFleet.IsValid', 'ShipConstruction.GetFleet.GetIDString'))
    all_cons = state('mso_sc', g, [emit('mso_sc|', cons_expr)], .1)
    fleet_cons = state('mso_scf', g, [emit('mso_scf|', cons_expr)], .1)
    body = model('Country.GetShipList.GetShipTemplates', tpl)
    # The country ShipList includes unassigned/default-fleet orders; the per-fleet list is
    # also read because fleet-assigned constructions are authoritative there. Deduplicate.
    body += model('Country.GetShipList.GetShipConstructions', all_cons)
    body += model('Country.GetMilitaryFormationsFleet',
                  model('MilitaryFormation.GetShipList.GetShipConstructions', fleet_cons))
    body += state('mso_sy', g, [emit('mso_sy|', cat(
        S('Country.IsShipConstructionPaused'), S('Country.HasShipConstructionQueued'),
        'ToString_int32(Country.GetNumSupplyShips)',
        'ToString_int32(Country.GetNumAvailableSupplyShips)',
        'ToString_int32(Country.GetNumRequiredSupplyShips)',
        S('IsValid(Country.PauseShipConstruction)'), S('IsValid(Country.ResumeShipConstruction)'),
        S('IsValid(Country.SetSupplyShipConstructionLevelVeryLow)'),
        S('IsValid(Country.SetSupplyShipConstructionLevelLow)'),
        S('IsValid(Country.SetSupplyShipConstructionLevelMedium)'),
        S('IsValid(Country.SetSupplyShipConstructionLevelHigh)'),
        S('IsValid(Country.SetSupplyShipConstructionLevelVeryHigh)'),
        pick('Country.HasDefaultConstructionFleet', 'Country.GetDefaultConstructionFleet.GetIDString'),
        pick('Country.HasDefaultConstructionFleet', 'Country.GetDefaultConstructionFleet.GetNameNoFormatting')))], .1)
    # Ship templates x fleets: QueueConstructionForFleet(MilitaryFormation.Self).
    xf = state('mso_sf', g, [emit('mso_sf|', cat(
        'ShipTemplate.GetNameNoFormatting', MF + 'GetIDString',
        S('IsValid(ShipTemplate.QueueConstructionForFleet(MilitaryFormation.Self))')))], .1)
    body += model('Country.GetShipList.GetShipTemplates',
                  model('Country.GetMilitaryFormationsFleet', xf))
    return body


def fleet_ships_body(g):
    ship = state('mso_sh', g, [emit('mso_sh|', cat(
        MF + 'GetIDString', 'Ship.GetNameNoFormatting',
        _concat([S('Ship.IsFlagship'), S('Ship.CanBeFlagship'), S('Ship.IsToRetrofit'),
                 S('Ship.HasFlagshipSignalFlags')]),
        S('IsValid(Ship.AssignAsFlagship)'), S('IsValid(Ship.UnassignAsFlagship)'),
        S('IsValid(Ship.Repair)'), S('IsValid(Ship.Decommission)'),
        S('IsValid(Ship.Retrofit)'), S('IsValid(Ship.CancelRetrofit)'),
        atom('0')))], .1)
    return model('Country.GetMilitaryFormationsFleet',
                 model(MF + 'GetShipList.GetShips', ship))


# --- parsers ---

def _rows(lines):
    out = {}
    for line in lines:
        key, sep, rest = line.partition('|')
        if not sep:
            continue
        out.setdefault(key, []).append(rest.split('|'))
    return out


def _flags(text, n):
    return [c == '1' for c in text] if len(text) == n and set(text) <= {'0', '1'} else None


def _int(text, default=None):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def _ident(text):
    return text if text and text != '-' else None


def parse(lines):
    r = _rows(lines)
    out = {'armies': [], 'fleets': [], 'mission_types': {}, 'mission_regions': {},
           'wars': [], 'fronts': [], 'battles': [], 'invasions': [],
           'officers': {'assigned_generals': [], 'assigned_admirals': [],
                        'unassigned_generals': [], 'unassigned_admirals': [],
                        'generals_offer': [], 'admirals_offer': [], 'recruit_pairs': []},
           'groups': [], 'units': [], 'mobilization': [], 'supply': [], 'borrow': [],
           'shipyard': {'templates': [], 'constructions': [], 'state': {}, 'fleet_queue': []},
           'ships': {}, 'head': {}, 'errors': []}

    head = r.get('mso_head', [])
    if len(head) == 1 and len(head[0]) == 10:
        p = head[0]
        out['head'] = {'tag': p[0], 'date': p[1], 'speed': _int(p[2]),
                       'paused': p[3] == '1', 'battalions': _int(p[4], 0),
                       'ships': _int(p[5], 0), 'at_war': p[6] == '1',
                       'mobilization_milli': _int(p[7], 0),
                       'can_mob_all': p[8] == '1', 'can_demob_all': p[9] == '1'}
    elif head:
        out['errors'].append('head row')

    for row in r.get('mso_a', []):
        if len(row) != 11:
            out['errors'].append('army row'); continue
        flags = _flags(row[2], 10)
        if not flags:
            out['errors'].append('army flags'); continue
        out['armies'].append({
            'id': row[0], 'name': row[1], 'mobilized': flags[0], 'can_deploy': flags[1],
            'traveling': flags[2], 'awaiting_transport': flags[3],
            'being_transported': flags[4], 'has_commander': flags[5],
            'has_raised_conscripts': flags[6], 'can_raise_conscripts': flags[7],
            'can_disband': flags[8], 'disband_asks': flags[9],
            'current_front': {'id': row[3], 'name': row[4]} if _ident(row[3]) else None,
            'target_front': {'id': row[5], 'name': row[6]} if _ident(row[5]) else None,
            'travel_days_left': _int(row[7]), 'regulars': _int(row[8], 0),
            'conscripts': _int(row[9], 0), 'can_upgrade': row[10] == '1'})

    for row in r.get('mso_f', []):
        if len(row) != 10:
            out['errors'].append('fleet row'); continue
        flags = _flags(row[2], 12)
        if not flags:
            out['errors'].append('fleet flags'); continue
        out['fleets'].append({
            'id': row[0], 'name': row[1], 'has_mission': flags[0], 'has_transport': flags[1],
            'traveling': flags[2], 'being_transported': flags[3], 'awaiting_transport': flags[4],
            'selected': flags[5], 'recalled_for_repairs': flags[6],
            'can_remove_mission': flags[7], 'can_recall': flags[8],
            'can_disband': flags[9], 'disband_asks': flags[10], 'has_commander': flags[11],
            'mission_type': _ident(row[3]), 'num_sea_regions': _int(row[4]),
            'max_sea_regions': _int(row[5]), 'travel_days_left': _int(row[6]),
            'ships': _int(row[7], 0), 'replaces_lost': row[8] == '1',
            'can_replace_lost': row[9] == '1'})
    for row in r.get('mso_fr', []):
        if len(row) == 2:
            out['mission_regions'].setdefault(row[0], []).append(row[1])
    for row in r.get('mso_ft', []):
        if len(row) == 4:
            out['mission_types'].setdefault(row[0], {})[row[1]] = {
                'create': row[2] == '1', 'change': row[3] == '1'}

    for row in r.get('mso_w', []):
        if len(row) == 5:
            out['wars'].append({'name': row[0], 'support': _int(row[1]), 'start': row[2],
                                'fronts': _int(row[3], 0), 'invasions': _int(row[4], 0)})
    for row in r.get('mso_wf', []):
        if len(row) == 6:
            out['fronts'].append({'war': row[0], 'id': row[1], 'name': row[2],
                                  'advantage': _int(row[3]), 'units_at_front': _int(row[4]),
                                  'units_traveling': _int(row[5])})
    for row in r.get('mso_b', []):
        if len(row) == 10:
            out['battles'].append({'war': row[0], 'name': row[1], 'winner': row[2],
                                   'attacker': row[3], 'defender': row[4],
                                   'attacker_dead': _int(row[5], 0),
                                   'attacker_wounded': _int(row[6], 0),
                                   'defender_dead': _int(row[7], 0),
                                   'defender_wounded': _int(row[8], 0), 'date': row[9]})
    # Join the two eligibility lists to the invasion within this paused read.
    def eligible(prefix):
        return {tuple(row[1:9]) for row in r.get(prefix, [])
                if len(row) == 10 and row[9] == '1'}

    army_defense, fleet_defense = eligible('mso_wda'), eligible('mso_wdf')
    for row in r.get('mso_wi', []):
        if len(row) != 10:
            continue
        flags = _flags(row[7], 3) or _flags(row[7], 5)
        if not flags:
            continue
        key = tuple(row[:8])
        can_army = flags[3] if len(flags) == 5 else key in army_defense
        can_fleet = flags[4] if len(flags) == 5 else key in fleet_defense
        out['invasions'].append({
            'war': row[0], 'name': row[1], 'invader': row[2], 'invaded': row[3],
            'target_state': row[4], 'progress_milli': _int(row[5], 0),
            'prep_days': _int(row[6]), 'ended': flags[0],
            'on_invader_side': flags[1], 'valid': flags[2],
            'can_defend_army': can_army, 'can_defend_fleet': can_fleet,
            'defending_armies': _int(row[8], 0), 'invading_armies': _int(row[9], 0)})

    keymap = {'mso_ag': 'assigned_generals', 'mso_aa': 'assigned_admirals',
              'mso_ug': 'unassigned_generals', 'mso_ua': 'unassigned_admirals',
              'mso_go': 'generals_offer', 'mso_ao': 'admirals_offer'}
    for key, dest in keymap.items():
        for row in r.get(key, []):
            if len(row) != 10:
                out['errors'].append(key + ' row'); continue
            flags = _flags(row[2], 3)
            if not flags:
                continue
            out['officers'][dest].append({
                'id': row[0], 'name': row[1], 'is_general': flags[0], 'is_admiral': flags[1],
                'has_formation': flags[2], 'formation_id': _ident(row[3]),
                'formation_name': row[4], 'promotable': row[5] == '1',
                'unassignable': row[6] == '1', 'reserve_recruitable': row[7] == '1',
                'command_limit': _int(row[8], 0), 'rank': row[9]})
    for key in ('mso_grp', 'mso_arp'):
        for row in r.get(key, []):
            if len(row) == 4:
                out['officers']['recruit_pairs'].append({
                    'character': row[0], 'formation': row[1], 'formation_name': row[2],
                    'valid': row[3] == '1',
                    'service': 'army' if key == 'mso_grp' else 'navy'})

    for row in r.get('mso_ugp', []):
        if len(row) == 5:
            out['groups'].append({'army': row[0], 'group': row[1], 'group_name': row[2],
                                  'can_upgrade': row[3] == '1',
                                  'selected_unit': _ident(row[4])})
    for row in r.get('mso_au', []):
        if len(row) == 15:
            out['units'].append({
                'army': row[0], 'group': row[1], 'group_name': row[2], 'unit_type': row[3],
                'can_set_default': row[4] == '1', 'can_disband_regular': row[5] == '1',
                'can_disband_conscript': row[6] == '1', 'can_upgrade_regular': row[7] == '1',
                'can_upgrade_conscript': row[8] == '1', 'regulars': _int(row[9], 0),
                'conscripts': _int(row[10], 0), 'upgrading_regular': row[11] == '1',
                'upgrading_conscript': row[12] == '1',
                'expected_regulars': _int(row[13], 0), 'expected_conscripts': _int(row[14], 0)})

    for row in r.get('mso_mo', []):
        if len(row) == 6:
            out['mobilization'].append({
                'army': row[0], 'group': row[1], 'option': row[2], 'activated': row[3] == '1',
                'can_toggle': row[4] == '1', 'ask_confirmation': row[5] == '1'})
    for row in r.get('mso_sp', []):
        if len(row) == 4:
            out['supply'].append({'army': row[0], 'level': row[1], 'selected': row[2] == '1',
                                  'valid': row[3] == '1'})
    for row in r.get('mso_bs', []):
        if len(row) == 4:
            out['borrow'].append({'army': row[0], 'setting': row[1],
                                  'selected': row[2] == '1', 'valid': row[3] == '1'})

    for row in r.get('mso_st', []):
        if len(row) == 6:
            out['shipyard']['templates'].append({
                'name': row[0], 'can_queue': row[1] == '1', 'queue_confirmation': row[2] == '1',
                'can_default': row[3] == '1', 'can_default_fleet': row[4] == '1',
                'custom': row[5] == '1'})
    constructions = {}
    for row in r.get('mso_sc', []) + r.get('mso_scf', []):
        if len(row) == 13:
            item = {
                'index': _int(row[0]), 'place': _int(row[1]), 'progress_milli': _int(row[2]),
                'is_repair': row[3] == '1', 'is_retrofit': row[4] == '1', 'template': row[5],
                'fleet': row[6], 'can_cancel': row[7] == '1', 'can_move_up': row[8] == '1',
                'can_move_down': row[9] == '1', 'can_move_top': row[10] == '1',
                'can_move_bottom': row[11] == '1', 'fleet_id': _ident(row[12])}
            constructions[(item['index'], item['fleet_id'])] = item
    out['shipyard']['constructions'] = sorted(
        constructions.values(), key=lambda x: (x['place'] if x['place'] is not None else 10**9,
                                                x['index'] if x['index'] is not None else 10**9))
    for row in r.get('mso_sy', []):
        if len(row) == 14:
            out['shipyard']['state'] = {
                'paused': row[0] == '1', 'has_queued': row[1] == '1',
                'supply_ships': _int(row[2], 0), 'available_supply_ships': _int(row[3], 0),
                'required_supply_ships': _int(row[4], 0),
                'can_pause': row[5] == '1', 'can_resume': row[6] == '1',
                'levels_valid': [x == '1' for x in row[7:12]],
                'default_fleet_id': _ident(row[12]), 'default_fleet_name': row[13]}
    for row in r.get('mso_sf', []):
        if len(row) == 3:
            out['shipyard']['fleet_queue'].append(
                {'template': row[0], 'fleet': row[1], 'valid': row[2] == '1'})
    for row in r.get('mso_sh', []):
        if len(row) == 10:
            flags = _flags(row[2], 4)
            if not flags:
                continue
            out['ships'].setdefault(row[0], []).append({
                'name': row[1], 'flagship': flags[0], 'can_flagship': flags[1],
                'to_retrofit': flags[2], 'signal_flags': flags[3],
                'can_assign_flagship': row[3] == '1', 'can_unassign_flagship': row[4] == '1',
                'can_repair': row[5] == '1', 'can_decommission': row[6] == '1',
                'can_retrofit': row[7] == '1', 'can_cancel_retrofit': row[8] == '1',
                'can_change_template': row[9] == '1'})
    return out


def read(b, tag, date):
    """One paused batch covering every military scan section for this seat."""
    g = gate(tag, date)
    body = (head_body(g) + overview_body(g) + officers_body(g) + army_unit_scan(g)
            + mobilization_body(g) + supply_priority_body(g) + borrow_body(g)
            + shipyard_body(g) + fleet_ships_body(g))
    rows = b.run(context(actor(tag), body), guard=g, delay=1.2, timeout=30)
    return parse(rows)
