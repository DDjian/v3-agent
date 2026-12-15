"""Display labels only. Unknown game keys stay verbatim in all reports."""
import json
import re

NAMES = {
    'GBR':'英国', 'FRA':'法国', 'PRU':'普鲁士', 'AUS':'奥地利', 'RUS':'俄国', 'USA':'美国',
    'SPA':'西班牙', 'SPC':'卡洛斯派西班牙', 'TUR':'奥斯曼', 'NET':'荷兰', 'BEL':'比利时',
    'JAP':'日本', 'CHI':'大清', 'SWE':'瑞典', 'SIC':'两西西里', 'POR':'葡萄牙', 'EGY':'埃及',
    'BRZ':'巴西', 'PNI':'皮拉蒂尼', 'PRA':'大帕拉', 'TRI':'的黎波里塔尼亚', 'FZN':'费赞',
    'NNG':'农阿', 'WAS':'西澳大利亚', 'HER':'赫拉特', 'KAN':'坎大哈', 'PER':'波斯', 'KAB':'喀布尔',
    'KAF':'卡菲里斯坦', 'KUN':'库纳尔', 'BIC':'东印度公司', 'MEX':'墨西哥', 'TEX':'得克萨斯',
    'DEN':'丹麦', 'QNG':'大清', 'SAR':'撒丁-皮埃蒙特', 'GER':'德意志', 'ITA':'意大利',
    'first_carlist_war':'第一次卡洛斯战争', 'cabanagem_war':'卡巴纳任起义', 'ragamuffin_war':'破衫汉战争',
    'dp_revolution':'革命', 'dp_annex_war':'吞并博弈', 'dp_native_uprising':'原住民起义',
    'dp_conquer_state':'征服地区', 'dp_reduce_autonomy':'降低自治', 'dp_make_protectorate':'建立保护国',
    'dp_independence':'独立博弈', 'dp_secession':'分离运动', 'dp_return_state':'归还地区',
    'dp_unify_germany':'统一德意志', 'dp_unify_italy':'统一意大利', 'dp_humiliation':'羞辱',
    'annex_country':'吞并国家', 'revoke_all_claims':'撤销全部宣称', 'reduce_autonomy':'降低自治',
    'conquer_state':'征服地区', 'return_state':'归还地区', 'colonization_rights':'殖民权',
    'war_reparations':'战争赔款', 'make_protectorate':'建立保护国', 'transfer_subject':'转交附属国',
    'back_down':'退让', 'peace_deal':'和约', 'capitulation':'投降', 'surrender':'投降',
    'ig_armed_forces':'军队', 'ig_industrialists':'实业家', 'ig_rural_folk':'乡村民众', 'ig_intelligentsia':'知识分子',
    'ig_landowners':'地主', 'ig_devout':'虔信者', 'ig_petty_bourgeoisie':'小市民', 'ig_trade_unions':'工会',
    'law_public_schools':'公立学校', 'law_proportional_taxation':'比例税制', 'law_dedicated_police':'专职警察',
    'law_restricted_child_labor':'限制童工', 'law_no_schools':'无学校', 'law_religious_schools':'宗教学校',
    'law_census_voting':'普查选举制', 'law_wealth_voting':'财富选举制', 'law_landed_voting':'地产选举制',
    'law_universal_suffrage':'普选制', 'law_monarchy':'君主制', 'law_interventionism':'干预主义',
    'law_laissez_faire':'自由放任', 'law_free_trade':'自由贸易', 'law_per_capita_based_taxation':'人均税制',
    'law_protectionism':'保护主义', 'law_mercantilism':'重商主义', 'law_no_police':'无警察',
    'law_local_police':'地方警察', 'law_freedom_of_conscience':'信仰自由', 'law_total_separation':'完全分离',
    'institution_schools':'教育', 'institution_police':'执法', 'institution_health_system':'卫生系统',
    'institution_social_security':'社会保障', 'institution_home_affairs':'内务', 'institution_colonial_affairs':'殖民事务',
    'watertube_boiler':'水管锅炉', 'bessemer_process':'贝塞麦转炉炼钢法', 'nationalism':'民族主义',
    'fractional_distillation':'分馏', 'railways':'铁路', 'mechanical_tools':'机械工具', 'atmospheric_engine':'大气式蒸汽机',
    'debate':'辩论', 'advance':'推进', 'stall':'停滞', 'success':'成功', 'setback':'受挫',
    'tax':'税率', 'civil':'文官薪资', 'milpay':'军饷', 'law':'发起立法', 'research':'选择研究', 'reform':'改组政府',
    'institution':'机构投资', 'event':'事件', 'allow_expiry':'允许到期', 'pm':'生产方式',
    'improve':'改善关系', 'increase_relations':'改善关系', 'damage':'恶化关系', 'damage_relations':'恶化关系',
    'rivalry':'宿敌', 'embargo':'禁运', 'colonize':'殖民', 'pause_colony':'暂停殖民', 'resume_colony':'恢复殖民',
    'protectorate':'保护国', 'puppet':'傀儡国', 'vassal':'附庸', 'dominion':'自治领', 'personal_union':'共主邦联',
    'defensive_pact':'共同防御', 'alliance':'同盟', 'trade_privilege':'贸易特权', 'military_assistance':'军事援助',
    'foreign_investment_rights':'海外投资权', 'colony':'殖民地', 'tribute':'纳贡', 'tributary':'朝贡国',
    'mobilize':'动员', 'demobilize':'解除动员', 'assign':'调任', 'promote':'晋升', 'priority':'调整建造顺序',
    'decision':'决议', 'journal':'日志', 'build':'排建', 'tariff':'关税', 'very_low':'极低', 'low':'低',
    'medium':'中', 'high':'高', 'very_high':'极高', 'iron':'铁', 'steel':'钢', 'paper':'纸', 'coal':'煤',
    'tools':'工具', 'wood':'木材', 'grain':'谷物', 'fabric':'布料', 'engines':'发动机', 'glass':'玻璃',
    'food_industry':'食品厂', 'furniture_manufactory':'家具厂', 'textile_mill':'纺织厂', 'tooling_workshop':'工具厂',
    'construction_sector':'建造部门', 'iron_mine':'铁矿', 'coal_mine':'煤矿', 'logging_camp':'伐木营地',
    'steel_mill':'钢厂', 'railway':'铁路', 'port':'港口', 'paper_mill':'造纸厂', 'university':'大学',
    'government_administration':'行政机构', 'wheat_farm':'小麦农场', 'rye_farm':'黑麦农场', 'livestock_ranch':'畜牧场',
    'fishing_wharf':'渔业码头', 'vineyard':'葡萄园', 'glassworks':'玻璃厂', 'motor_industry':'动力机械厂',
    'sulfur_mine':'硫矿', 'lead_mine':'铅矿', 'copper_mine':'铜矿', 'chemical_plant':'化工厂',
    'shipyard':'造船厂', 'sugar_plantation':'甘蔗种植园', 'EAST_ANGLIA':'东盎格利亚', 'LANCASHIRE':'兰开夏',
    'HOME_COUNTIES':'伦敦周边', 'LOWLANDS':'苏格兰低地', 'LORRAINE':'洛林', 'RHINELAND':'莱茵兰',
    'ANHALT':'安哈尔特', 'BRANDENBURG':'勃兰登堡', 'EAST_PRUSSIA':'东普鲁士', 'LOWER_SILESIA':'下西里西亚',
    'DEI':'荷属东印度', 'BRU':'文莱', 'HERAT':'赫拉特', 'exempt_from_service':'免除服役',
    'ALGIERS':'阿尔及尔', 'BURGUNDY':'勃艮第', 'NORMANDY':'诺曼底', 'CHELYABINSK':'车里雅宾斯克',
    'WESTERN_AUSTRALIA':'西澳大利亚', 'RIO_GRANDE_DO_SUL':'南里奥格兰德', 'military_access':'军事通行权',
    'da_knowledge_sharing':'知识共享', 'da_evangelize':'传教', 'da_support_regime':'支持政权', 'da_overlord_grant_investment_rights':'授予投资权', 'AUVERGNE_LIMOUSIN':'奥弗涅-利穆赞', 'pm_sheep_farms':'养羊场',
    'pm_vertical_filing_cabinets':'立式文件柜', 'pm_atmospheric_engine_pump_building_iron_mine':'大气式蒸汽泵',
    'pm_no_hardwood':'停止硬木生产', 'pm_philosophy_department':'哲学系',
}
def label(x):
    if x is None:
        return '—'
    if isinstance(x, (list, dict)):
        return json.dumps(x, ensure_ascii=False, separators=(',', ':'))
    if isinstance(x, str) and re.fullmatch(r'[A-Z0-9_]+#\d+', x):
        root, number = x.split('#')
        return NAMES.get(root, root) + '（#' + number + '）'
    return NAMES.get(x, str(x))


def action_text(choice, title=None):
    k, *v = choice
    if k == 'treaty_reply':
        return {'accept': '接受草案', 'decline': '拒绝草案'}.get(v[0], '答复待核')
    if k == 'play_stance':
        return f'{v[1]}（{v[2]} → {v[3]}）表态为{v[0]}'
    if k == 'event' and len(v) >= 2:
        return f'「{title or v[0]}」选项 {v[1]} ' + (str(v[2]) if len(v) > 2 else '')
    if k == 'build' and len(v) >= 2:
        return f'排建{label(v[1])}的{label(v[0])}'
    if k == 'priority' and len(v) >= 3:
        return f'将队列第 {v[0]} 项{label(v[2])}的{label(v[1])}置顶'
    if k == 'pm' and len(v) >= 5:
        return f'{label(v[1])}的{label(v[0])}改用{label(v[4])}'
    if k == 'reform' and len(v) >= 2:
        return f'改组政府，预演合法性 {v[1]}'
    if k == 'tariff' and len(v) >= 2:
        m = re.fullmatch(r'(Import|Export)Tariffs(None|Low|High|Max)', str(v[1]))
        if m:
            return label(v[0]) + ('进口' if m[1] == 'Import' else '出口') + '关税调至' + {'None':'零','Low':'低','High':'高','Max':'最高'}[m[2]]
    verb = '停止' + label(k[5:]) if k.startswith('stop_') else label(k)
    return ' '.join([verb, *map(label, v)])
