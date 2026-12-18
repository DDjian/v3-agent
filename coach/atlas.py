"""Offline country / state / sea atlas for cabinet briefs.

Hand-curated lookup table only: no vanilla data files are copied.  Entries use
the game's real country tags and state-region keys (the ``STATE_`` prefix is
dropped for states and seas).

``modern`` is a modern geographic reference only, not a statement about 1836
sovereignty or modern administrative divisions.  ``context`` is historical
background, not a fact about this save or this game run: industry, population
and borders can differ in play.  See ``MODERN_NOTE`` and ``HISTORY_NOTE``.

    >>> lookup("约克郡", "state")[0]["key"]
    'YORKSHIRE'
    >>> sorted(glossary(brief))          # brief is a seat packet dict
    ['country', 'sea', 'state']
"""
from __future__ import annotations

import re
import unicodedata

KINDS = ("country", "state", "sea")
MODERN_NOTE = "modern 仅为现代地理参照，历史区域不是现代行政区，现代所属不代表1836年游戏主权。"
HISTORY_NOTE = "context 仅为历史背景，不代表本局存档中的产业、人口或外交状态。"

# (key, name, aliases, modern, context)
_COUNTRIES = [
    ("GBR", "大不列颠",
     ("英国", "联合王国", "不列颠", "大英帝国", "UK", "GB", "Britain", "Great Britain", "United Kingdom"),
     "今英国（大不列颠及北爱尔兰联合王国）",
     "19世纪世界头号工业与海军强国，议会君主制；英格兰只是其中一部分，不能等同于整个国家。"),
    ("ENG", "英格兰",
     ("England",),
     "今英格兰（大不列颠岛南部）",
     "与大不列颠（GBR）不同的国家标签，只能是英格兰本身。"),
    ("FRA", "法兰西",
     ("法国", "法国王国", "France"),
     "今法国（含科西嘉）",
     "西欧大国，1830年七月王朝，农业人口多，工业化次于英国。"),
    ("PRU", "普鲁士",
     ("普鲁士王国", "Prussia"),
     "今德国北部、波兰西部及加里宁格勒一带（历史疆域跨界）",
     "德意志关税同盟核心，莱茵兰工业与东北农业并存。"),
    ("AUS", "奥地利",
     ("奥地利帝国", "哈布斯堡帝国", "Austria", "Austrian Empire"),
     "今奥地利、匈牙利、捷克、斯洛伐克、克罗地亚等中欧多地（历史疆域跨界）",
     "哈布斯堡多民族帝国，欧洲保守秩序支柱。"),
    ("RUS", "俄罗斯",
     ("俄国", "俄罗斯帝国", "Russia", "Russian Empire"),
     "今俄罗斯及芬兰、东欧、高加索、中亚部分地区（历史疆域跨界）",
     "欧陆陆军与疆域第一大国，农奴制，向南向东扩张。"),
    ("TUR", "土耳其",
     ("奥斯曼", "奥斯曼帝国", "Ottoman Empire", "Turkey", "Ottomans"),
     "今土耳其及巴尔干、中东、北非部分地区（历史疆域跨界）",
     "横跨欧亚的衰落帝国，1836年面临埃及问题与边疆收缩。"),
    ("USA", "美利坚",
     ("美国", "美利坚合众国", "United States", "America"),
     "今美国本土（1836年以东部为主）",
     "西进扩张中的联邦共和国，棉花与奴隶制经济，工业起步。"),
    ("SPA", "西班牙",
     ("西班牙王国", "Spain"),
     "今西班牙（含加那利群岛）",
     "失去美洲大陆殖民地后的旧帝国，卡洛斯战争与财政危机。"),
    ("POR", "葡萄牙",
     ("葡萄牙王国", "Portugal"),
     "今葡萄牙",
     "大西洋旧帝国，在非洲和亚洲保有据点，与英国同盟。"),
    ("NET", "尼德兰",
     ("荷兰", "荷兰王国", "Netherlands", "Holland"),
     "今荷兰（含加勒比属地）",
     "莱茵河口贸易与航运国家，荷属东印度帝国。"),
    ("BEL", "比利时",
     ("比利时王国", "Belgium"),
     "今比利时",
     "1830年刚独立，煤铁与港口，重工业早发。"),
    ("DEN", "丹麦",
     ("丹麦王国", "Denmark"),
     "今丹麦（含格陵兰、法罗群岛）",
     "斯堪的纳维亚小国，海峡通行税与农业出口。"),
    ("SWE", "瑞典",
     ("瑞典王国", "Sweden"),
     "今瑞典",
     "与挪威共主邦联，铁矿与木材出口。"),
    ("SAR", "撒丁-皮埃蒙特",
     ("撒丁尼亚-皮埃蒙特", "撒丁王国", "Sardinia-Piedmont", "Sardinia", "Piedmont"),
     "今意大利西北部皮埃蒙特、萨伏依及撒丁岛（跨地区）",
     "意大利统一运动的王朝核心，阿尔卑斯山南麓强国。"),
    ("SIC", "两西西里",
     ("两西西里王国", "西西里王国", "Two Sicilies", "Sicily", "Naples"),
     "今意大利南部及西西里岛",
     "波旁统治的南意大利王国，农业为主，自由派动荡。"),
    ("PAP", "罗马",
     ("教皇国", "教宗国", "Rome", "Papal States", "Papacy"),
     "今意大利中部（拉齐奥、马尔凯等地，大致）",
     "教皇世俗领地，法国驻军保护，意大利统一的障碍。"),
    ("SWI", "瑞士",
     ("瑞士联邦", "Switzerland"),
     "今瑞士",
     "阿尔卑斯山地联邦，维也纳会议保证的中立国。"),
    ("BAV", "巴伐利亚",
     ("巴伐利亚王国", "Bavaria"),
     "今德国南部巴伐利亚州一带",
     "德意志第二大邦，天主教与农业，慕尼黑文化中心。"),
    ("SAX", "萨克森",
     ("萨克森王国", "Saxony"),
     "今德国东部萨克森州一带",
     "德意志纺织与早期工业较发达的王国。"),
    ("HAN", "汉诺威",
     ("汉诺威王国", "Hanover"),
     "今德国下萨克森州一带",
     "北德王国，1837年前与英国王室有共主联系。"),
    ("WUR", "符腾堡",
     ("符腾堡王国", "Württemberg", "Wuerttemberg"),
     "今德国西南部巴登-符腾堡州一带",
     "西南德意志邦国，农业与早期工业。"),
    ("BAD", "巴登",
     ("巴登大公国", "Baden"),
     "今德国巴登-符腾堡州西部",
     "莱茵河畔小邦，自由主义与早期工业化。"),
    ("BRZ", "巴西",
     ("巴西帝国", "Brazil"),
     "今巴西",
     "1822年独立的南美帝国，咖啡与糖出口，奴隶制。"),
    ("MEX", "墨西哥",
     ("墨西哥共和国", "Mexico"),
     "今墨西哥及中美洲北部（1836年含得克萨斯，历史范围跨界）",
     "独立后的北美共和国，得克萨斯战争与财政不稳。"),
    ("EGY", "埃及",
     ("埃及省", "Egypt", "Egyptian Eyalet"),
     "今埃及及苏丹部分地区（历史势力范围）",
     "名义属奥斯曼的穆罕默德·阿里政权，军事改革，与奥斯曼争叙利亚。"),
    ("PER", "波斯",
     ("伊朗", "波斯帝国", "Persia", "Iran"),
     "今伊朗（历史疆域含高加索边缘）",
     "卡扎尔王朝，俄英大博弈的缓冲区。"),
    ("JAP", "日本",
     ("日本国", "江户幕府", "Japan", "Edo Shogunate"),
     "今日本列岛",
     "德川幕府治下，锁国体制持续到1850年代。"),
    ("KOR", "大韩",
     ("朝鲜", "朝鲜王朝", "朝鲜国", "Korea", "Joseon"),
     "今朝鲜半岛（南北双方）",
     "李氏朝鲜，东亚朝贡体系中的王国。"),
    ("CHI", "中国",
     ("大清", "清", "清朝", "Qing", "China", "Chinese Empire"),
     "今中国本部及东北、蒙古、新疆、西藏等（历史疆域）",
     "清朝道光年间，鸦片战争前夜，人口与土地大国。"),
    ("GRE", "希腊",
     ("希腊王国", "Greece", "Kingdom of Greece"),
     "今希腊",
     "1830年独立的新王国，东方问题焦点。"),
    ("BIC", "东印度",
     ("英属印度", "东印度公司", "英属东印度公司", "East India", "British India", "East India Company", "British East India Company", "EIC"),
     "今印度、巴基斯坦、孟加拉国及缅甸等（历史范围跨界）",
     "英国东印度公司治下的南亚领地，1857年后转归王室。"),
    ("NOR", "挪威",
     ("挪威王国", "Norway"),
     "今挪威",
     "1814年后与瑞典共主邦联，海运与渔业。"),
    ("ARG", "阿根廷",
     ("阿根廷邦联", "Argentina"),
     "今阿根廷",
     "拉普拉塔地区共和国，草原牧牛与皮革出口。"),
    ("CHL", "智利",
     ("智利共和国", "Chile"),
     "今智利",
     "南美太平洋沿岸，铜矿与港口。"),
    ("BOL", "玻利维亚",
     ("玻利维亚共和国", "Bolivia"),
     "今玻利维亚及太平洋沿岸部分地区（历史疆域跨界）",
     "独立后的安第斯共和国，白银矿业，沿海领土争端。"),
    ("COL", "哥伦比亚",
     ("新格拉纳达", "哥伦比亚共和国", "Colombia", "Columbia", "New Granada"),
     "今哥伦比亚、巴拿马一带（历史范围）",
     "大哥伦比亚解体后的共和国，1836年称新格拉纳达。"),
    ("VEN", "威尼斯",
     ("威尼斯共和国", "Venice", "Most Serene Republic of Venice"),
     "今意大利东北部威尼托一带",
     "意大利东北部的海上共和国，与委内瑞拉无关。"),
    ("VNZ", "委内瑞拉",
     ("委内瑞拉共和国", "Venezuela"),
     "今委内瑞拉",
     "独立共和国，可可与畜牧，与英属圭亚那边界未定。"),
    ("PEU", "秘鲁",
     ("秘鲁共和国", "Peru"),
     "今秘鲁",
     "太平洋沿岸矿业与鸟粪出口国。"),
    ("ECU", "厄瓜多尔",
     ("厄瓜多尔共和国", "Ecuador"),
     "今厄瓜多尔",
     "1830年脱离大哥伦比亚的共和国。"),
    ("HAI", "海地",
     ("海地共和国", "Haiti"),
     "今海地",
     "1804年独立的加勒比国家。"),
    ("CUB", "古巴",
     ("古巴岛", "Cuba"),
     "今古巴",
     "西班牙殖民地，糖与奴隶种植园，加勒比要冲。"),
    ("TEX", "得克萨斯",
     ("得克萨斯共和国", "Texas", "Republic of Texas"),
     "今美国得克萨斯州一带",
     "1836年脱离墨西哥的单立共和国。"),
    ("SPC", "卡洛斯派西班牙",
     ("卡洛斯西班牙", "Carlist Spain"),
     "今西班牙北部一带（第一次卡洛斯战争控制区）",
     "第一次卡洛斯战争中的卡洛斯派政权。"),
    ("WAS", "西澳大利亚",
     ("西澳", "Western Australia", "West Australia"),
     "今澳大利亚西澳大利亚州",
     "1829年建立的英国殖民据点，原住民土地。"),
    ("GER", "德意志",
     ("德国", "Germany"),
     "今德国",
     "德意志邦联与统一运动目标，非1836年单一国家。"),
    ("ITA", "意大利",
     ("意大利王国", "Italy"),
     "今意大利",
     "意大利统一运动目标，非1836年单一国家。"),
    ("CAR", "卡纳提克",
     ("卡纳提克土邦", "Carnatic", "Carnatic State"),
     "今印度东南部泰米尔纳德邦一带",
     "印度东南部历史地区；游戏国家标签 CAR，首府为 STATE_MADRAS。"),
    ("HYD", "海得拉巴",
     ("海得拉巴土邦", "Hyderabad"),
     "今印度特伦甘纳邦及安得拉邦一带",
     "南印度大土邦，英国东印度公司的附属国。"),
    ("MYS", "迈索尔",
     ("迈索尔王国", "Mysore"),
     "今印度卡纳塔克邦南部",
     "南印度土邦，英国附属。"),
]

_STATES = [
    ("HOME_COUNTIES", "伦敦周边",
     ("伦敦周边", "本土郡", "Home Counties", "HOME COUNTIES"),
     "今英格兰东南部，环绕大伦敦的伯克郡、白金汉郡、赫特福德郡、埃塞克斯郡一带",
     "伦敦周边诸郡的历史统称，紧邻首都，人口与农业密集。"),
    ("EAST_ANGLIA", "东盎格利亚",
     ("东盎格利亚", "东盎格鲁", "East Anglia"),
     "今英格兰东部，诺福克、萨福克及剑桥郡一带",
     "英格兰东部农业区，临北海。"),
    ("LANCASHIRE", "兰开夏",
     ("兰开夏", "兰开夏郡", "Lancashire"),
     "今英格兰西北部，曼彻斯特、利物浦周边一带",
     "工业革命时期棉纺织与港口集中地，曼彻斯特、利物浦一带。"),
    ("YORKSHIRE", "约克郡",
     ("约克郡", "约克", "Yorkshire"),
     "今英格兰北部约克郡一带",
     "羊毛、纺织与煤矿重地。"),
    ("MIDLANDS", "中英格兰",
     ("中英格兰", "英格兰中部", "米德兰", "米德兰兹", "Midlands"),
     "今英格兰中部，伯明翰、诺丁汉、莱斯特一带",
     "煤铁与制造业集中地，伯明翰、诺丁汉、莱斯特一带。"),
    ("WEST_COUNTRY", "西南诸郡",
     ("西南诸郡", "英格兰西南部", "西南英格兰", "西乡", "West Country"),
     "今英格兰西南部，布里斯托尔、德文、康沃尔一带",
     "农牧与矿业区，西临大西洋。"),
    ("WALES", "威尔士",
     ("威尔士", "Wales"),
     "今英国威尔士",
     "多山，煤铁资源丰富。"),
    ("LOWLANDS", "苏格兰低地",
     ("苏格兰低地", "低地", "Scottish Lowlands", "Lowlands"),
     "今苏格兰中部偏南，格拉斯哥、爱丁堡一带",
     "苏格兰人口与工业核心，格拉斯哥、爱丁堡一带；与低地国家无关。"),
    ("HIGHLANDS", "苏格兰高地",
     ("苏格兰高地", "高地", "Scottish Highlands", "Highlands"),
     "今苏格兰北部及西部群岛",
     "山地、畜牧与渔业区。"),
    ("CONNAUGHT", "康诺特",
     ("康诺特", "康诺特省", "Connacht", "Connaught"),
     "今爱尔兰西部，戈尔韦郡、梅奥郡一带",
     "爱尔兰西部农业与渔业区。"),
    ("LEINSTER", "伦斯特",
     ("伦斯特", "伦斯特省", "Leinster"),
     "今爱尔兰东部，都柏林周边",
     "爱尔兰东部，都柏林周边，人口较密。"),
    ("MUNSTER", "芒斯特",
     ("芒斯特", "芒斯特省", "Munster"),
     "今爱尔兰西南部，科克、利默里克一带",
     "爱尔兰西南部，农牧与港口区。"),
    ("ULSTER", "阿尔斯特",
     ("阿尔斯特", "阿尔斯特省", "Ulster"),
     "今爱尔兰北部，北爱尔兰与多尼戈尔一带",
     "亚麻、造船与农业并存。"),
    ("MALTA", "马耳他",
     ("马耳他", "Malta"),
     "今地中海岛国马耳他",
     "地中海小岛，位置关键。"),
    ("CEYLON", "锡兰",
     ("锡兰", "斯里兰卡", "Ceylon", "Sri Lanka"),
     "今南亚岛国斯里兰卡",
     "印度洋岛，茶叶、橡胶与港口。"),
    ("MALAYA", "马来亚",
     ("马来亚", "马来半岛", "Malaya", "Malay Peninsula"),
     "今马来西亚半岛及新加坡一带",
     "马来半岛，海峡殖民地与土邦所在。"),
    ("BAHAMAS", "巴哈马",
     ("巴哈马", "Bahamas", "The Bahamas"),
     "今巴哈马群岛（西印度群岛北部）",
     "巴哈马群岛，农业与航运。"),
    ("BERMUDA", "百慕大",
     ("百慕大", "百慕大群岛", "Bermuda"),
     "今北大西洋百慕大群岛",
     "北大西洋要冲与海军基地。"),
    ("JAMAICA", "牙买加",
     ("牙买加", "Jamaica"),
     "今加勒比海岛国牙买加",
     "加勒比岛，糖业与种植园经济。"),
    ("WEST_INDIES", "西印度群岛",
     ("西印度群岛", "加勒比群岛", "West Indies", "Caribbean"),
     "今加勒比海诸岛（小安的列斯等，范围大致）",
     "加勒比诸岛殖民地统称，糖业种植园集中。"),
    ("NEWFOUNDLAND", "纽芬兰",
     ("纽芬兰", "纽芬兰岛", "Newfoundland"),
     "今加拿大纽芬兰岛与拉布拉多南部（大致）",
     "纽芬兰岛与拉布拉多南部，鳕鱼渔场与北大西洋门户。"),
    ("SOUTH_ATLANTIC_ISLANDS", "南大西洋群岛",
     ("南大西洋群岛", "南大西洋岛屿", "South Atlantic Islands"),
     "今南大西洋诸岛，含圣赫勒拿、阿森松、福克兰群岛等（跨越大范围）",
     "南大西洋诸岛，含圣赫勒拿、阿森松、福克兰等，海军与补给据点。"),
    ("GUAYANA", "圭亚那",
     ("圭亚那", "英属圭亚那", "Guayana", "Guiana", "Guyana"),
     "今南美北部圭亚那及周边圭亚那地盾（含英、荷、法属圭亚那的泛称区域）",
     "南美北部圭亚那地盾，糖、棉花与热带林业。"),
    ("GUATEMALA", "危地马拉",
     ("危地马拉", "Guatemala"),
     "今中美洲危地马拉及周边（大致）",
     "中美洲地峡，咖啡与香蕉。"),
    ("UPPER_ANDALUSIA", "上安达卢西亚",
     ("上安达卢西亚", "安达卢西亚", "Upper Andalusia", "直布罗陀", "Gibraltar"),
     "今西班牙南部安达卢西亚一带（格拉纳达、马拉加、阿尔梅里亚、哈恩，南端含直布罗陀）",
     "西班牙南部安达卢西亚一带；直布罗陀只是该州内的港口锚点，不等于整个上安达卢西亚州。"),
    ("INDIAN_OCEAN_TERRITORY", "印度洋领地",
     ("印度洋领地", "印度洋属地", "Indian Ocean Territory"),
     "今西印度洋的英国岛屿与据点，含毛里求斯、塞舌尔等（跨越大范围）",
     "西印度洋的英国岛屿与据点，含毛里求斯、塞舌尔等。"),
    ("FIJI", "斐济",
     ("斐济", "Fiji"),
     "今南太平洋岛国斐济",
     "南太平洋岛群，1836年可供殖民。"),
    ("ALGIERS", "阿尔及尔",
     ("阿尔及尔", "Algiers"),
     "今阿尔及利亚北部沿海，阿尔及尔一带",
     "阿尔及利亚北部沿海，法国1830年占领。"),
    ("ALSACE_LORRAINE", "阿尔萨斯‑洛林",
     ("阿尔萨斯‑洛林", "阿尔萨斯-洛林", "阿尔萨斯·洛林", "Alsace-Lorraine"),
     "今法国东北部与德国西南部边境（莱茵河两岸）",
     "法德边境，纺织与煤铁。"),
    ("AQUITAINE", "阿基坦",
     ("阿基坦", "Aquitaine"),
     "今法国西南部，波尔多一带",
     "法国西南部，葡萄酒与波尔多港口。"),
    ("AUVERGNE_LIMOUSIN", "奥弗涅‑利穆赞",
     ("奥弗涅‑利穆赞", "奥弗涅-利穆赞", "Auvergne-Limousin"),
     "今法国中南部山区",
     "法国中南部山区，山地牧业。"),
    ("BRITTANY", "布列塔尼",
     ("布列塔尼", "Brittany", "Bretagne"),
     "今法国西北部布列塔尼半岛",
     "法国西北部布列塔尼半岛，渔业与农业。"),
    ("BURGUNDY", "勃艮第",
     ("勃艮第", "Burgundy", "Bourgogne"),
     "今法国东部勃艮第地区",
     "法国东部勃艮第，葡萄酒与农业。"),
    ("CHAMPAGNE", "香槟",
     ("香槟", "Champagne"),
     "今法国东北部香槟地区",
     "法国东北部香槟，葡萄酒与农业。"),
    ("CONSTANTINE", "君士坦丁",
     ("君士坦丁", "Constantine"),
     "今阿尔及利亚东北部君士坦丁一带",
     "阿尔及利亚东北部内陆，山地。"),
    ("CORSICA", "科西嘉",
     ("科西嘉", "Corsica", "Corse"),
     "今法国科西嘉岛",
     "地中海科西嘉岛，山地。"),
    ("FRANCHE_COMTE", "弗朗什孔泰",
     ("弗朗什孔泰", "弗朗什-孔泰", "Franche-Comté"),
     "今法国东部",
     "法国东部边境，钟表与工业。"),
    ("FRENCH_LOW_COUNTRIES", "法属低地",
     ("法属低地", "低地", "French Low Countries", "French Flanders"),
     "今法国北部与比利时边境，里尔一带",
     "法国北部与比利时边境，里尔一带，煤铁与纺织。"),
    ("GUYENNE", "吉耶讷",
     ("吉耶讷", "Guyenne"),
     "今法国西南部阿基坦北部",
     "法国西南部阿基坦北部，农业与葡萄酒。"),
    ("ILE_DE_FRANCE", "法兰西岛",
     ("法兰西岛", "Île-de-France", "Ile-de-France"),
     "今法国巴黎大区",
     "巴黎所在，政治与金融中心。"),
    ("IVORY_COAST", "象牙海岸",
     ("象牙海岸", "科特迪瓦", "Ivory Coast", "Côte d'Ivoire"),
     "今科特迪瓦沿海",
     "科特迪瓦沿海，西非海岸贸易据点。"),
    ("LANGUEDOC", "朗格多克",
     ("朗格多克", "Languedoc"),
     "今法国南部地中海沿岸",
     "法国南部地中海沿岸，葡萄酒与农业。"),
    ("LORRAINE", "洛林",
     ("洛林", "Lorraine"),
     "今法国东北部",
     "法国东北部，煤铁与边境工业。"),
    ("MADRAS", "卡纳提克",
     ("卡纳提克", "马德拉斯", "金奈", "Madras", "Chennai", "Carnatic"),
     "今印度东南部泰米尔纳德邦与安得拉邦沿海（大致）",
     "英属印度东南沿海，卡纳提克地区；游戏简中名也叫“卡纳提克”。"),
    ("NORMANDY", "诺曼底",
     ("诺曼底", "Normandy", "Normandie"),
     "今法国西北部诺曼底",
     "法国西北部，农业、纺织与港口。"),
    ("ORAN", "奥兰",
     ("奥兰", "Oran"),
     "今阿尔及利亚西北部奥兰一带",
     "阿尔及利亚西北部沿海港口。"),
    ("ORLEANS", "奥尔良‑贝里",
     ("奥尔良‑贝里", "奥尔良", "Orléans", "Orleans", "Orléanais-Berry"),
     "今法国中部奥尔良一带",
     "法国中部奥尔良-贝里一带，卢瓦尔河谷农业。"),
    ("PICARDY", "皮卡第",
     ("皮卡第", "Picardy", "Picardie"),
     "今法国北部",
     "法国北部，农业与纺织。"),
    ("PROVENCE", "普罗旺斯",
     ("普罗旺斯", "Provence"),
     "今法国东南部",
     "法国东南部地中海沿岸，葡萄酒与马赛港。"),
    ("RHONE", "罗讷",
     ("罗讷", "Rhône", "Rhone"),
     "今法国东南部罗讷河谷与里昂一带",
     "法国东南部罗讷河谷与里昂一带，丝绸工业与交通走廊。"),
    ("ANHALT", "安哈尔特",
     ("安哈尔特", "Anhalt"),
     "今德国萨克森-安哈尔特州一带",
     "中德小邦。"),
    ("BRANDENBURG", "勃兰登堡",
     ("勃兰登堡", "Brandenburg"),
     "今德国东北部柏林与勃兰登堡州",
     "普鲁士核心与首都柏林所在。"),
    ("BRUNSWICK", "不伦瑞克",
     ("不伦瑞克", "Braunschweig", "Brunswick"),
     "今德国下萨克森州一带",
     "北德小邦。"),
    ("EAST_PRUSSIA", "东普鲁士",
     ("东普鲁士", "East Prussia"),
     "今俄罗斯加里宁格勒州及波兰东北部（跨界）",
     "普鲁士东北领地，农业与港口。"),
    ("LOWER_SILESIA", "下西里西亚",
     ("下西里西亚", "Lower Silesia"),
     "今波兰西南部弗罗茨瓦夫一带",
     "普鲁士纺织与矿业区，弗罗茨瓦夫一带。"),
    ("NORTH_RHINE", "北莱茵",
     ("北莱茵", "North Rhine"),
     "今德国北莱茵-威斯特法伦州北部",
     "莱茵兰工业带。"),
    ("POMERANIA", "波美拉尼亚",
     ("波美拉尼亚", "Pomerania"),
     "今德国东北部与波兰西北部沿海（跨界）",
     "波罗的海沿岸农业区。"),
    ("POSEN", "波森",
     ("波森", "Poznań", "Posen"),
     "今波兰中西部波兹南一带",
     "普鲁士波兰地区，波兹南一带，农业。"),
    ("RHINELAND", "莱茵兰",
     ("莱茵兰", "Rheinland", "Rhineland"),
     "今德国西部莱茵河沿岸",
     "莱茵河沿岸，煤铁、早期工业与关税同盟核心。"),
    ("RUHR", "鲁尔",
     ("鲁尔", "Ruhr"),
     "今德国北莱茵-威斯特法伦州鲁尔区",
     "鲁尔煤铁矿与工业区。"),
    ("UPPER_SILESIA", "上西里西亚",
     ("上西里西亚", "Upper Silesia"),
     "今波兰南部与捷克边境（跨界）",
     "上西里西亚煤铁重工业区。"),
    ("WESTPHALIA", "威斯特伐利亚",
     ("威斯特伐利亚", "威斯特法伦", "Westphalia", "Westfalen"),
     "今德国西北部",
     "威斯特伐利亚农业与纺织区。"),
    ("WEST_PRUSSIA", "西普鲁士",
     ("西普鲁士", "West Prussia"),
     "今波兰北部格但斯克一带",
     "西普鲁士，波罗的海港口与农业。"),
]

_SEAS = [
    ("ENGLISH_CHANNEL", "英吉利海峡",
     ("英吉利海峡", "English Channel", "拉芒什海峡", "La Manche"),
     "今英国与法国之间的英吉利海峡",
     "英欧之间最窄水道，海权与登陆要冲。"),
    ("NORTH_SEA", "北海",
     ("北海", "North Sea", "Nordsee"),
     "今英国、挪威、丹麦、荷兰、德国之间的北海",
     "英国东岸航运、渔业与海军要区。"),
    ("IRISH_SEA", "爱尔兰海",
     ("爱尔兰海", "Irish Sea"),
     "今大不列颠岛与爱尔兰岛之间的爱尔兰海",
     "英伦诸岛间航运。"),
    ("CELTIC_SEA", "凯尔特海",
     ("凯尔特海", "Celtic Sea"),
     "今爱尔兰南部与大不列颠西南之间的凯尔特海",
     "大西洋航运入口。"),
    ("BAY_OF_BISCAY", "比斯开湾",
     ("比斯开湾", "Bay of Biscay"),
     "今法国西岸与西班牙北岸之间的比斯开湾",
     "大西洋航运与法西海军要区。"),
    ("NORTHEAST_ATLANTIC_COAST", "大西洋海岸东北部",
     ("大西洋海岸东北部", "东北大西洋海岸", "Northeast Atlantic Coast"),
     "今爱尔兰、英国西部及法国西岸外海（大致）",
     "北大西洋航线与英国西部海防。"),
    ("WESTERN_MEDITERRANEAN_SEA", "西地中海",
     ("西地中海", "Western Mediterranean Sea"),
     "今西班牙东岸、法国南岸与北非之间的西地中海",
     "直布罗陀与法国舰队活动区。"),
    ("CENTRAL_MEDITERRANEAN_SEA", "中地中海",
     ("中地中海", "Central Mediterranean Sea"),
     "今撒丁岛、西西里岛、突尼斯及意大利西岸之间的中地中海",
     "马耳他、撒丁与北非争夺区。"),
    ("EASTERN_MEDITERRANEAN_SEA", "东地中海",
     ("东地中海", "Eastern Mediterranean Sea"),
     "今希腊、土耳其、埃及、黎凡特之间的东地中海",
     "奥斯曼与埃及问题焦点。"),
    ("WESTERN_CARIBBEAN_SEA", "西加勒比海",
     ("西加勒比海", "Western Caribbean Sea"),
     "今尤卡坦、古巴西部与中美洲之间水域（大致）",
     "中美与加勒比航线。"),
    ("EASTERN_CARIBBEAN_SEA", "东加勒比海",
     ("东加勒比海", "Eastern Caribbean Sea"),
     "今小安的列斯群岛与南美北岸之间（大致）",
     "西印度群岛殖民地间航线。"),
    ("BAHAMA_BANKS", "巴哈马浅滩",
     ("巴哈马浅滩", "Bahama Banks"),
     "今巴哈马群岛周边浅海",
     "大西洋航道与私掠活动区。"),
    ("COAST_OF_GUYANA", "圭亚那海岸",
     ("圭亚那海岸", "Coast of Guyana"),
     "今圭亚那、苏里南、法属圭亚那沿海",
     "南美北岸航线与殖民地。"),
    ("BAY_OF_BENGAL", "孟加拉湾",
     ("孟加拉湾", "Bay of Bengal"),
     "今印度东部与缅甸之间的孟加拉湾",
     "英属印度与东南亚航线。"),
    ("ARABIAN_SEA", "阿拉伯海",
     ("阿拉伯海", "Arabian Sea"),
     "今阿拉伯半岛与印度之间的阿拉伯海",
     "印度洋航线，英国与波斯湾方向。"),
    ("LACCADIVE_SEA", "拉克代夫海",
     ("拉克代夫海", "Laccadive Sea"),
     "今印度西南外海，拉克沙群岛一带",
     "印度洋航道。"),
    ("MALACCA_STRAIT", "马六甲海峡",
     ("马六甲海峡", "Malacca Strait", "Strait of Malacca"),
     "今马来半岛与苏门答腊之间的马六甲海峡",
     "东西洋航运咽喉。"),
    ("SOUTH_CHINA_SEA", "南海",
     ("南海", "South China Sea"),
     "今中国南海",
     "东亚与东南亚贸易航道。"),
    ("RED_SEA", "红海",
     ("红海", "Red Sea"),
     "今阿拉伯半岛与非洲之间的红海",
     "苏伊士运河开通前的欧亚航线。"),
    ("PERSIAN_GULF", "波斯湾",
     ("波斯湾", "Persian Gulf"),
     "今波斯湾",
     "波斯与奥斯曼沿海，英国势力渗入。"),
    ("CAPE_OF_GOOD_HOPE", "好望角",
     ("好望角", "Cape of Good Hope"),
     "今南非好望角周边海域",
     "大西洋—印度洋航线要冲。"),
    ("MOZAMBIQUE_CHANNEL", "莫桑比克海峡",
     ("莫桑比克海峡", "Mozambique Channel"),
     "今马达加斯加与非洲大陆之间的莫桑比克海峡",
     "东非航线。"),
    ("WESTERN_INDIAN_OCEAN", "西印度洋",
     ("西印度洋", "West Indian Ocean"),
     "今东非、阿拉伯海与印度洋西部（大致）",
     "英属印度西向航线。"),
    ("GULF_OF_MEXICO", "墨西哥湾",
     ("墨西哥湾", "Gulf of Mexico"),
     "今美国南部与墨西哥东岸之间的墨西哥湾",
     "北美南部与加勒比航运。"),
    ("NORTH_ATLANTIC_OCEAN", "北大西洋",
     ("北大西洋", "North Atlantic Ocean"),
     "今北美洲、欧洲与非洲西北之间的北大西洋",
     "跨大西洋航线。"),
    ("SOUTH_ATLANTIC_OCEAN", "南大西洋",
     ("南大西洋", "South Atlantic Ocean"),
     "今南美洲与非洲之间的南大西洋",
     "南大西洋航运。"),
]


def _records(kind, rows):
    records = []
    for key, name, aliases, modern, context in rows:
        alias = list(dict.fromkeys((name, *aliases)))
        records.append({"kind": kind, "key": key, "name": name,
                        "aliases": alias, "modern": modern, "context": context})
    return records


RECORDS = tuple(_records("country", _COUNTRIES) + _records("state", _STATES)
                + _records("sea", _SEAS))


def _token(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.replace("\u2010", "-").replace("\u2011", "-")
    return re.sub(r"[\s_\-–—·・•／/()（）]+", "", text)


def _entry_tokens(record):
    tokens = {_token(record["key"]), _token(record["name"])}
    tokens.update(_token(a) for a in record["aliases"])
    return frozenset(t for t in tokens if t)


_ENTRIES = tuple((record, _entry_tokens(record)) for record in RECORDS)
_BY_KEY = {}
for _record in RECORDS:
    _BY_KEY.setdefault(_record["key"].upper(), []).append(_record)
del _record


def lookup(query: str, kind: str | None = None) -> list[dict]:
    """Return candidates matching an exact code, name or alias.

    Searches the game code (with or without ``STATE_`` prefix), Chinese/foreign
    names and short aliases.  A ``STATE_`` prefix means a state-region code, so
    it searches states and seas only and never falls back to a country.
    Ambiguous queries return every matching candidate in stable country / state
    / sea order; unknown queries return ``[]``.  ``kind`` may be ``"country"``,
    ``"state"``, ``"sea"`` or ``None``.
    """
    if kind not in (None, *KINDS):
        raise ValueError(f"kind must be one of {KINDS} or None")
    if not isinstance(query, str):
        raise TypeError("query must be str")
    raw = unicodedata.normalize("NFKC", query).strip()
    if not raw:
        return []
    prefixed = raw.upper().startswith("STATE_")
    wanted = _token(raw[6:] if prefixed else raw)
    if not wanted:
        return []
    allowed = KINDS if kind is None else (kind,)
    if prefixed:
        allowed = tuple(k for k in allowed if k in ("state", "sea"))
    out = []
    for record, tokens in _ENTRIES:
        if record["kind"] not in allowed:
            continue
        if wanted in tokens:
            item = dict(record)
            item["aliases"] = list(record["aliases"])
            out.append(item)
    return out


def _key_records(code):
    if not isinstance(code, str):
        return []
    text = unicodedata.normalize("NFKC", code).strip()
    if text.upper().startswith("STATE_"):
        text = text[6:]
    return _BY_KEY.get(text.upper(), [])


_DIPLOMATIC_KINDS = {
    "improve", "damage", "stop_improve", "stop_damage",
    "increase_relations", "damage_relations", "rivalry", "embargo",
}


def _front_names(military):
    """Yield the front-name strings that real seat packets carry."""
    for row in military.get("fronts") or ():
        if isinstance(row, (list, tuple)) and len(row) > 1 and isinstance(row[1], str):
            yield row[1]
        elif isinstance(row, dict) and isinstance(row.get("name"), str):
            yield row["name"]
    for row in military.get("front_status") or ():
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            yield row["name"]
    for row in military.get("on_front") or ():
        if isinstance(row, (list, tuple)) and len(row) > 1 and isinstance(row[1], str):
            yield row[1]


def glossary(brief: dict) -> dict:
    """Collect known codes that actually appear in one seat packet.

    Reads only the explicit packet fields: ``seat``, ``seats``, ``public``,
    ``own.regions``, ``own.colonies``, ``own.state_decrees``,
    ``own.building_ownership``, ``own.country_formations``,
    ``own.diplomacy.upkeep``, military front names and the location slots of
    ``actions``.  Action arrays are read by their documented shape
    (build/pm/priority state, colonize state, decree state, country formation,
    diplomacy tag); event, journal and decision labels are never scanned as
    places.  Unknown values are skipped; the result is grouped and deduplicated.
    """
    out = {"country": [], "state": [], "sea": []}
    seen = set()

    def put(record):
        ident = (record["kind"], record["key"])
        if ident in seen:
            return
        seen.add(ident)
        item = dict(record)
        item["aliases"] = list(record["aliases"])
        out[record["kind"]].append(item)

    def add_key(code, kind):
        for record in _key_records(code):
            if record["kind"] == kind:
                put(record)

    def add_name(text, kind):
        if isinstance(text, str):
            for record in lookup(text, kind):
                put(record)

    add_key(brief.get("seat"), "country")
    if isinstance(brief.get("seats"), dict):
        for tag in brief["seats"]:
            add_key(tag, "country")
    if isinstance(brief.get("public"), dict):
        for tag in brief["public"]:
            add_key(tag, "country")

    own = brief.get("own")
    if isinstance(own, dict):
        regions = own.get("regions")
        if isinstance(regions, dict):
            for state in regions:
                add_key(state, "state")
        for row in own.get("state_decrees") or ():
            if isinstance(row, dict):
                add_key(row.get("state_id"), "state")
                add_name(row.get("state_name"), "state")
        for row in own.get("building_ownership") or ():
            if isinstance(row, dict):
                add_key(row.get("state_id"), "state")
        for row in own.get("country_formations") or ():
            if isinstance(row, dict):
                add_key(row.get("id"), "country")
                add_name(row.get("name"), "country")
        colonies = own.get("colonies")
        if isinstance(colonies, list):
            for colony in colonies:
                add_key(colony.get("region") if isinstance(colony, dict) else colony, "state")
        diplomacy = own.get("diplomacy")
        if isinstance(diplomacy, dict) and isinstance(diplomacy.get("upkeep"), dict):
            for tag in diplomacy["upkeep"]:
                add_key(tag, "country")
        military = own.get("military")
        if isinstance(military, dict):
            for name in _front_names(military):
                add_name(name, "state")
                for suffix in ("前线", "总部", "地区"):
                    if name.endswith(suffix):
                        add_name(name[:-len(suffix)], "state")

    actions = brief.get("actions")
    if isinstance(actions, dict):
        for choice in actions.values():
            if not isinstance(choice, list) or not choice:
                continue
            kind = choice[0]
            if kind in ("build", "pm") and len(choice) > 2:
                add_key(choice[2], "state")
            elif kind == "priority" and len(choice) > 3:
                add_key(choice[3], "state")
            elif kind in ("decree_add", "decree_remove") and len(choice) > 1:
                add_key(choice[1], "state")
            elif kind == "form_country" and len(choice) > 1:
                add_key(choice[1], "country")
            elif kind in ("colonize", "pause_colony", "resume_colony") and len(choice) > 1:
                add_key(choice[1], "state")
            elif kind == "incorporate_state" and len(choice) > 2:
                add_name(choice[2], "state")
            elif kind in ("colony_growth_pause", "colony_growth_resume") and len(choice) > 2:
                add_name(choice[2], "state")
            elif kind == "naval_mission_area" and len(choice) > 2:
                add_name(choice[2], "sea")
            elif kind in _DIPLOMATIC_KINDS and len(choice) > 1:
                add_key(choice[1], "country")
            elif kind == "treaty_send" and len(choice) > 1:
                add_key(choice[1], "country")
            elif kind == "foreign_action" and len(choice) > 2:
                add_key(choice[2], "country")
            elif kind in ("play_support_initiator", "play_support_target",
                          "play_declare_neutral", "play_yield") and len(choice) > 3:
                add_key(choice[2], "country")
                add_key(choice[3], "country")
            elif kind == "power_bloc_kick" and len(choice) > 3:
                add_key(choice[1], "country")
                add_name(choice[3], "country")
            elif kind == "play_stance" and len(choice) > 4:
                add_name(choice[3], "country")
                add_name(choice[4], "country")
    return out
