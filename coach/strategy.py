"""Compact strategy notes and atlas view for a decision-ready cabinet brief.

Everything is derived from the filtered brief that will be sent to the model;
nothing reads extra game data or assumes a date, country or action number.
"""
from __future__ import annotations

_ORDER = ("construction", "industry", "pm", "budget", "imports", "exports",
          "politics", "research", "diplomacy", "military", "colonies", "journal")

_GOOD_NAMES = {
    "wood": "木材", "fabric": "布料", "iron": "铁", "tools": "工具",
    "coal": "煤", "steel": "钢", "glass": "玻璃", "explosives": "炸药",
    "electricity": "电力", "copper": "铜", "lead": "铅", "sulfur": "硫磺",
    "engines": "发动机", "paper": "纸", "grain": "谷物",
}
_PM_NAMES = {
    "pm_wooden_buildings": "木结构",
    "pm_iron_frame_buildings": "铁框架",
    "pm_steel_frame_buildings": "钢框架",
}

_TEXT = {
    "industry": (
        "产业：build 末项是既有建筑每级利润参考（levels 为 0 是新建），不是保证收益；"
        "结合 regions 失业、market_orders 的[单价,买单,卖单,短缺标记]与原料供给再扩产。"
        "下月复查 site_jobs 实际就业、利润参考与短缺。"),
    "pm": (
        "PM：pm 末项是每级投入产出和岗位基准变化（difference(old,new)，按满级、未计实际用工与市价）；"
        "market_orders 为[单价,买单,卖单,短缺标记]，site_jobs 为[实际就业,岗位上限]。"
        "改配方会变投入、产出与岗位，下月复查 input_shortages、就业与物价。"),
    "imports": (
        "进口关税：tariffs 列可选档位；调整可能影响进口量、国内价格与财政，方向取决于供需。"
        "结合 market_orders 的[单价,买单,卖单,短缺标记]逐商品权衡，下月复查订单与价格。"),
    "exports": (
        "出口关税：tariffs 列可选档位；调整可能影响出口量、国内价格与财政，方向取决于供需。"
        "结合 market_orders 的[单价,买单,卖单,短缺标记]与国内供给权衡，下月复查订单与价格。"),
    "diplomacy": (
        "外交：improve/damage 是关系投资，treaty/pact/alliance/bloc 是长期承诺，bankroll 是资助；"
        "play_stance 只是倾向、不等于承诺参战。diplomacy.upkeep 是每周影响力占用；"
        "结合 public 的 rank/prestige/relations_to_you 权衡，下月复查关系与影响力。"),
    "military": (
        "军事：front_status 的 advantage_raw 是己方阵营优势原值，side_at_front 为在场、side_traveling 为在途；"
        "military.routes 逐军团列 current/target/traveling/waiting_transport/transported/days_left；"
        "military.deployment 为[军团,总部,组织度,补给]；formations 末位为已动员。"
        "mobilize 只表示动员，不等于抵达；下月分开复查在场、在途与抵达后的 front_status。"),
    "colonies": (
        "殖民：colonize 发起开拓，pause_colony/resume_colony 切换；"
        "看 colonies 的 paused 与 days_to_growth，下月复查进度与变化。"),
    "journal": (
        "日志/决议：journal_choices 已列成本、期限、效果；event 每个必须选一项"
        "（allow_expiry 是放弃）；按代价与国策选，办后看下月进度或效果。"),
}


def compact_atlas(glossary):
    """Turn atlas.glossary() output into a compact kind -> key -> [name, modern, context] map."""
    out = {}
    for kind in ("country", "state", "sea"):
        rows = glossary.get(kind) if isinstance(glossary, dict) else None
        bucket = {}
        for row in rows or ():
            if not isinstance(row, dict) or not row.get("key"):
                continue
            bucket[row["key"]] = [row.get("name", ""), row.get("modern", ""), row.get("context", "")]
        if bucket:
            out[kind] = bucket
    return out


def _is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _good(name):
    zh = _GOOD_NAMES.get(name)
    return f"{zh}（{name}）" if zh else str(name)


def _market_check(inputs, book):
    """Quote raw market_orders fields for one_level inputs; None when no row matches."""
    if not isinstance(inputs, dict) or not isinstance(book, dict):
        return None
    rows = []
    for good in inputs:
        row = book.get(good)
        if not isinstance(row, (list, tuple)) or len(row) < 4:
            continue
        price, buy, sell, flag = row[:4]
        if not all(_is_num(v) for v in (price, buy, sell, flag)):
            continue
        gap = round(buy - sell, 3)
        relation = "买单>卖单" if gap > 0 else "买单<卖单" if gap < 0 else "买单=卖单"
        item = (f"{_good(good)} 单价{price}、买单{buy}、卖单{sell}"
                f"（{relation} {gap:+g}）、短缺标记{flag}")
        if flag:
            item += "（有短缺）"
        rows.append(item)
    if not rows:
        return None
    return "本期 market_orders 对照：" + "；".join(rows) + "。"


def _construction_text(own):
    c = own.get("construction") if isinstance(own.get("construction"), dict) else {}
    facts = [f"{key} {c[key]}" for key in
             ("capacity", "government_use", "private_use", "unused", "queue_weeks")
             if _is_num(c.get(key))]
    lead = f"建设提速：本期 {'、'.join(facts)}。" if facts else "建设提速："
    projects = c.get("projects")
    if isinstance(projects, list) and projects and isinstance(projects[0], dict):
        p = projects[0]
        if p.get("project") and p.get("state"):
            lead += f"在建 {p['project']}@{p['state']} {p.get('weeks', '?')} 周。"
    return (lead
            + "capacity 为总建造力（含官建与私建），unused 为闲置，queue_weeks 为官建队列周数；"
              "选州看 regions[基建余量,市场接入%,失业]。"
              "建设链供给优先：先补铁煤木与建造部门，再看钢/工具、铁路港口。"
              "下月复查 unused、queue_weeks、投入品价格与 market_orders 缺口。")


def _budget_text(own):
    b = own.get("budget") if isinstance(own.get("budget"), dict) else {}
    r = own.get("resources") if isinstance(own.get("resources"), dict) else {}
    facts = []
    for label, value in (
            ("weeklyDiff", own.get("weeklyDiff")), ("cash", own.get("cash")),
            ("resources.credit", r.get("credit")), ("interest", b.get("interest")),
            ("investment_pool", b.get("investment_pool")), ("tax_waste", b.get("tax_waste")),
            ("uncollected_tax", b.get("uncollected_tax")), ("tax_level", own.get("tax_level")),
            ("salaries", own.get("salaries")), ("mil_salaries", own.get("mil_salaries"))):
        if _is_num(value) or (isinstance(value, str) and value):
            facts.append(f"{label} {value}")
    lead = f"预算可持续：本期 {'、'.join(facts)}。" if facts else "预算可持续："
    return (lead
            + "先看 tax_waste、uncollected_tax 与支出结构，再调 tax/civil/milpay 档位；"
              "下月复查 weeklyDiff、cash 与利息。")


def _politics_text(own):
    leg = own.get("legislation")
    facts = []
    if isinstance(leg, dict):
        for key in ("days_left", "setback_count"):
            if _is_num(leg.get(key)):
                facts.append(f"{key} {leg[key]}")
        pct = leg.get("percent")
        if isinstance(pct, dict) and pct:
            facts.append("percent " + "/".join(f"{k} {v}" for k, v in pct.items()))
    lead = f"政治：本期 legislation {'、'.join(facts)}。" if facts else "政治："
    return (lead
            + "legislation 的 days_left/percent/setback_count 是立法阶段与受挫数据"
              "（law 为当前法案名）；institution 扩编看 resources.bureaucracy 与预算；"
              "reform 是组阁预演，比较合法性与利益集团。下月复查立法进度与合法性。")


def _research_text(own):
    tech = own.get("technology") if isinstance(own.get("technology"), dict) else {}
    facts = []
    counts = [f"{k} {len(tech[k])} 项" for k in ("Production", "Society", "Military", "Other")
              if isinstance(tech.get(k), list)]
    if counts:
        facts.append("technology " + "、".join(counts))
    if _is_num(tech.get("weekly_innovation")):
        facts.append(f"weekly_innovation {tech['weekly_innovation']}")
    research = own.get("research")
    if research:
        facts.append(f"在研 {research}")
    elif "research" in own:
        facts.append("research 为空（在研未知）")
    lead = f"科研：本期 {'；'.join(facts)}。" if facts else "科研："
    return (lead
            + "technology 各分支列 [名称,成本,进度]，technology.weekly_innovation 是每周创新点数（不是进度）；"
              "按产业瓶颈与国策选，下月复查 progress 与创新。")


def _one_level(own):
    construction = own.get("construction")
    levels = construction.get("one_level") if isinstance(construction, dict) else None
    if not isinstance(levels, dict) or not levels:
        return None
    book = own.get("market_orders") if isinstance(own.get("market_orders"), dict) else {}
    parts = []
    checks = []
    for pm, row in levels.items():
        if not isinstance(row, dict):
            continue
        name = _PM_NAMES.get(pm)
        head = f"{name}（{pm}）" if name else pm
        bits = []
        if _is_num(row.get("added_capacity")):
            bits.append(f"每级 +{row['added_capacity']} 建造力")
        inputs = row.get("inputs")
        if isinstance(inputs, dict) and inputs:
            bits.append("满负荷投入 " + "、".join(f"{_good(k)} {v}" for k, v in inputs.items()))
        cost = row.get("full_use_materials_at_market_prices")
        if _is_num(cost):
            bits.append(f"按时价材料 {cost}"
                        "（bridge/mechanics.py sector_cost：round(Σ 市场价×每级投入)）")
            if _is_num(row.get("added_capacity")) and row["added_capacity"]:
                bits.append(f"约 {round(cost / row['added_capacity'], 1):g} 材料/建造力")
        if bits:
            parts.append(f"{head} " + "，".join(bits))
            check = _market_check(inputs, book)
            if check:
                checks.append(check)
    if not parts:
        return None
    text = "本期 one_level：" + "；".join(parts) + "。这是满负荷材料成本，不是利润，按本期价格与产能权衡。"
    if checks:
        text += "".join(dict.fromkeys(checks))
    return text


def _shortages(own):
    signals = own.get("industry_signals")
    if not isinstance(signals, dict):
        return None
    names = signals.get("market_shortages")
    names = [str(n) for n in names] if isinstance(names, list) and names else []
    book = own.get("market_orders") if isinstance(own.get("market_orders"), dict) else {}
    bits = []
    if names:
        line = "本期 market_shortages：" + "、".join(names)
        rows = []
        for name in names:
            row = book.get(name)
            if isinstance(row, (list, tuple)) and len(row) >= 4 and all(_is_num(v) for v in row[:4]):
                rows.append(f"{name} 单价{row[0]}、买单{row[1]}、卖单{row[2]}、短缺标记{row[3]}")
        if rows:
            line += "（" + "；".join(rows) + "）"
        bits.append(line)
    sites = signals.get("input_shortage_sites")
    if _is_num(sites) and sites:
        detail = signals.get("input_shortages")
        bits.append(f"input_shortage_sites {sites}" + (f"；input_shortages {detail}" if detail else ""))
    if not bits:
        return None
    return ("；".join(bits)
            + "。对照供需与可用 pm/进口动作权衡，下月复查 market_shortages 与 input_shortages。")


def strategy_notes(brief, topics=None):
    """Build one compact note per offered action group plus present situation facts.

    ``topics`` is the set of briefing._topic labels that survived task filtering;
    when omitted (direct callers and tests), it is derived with the same helper.
    """
    if not isinstance(brief, dict):
        return {}
    actions = brief.get("actions")
    own = brief.get("own") if isinstance(brief.get("own"), dict) else {}
    if not isinstance(actions, dict) or not actions:
        return {}
    mode = own.get("mode")
    if mode == "event_only":
        return {"event": "专会只处理所列事件：每个事件在 actions 里选一个选项，效果以选项文字为准，不改月令。"}
    if mode == "treaty_only":
        return {"treaty": "专会只回复来函：在 actions 里选 accept 或 decline，按条款对本国利益的影响裁定，不改月令。"}

    if topics is None:
        from .briefing import _topic
        topics = {_topic(action) for action in actions.values()
                  if isinstance(action, list) and action}
    groups = set(topics)
    out = {}
    for name in _ORDER:
        if name not in groups:
            continue
        if name == "construction":
            out[name] = _construction_text(own)
        elif name == "budget":
            out[name] = _budget_text(own)
        elif name == "politics":
            out[name] = _politics_text(own)
        elif name == "research":
            out[name] = _research_text(own)
        else:
            out[name] = _TEXT[name]
    if groups & {"construction", "pm"}:
        note = _one_level(own)
        if note:
            out["one_level"] = note
    if groups & {"construction", "pm", "industry", "imports", "exports"}:
        note = _shortages(own)
        if note:
            out["shortages"] = note
    return out
