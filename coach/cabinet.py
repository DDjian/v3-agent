"""Read-only view of the visible action menu for one seat packet.

A packet is the plain dict written as ``<TAG>.json`` for one cabinet turn
(``seat``, ``date``, ``own``, ``actions``, optionally ``public``).  Cabinet
exposes exactly the menu the automatic coach sees (``briefing._menu``):
monthly rounds omit treaty replies and omit ``allow_expiry`` when the event
has selectable options; ``event_only`` shows only event options; ``treaty_only``
shows only accept/decline.

    from coach.cabinet import Cabinet
    import json

    packet = json.load(open("runtime/rounds/<round>/GBR.json", encoding="utf-8"))
    c = Cabinet(packet)

    c.search("铁矿", kind="build")[:3]      # id / 原动作 / 中文说明
    c.explain(1)                            # 按 ID 或原始动作解释
    c.build("铁矿", "威尔士")               # 唯一匹配的原始编号
    c.improve("法国")
    c.research("分馏")
    c.pm("黑麦农场", "英格兰中部", new="pm_apple_orchards")
    c.find("law", name="保障自由")
    c.find("tax", level="高")
    c.find("institution", institution="教育", level=2)
    c.find("colonize", key="STATE_LOWLANDS")
    c.find("event", event="<事件键>", option=0)
    c.queue_move(1, 111, "top")             # 建造队列
    c.deploy_front("201", "301", "401")      # 陆海军调度
    c.treaty_send("法国", article="military_access")
    c.confirm_popup("确认改组政府")           # 确认窗口

    picks = [c.build("铁矿", "威尔士"), c.build("铁矿", "威尔士"), c.improve("法国")]
    decision = c.decision(picks, line="本月扩张铁矿并改善对法关系。")
    json.dump(decision, open("GBR.decision.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

中文州名/国名经 coach.atlas 查询（地理别名以 atlas 为准），其他名称用
presentation.labels；重名或多种匹配会抛出带 candidates 的 CabinetLookupError，
不会默认挑第一个。

Command line (prints JSON; only writes a file when --out is given)::

    python -m coach.cabinet GBR.json search 铁矿 --kind build
    python -m coach.cabinet GBR.json explain 3
    python -m coach.cabinet GBR.json find pm building=黑麦农场 state=英格兰中部 new=pm_apple_orchards
    python -m coach.cabinet GBR.json build 铁矿 威尔士
    python -m coach.cabinet GBR.json decide 1 1 42 --line "..." --why "..." --out GBR.decision.json

``decision()`` returns the same shape as ``coach.decide`` (seat, date,
provided_ids, picks, chosen, line, why, watch, strategy) and applies the same
visible-menu checks through ``coach._reply``.  The packet contains visible
descriptions only, not the referee's hidden IDs: two same-named rows may
belong to different groups and two different-looking rows may conflict through
hidden IDs.  Cabinet deliberately does not guess such groups; the ticket still
has to pass the referee's hidden mutual-exclusion check in
``bridge.referee.Seat.select`` (called by ``bridge.campaign.check_vote``).
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import unicodedata

from presentation.labels import action_text, label

from . import _reply, atlas
from .briefing import _base, _menu


class CabinetLookupError(ValueError):
    """A lookup matched zero or several actions; ``candidates`` lists the matches."""

    def __init__(self, message, candidates=()):
        super().__init__(message)
        self.candidates = list(candidates)


# Fields follow the order of the action array after its kind.  The packet is
# the only source of truth: nothing here invents an action that is not offered.
_FIELDS = {
    "build": ("building", "state", "levels", "profit"),
    "priority": ("position", "building", "state"),
    "pm": ("building", "state", "levels", "old", "new", "delta"),
    "tariff": ("good", "setting"),
    "improve": ("country",),
    "damage": ("country",),
    "stop_improve": ("country",),
    "stop_damage": ("country",),
    "increase_relations": ("country",),
    "damage_relations": ("country",),
    "rivalry": ("country",),
    "embargo": ("country",),
    "research": ("name",),
    "law": ("name",),
    "assign": ("general", "army"),
    "institution": ("institution", "level"),
    "tax": ("level",),
    "civil": ("level",),
    "milpay": ("level",),
    "promote": ("general",),
    "reform": ("index", "legitimacy", "radicals", "loyalists"),
    "mobilize": ("army_id", "army"),
    "demobilize": ("army_id", "army"),
    "colonize": ("key", "name"),
    "pause_colony": ("name",),
    "resume_colony": ("name",),
    "journal": ("key", "name"),
    "decision": ("name",),
    "event": ("event", "option", "title"),
    "allow_expiry": ("event",),
    "treaty_reply": ("reply",),
    "play_stance": ("stance", "play", "initiator", "target", "phase", "date", "level"),
}

# The plug-in controls share the packet as their single source of truth. Their
# positional layouts are fixed by bridge/*_controls.py, so exposing every field
# here keeps find(), explain() and the convenience wrappers useful when a scan
# emits a kind for the first time.
_FIELDS.update({
    # domestic controls
    "construction_pause": (),
    "construction_resume": (),
    "queue_move": ("position", "building_id", "move"),
    "queue_index": ("position", "building_id", "index"),
    "queue_cancel": ("position", "building_id"),
    "auto_expand_on": ("building_id",),
    "auto_expand_off": ("building_id",),
    "construction_output_pause": ("building_id",),
    "construction_output_resume": ("building_id",),
    "downsize": ("building_id",),
    "subsidy_on": ("building_id",),
    "subsidy_off": ("building_id",),
    "pm_reset": ("building_id",),
    "consumption_tax": ("good",),
    "research_unlock": ("category", "name"),
    "research_enqueue": ("category", "name"),
    "research_remove": ("category", "name"),
    "institution_stop": ("institution",),
    "law_stop": ("law",),
    "incorporate_state": ("state_id", "state"),

    # military controls
    "disband_formation": ("service", "formation_id"),
    "formation_create": ("service", "hq"),
    "formation_split": ("source_id", "percent"),
    "formation_transfer": ("source_id", "target_id", "percent"),
    "naval_invasion": ("state_id", "state_name", "army_id", "fleet_id"),
    "deploy_front": ("army_id", "front_id", "fleet_id"),
    "deploy_preview": ("army_id", "front_id", "fleet_id"),
    "deploy_status": ("army_id", "front_id"),
    "mob_option": ("army_id", "group", "option"),
    "mob_all": (),
    "demob_all": (),
    "raise_conscripts": ("army_id",),
    "supply_priority": ("army_id", "level"),
    "borrow_setting": ("army_id", "setting"),
    "commander_recruit": ("character_id", "formation_id", "service"),
    "commander_assign": ("character_id", "formation_id", "service"),
    "commander_unassign": ("character_id",),
    "commander_order": ("character_id", "order_name"),
    "formation_station": ("selection", "state_id", "state_name"),
    "strategic_objective": (
        "selection", "state_id", "state_name", "desired",
    ),
    "commander_promote": ("character_id",),
    "commander_recruit_reserve": ("character_id",),
    "unit_type_default": ("army_id", "group", "unit_type"),
    "unit_group_upgrade": ("army_id", "group"),
    "unit_type_upgrade": ("army_id", "group", "unit_type", "service"),
    "unit_type_disband": ("army_id", "group", "unit_type", "service"),
    "recruit_unit": ("state_id", "building_id", "army_id", "unit_type"),
    "naval_mission_create": ("fleet_id", "mission"),
    "naval_mission_change": ("fleet_id", "mission"),
    "naval_mission_stop": ("fleet_id",),
    "naval_mission_area": ("fleet_id", "region"),
    "ship_queue": ("template",),
    "ship_queue_fleet": ("template", "fleet_id"),
    "ship_cancel": ("index",),
    "ship_move": ("index", "move"),
    "shipyard_pause": (),
    "shipyard_resume": (),
    "shipyard_supply_level": ("level",),
    "shipyard_default_fleet": ("fleet_id",),
    "ship_template_default": ("template",),
    "ship_flagship": ("fleet_id", "ship"),
    "ship_unflagship": ("fleet_id", "ship"),
    "ship_repair": ("fleet_id", "ship"),
    "ship_decommission": ("fleet_id", "ship"),
    "ship_retrofit": ("fleet_id", "ship"),
    "ship_cancel_retrofit": ("fleet_id", "ship"),
    "fleet_recall": ("fleet_id",),
    "fleet_replace_lost": ("fleet_id",),
    "screen_clear": (), "wargoal_add": ("play_fp", "type_name", "target_tag", "draft_name"),
    "game_speed": ("speed",),

    # foreign controls
    "treaty_accept": ("name", "fingerprint"),
    "treaty_decline": ("name", "fingerprint"),
    "treaty_send": ("country", "country_id", "region", "side", "article", "title"),
    "play_support_initiator": ("play", "initiator", "target", "fingerprint"),
    "play_support_target": ("play", "initiator", "target", "fingerprint"),
    "play_declare_neutral": ("play", "initiator", "target", "fingerprint"),
    "play_yield": ("play", "initiator", "target", "fingerprint"),
    "wargoal_primary": ("name", "play_fingerprint", "fingerprint"),
    "foreign_action": ("type", "country", "country_id", "region", "title"),
    "play_start": ("other_tag", "country_id", "region", "play_name"),
    "colony_growth_pause": ("state_id", "name"),
    "colony_growth_resume": ("state_id", "name"),
    "power_bloc_leave": ("name",),
    "power_bloc_kick": ("member_tag", "member_id", "member_name"),
    "power_bloc_principle_upgrade": ("group", "name"),
    "overlord_action": ("action_type", "other_tag", "other_country_id", "title"),
    "subject_action": ("action_type", "other_tag", "other_country_id", "title"),
    "war_goal_set": ("war_name", "war_start", "side", "goal_name", "goal_type", "desired"),
    "war_propose": ("war_name", "war_start"),
    "war_white_peace": ("war_name", "war_start"),
    "war_accept_set": ("war_name", "war_start", "desired"),
    "war_capitulate": ("war_name", "war_start"),

    # civic controls
    "interest_group_stage": ("name",),
    "interest_group_unstage": ("name",),
    "interest_group_reset": (),
    "interest_group_commit": ("asks",),
    "party_stage": ("party_name",),
    "party_unstage": ("party_name",),
    "character_interact": ("character_id", "index", "interaction"),
    "decision_take": ("name", "index", "asks"),
    "journal_button": ("key", "name", "instance", "index", "asks"),
    "trade_subsidy": ("good", "side", "level"),
    "confirm_popup_yes": ("description",),
    "confirm_popup_no": ("description",),
    "declare_bankruptcy": (),
})

_M4_FIELDS = {
    "decree_add": ("state_id", "decree_key"),
    "decree_remove": ("state_id", "decree_key"),
    "privatize_on": ("building_id",),
    "privatize_off": ("building_id",),
    "nationalize_building": ("building_id", "levels"),
    "company_establish": ("company_type_key",),
    "company_disband": ("company_id",),
    "company_charter_grant": ("company_id", "charter_key"),
    "company_charter_revoke": ("company_id", "charter_key"),
    "movement_bolster": ("movement_id",),
    "movement_suppress": ("movement_id",),
    "movement_stop_bolster": ("movement_id",),
    "movement_stop_suppress": ("movement_id",),
    "form_country": ("formation_id", "candidate_id"),
}
_FIELDS.update(_M4_FIELDS)
_M7_FIELDS = {
    "play_start_state": (
        "target_tag", "target_id", "state_id", "state", "play_key", "play_name",
    ),
    "play_start_return_state": (
        "target_tag", "target_id", "state_id", "state",
        "subject_tag", "subject_id", "subject_definition",
        "play_key", "play_name",
    ),
    "wargoal_add_state": (
        "play_fingerprint", "initiator_id", "target_id", "start",
        "play_key", "play_name", "war_goal_type", "war_goal_name",
        "draft_name", "holder_id", "holder_tag", "draft_target_id",
        "draft_state_id", "article_type", "state_id", "state",
    ),
    "wargoal_add_goods": (
        "play_fingerprint", "initiator_id", "target_id", "start",
        "play_key", "play_name", "war_goal_type", "war_goal_name",
        "draft_name", "holder_id", "holder_tag", "draft_target_id",
        "draft_state_id", "article_type", "goods_key", "goods_name",
        "quantity_milli",
    ),
    "treaty_send_state": (
        "target_tag", "target_id", "side", "article_type", "article",
        "first_id", "second_id", "state_id", "state",
    ),
    "treaty_send_goods": (
        "target_tag", "target_id", "side", "article_type", "article",
        "first_id", "second_id", "goods_key", "goods_name", "quantity_milli",
    ),
    "treaty_send_money": (
        "target_tag", "target_id", "side", "article_type", "article",
        "first_id", "second_id", "quantity_milli",
    ),
    "foreign_action_first_state": (
        "action_type", "action", "first_tag", "first_id",
        "second_tag", "second_id", "state_id", "state",
        "state_owner_id", "state_owner_tag",
    ),
    "foreign_action_second_state": (
        "action_type", "action", "first_tag", "first_id",
        "second_tag", "second_id", "state_id", "state",
        "state_owner_id", "state_owner_tag",
    ),
    "foreign_action_two_states": (
        "action_type", "action", "first_tag", "first_id",
        "second_tag", "second_id", "state_id", "state",
        "state_owner_id", "state_owner_tag",
        "second_state_id", "second_state",
        "second_state_owner_id", "second_state_owner_tag",
    ),
}
_FIELDS.update(_M7_FIELDS)
_M4_KINDS = frozenset(_M4_FIELDS)
_M7_KINDS = frozenset(_M7_FIELDS)
_CORE_KINDS = frozenset({
    "build", "priority", "pm", "tariff", "improve", "damage", "stop_improve",
    "stop_damage", "increase_relations", "damage_relations", "rivalry", "embargo",
    "research", "law", "assign", "institution", "tax", "civil", "milpay", "promote",
    "reform", "mobilize", "demobilize", "colonize", "pause_colony", "resume_colony",
    "journal", "decision", "event", "allow_expiry", "treaty_reply", "play_stance",
})
_CONTROL_KINDS = frozenset(_FIELDS) - _CORE_KINDS

_KIND_NAMES = {
    "build": "排建", "priority": "调整建造顺序", "pm": "生产方式", "tariff": "关税",
    "improve": "改善关系", "damage": "恶化关系", "stop_improve": "停止改善关系",
    "stop_damage": "停止恶化关系", "increase_relations": "改善关系",
    "damage_relations": "恶化关系", "rivalry": "宣布宿敌", "embargo": "实施禁运",
    "research": "科研", "law": "立法", "assign": "调任", "institution": "机构投资",
    "tax": "税率", "civil": "文官薪资", "milpay": "军饷", "promote": "晋升将领",
    "reform": "改组政府", "mobilize": "动员", "demobilize": "解除动员",
    "colonize": "殖民", "pause_colony": "暂停殖民", "resume_colony": "恢复殖民",
    "journal": "日志按钮", "decision": "决议", "event": "事件", "allow_expiry": "允许事件到期",
    "treaty_reply": "条约答复", "play_stance": "博弈表态",
    "construction_pause": "暂停建造", "construction_resume": "恢复建造",
    "queue_move": "移动建造队列", "queue_index": "调整队列位置",
    "queue_cancel": "取消建造队列项", "auto_expand_on": "开启自动扩建",
    "auto_expand_off": "关闭自动扩建", "construction_output_pause": "暂停建造部门产出",
    "construction_output_resume": "恢复建造部门产出", "downsize": "缩减建筑等级",
    "subsidy_on": "开启建筑补助", "subsidy_off": "关闭建筑补助",
    "pm_reset": "重置生产方式", "consumption_tax": "调整消费品税",
    "research_unlock": "解锁科技", "research_enqueue": "加入科研队列",
    "research_remove": "移出科研队列", "institution_stop": "停止机构投入",
    "law_stop": "停止立法", "incorporate_state": "合并地区",
    "disband_formation": "解散编制",
    "formation_create": "新建编制", "formation_split": "拆分编制",
    "formation_transfer": "移交编制人员", "naval_invasion": "发起海军登陆",
    "deploy_front": "调往战线",
    "deploy_preview": "预演调往战线", "deploy_status": "查询战线部署",
    "mob_option": "切换动员选项", "mob_all": "全部动员", "demob_all": "全部解除动员",
    "raise_conscripts": "征召后备兵", "supply_priority": "调整补给优先级",
    "borrow_setting": "调整征用设置", "commander_recruit": "招募指挥官",
    "commander_assign": "任命指挥官", "commander_unassign": "解除指挥官职务",
    "commander_order": "调整指挥官命令",
    "formation_station": "选中编制并驻扎",
    "strategic_objective": "选中编制并调整战略目标",
    "commander_promote": "晋升指挥官", "commander_recruit_reserve": "招募预备役指挥官",
    "unit_type_default": "设置默认兵种", "unit_group_upgrade": "升级兵种群",
    "unit_type_upgrade": "升级兵种", "unit_type_disband": "裁撤兵种人员",
    "recruit_unit": "征募部队", "naval_mission_create": "新建海军任务",
    "naval_mission_change": "更改海军任务", "naval_mission_stop": "停止海军任务",
    "naval_mission_area": "调整任务海域", "ship_queue": "建造舰船",
    "ship_queue_fleet": "为舰队建造舰船", "ship_cancel": "取消舰船建造",
    "ship_move": "调整舰船建造顺序", "shipyard_pause": "暂停造船厂",
    "shipyard_resume": "恢复造船厂", "shipyard_supply_level": "调整造船厂补给舰数量",
    "shipyard_default_fleet": "设置默认舰队", "ship_template_default": "设置默认舰船模板",
    "ship_flagship": "指定旗舰", "ship_unflagship": "取消旗舰",
    "ship_repair": "修理舰船", "ship_decommission": "退役舰船",
    "ship_retrofit": "改装舰船", "ship_cancel_retrofit": "取消舰船改装",
    "fleet_recall": "召回舰队", "fleet_replace_lost": "补充舰队损失",
    "screen_clear": "清理录屏画面", "wargoal_add": "追加战争目标",
    "game_speed": "调整游戏速度", "treaty_accept": "接受条约草案",
    "treaty_decline": "拒绝条约草案", "treaty_send": "发送条约提议",
    "play_support_initiator": "博弈支持发起方", "play_support_target": "博弈支持目标方",
    "play_declare_neutral": "博弈宣布中立", "play_yield": "退出博弈",
    "wargoal_primary": "设为首要战争目标", "foreign_action": "外交行动",
    "play_start": "发起外交博弈",
    "colony_growth_pause": "暂停殖民地增长", "colony_growth_resume": "恢复殖民地增长",
    "power_bloc_leave": "退出势力集团", "power_bloc_kick": "驱逐势力集团成员",
    "power_bloc_principle_upgrade": "升级集团原则", "interest_group_stage": "加入组阁",
    "interest_group_unstage": "移出组阁", "interest_group_reset": "重置组阁",
    "interest_group_commit": "确认组阁", "party_stage": "暂存入阁政党",
    "party_unstage": "撤回入阁政党", "overlord_action": "宗主国行动",
    "subject_action": "附属国行动", "war_goal_set": "勾选和约目标",
    "war_propose": "提出和约", "war_white_peace": "提出白和",
    "war_accept_set": "表态和约", "war_capitulate": "单方面投降",
    "character_interact": "人物互动",
    "decision_take": "执行决议", "journal_button": "按下日志按钮",
    "trade_subsidy": "调整贸易补助", "confirm_popup_yes": "确认弹窗",
    "confirm_popup_no": "拒绝弹窗", "declare_bankruptcy": "宣布破产",
    "decree_add": "颁布州法令", "decree_remove": "撤销州法令",
    "privatize_on": "开启建筑私有化", "privatize_off": "关闭建筑私有化",
    "nationalize_building": "国有化建筑", "company_establish": "成立公司",
    "company_disband": "解散公司", "company_charter_grant": "授予公司特许权",
    "company_charter_revoke": "撤销公司特许权", "movement_bolster": "扶持政治运动",
    "movement_suppress": "打压政治运动", "movement_stop_bolster": "停止扶持运动",
    "movement_stop_suppress": "停止打压运动", "form_country": "推进国家组建/统一",
    "play_start_state": "按州强制发起博弈",
    "play_start_return_state": "强制发起归还附属国州博弈",
    "wargoal_add_state": "追加选州战争目标",
    "wargoal_add_goods": "追加商品战争目标",
    "treaty_send_state": "发送选州条约",
    "treaty_send_goods": "发送商品条约",
    "treaty_send_money": "发送金额条约",
    "foreign_action_first_state": "执行本方选州外交",
    "foreign_action_second_state": "执行对方选州外交",
    "foreign_action_two_states": "执行双州外交",
}

_VALUE_NAMES = {
    "up": "上移", "down": "下移", "top": "置顶", "bottom": "置底",
    "army": "陆军", "fleet": "舰队", "navy": "海军",
    "regular": "正规军", "conscript": "征召兵",
    "mutual": "双向", "offer": "我方提议", "demand": "我方要求",
    "Export": "出口", "Import": "进口", "None": "取消",
    "Production": "生产", "Society": "社会", "Military": "军事", "Other": "其他",
    "attackers": "进攻方", "defenders": "防守方",
    "Advance": "推进", "Defend": "防守", "Blockade": "封锁", "Patrol": "巡逻",
    "Attack": "进攻", "Hold": "驻守", "Raid": "袭击", "Train": "训练", "Rest": "休整",
}

_FIELD_ALIASES = {
    "type": "building", "建筑": "building", "建筑类型": "building", "建筑种类": "building",
    "region": "state", "province": "state", "州": "state", "地区": "state", "省份": "state",
    "target": "country", "国家": "country", "目标": "country", "目标国": "country",
    "tier": "level", "档位": "level", "等级": "level",
    "tech": "name", "科技": "name", "科技名": "name", "technology": "name",
    "法案": "name", "法律": "name", "law": "name", "button": "name", "按钮": "name",
    "机构": "institution", "institution_name": "institution",
    "将领": "general", "将军": "general", "gen": "general",
    "军团": "army", "army_name": "army",
    "to": "new", "新": "new", "new_pm": "new",
    "from": "old", "旧": "old", "old_pm": "old",
    "goods": "good", "商品": "good",
    "选项": "option", "事件": "event", "回复": "reply",
    "bid": "building_id", "建筑编号": "building_id", "建筑id": "building_id",
    "building": "building_id",
    "direction": "move", "direction_name": "move", "方向": "move",
    "pos": "position", "位置": "position", "序号": "position",
    "queue_position": "position", "target_index": "index", "to_index": "index",
    "study": "category", "科技类型": "category", "tech_type": "category",
    "research_type": "category",
    "sid": "state_id", "州id": "state_id", "地区id": "state_id",
    "州名": "state", "地区名": "state",
    "formation": "formation_id", "unit": "formation_id", "编制": "formation_id",
    "formation_name": "formation_id", "编制id": "formation_id",
    "army": "army_id", "军团": "army_id", "军团id": "army_id",
    "front": "front_id", "战线": "front_id", "战线id": "front_id",
    "fleet": "fleet_id", "舰队": "fleet_id", "舰队id": "fleet_id",
    "character": "character_id", "人物": "character_id", "人物id": "character_id",
    "commander": "character_id", "将领": "character_id", "指挥官": "character_id",
    "模板": "template", "舰船模板": "template",
    "名称": "name", "名字": "name",
    "军种": "service", "役种": "service",
    "group_name": "group", "兵种群": "group", "组": "group",
    "兵种": "unit_type", "兵种名": "unit_type",
    "选项名": "option",
    "设置": "setting",
    "商品名": "good",
    "买卖方向": "side", "进出口": "side",
    "条款": "article", "条约条款": "article",
    "标题": "title",
    "博弈": "play", "play_name": "play",
    "play_id": "play",
    "发起国": "initiator", "发起方": "initiator",
    "other": "country", "对方国": "country",
    "国家id": "country_id", "国家编号": "country_id",
    "成员国": "member_tag", "成员": "member_tag",
    "成员id": "member_id", "成员国名": "member_name",
    "日志键": "key", "实例": "instance", "编号": "index",
    "询问": "asks", "需要确认": "asks",
    "互动": "interaction", "人物互动": "interaction",
    "描述": "description", "确认文字": "description",
    "速度": "speed", "ship_name": "ship", "舰船": "ship", "舰船名": "ship",
    "指纹": "fingerprint",
    "法令": "decree_key", "法令键": "decree_key", "decree": "decree_key",
    "公司类型键": "company_type_key", "company_type": "company_type_key",
    "特许权键": "charter_key", "特许权": "charter_key",
    "运动": "movement_id", "运动id": "movement_id", "movement": "movement_id",
    "国家组建": "formation_id", "统一": "formation_id",
}

_KIND_ALIASES = {
    "建造": "build", "排建": "build", "生产基地": "build",
    "优先级": "priority", "置顶": "priority", "队列": "priority",
    "生产方式": "pm", "关税": "tariff",
    "改善关系": "improve", "友好": "improve", "恶化关系": "damage", "恶化": "damage",
    "科研": "research", "研究": "research", "立法": "law", "法律": "law",
    "机构": "institution", "机构投资": "institution",
    "税率": "tax", "文官薪资": "civil", "军饷": "milpay",
    "晋升": "promote", "调任": "assign", "动员": "mobilize", "解除动员": "demobilize",
    "改组": "reform", "改组政府": "reform", "殖民": "colonize",
    "暂停殖民": "pause_colony", "恢复殖民": "resume_colony",
    "日志": "journal", "决议": "decision", "事件": "event", "允许到期": "allow_expiry",
    "条约": "treaty_reply", "条约回复": "treaty_reply",
    "表态": "play_stance", "外交表态": "play_stance",
}
for _kind, _name in _KIND_NAMES.items():
    _KIND_ALIASES.setdefault(_name, _kind)
_KIND_ALIASES.update({
    "队列上移": "queue_move", "队列下移": "queue_move", "队列置顶": "queue_move",
    "队列置底": "queue_move", "取消队列": "queue_cancel", "自动扩建": "auto_expand_on",
    "暂停建造部门": "construction_output_pause", "恢复建造部门": "construction_output_resume",
    "减少建筑": "downsize", "建筑补助": "subsidy_on", "消费品税": "consumption_tax",
    "解锁研究": "research_unlock", "科研入队": "research_enqueue", "科研出队": "research_remove",
    "停止机构": "institution_stop", "停止法律": "law_stop", "合并州": "incorporate_state",
    "战线部署": "deploy_front", "补给优先级": "supply_priority", "陆军补给": "supply_priority",
    "招募将领": "commander_recruit", "调任将领": "commander_assign",
    "解除将领": "commander_unassign", "晋升将领": "commander_promote",
    "将领命令": "commander_order", "指挥官命令": "commander_order",
    "驻扎所选部队": "formation_station", "部队驻扎": "formation_station",
    "战略目标": "strategic_objective", "设置战略目标": "strategic_objective",
    "取消战略目标": "strategic_objective",
    "海军任务": "naval_mission_create", "停止海军任务": "naval_mission_stop",
    "创建编制": "formation_create", "拆编": "formation_split",
    "转移编制": "formation_transfer", "海军登陆": "naval_invasion",
    "造船": "ship_queue", "造船厂暂停": "shipyard_pause", "造船厂恢复": "shipyard_resume",
    "旗舰": "ship_flagship", "修理舰船": "ship_repair", "退役舰船": "ship_decommission",
    "条约发送": "treaty_send", "发条约": "treaty_send",
    "接受条约": "treaty_accept", "拒绝条约": "treaty_decline",
    "支持发起方": "play_support_initiator", "支持目标方": "play_support_target",
    "宣布中立": "play_declare_neutral", "退出博弈": "play_yield",
    "清屏": "screen_clear", "追加战争目标": "wargoal_add",
    "战争目标": "wargoal_primary", "外交动作": "foreign_action",
    "发起外交博弈": "play_start",
    "暂停殖民地增长": "colony_growth_pause", "恢复殖民地增长": "colony_growth_resume",
    "退出集团": "power_bloc_leave", "驱逐成员": "power_bloc_kick",
    "升级集团原则": "power_bloc_principle_upgrade", "加入组阁": "interest_group_stage",
    "移出组阁": "interest_group_unstage", "重置组阁": "interest_group_reset",
    "确认组阁": "interest_group_commit", "人物互动": "character_interact",
    "暂存政党": "party_stage", "撤回政党": "party_unstage",
    "宗主国行动": "overlord_action", "附属国行动": "subject_action",
    "和约目标": "war_goal_set", "提出和约": "war_propose", "白和": "war_white_peace",
    "和约表态": "war_accept_set", "单方面投降": "war_capitulate",
    "执行决议": "decision_take", "日志按钮": "journal_button",
    "贸易补助": "trade_subsidy", "确认弹窗": "confirm_popup_yes",
    "拒绝弹窗": "confirm_popup_no", "破产": "declare_bankruptcy",
    "州法令": "decree_add", "颁布法令": "decree_add",
    "撤销法令": "decree_remove", "私有化": "privatize_on",
    "国有化": "nationalize_building", "公司": "company_establish",
    "政治运动": "movement_bolster", "国家统一": "form_country",
    "带州博弈": "play_start_state", "州博弈": "play_start_state",
    "归还州博弈": "play_start_return_state",
    "选州战争目标": "wargoal_add_state", "带商品战争目标": "wargoal_add_goods",
    "选州条约": "treaty_send_state", "商品条约": "treaty_send_goods",
    "金额条约": "treaty_send_money",
    "本方选州外交": "foreign_action_first_state",
    "对方选州外交": "foreign_action_second_state",
    "双州外交": "foreign_action_two_states",
})


def _token(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = text.replace("\u2010", "-").replace("\u2011", "-")
    return re.sub(r"[\s_\-–—·・•／/()（）]+", "", text)


def _codes(value, state=False):
    text = str(value).strip()
    out = {_token(text)}
    if state and text.upper().startswith("STATE_"):
        out.add(_token(text[6:]))
    return out


def _geo_kind(kind, field):
    if kind in _M7_KINDS:
        if field in (
                "state", "state_id", "second_state", "second_state_id",
                "draft_state_id", "second_state_name"):
            return "state"
        if field in (
                "target_tag", "target_id", "holder_id", "holder_tag",
                "subject_tag", "subject_id", "initiator_id",
                "draft_target_id",
                "first_tag", "first_id", "second_tag", "second_id",
                "state_owner_id", "state_owner_tag",
                "second_state_owner_id", "second_state_owner_tag"):
            return "country"
    if field == "state":
        return "state"
    if kind in ("decree_add", "decree_remove") and field == "state_id":
        return "state"
    if kind == "colonize" and field == "key":
        return "state"
    if kind in ("pause_colony", "resume_colony", "colony_growth_pause", "colony_growth_resume") \
            and field == "name":
        return "state"
    if kind == "naval_invasion" and field in ("state_id", "state_name"):
        return "state"
    if kind == "naval_mission_area" and field == "region":
        return "sea"
    if field in ("country", "initiator", "target", "member_tag", "other_tag"):
        return "country"
    return None


def _kind_help(kind):
    fields = _FIELDS.get(kind)
    name = _KIND_NAMES.get(kind, kind)
    if fields is None:
        return f"{name}（{kind}）：按当期 actions 的原始参数为准。"
    return f"{name}（{kind}）参数：{'、'.join(fields) if fields else '无'}"


class Cabinet:
    """A read-only view over one seat packet's visible action menu."""

    def __init__(self, packet):
        if not isinstance(packet, dict):
            raise TypeError("Cabinet 需要一个 seat packet dict")
        actions = packet.get("actions")
        if not isinstance(actions, dict):
            raise ValueError("packet 缺少 actions 字典")
        for key, action in actions.items():
            if not isinstance(action, list) or not action or not isinstance(action[0], str):
                raise ValueError(f"actions[{key!r}] 不是原始动作数组")
            int(key)
        _base(packet, ())
        self.packet = packet
        self.seat = str(packet.get("seat", ""))
        self.date = str(packet.get("date", ""))
        self.own = packet.get("own") or {}
        self.public = packet.get("public") or {}
        rows = [(int(key), action, topic) for key, action, topic in _menu(packet)]
        self._by_id = {number: action for number, action, _ in rows}
        self._topics = {number: topic for number, _, topic in rows}
        self._visible = {str(number): action for number, action, _ in rows}
        self.ids = [number for number, _, _ in rows]
        self.counts = Counter(action[0] for _, action, _ in rows)
        self._text_cache = {}
        self._name_cache = {}
        if self.own.get("mode") in ("event_only", "treaty_only") and not self.ids:
            raise ValueError("专会缺少可用选项")

    # ------------------------------------------------------------------ query

    def _item(self, number):
        action = self._by_id[number]
        return {
            "id": number,
            "kind": action[0],
            "args": list(action[1:]),
            "action": list(action),
            "text": self._text(number),
            "topic": self._topics[number],
        }

    def actions(self, kind=None, topic=None, query=None, limit=None):
        """Return matching visible actions: id, kind, args, action, text, topic."""
        kinds = None
        if kind is not None:
            wanted = [kind] if isinstance(kind, str) else list(kind)
            kinds = {self._kind_name(item) for item in wanted}
        out = []
        for number in self.ids:
            action = self._by_id[number]
            if kinds is not None and action[0] not in kinds:
                continue
            if topic is not None and self._topics[number] != topic:
                continue
            if query is not None and not self._matches(number, query):
                continue
            out.append(self._item(number))
            if limit is not None and len(out) >= limit:
                break
        return out

    def search(self, query, kind=None, topic=None, limit=None):
        """Whitespace-separated terms must all occur in text/args/kind/id."""
        return self.actions(kind=kind, topic=topic, query=query, limit=limit)

    def summary(self):
        topics = Counter(self._topics[i] for i in self.ids)
        return {"seat": self.seat, "date": self.date, "total": len(self.ids),
                "kinds": dict(self.counts.most_common()), "topics": dict(topics.most_common())}

    def _matches(self, number, query):
        terms = [t.casefold() for t in str(query).split() if t.strip()]
        if not terms:
            return True
        action = self._by_id[number]
        hay = " ".join((self._text(number), action[0], str(number),
                        json.dumps(action, ensure_ascii=False))).casefold()
        return all(term in hay for term in terms)

    # ---------------------------------------------------------------- explain

    def explain(self, target):
        """Explain a visible action by ID, action array or search() item; or a kind."""
        if isinstance(target, bool):
            raise ValueError("target 不能是 bool")
        if isinstance(target, int):
            return self._explain_id(target)
        if isinstance(target, str):
            text = target.strip()
            if text.lstrip("-").isdigit():
                return self._explain_id(int(text))
            kind = self._kind_name(text)
            if kind in self.counts:
                ids = [i for i in self.ids if self._by_id[i][0] == kind]
                return {"kind": kind, "count": len(ids), "help": _kind_help(kind),
                        "kind_label": _KIND_NAMES.get(kind, kind),
                        "fields": list(_FIELDS.get(kind, ())), "ids": ids}
            raise ValueError(f"无法解释 {target!r}：不是本包的动作编号或类型")
        if isinstance(target, dict):
            if "id" in target:
                return self._explain_id(int(target["id"]))
            if "action" in target:
                return self._explain_id(self._id_for_action(target["action"]))
            raise ValueError("动作 dict 需要含 id 或 action")
        if isinstance(target, (list, tuple)):
            return self._explain_id(self._id_for_action(target))
        raise TypeError("explain 需要 ID、原始动作数组、search() 项或类型名")

    def _explain_id(self, number):
        if number not in self._by_id:
            raise ValueError(f"编号 {number} 不在本包的可见 actions 中")
        action = self._by_id[number]
        fields = _FIELDS.get(action[0])
        arg_count = len(action) - 1
        parse_fields = fields and (
            arg_count == len(fields)
            or (action[0] == "form_country" and arg_count == 1)
        )
        params = dict(zip(fields, action[1:])) if parse_fields \
            else {f"arg{n}": value for n, value in enumerate(action[1:], 1)}
        return {"id": number, "kind": action[0], "topic": self._topics[number],
                "args": list(action[1:]), "action": list(action),
                "text": self._text(number), "params": params,
                "help": _kind_help(action[0])}

    def _id_for_action(self, action):
        matches = [i for i in self.ids if self._by_id[i] == list(action)]
        if not matches:
            raise ValueError("该动作不在本包的可见 actions 中")
        if len(matches) > 1:
            raise CabinetLookupError(f"该动作数组对应多个编号：{matches}",
                                     [self._item(i) for i in matches])
        return matches[0]

    # --------------------------------------------------------------- lookup id

    def find_all(self, kind, **params):
        """All visible action dicts of one kind matching named parameters."""
        canonical = self._kind_name(kind) if isinstance(kind, str) else kind
        if canonical not in self.counts:
            raise CabinetLookupError(f"本包没有类型 {kind!r} 的动作", [])
        fields = _FIELDS.get(canonical, ())
        numbers = [i for i in self.ids if self._by_id[i][0] == canonical]
        for name, query in params.items():
            if query is None:
                continue
            field = self._field_name(canonical, name)
            if field is None:
                raise ValueError(f"{canonical} 没有参数 {name!r}；可用：{', '.join(fields) or '（无）'}")
            pos = fields.index(field) + 1
            values = {str(self._by_id[i][pos]) for i in numbers if len(self._by_id[i]) > pos}
            allowed = self._match_values(query, field, canonical, values)
            if not allowed:
                preview = "、".join(sorted(values))
                raise CabinetLookupError(f"{canonical}.{field} 没有匹配 {query!r} 的取值；本包可选：{preview}", [])
            numbers = [i for i in numbers if len(self._by_id[i]) > pos and str(self._by_id[i][pos]) in allowed]
        return [self._item(i) for i in numbers]

    def find(self, kind, **params):
        """Return the single matching original ID; ambiguous hits raise with candidates."""
        items = self.find_all(kind, **params)
        if len(items) == 1:
            return items[0]["id"]
        if not items:
            raise CabinetLookupError(f"{kind} 没有匹配 {params} 的动作；可先用 search() 或 actions() 查看", [])
        lines = "\n".join(f"  {x['id']}: {x['text']}" for x in items)
        raise CabinetLookupError(
            f"{kind} 匹配到 {len(items)} 个动作，请补充参数或用 ID 选择：\n{lines}", items)

    # ---------------------------------------------------------- common helpers

    def build(self, building, state=None, levels=None, profit=None):
        """Convenience: build('<建筑>', '<州>') -> original ID."""
        params = {"building": building}
        for name, value in (("state", state), ("levels", levels), ("profit", profit)):
            if value is not None:
                params[name] = value
        return self.find("build", **params)

    def improve(self, country):
        return self.find("improve", country=country)

    def research(self, name):
        return self.find("research", name=name)

    def pm(self, building, state=None, new=None, old=None):
        params = {"building": building}
        for name, value in (("state", state), ("new", new), ("old", old)):
            if value is not None:
                params[name] = value
        return self.find("pm", **params)

    # ------------------------------------------------------- control helpers

    @staticmethod
    def _with(params, **extra):
        params.update({key: value for key, value in extra.items() if value is not None})
        return params

    def queue_move(self, position, building_id, move):
        return self.find("queue_move", position=position, building_id=building_id, move=move)

    def queue_index(self, position, building_id, index):
        return self.find("queue_index", position=position, building_id=building_id, index=index)

    def queue_cancel(self, position, building_id):
        return self.find("queue_cancel", position=position, building_id=building_id)

    def pause_construction(self):
        return self.find("construction_pause")

    def resume_construction(self):
        return self.find("construction_resume")

    def auto_expand(self, building_id, enabled=True):
        return self.find("auto_expand_on" if enabled else "auto_expand_off",
                         building_id=building_id)

    def construction_output(self, building_id, enabled=True):
        return self.find("construction_output_resume" if enabled
                         else "construction_output_pause", building_id=building_id)

    def downsize(self, building_id):
        return self.find("downsize", building_id=building_id)

    def building_subsidy(self, building_id, enabled=True):
        return self.find("subsidy_on" if enabled else "subsidy_off",
                         building_id=building_id)

    def reset_pm(self, building_id):
        return self.find("pm_reset", building_id=building_id)

    def consumption_tax(self, good):
        return self.find("consumption_tax", good=good)

    def research_action(self, action, category, name):
        kind = {
            "unlock": "research_unlock", "enqueue": "research_enqueue",
            "remove": "research_remove",
        }.get(action, action)
        return self.find(kind, category=category, name=name)

    def unlock_research(self, category, name):
        return self.research_action("unlock", category, name)

    def enqueue_research(self, category, name):
        return self.research_action("enqueue", category, name)

    def remove_research(self, category, name):
        return self.research_action("remove", category, name)

    def stop_institution(self, institution):
        return self.find("institution_stop", institution=institution)

    def stop_law(self, law=None):
        return self.find("law_stop", **self._with({}, law=law))

    def incorporate_state(self, state_id=None, state=None):
        return self.find("incorporate_state", **self._with({}, state_id=state_id, state=state))

    def disband_formation(self, service, formation_id):
        return self.find("disband_formation", service=service, formation_id=formation_id)

    def formation_create(self, service, hq):
        return self.find("formation_create", service=service, hq=hq)

    def formation_split(self, source_id, percent):
        return self.find("formation_split", source_id=source_id, percent=percent)

    def formation_transfer(self, source_id, target_id, percent):
        return self.find("formation_transfer", source_id=source_id,
                         target_id=target_id, percent=percent)

    def naval_invasion(self, state_id, state_name, army_id, fleet_id):
        return self.find("naval_invasion", state_id=state_id, state_name=state_name,
                         army_id=army_id, fleet_id=fleet_id)

    def deploy_front(self, army_id, front_id, fleet_id):
        return self.find("deploy_front", army_id=army_id, front_id=front_id,
                         fleet_id=fleet_id)

    def deploy_preview(self, army_id, front_id, fleet_id):
        return self.find("deploy_preview", army_id=army_id, front_id=front_id,
                         fleet_id=fleet_id)

    def deploy_status(self, army_id, front_id=None):
        return self.find("deploy_status",
                         **self._with({"army_id": army_id}, front_id=front_id))

    def mobilize_all(self):
        return self.find("mob_all")

    def demobilize_all(self):
        return self.find("demob_all")

    def mobilize_option(self, army_id, group, option):
        return self.find("mob_option", army_id=army_id, group=group, option=option)

    def raise_conscripts(self, army_id):
        return self.find("raise_conscripts", army_id=army_id)

    def supply_priority(self, army_id, level):
        return self.find("supply_priority", army_id=army_id, level=level)

    def borrow_setting(self, army_id, setting):
        return self.find("borrow_setting", army_id=army_id, setting=setting)

    def commander_recruit(self, character_id, formation_id, service):
        return self.find("commander_recruit", character_id=character_id,
                         formation_id=formation_id, service=service)

    def commander_assign(self, character_id, formation_id, service):
        return self.find("commander_assign", character_id=character_id,
                         formation_id=formation_id, service=service)

    def commander_unassign(self, character_id):
        return self.find("commander_unassign", character_id=character_id)

    def commander_order(self, character_id, order_name):
        return self.find("commander_order", character_id=character_id,
                         order_name=order_name)

    def formation_station(self, selection, state_id, state_name):
        return self.find("formation_station", selection=selection,
                         state_id=state_id, state_name=state_name)

    def strategic_objective(self, selection, state_id, state_name, desired):
        return self.find("strategic_objective", selection=selection,
                         state_id=state_id, state_name=state_name,
                         desired=bool(desired))

    def commander_promote(self, character_id):
        return self.find("commander_promote", character_id=character_id)

    def commander_recruit_reserve(self, character_id):
        return self.find("commander_recruit_reserve", character_id=character_id)

    def unit_type_default(self, army_id, group, unit_type):
        return self.find("unit_type_default", army_id=army_id, group=group,
                         unit_type=unit_type)

    def unit_group_upgrade(self, army_id, group):
        return self.find("unit_group_upgrade", army_id=army_id, group=group)

    def unit_type_upgrade(self, army_id, group, unit_type, service):
        return self.find("unit_type_upgrade", army_id=army_id, group=group,
                         unit_type=unit_type, service=service)

    def unit_type_disband(self, army_id, group, unit_type, service):
        return self.find("unit_type_disband", army_id=army_id, group=group,
                         unit_type=unit_type, service=service)

    def recruit_unit(self, state_id, building_id, army_id, unit_type):
        return self.find("recruit_unit", state_id=state_id, building_id=building_id,
                         army_id=army_id, unit_type=unit_type)

    def naval_mission_create(self, fleet_id, mission):
        return self.find("naval_mission_create", fleet_id=fleet_id, mission=mission)

    def naval_mission_change(self, fleet_id, mission):
        return self.find("naval_mission_change", fleet_id=fleet_id, mission=mission)

    def naval_mission_stop(self, fleet_id):
        return self.find("naval_mission_stop", fleet_id=fleet_id)

    def naval_mission_area(self, fleet_id, region):
        return self.find("naval_mission_area", fleet_id=fleet_id, region=region)

    def ship_queue(self, template, fleet_id=None):
        kind = "ship_queue_fleet" if fleet_id is not None else "ship_queue"
        return self.find(kind, **self._with({"template": template}, fleet_id=fleet_id))

    def ship_cancel(self, index):
        return self.find("ship_cancel", index=index)

    def ship_move(self, index, move):
        return self.find("ship_move", index=index, move=move)

    def shipyard_pause(self):
        return self.find("shipyard_pause")

    def shipyard_resume(self):
        return self.find("shipyard_resume")

    def shipyard_supply_level(self, level):
        return self.find("shipyard_supply_level", level=level)

    def shipyard_default_fleet(self, fleet_id):
        return self.find("shipyard_default_fleet", fleet_id=fleet_id)

    def ship_template_default(self, template):
        return self.find("ship_template_default", template=template)

    def ship_action(self, action, fleet_id, ship):
        kind = action if action.startswith("ship_") else "ship_" + action
        return self.find(kind, fleet_id=fleet_id, ship=ship)

    def ship_flagship(self, fleet_id, ship):
        return self.ship_action("flagship", fleet_id, ship)

    def ship_unflagship(self, fleet_id, ship):
        return self.ship_action("unflagship", fleet_id, ship)

    def ship_repair(self, fleet_id, ship):
        return self.ship_action("repair", fleet_id, ship)

    def ship_decommission(self, fleet_id, ship):
        return self.ship_action("decommission", fleet_id, ship)

    def ship_retrofit(self, fleet_id, ship):
        return self.ship_action("retrofit", fleet_id, ship)

    def ship_cancel_retrofit(self, fleet_id, ship):
        return self.ship_action("cancel_retrofit", fleet_id, ship)

    def fleet_recall(self, fleet_id):
        return self.find("fleet_recall", fleet_id=fleet_id)

    def fleet_replace_lost(self, fleet_id):
        return self.find("fleet_replace_lost", fleet_id=fleet_id)

    def screen_clear(self):
        return self.find("screen_clear")

    def wargoal_add(self, play_fp=None, type_name=None, target_tag=None, draft_name=None):
        return self.find("wargoal_add", play_fp=play_fp, type_name=type_name,
                         target_tag=target_tag, draft_name=draft_name)

    def game_speed(self, speed):
        return self.find("game_speed", speed=speed)

    def treaty_send(self, country, article, side="mutual", *, country_id=None,
                    region=None, title=None):
        params = {"country": country, "article": article, "side": side}
        return self.find("treaty_send",
                         **self._with(params, country_id=country_id, region=region,
                                      title=title))

    def treaty_reply(self, name, reply="accept", fingerprint=None):
        wanted = str(reply).strip().casefold()
        if wanted in ("accept", "yes", "接受"):
            kind = "treaty_accept"
        elif wanted in ("decline", "reject", "no", "拒绝"):
            kind = "treaty_decline"
        else:
            raise ValueError("treaty_reply 的 reply 应为 accept 或 decline")
        params = self._with({"name": name}, fingerprint=fingerprint)
        if kind in self.counts or "treaty_reply" not in self.counts:
            return self.find(kind, **params)
        return self.find("treaty_reply", reply=reply)

    def accept_treaty(self, name, fingerprint=None):
        return self.treaty_reply(name, "accept", fingerprint)

    def decline_treaty(self, name, fingerprint=None):
        return self.treaty_reply(name, "decline", fingerprint)

    def play_action(self, action, *, play=None, initiator=None, target=None,
                    fingerprint=None):
        aliases = {
            "support_initiator": "play_support_initiator",
            "support": "play_support_initiator",
            "support_target": "play_support_target",
            "neutral": "play_declare_neutral",
            "declare_neutral": "play_declare_neutral",
            "yield": "play_yield",
        }
        kind = aliases.get(action, action)
        params = self._with({}, play=play, initiator=initiator, target=target,
                            fingerprint=fingerprint)
        return self.find(kind, **params)

    def support_initiator(self, play=None, initiator=None, target=None, fingerprint=None):
        return self.play_action("play_support_initiator", play=play, initiator=initiator,
                                target=target, fingerprint=fingerprint)

    def support_target(self, play=None, initiator=None, target=None, fingerprint=None):
        return self.play_action("play_support_target", play=play, initiator=initiator,
                                target=target, fingerprint=fingerprint)

    def declare_neutral(self, play=None, initiator=None, target=None, fingerprint=None):
        return self.play_action("play_declare_neutral", play=play, initiator=initiator,
                                target=target, fingerprint=fingerprint)

    def yield_play(self, play=None, initiator=None, target=None, fingerprint=None):
        return self.play_action("play_yield", play=play, initiator=initiator,
                                target=target, fingerprint=fingerprint)

    def wargoal_primary(self, name=None, play_fingerprint=None, fingerprint=None):
        return self.find("wargoal_primary",
                         **self._with({}, name=name, play_fingerprint=play_fingerprint,
                                      fingerprint=fingerprint))

    def foreign_action(self, type, country=None, *, country_id=None, region=None,
                       title=None):
        return self.find("foreign_action",
                         **self._with({"type": type, "country": country},
                                      country_id=country_id, region=region, title=title))

    def play_start(self, other_tag=None, country_id=None, region=None,
                   play_name=None):
        return self.find("play_start",
                         **self._with({}, other_tag=other_tag, country_id=country_id,
                                      region=region, play_name=play_name))

    def play_start_state(self, target=None, state=None, play=None, **params):
        return self.find("play_start_state", **self._with(
            params, target=target, state=state, play=play))

    def play_start_return_state(self, target=None, state=None, subject=None,
                                play=None, **params):
        return self.find("play_start_return_state", **self._with(
            params, target=target, state=state, subject=subject, play=play))

    def wargoal_add_state(self, play=None, type=None, state=None, **params):
        return self.find("wargoal_add_state", **self._with(
            params, play=play, type=type, state=state))

    def wargoal_add_goods(self, play=None, type=None, goods=None, **params):
        return self.find("wargoal_add_goods", **self._with(
            params, play=play, type=type, goods=goods))

    def treaty_send_state(self, target=None, article=None, state=None, **params):
        return self.find("treaty_send_state", **self._with(
            params, target=target, article=article, state=state))

    def treaty_send_goods(self, target=None, article=None, goods=None, **params):
        return self.find("treaty_send_goods", **self._with(
            params, target=target, article=article, goods=goods))

    def treaty_send_money(self, target=None, article=None, quantity=None, **params):
        return self.find("treaty_send_money", **self._with(
            params, target=target, article=article, quantity=quantity))

    def foreign_action_first_state(self, action=None, target=None, state=None,
                                   **params):
        return self.find("foreign_action_first_state", **self._with(
            params, name=action, target=target, state=state))

    def foreign_action_second_state(self, action=None, target=None, state=None,
                                    **params):
        return self.find("foreign_action_second_state", **self._with(
            params, name=action, target=target, state=state))

    def foreign_action_two_states(self, action=None, target=None, state=None,
                                  second_state=None, **params):
        return self.find("foreign_action_two_states", **self._with(
            params, name=action, target=target, state=state,
            second_state_name=second_state))

    def colony_growth_pause(self, state_id=None, name=None):
        return self.find("colony_growth_pause",
                         **self._with({}, state_id=state_id, name=name))

    def colony_growth_resume(self, state_id=None, name=None):
        return self.find("colony_growth_resume",
                         **self._with({}, state_id=state_id, name=name))

    def power_bloc_leave(self, name=None):
        return self.find("power_bloc_leave", **self._with({}, name=name))

    def power_bloc_kick(self, member_tag, member_id=None, member_name=None):
        return self.find("power_bloc_kick",
                         **self._with({"member_tag": member_tag}, member_id=member_id,
                                      member_name=member_name))

    def power_bloc_principle_upgrade(self, group, name=None):
        return self.find("power_bloc_principle_upgrade",
                         **self._with({"group": group}, name=name))

    def overlord_action(self, action_type, other_tag, other_country_id, title=None):
        params = {"action_type": action_type, "other_tag": other_tag,
                  "other_country_id": other_country_id}
        return self.find("overlord_action", **self._with(params, title=title))

    def subject_action(self, action_type, other_tag, other_country_id, title=None):
        params = {"action_type": action_type, "other_tag": other_tag,
                  "other_country_id": other_country_id}
        return self.find("subject_action", **self._with(params, title=title))

    def war_goal_set(self, war_name, war_start, side, goal_name, goal_type, desired):
        return self.find("war_goal_set", war_name=war_name, war_start=war_start,
                         side=side, goal_name=goal_name, goal_type=goal_type,
                         desired=desired)

    def war_propose(self, war_name, war_start):
        return self.find("war_propose", war_name=war_name, war_start=war_start)

    def war_white_peace(self, war_name, war_start):
        return self.find("war_white_peace", war_name=war_name, war_start=war_start)

    def war_accept_set(self, war_name, war_start, desired):
        return self.find("war_accept_set", war_name=war_name, war_start=war_start,
                         desired=desired)

    def war_capitulate(self, war_name, war_start):
        return self.find("war_capitulate", war_name=war_name, war_start=war_start)

    def interest_group_stage(self, name):
        return self.find("interest_group_stage", name=name)

    def interest_group_unstage(self, name):
        return self.find("interest_group_unstage", name=name)

    def interest_group_reset(self):
        return self.find("interest_group_reset")

    def interest_group_commit(self, asks=None):
        """放在同轮政党和独立集团编辑票之后；不带提交票只预演。"""
        return self.find("interest_group_commit", **self._with({}, asks=asks))

    def party_stage(self, party_name):
        return self.find("party_stage", party_name=party_name)

    def party_unstage(self, party_name):
        return self.find("party_unstage", party_name=party_name)

    def character_interact(self, character_id, index, interaction):
        return self.find("character_interact", character_id=character_id, index=index,
                         interaction=interaction)

    def decision_take(self, name, index=None, asks=None):
        return self.find("decision_take",
                         **self._with({"name": name}, index=index, asks=asks))

    def journal_button(self, name, key=None, instance=None, index=None, asks=None):
        return self.find("journal_button",
                         **self._with({"name": name}, key=key, instance=instance,
                                      index=index, asks=asks))

    def trade_subsidy(self, good, side, level):
        return self.find("trade_subsidy", good=good, side=side, level=level)

    def confirm_popup(self, description, accept=True):
        return self.find("confirm_popup_yes" if accept else "confirm_popup_no",
                         description=description)

    def declare_bankruptcy(self):
        return self.find("declare_bankruptcy")

    # M4 bridge contract controls (reports/m4/contract.md).
    def decree_add(self, state_id, decree_key):
        return self.find("decree_add", state_id=state_id, decree_key=decree_key)

    def decree_remove(self, state_id, decree_key):
        return self.find("decree_remove", state_id=state_id, decree_key=decree_key)

    def privatize_on(self, building_id):
        return self.find("privatize_on", building_id=building_id)

    def privatize_off(self, building_id):
        return self.find("privatize_off", building_id=building_id)

    def nationalize_building(self, building_id, levels):
        return self.find("nationalize_building", building_id=building_id, levels=levels)

    def company_establish(self, company_type_key):
        return self.find("company_establish", company_type_key=company_type_key)

    def company_disband(self, company_id):
        return self.find("company_disband", company_id=company_id)

    def company_charter_grant(self, company_id, charter_key):
        return self.find("company_charter_grant", company_id=company_id,
                         charter_key=charter_key)

    def company_charter_revoke(self, company_id, charter_key):
        return self.find("company_charter_revoke", company_id=company_id,
                         charter_key=charter_key)

    def movement_bolster(self, movement_id):
        return self.find("movement_bolster", movement_id=movement_id)

    def movement_suppress(self, movement_id):
        return self.find("movement_suppress", movement_id=movement_id)

    def movement_stop_bolster(self, movement_id):
        return self.find("movement_stop_bolster", movement_id=movement_id)

    def movement_stop_suppress(self, movement_id):
        return self.find("movement_stop_suppress", movement_id=movement_id)

    def form_country(self, formation_id, candidate_id=None):
        if candidate_id is not None:
            return self.find("form_country", formation_id=formation_id,
                             candidate_id=candidate_id)
        items = [item for item in self.find_all(
            "form_country", formation_id=formation_id) if len(item["args"]) == 1]
        if len(items) == 1:
            return items[0]["id"]
        raise CabinetLookupError(
            "form_country 没有唯一直接成立动作；支持候选时请指定 candidate_id",
            items,
        )

    # Short aliases used by callers that mirror the bridge executor names.
    move_queue = queue_move
    move_queue_to = queue_index
    queue_to = queue_index
    cancel_queue = queue_cancel
    construction_pause = pause_construction
    construction_resume = resume_construction
    auto_expand_on = lambda self, building_id: self.auto_expand(building_id, True)
    auto_expand_off = lambda self, building_id: self.auto_expand(building_id, False)
    subsidy_on = lambda self, building_id: self.building_subsidy(building_id, True)
    subsidy_off = lambda self, building_id: self.building_subsidy(building_id, False)
    research_unlock = unlock_research
    research_enqueue = enqueue_research
    research_remove = remove_research
    institution_stop = stop_institution
    law_stop = stop_law
    deploy = deploy_front
    mob_all = mobilize_all
    demob_all = demobilize_all
    naval_mission = naval_mission_create
    shipyard_supply = shipyard_supply_level
    reply_treaty = treaty_reply
    diplomatic_action = foreign_action
    play_support_initiator = support_initiator
    play_support_target = support_target
    play_declare_neutral = declare_neutral
    leave_bloc = power_bloc_leave
    kick_member = power_bloc_kick
    upgrade_bloc_principle = power_bloc_principle_upgrade
    pause_colony_growth = colony_growth_pause
    resume_colony_growth = colony_growth_resume
    take_decision = decision_take
    press_journal = journal_button
    answer_confirmation = confirm_popup

    def confirm_popup_yes(self, description):
        return self.confirm_popup(description, True)

    def confirm_popup_no(self, description):
        return self.confirm_popup(description, False)

    # -------------------------------------------------------------- decisions

    def decision(self, picks=(), *, line="", why="", watch="", strategy=""):
        """Serialize picks into the dict consumed by bridge/campaign.check_vote.

        Visible-menu rules are the same as ``coach.decide`` via ``coach._reply``.
        The referee still checks hidden IDs (mutual-exclusion groups) on play.
        """
        ids = [self._pick_id(p) for p in picks]
        reply = _reply({"picks": ids, "line": line, "why": why, "watch": watch,
                        "strategy": strategy}, self._visible, self.own)
        return {
            "seat": self.seat,
            "date": self.date,
            "provided_ids": list(self.ids),
            "picks": reply["picks"],
            "chosen": reply["chosen"],
            "line": reply["line"],
            "why": reply["why"],
            "watch": reply["watch"],
            "strategy": reply["strategy"],
        }

    def check(self, picks):
        """Run the visible-menu checks; hidden conflict groups remain referee-only."""
        ids = [self._pick_id(p) for p in picks]
        _reply({"picks": ids}, self._visible, self.own)
        return ids

    def _pick_id(self, item):
        if type(item) is bool:
            raise ValueError("picks 不能包含 bool")
        if type(item) is int:
            return item
        if isinstance(item, str) and item.strip().lstrip("-").isdigit():
            return int(item)
        if isinstance(item, dict):
            if "id" in item:
                return int(item["id"])
            if "action" in item:
                return self._id_for_action(item["action"])
        if isinstance(item, (list, tuple)):
            return self._id_for_action(item)
        raise TypeError(f"无法把 {item!r} 当作动作编号")

    # ------------------------------------------------------------------- text

    def _text(self, number):
        if number not in self._text_cache:
            self._text_cache[number] = self._make_text(self._by_id[number])
        return self._text_cache[number]

    def _shown_action(self, action):
        kind = action[0]
        v = action[1:]
        if kind in ("build", "pm") and len(v) >= 2:
            return [kind, v[0], self._display("state", v[1]), *v[2:]]
        if kind == "priority" and len(v) >= 3:
            return [kind, v[0], v[1], self._display("state", v[2])]
        if kind == "play_stance" and len(v) >= 4:
            return [kind, v[0], v[1], self._display("country", v[2]),
                    self._display("country", v[3]), *v[4:]]
        return action

    def _make_text(self, action):
        kind = action[0]
        v = action[1:]
        if kind in _CONTROL_KINDS:
            return self._control_text(kind, v)
        text = action_text(self._shown_action(action))
        if not text:
            return " ".join(str(x) for x in action)
        if kind == "build" and len(v) == 4:
            tail = f"，每级参考利润 {v[3]}" if v[3] else ""
            return f"{text}（现有 {v[2]} 级{tail}）"
        if kind == "pm" and len(v) == 6:
            delta = "" if not v[5] else "；变化 " + json.dumps(v[5], ensure_ascii=False, separators=(",", ":"))
            return f"{text}（{v[2]} 级，{label(v[3])} → {label(v[4])}{delta}）"
        if kind == "institution" and len(v) == 2:
            return f"将机构「{v[0]}」的投入等级设为 {v[1]}"
        if kind == "reform" and len(v) == 4:
            return f"{text}（方案 {v[0]}，激进派 {v[2]}，效忠派 {v[3]}）"
        if kind == "event" and len(v) >= 3:
            title = self._event_title(v[0])
            return f"事件「{title or v[0]}」选项 {v[1]}：{v[2]}"
        if kind in ("mobilize", "demobilize") and v:
            name = v[1] if len(v) > 1 else v[0]
            return f"{'动员' if kind == 'mobilize' else '解除动员'}军团：{name}（{v[0]}）"
        if kind == "colonize" and len(v) >= 2:
            return f"在{v[1]}发起殖民（{v[0]}）"
        if kind == "play_stance" and len(v) >= 7:
            return f"{text}（{v[4]}，开局 {v[5]}，升级数 {v[6]}）"
        if kind in ("improve", "damage") and len(v) == 1:
            fee = ((self.own.get("diplomacy") or {}).get("upkeep") or {}).get(v[0], {}).get(kind)
            if fee is not None:
                return f"{text}（约 {fee} 影响力/周）"
        return text

    def _control_text(self, kind, v):
        title = _KIND_NAMES[kind]

        def name(value):
            text = str(value)
            return _VALUE_NAMES.get(text, self._display("value", value))

        def country(value):
            return self._display("country", value)

        def state(value):
            return self._display("state", value)

        def sea(value):
            return self._display("sea", value)

        def ask(value):
            return "需要确认" if value is True else "直接提交" if value is False else str(value)

        def military_name(ident, sections=("armies", "fleets", "fronts")):
            for key in ("operations_controls", "military_controls"):
                controls = self.own.get(key) or {}
                for section in sections:
                    for row in controls.get(section) or ():
                        if str(row.get("id")) == str(ident):
                            return str(row.get("name") or ident)
            controls = self.own.get("military_controls") or {}
            officers = controls.get("officers") or {}
            for rows in officers.values():
                if isinstance(rows, list):
                    for row in rows:
                        if isinstance(row, dict) and str(row.get("id")) == str(ident):
                            return str(row.get("name") or ident)
            for row in self.own.get("armies") or ():
                if isinstance(row, dict) and str(row.get("id") or row.get("name")) == str(ident):
                    return str(row.get("name") or ident)
            return str(ident)

        def building_name(ident):
            for row in self.own.get("construction_queue") or ():
                if str(row.get("building_id")) == str(ident):
                    return f"{label(row.get('project', ident))}（#{ident}）"
            owned = self._display("building_id", ident)
            if owned != str(ident):
                return owned
            return f"建筑 #{ident}"

        def amount(value):
            try:
                milli = int(str(value))
            except (TypeError, ValueError):
                return str(value)
            return f"{milli / 1000:.3f}".rstrip("0").rstrip(".")

        if kind == "play_start_state" and len(v) >= 6:
            return (f"{title}：对{country(v[0])}的{state(v[3])}"
                    f"发起「{name(v[5])}」")
        if kind == "play_start_return_state" and len(v) >= 9:
            return (f"{title}：对{country(v[0])}发起"
                    f"「{name(v[8])}」，{state(v[3])} → {country(v[4])}")
        if kind == "wargoal_add_state" and len(v) >= 16:
            return (f"{title}：{name(v[5])}（{country(v[1])} → {country(v[2])}）"
                    f" / {name(v[7])} / {state(v[15])}")
        if kind == "wargoal_add_goods" and len(v) >= 17:
            return (f"{title}：{name(v[5])}（{country(v[1])} → {country(v[2])}）"
                    f" / {name(v[7])} / {name(v[15])} {amount(v[16])}")
        if kind == "treaty_send_state" and len(v) >= 9:
            return (f"{title}：{country(v[0])} / {name(v[2])} / "
                    f"{name(v[4])} / {state(v[8])}")
        if kind == "treaty_send_goods" and len(v) >= 10:
            return (f"{title}：{country(v[0])} / {name(v[2])} / "
                    f"{name(v[4])} / {name(v[8])} {amount(v[9])}")
        if kind == "treaty_send_money" and len(v) >= 8:
            return (f"{title}：{country(v[0])} / {name(v[2])} / "
                    f"{name(v[4])} / {amount(v[7])}")
        if kind in ("foreign_action_first_state",
                    "foreign_action_second_state") and len(v) >= 10:
            side = "本国" if kind == "foreign_action_first_state" else "对方"
            return (f"{title}：对{country(v[4])}执行「{name(v[1])}」，"
                    f"选择{side}州 {state(v[7])}")
        if kind == "foreign_action_two_states" and len(v) >= 14:
            return (f"{title}：{country(v[2])} / {country(v[4])}，"
                    f"执行「{name(v[1])}」：{state(v[7])} ↔ {state(v[11])}")
        if kind in ("decree_add", "decree_remove"):
            target = state(v[0]) if v else "未指定地区"
            decree = name(v[1]) if len(v) > 1 else "未指定法令"
            return f"{title}：{target} / {decree}"
        if kind in ("privatize_on", "privatize_off"):
            return f"{title}：{building_name(v[0]) if v else '未指定建筑'}"
        if kind == "nationalize_building":
            levels = f"{v[1]} 级" if len(v) > 1 else "国家规定级数"
            return f"{title}：{building_name(v[0]) if v else '未指定建筑'} / {levels}"
        if kind == "company_establish":
            company = self._display("company_type_key", v[0]) if v else "未指定公司"
            return f"{title}：{company}"
        if kind == "company_disband":
            company = self._display("company_id", v[0]) if v else "未指定公司"
            return f"{title}：{company}"
        if kind in ("company_charter_grant", "company_charter_revoke"):
            company = self._display("company_id", v[0]) if v else "未指定公司"
            charter = self._display("charter_key", v[1]) if len(v) > 1 else "未指定特许权"
            return f"{title}：{company} / {charter}"
        if kind in ("movement_bolster", "movement_suppress",
                    "movement_stop_bolster", "movement_stop_suppress"):
            movement = self._display("movement_id", v[0]) if v else "未指定运动"
            return f"{title}：{movement}"
        if kind == "form_country":
            formation = self._display("formation_id", v[0]) if v else "未指定组建"
            if len(v) > 1:
                candidate = self._display("candidate_id", v[1])
                return f"{title}：{formation} / 候选 {candidate}"
            return f"{title}：{formation}"
        if kind in {
            "construction_pause", "construction_resume", "mob_all", "demob_all",
            "shipyard_pause", "shipyard_resume", "interest_group_reset",
            "declare_bankruptcy",
        }:
            return title
        if kind in {
            "auto_expand_on", "auto_expand_off", "construction_output_pause",
            "construction_output_resume", "downsize", "subsidy_on", "subsidy_off",
            "pm_reset",
        }:
            return f"{title}：{building_name(v[0]) if v else '未指定建筑'}"
        if kind in ("queue_move", "queue_index", "queue_cancel"):
            building = building_name(v[1]) if len(v) > 1 else "未指定建筑"
            tail = name(v[2]) if kind == "queue_move" and len(v) > 2 else (
                f"→ 序号 {v[2]}" if kind == "queue_index" and len(v) > 2 else "")
            return f"{title}：第 {v[0] if v else '?'} 项 {building}{'，' + tail if tail else ''}"
        if kind == "consumption_tax":
            return f"{title}：{name(v[0]) if v else '未指定商品'}"
        if kind in ("research_unlock", "research_enqueue", "research_remove"):
            category = name(v[0]) if v else "?"
            tech = label(v[1]) if len(v) > 1 else "未指定科技"
            return f"{title}：{category} · {tech}"
        if kind in ("institution_stop", "law_stop"):
            return f"{title}：{label(v[0]) if v else '未指定目标'}"
        if kind == "incorporate_state":
            return f"{title}：{state(v[1]) if len(v) > 1 else v[0] if v else '未指定地区'}" + (
                f"（#{v[0]}）" if v else "")
        if kind == "disband_formation":
            service = name(v[0]) if v else "陆军"
            return f"{title}：{service}编制 {military_name(v[1] if len(v) > 1 else '?')}"
        if kind == "formation_create":
            service = name(v[0]) if v else "?"
            hq = label(v[1]) if len(v) > 1 else "未指定总部"
            return f"{title}：{service} → {hq}"
        if kind == "formation_split":
            source = military_name(v[0] if v else "?")
            percent = v[1] if len(v) > 1 else "?"
            return f"{title}：{source} → {percent}%"
        if kind == "formation_transfer":
            source = military_name(v[0] if v else "?")
            target = military_name(v[1] if len(v) > 1 else "?")
            percent = v[2] if len(v) > 2 else "?"
            return f"{title}：{source} → {target}（{percent}%）"
        if kind == "naval_invasion":
            target = state(v[1]) if len(v) > 1 else (v[0] if v else "未指定州")
            army = military_name(v[2] if len(v) > 2 else "?", ("armies",))
            fleet = military_name(v[3] if len(v) > 3 else "?", ("fleets",))
            ident = f"（#{v[0]}）" if v else ""
            return f"{title}：{army} + {fleet} → {target}{ident}"
        if kind in ("deploy_front", "deploy_preview"):
            army = military_name(v[0] if v else "?")
            front = military_name(v[1] if len(v) > 1 else "?", ("fronts",))
            fleet = military_name(v[2] if len(v) > 2 else "?", ("fleets",))
            return f"{title}：{army} → {front}，运输舰队 {fleet}"
        if kind == "deploy_status":
            army = military_name(v[0] if v else "?")
            front = military_name(v[1], ("fronts",)) if len(v) > 1 and str(v[1]) not in ("", "-") else "当前战线"
            return f"{title}：{army} · {front}"
        if kind == "mob_option":
            return f"{title}：{military_name(v[0])} / {label(v[1])} / {label(v[2])}"
        if kind == "raise_conscripts":
            return f"{title}：{military_name(v[0] if v else '?')}"
        if kind == "supply_priority":
            return f"{title}：{military_name(v[0])} → {name(v[1])}"
        if kind == "borrow_setting":
            return f"{title}：{military_name(v[0])} → {label(v[1])}"
        if kind in ("commander_recruit", "commander_assign"):
            character = military_name(v[0] if v else "?")
            formation = military_name(v[1] if len(v) > 1 else "?",
                                      ("armies", "fleets"))
            service = name(v[2]) if len(v) > 2 else ""
            return f"{title}：{character} → {formation}" + (f"（{service}）" if service else "")
        if kind in ("commander_unassign", "commander_promote", "commander_recruit_reserve"):
            return f"{title}：{military_name(v[0] if v else '?')}"
        if kind == "commander_order":
            character = military_name(v[0] if v else "?")
            order = name(v[1]) if len(v) > 1 else "未指定命令"
            return f"{title}：{character} → {order}"
        if kind in ("formation_station", "strategic_objective"):
            target = name(v[2]) if len(v) > 2 else str(v[1] if len(v) > 1 else "?")
            formation = str(v[0]) if v else "?"
            service, _, ident = formation.partition(":")
            if service in ("army", "fleet") and ident:
                formation = military_name(ident, ("armies" if service == "army" else "fleets",))
            if kind == "formation_station":
                return f"{title}：{formation} → {target}"
            desired = "设置" if len(v) > 3 and v[3] else "取消"
            return f"{title}：{formation} · {desired} → {target}"
        if kind == "unit_group_upgrade":
            return f"{title}：{military_name(v[0])} / {label(v[1])}"
        if kind in ("unit_type_default", "unit_type_upgrade", "unit_type_disband"):
            army = military_name(v[0])
            group = label(v[1])
            unit = label(v[2]) if len(v) > 2 else "?"
            service = f" · {name(v[3])}" if len(v) > 3 else ""
            return f"{title}：{army} / {group} / {unit}{service}"
        if kind == "recruit_unit":
            return (f"{title}：{military_name(v[2])}征募{label(v[3])}"
                    f"（地区 #{v[0]}，建筑 #{v[1]}）")
        if kind in ("naval_mission_create", "naval_mission_change"):
            return f"{title}：{military_name(v[0], ('fleets',))} → {label(v[1])}"
        if kind == "naval_mission_stop":
            return f"{title}：{military_name(v[0], ('fleets',))}"
        if kind == "naval_mission_area":
            return f"{title}：{military_name(v[0], ('fleets',))} → {sea(v[1])}"
        if kind == "ship_queue":
            return f"{title}：{label(v[0])}"
        if kind == "ship_queue_fleet":
            return f"{title}：{label(v[0])} → {military_name(v[1], ('fleets',))}"
        if kind == "ship_cancel":
            return f"{title}：序号 {v[0]}"
        if kind == "ship_move":
            return f"{title}：序号 {v[0]} {name(v[1])}"
        if kind == "shipyard_supply_level":
            return f"{title}：{name(v[0])}"
        if kind == "shipyard_default_fleet":
            return f"{title}：{military_name(v[0], ('fleets',))}"
        if kind == "ship_template_default":
            return f"{title}：{label(v[0])}"
        if kind.startswith("ship_") and len(v) >= 2:
            return f"{title}：{military_name(v[0], ('fleets',))} / {label(v[1])}"
        if kind in ("fleet_recall", "fleet_replace_lost"):
            return f"{title}：{military_name(v[0], ('fleets',))}"
        if kind == "screen_clear":
            return title
        if kind == "wargoal_add":
            return f"{title}：{country(v[2])} · {label(v[1])} · {label(v[3])}"
        if kind == "game_speed":
            return f"{title}：{v[0]} 档"
        if kind in ("treaty_accept", "treaty_decline"):
            suffix = f"（草案 {v[1]}）" if len(v) > 1 else ""
            return f"{title}：{label(v[0])}{suffix}"
        if kind == "treaty_send":
            target = country(v[0])
            side = name(v[3]) if len(v) > 3 else ""
            article = label(v[4]) if len(v) > 4 else ""
            title_text = label(v[5]) if len(v) > 5 else ""
            suffix = side + (f"；{title_text}" if title_text and title_text != article else "")
            return f"{title}：向{target}发送「{article}」" + (f"（{suffix}）" if suffix else "")
        if kind.startswith("play_") and kind not in ("play_stance", "play_start"):
            play = label(v[0]) if v else "?"
            return f"{title}：{play}（{country(v[1])} → {country(v[2])}）"
        if kind == "play_start":
            return f"{title}：对{country(v[0])}发起「{label(v[3])}」"
        if kind == "wargoal_primary":
            return f"{title}：{label(v[0])}"
        if kind == "foreign_action":
            target = country(v[1]) if len(v) > 1 else "?"
            action = label(v[4]) if len(v) > 4 else label(v[0])
            return f"{title}：对{target}{action}"
        if kind in ("colony_growth_pause", "colony_growth_resume"):
            return f"{title}：{state(v[1]) if len(v) > 1 else state(v[0])}"
        if kind == "power_bloc_leave":
            return f"{title}：{label(v[0])}"
        if kind == "power_bloc_kick":
            return (f"{title}：{label(v[2]) if len(v) > 2 else v[0]}"
                    f"（{v[0]}，ID {v[1] if len(v) > 1 else '?'}）")
        if kind == "power_bloc_principle_upgrade":
            return f"{title}：{label(v[1]) if len(v) > 1 else label(v[0])}"
        if kind in ("overlord_action", "subject_action"):
            target = country(v[1]) if len(v) > 1 else "?"
            ident = f"（#{v[2]}）" if len(v) > 2 else ""
            action = label(v[3]) if len(v) > 3 and v[3] else (
                label(v[0]) if v else "未指定行动")
            return f"{title}：对{target}{ident}执行「{action}」"
        if kind == "war_goal_set":
            war = label(v[0]) if v else "未指定战争"
            start = f"（{v[1]}）" if len(v) > 1 else ""
            side = name(v[2]) if len(v) > 2 else "?"
            goal = label(v[3]) if len(v) > 3 else "?"
            goal_type = label(v[4]) if len(v) > 4 else "?"
            desired = "勾选" if len(v) > 5 and v[5] is True else "撤销"
            return f"{title}：{war}{start} / {side} / {goal}（{goal_type}）→ {desired}"
        if kind in ("war_propose", "war_white_peace", "war_capitulate"):
            war = label(v[0]) if v else "未指定战争"
            start = f"（{v[1]}）" if len(v) > 1 else ""
            return f"{title}：{war}{start}"
        if kind == "war_accept_set":
            war = label(v[0]) if v else "未指定战争"
            start = f"（{v[1]}）" if len(v) > 1 else ""
            desired = "接受" if len(v) > 2 and v[2] is True else "拒绝"
            return f"{title}：{war}{start} → {desired}"
        if kind in ("interest_group_stage", "interest_group_unstage"):
            return f"{title}：{label(v[0])}"
        if kind in ("party_stage", "party_unstage"):
            return f"{title}：{label(v[0])}"
        if kind == "interest_group_commit":
            return f"{title}（{ask(v[0]) if v else '未标明确认方式'}）"
        if kind == "character_interact":
            return (f"{title}：人物 {v[0]} · 第 {v[1]} 项 · {label(v[2])}"
                    if len(v) > 2 else title)
        if kind == "decision_take":
            suffix = f"（{ask(v[2])}）" if len(v) > 2 else ""
            return f"{title}：{label(v[0])}{suffix}"
        if kind == "journal_button":
            journal = label(v[0])
            button = label(v[1]) if len(v) > 1 else title
            suffix = f"（{ask(v[4])}）" if len(v) > 4 else ""
            return f"{title}：{journal} / {button}{suffix}"
        if kind == "trade_subsidy":
            return (f"{title}：{name(v[0])} · {name(v[1])} · {name(v[2])}"
                    if len(v) > 2 else title)
        if kind in ("confirm_popup_yes", "confirm_popup_no"):
            return f"{title}：{v[0] if v else '当前窗口'}"
        return f"{title}：" + " / ".join(name(item) for item in v)

    def _event_title(self, event):
        for row in self.own.get("events") or ():
            if row.get("id") == event:
                return row.get("title")
        return None

    @staticmethod
    def _rows(value):
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
        if isinstance(value, dict):
            return [row for row in value.values() if isinstance(row, dict)]
        return []

    def _entity_info(self, field, value):
        """Return the display label and current-packet names for one entity ID."""
        raw = str(value)
        shown = label(value) if not isinstance(value, (dict, list)) else raw
        terms = [raw]

        def append(*values):
            for item in values:
                if item is not None and str(item):
                    terms.append(str(item))

        if field in ("state", "state_id", "state_name"):
            operations = self.own.get("operations_controls") or {}
            sources = [
                self.own.get("state_decrees"),
                operations.get("naval_invasion_targets"),
                operations.get("existing_invasion_targets"),
            ]
            found = False
            for source in sources:
                for row in self._rows(source):
                    names = [
                        str(value) for value in (
                            row.get("state_id"), row.get("state_name")
                        ) if value is not None
                    ]
                    if raw not in names:
                        continue
                    if row.get("state_name"):
                        shown = str(row["state_name"])
                    append(row.get("state_id"), row.get("state_name"))
                    found = True
                    break
                if found:
                    break
        elif field in ("army_id", "fleet_id", "source_id", "target_id"):
            sections = (
                ("armies",) if field == "army_id" else
                ("fleets",) if field == "fleet_id" else
                ("armies", "fleets")
            )
            found = False
            for key in ("operations_controls", "military_controls"):
                controls = self.own.get(key) or {}
                for section in sections:
                    for row in self._rows(controls.get(section)):
                        if str(row.get("id")) != raw:
                            continue
                        shown = str(row.get("name") or raw)
                        append(row.get("id"), row.get("name"))
                        found = True
                        break
                    if found:
                        break
                if found:
                    break
        elif field == "building_id":
            for row in self._rows(self.own.get("building_ownership")):
                if str(row.get("building_id")) != raw:
                    continue
                kind = row.get("building_type")
                state_id = row.get("state_id")
                kind_text = label(kind) if kind is not None else raw
                state_text = self._display("state_id", state_id) if state_id is not None else ""
                append(kind, kind_text, state_id, state_text)
                if state_text:
                    shown = f"{kind_text}（{state_text} · {raw}）"
                elif kind is not None:
                    shown = f"{kind_text}（{raw}）"
                break
        elif field == "company_type_key":
            companies = self.own.get("companies") or {}
            for row in self._rows(companies.get("available")):
                if str(row.get("key")) == raw:
                    shown = str(row.get("name") or raw)
                    append(row.get("key"), row.get("name"))
                    if shown != raw:
                        shown = f"{shown}（{raw}）"
                    break
        elif field == "company_id":
            companies = self.own.get("companies") or {}
            for row in self._rows(companies.get("established")):
                if str(row.get("id")) == raw:
                    shown = str(row.get("name") or raw)
                    append(row.get("id"), row.get("key"), row.get("name"))
                    if shown != raw:
                        shown = f"{shown}（{raw}）"
                    break
        elif field == "charter_key":
            companies = self.own.get("companies") or {}
            for company in self._rows(companies.get("established")):
                for row in self._rows(company.get("charters")):
                    if str(row.get("key")) == raw:
                        shown = str(row.get("name") or raw)
                        append(row.get("key"), row.get("name"))
                        break
                else:
                    continue
                break
        elif field == "movement_id":
            for row in self._rows(self.own.get("political_movements")):
                if str(row.get("id")) == raw:
                    shown = str(row.get("name") or raw)
                    append(row.get("id"), row.get("name"))
                    break
        elif field == "formation_id":
            for row in self._rows(self.own.get("country_formations")):
                if str(row.get("id")) == raw:
                    shown = str(row.get("name") or raw)
                    append(row.get("id"), row.get("name"))
                    break
        elif field == "candidate_id":
            for row in self._rows(self.own.get("country_formations")):
                for candidate in self._rows(row.get("support_candidates")):
                    if str(candidate.get("id")) != raw:
                        continue
                    shown = str(candidate.get("name") or raw)
                    append(candidate.get("id"), candidate.get("name"))
                    if shown != raw:
                        shown = f"{shown}（{raw}）"
                    break
                else:
                    continue
                break
        elif field == "character_id":
            officers = (self.own.get("military_controls") or {}).get("officers") or {}
            for rows in officers.values():
                for row in self._rows(rows):
                    if str(row.get("id")) != raw:
                        continue
                    shown = str(row.get("name") or raw)
                    append(row.get("id"), row.get("name"))
                    break
                if shown != raw:
                    break
        return shown, [item for item in dict.fromkeys(terms) if item]

    def _display(self, field, value):
        key = (field, str(value))
        if key in self._name_cache:
            return self._name_cache[key]
        text = str(value)
        named, _ = self._entity_info(field, value)
        if named != text:
            self._name_cache[key] = named
            return named
        if field in ("state", "state_id", "country", "sea"):
            state = field in ("state", "state_id")
            for row in atlas.lookup(text, kind="state" if state else field):
                if _codes(row.get("key", ""), state) & _codes(text, state):
                    name = str(row.get("name") or text)
                    self._name_cache[key] = name
                    return name
        self._name_cache[key] = text
        return text

    # -------------------------------------------------------------- resolving

    def _kind_name(self, name):
        if name in self.counts:
            return name
        mapped = _KIND_ALIASES.get(name)
        if mapped in self.counts:
            return mapped
        for kind, shown in _KIND_NAMES.items():
            if shown == name and kind in self.counts:
                return kind
        low = str(name).casefold()
        for key in self.counts:
            if key.casefold() == low:
                return key
        if mapped:
            return mapped
        return str(name)

    @staticmethod
    def _field_name(kind, name):
        fields = _FIELDS.get(kind, ())
        if name in fields:
            return name
        if kind in _M7_KINDS:
            if kind in ("play_start_state", "play_start_return_state"):
                if name in ("target", "target_country", "country", "other",
                            "目标", "目标国", "国家"):
                    return "target_tag"
                if name in ("cid", "country_id", "国家id", "国家编号"):
                    return "target_id"
                if name in ("play", "type", "name", "title", "play_name",
                            "博弈", "博弈名"):
                    return "play_name"
                if name in ("play_type", "play_key", "博弈类型"):
                    return "play_key"
                if name in ("subject", "subject_country", "附属国", "归还给"):
                    return "subject_tag"
            if kind.startswith("wargoal_add_"):
                if name in ("play", "name", "title", "play_name"):
                    return "play_name"
                if name in ("play_type", "play_key"):
                    return "play_key"
                if name in ("type", "war_goal_type", "目标类型"):
                    return "war_goal_type"
                if name in ("war_goal", "war_goal_name", "战争目标", "目标名"):
                    return "war_goal_name"
                if name in ("holder", "holder_id", "持有国id"):
                    return "holder_id"
                if name in ("holder_tag", "holder_country", "持有国"):
                    return "holder_tag"
                if name in ("article", "article_type", "条款类型"):
                    return "article_type"
                if name in ("target_country", "play_target"):
                    return "target_id"
                if name in ("good", "goods", "commodity", "商品", "商品名"):
                    return "goods_key"
                if name in ("quantity", "amount", "数量", "金额"):
                    return "quantity_milli"
            if kind.startswith("treaty_send_"):
                if name in ("target", "target_country", "country", "other",
                            "目标国", "国家"):
                    return "target_tag"
                if name in ("cid", "country_id", "国家id"):
                    return "target_id"
                if name in ("type", "type_key", "条款类型"):
                    return "article_type"
                if name in ("terms", "title", "条款名"):
                    return "article"
                if name in ("inbound", "outbound", "方向", "条约方向"):
                    return "side"
                if name in ("good", "goods", "commodity", "商品"):
                    return "goods_key"
                if name in ("quantity", "amount", "金额", "数量"):
                    return "quantity_milli"
            if kind.startswith("foreign_action_"):
                if name in ("type", "key", "行动类型"):
                    return "action_type"
                if name in ("name", "title", "行动名"):
                    return "action"
                if name in ("country", "target", "target_country", "other",
                            "目标国", "国家"):
                    return "second_tag"
                if name in ("cid", "country_id", "国家id"):
                    return "second_id"
                if name in ("first", "first_country", "本方", "第一国"):
                    return "first_tag"
                if name in ("second", "second_country", "对方", "第二国"):
                    return "second_tag"
                if name in ("state_name", "地区名", "州名"):
                    return "state"
                if name in ("second_state_name", "第二州名"):
                    return "second_state"
            if _FIELD_ALIASES.get(name) in fields:
                return _FIELD_ALIASES[name]
        if kind in ("decree_add", "decree_remove"):
            if name in ("state", "state_name", "州", "地区", "地区名", "州名"):
                return "state_id"
            if name in ("decree", "法令", "法令名"):
                return "decree_key"
        if kind in ("privatize_on", "privatize_off", "nationalize_building"):
            if name in ("building", "name", "type", "建筑", "建筑名", "建筑类型",
                        "建筑id", "建筑编号"):
                return "building_id"
            if name in ("state", "state_id", "state_name", "州", "州名", "地区", "地区名"):
                return "building_id"
        if kind == "company_establish":
            if name in ("company", "company_type", "name", "公司", "公司名", "公司类型"):
                return "company_type_key"
        if kind in ("company_disband", "company_charter_grant", "company_charter_revoke"):
            if name in ("company", "name", "公司", "公司名"):
                return "company_id"
        if kind in ("company_charter_grant", "company_charter_revoke"):
            if name in ("charter", "特许权", "特许权名", "特许权键"):
                return "charter_key"
        if kind in ("movement_bolster", "movement_suppress",
                    "movement_stop_bolster", "movement_stop_suppress"):
            if name in ("movement", "name", "运动", "运动名"):
                return "movement_id"
        if kind == "form_country":
            if name in ("formation", "country", "name", "国家", "组建", "国家名"):
                return "formation_id"
            if name in ("candidate", "candidate_id", "candidate_country",
                        "候选", "候选国", "候选国家", "候选id", "候选编号"):
                return "candidate_id"
        if kind in ("research_unlock", "research_enqueue", "research_remove") \
                and name in ("type", "research_type", "类别", "类型"):
            return "category"
        if kind == "foreign_action" and name in ("action", "action_type", "外交动作"):
            return "type"
        if kind in ("play_support_initiator", "play_support_target",
                    "play_declare_neutral", "play_yield") and name in ("name", "title"):
            return "play"
        if kind == "commander_order" and name in ("order", "order_name", "命令", "指令"):
            return "order_name"
        if kind in ("commander_recruit", "commander_assign") and name in ("army", "fleet"):
            return "service"
        if kind in ("party_stage", "party_unstage") \
                and name in ("name", "party", "党派", "政党", "政党名"):
            return "party_name"
        if kind in ("overlord_action", "subject_action"):
            if name in ("action", "type", "动作", "行动"):
                return "action_type"
            if name in ("country", "tag", "other", "country_tag",
                        "国家", "国家标签", "对方国"):
                return "other_tag"
            if name in ("id", "country_id", "other_id", "国家id", "国家编号"):
                return "other_country_id"
            if name in ("name", "display", "标题"):
                return "title"
        if kind.startswith("war_"):
            if name in ("war", "name", "战争", "战争名"):
                return "war_name"
            if name in ("start", "date", "start_date", "开始日期"):
                return "war_start"
            if name in ("side", "阵营", "目标方"):
                return "side"
            if name in ("goal", "目标", "目标名"):
                return "goal_name"
            if name in ("type", "目标类型"):
                return "goal_type"
            if name in ("enabled", "checked", "pressed", "state",
                        "状态", "是否", "勾选"):
                return "desired"
        if kind in ("shipyard_supply_level",) and name in ("supply_level", "补给等级"):
            return "level"
        if kind == "incorporate_state" and name in ("name", "state_name", "地区名"):
            return "state"
        if kind == "disband_formation":
            if name in ("kind", "type", "target"):
                return "service"
            if name in ("id", "target_id"):
                return "formation_id"
        if kind == "formation_create":
            if name in ("hq_name", "hq_key", "headquarters", "总部", "军区", "大本营"):
                return "hq"
            if name in ("kind", "type", "army_or_fleet"):
                return "service"
        if kind in ("formation_split", "formation_transfer"):
            if name in ("formation", "formation_id", "source", "source_formation",
                        "source_id", "源", "源编制", "源编制id"):
                return "source_id"
            if kind == "formation_transfer" and name in (
                "target", "target_formation", "target_id", "destination", "dst",
                "目标", "目标编制", "目标编制id",
            ):
                return "target_id"
            if name in ("percent", "pct", "ratio", "比例", "百分比"):
                return "percent"
        if kind == "naval_invasion":
            if name in ("sid", "state_id", "州id", "地区id"):
                return "state_id"
            if name in ("state", "state_name", "region", "province",
                        "州", "地区", "州名", "地区名"):
                return "state_name"
            if name in ("army", "army_id", "army_name", "军团", "军团id", "军团名"):
                return "army_id"
            if name in ("fleet", "fleet_id", "fleet_name", "舰队", "舰队id", "舰队名"):
                return "fleet_id"
        if kind == "recruit_unit":
            if name in ("building", "building_name"):
                return "building_id"
            if name in ("unit", "type", "unit_name"):
                return "unit_type"
            if name in ("army", "army_name"):
                return "army_id"
        if kind in ("unit_type_default", "unit_type_upgrade", "unit_type_disband") \
                and name in ("unit", "unit_name", "type"):
            return "unit_type"
        if kind == "naval_mission_area" and name in ("area", "sea_region", "state"):
            return "region"
        if kind == "treaty_send":
            if name in ("cid", "target_id"):
                return "country_id"
            if name == "name":
                return "title"
        if kind == "foreign_action":
            if name in ("other", "target", "target_country"):
                return "country"
            if name in ("cid", "target_id"):
                return "country_id"
            if name == "display":
                return "title"
        if kind == "play_start":
            if name in ("target", "target_tag", "other"):
                return "other_tag"
            if name in ("cid", "target_id"):
                return "country_id"
            if name in ("play", "name", "type", "play_type"):
                return "play_name"
        if kind == "wargoal_primary" and name in ("play", "play_id", "play_fingerprint"):
            return "play_fingerprint"
        if kind == "power_bloc_leave" and name in ("bloc", "bloc_name"):
            return "name"
        if kind == "power_bloc_kick":
            if name in ("country", "tag", "country_tag"):
                return "member_tag"
            if name in ("id", "country_id"):
                return "member_id"
            if name in ("name", "country_name", "display"):
                return "member_name"
        if kind in ("colony_growth_pause", "colony_growth_resume") \
                and name in ("state", "state_name", "region"):
            return "name"
        if kind == "decision_take" and name in ("decision", "decision_name"):
            return "name"
        if kind == "journal_button":
            if name in ("journal", "journal_id"):
                return "key"
            if name in ("button", "button_name"):
                return "name"
        if kind == "trade_subsidy" and name in ("direction", "entry_side"):
            return "side"
        if kind == "trade_subsidy" and name in ("goods", "commodity"):
            return "good"
        alias = _FIELD_ALIASES.get(name)
        if alias in fields:
            return alias
        low = str(name).casefold()
        for field in fields:
            if field.casefold() == low:
                return field
        if low in ("level", "等级", "tier") and "levels" in fields:
            return "levels"
        return None

    def _match_values(self, query, field, kind, values):
        text = str(query).strip()
        if not text:
            return set()
        geo = _geo_kind(kind, field)
        state = geo == "state"
        hits = {value for value in values if _codes(value, state) & _codes(text, state)}
        if geo:
            for row in atlas.lookup(text, kind=geo):
                tokens = _codes(row.get("key", ""), state) | _codes(row.get("name", ""), state)
                tokens.update(_token(alias) for alias in row.get("aliases", ()))
                hits |= {value for value in values if _codes(value, state) & tokens}
            if hits:
                return hits
        for value in values:
            _, terms = self._entity_info(field, value)
            if any(_codes(term, state) & _codes(text, state) for term in terms):
                hits.add(value)
        for raw, shown in _VALUE_NAMES.items():
            if _token(raw) == _token(text) or _token(shown) == _token(text):
                hits.add(raw)
        hits |= {value for value in values if _token(label(value)) == _token(text)}
        return hits


# ----------------------------------------------------------------------- CLI

def _read_packet(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _dump(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _assignments(pairs):
    out = {}
    for item in pairs:
        key, sep, value = item.partition("=")
        if not sep:
            raise ValueError(f"参数应为 key=value：{item!r}")
        out[key] = int(value) if re.fullmatch(r"-?\d+", value.strip()) else value
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m coach.cabinet",
                                     description="查询一个 seat packet 的 actions 并编制决定 JSON")
    parser.add_argument("packet", help="<TAG>.json 路径")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("summary", help="动作数量概览")

    p = sub.add_parser("actions", help="列出并过滤动作")
    p.add_argument("--kind")
    p.add_argument("--topic")
    p.add_argument("--query")
    p.add_argument("--limit", type=int, default=30)

    p = sub.add_parser("search", help="全文搜索动作（中文说明/原始参数/类型/编号）")
    p.add_argument("query")
    p.add_argument("--kind")
    p.add_argument("--topic")
    p.add_argument("--limit", type=int, default=20)

    p = sub.add_parser("explain", help="按编号、动作数组或类型解释")
    p.add_argument("target")

    p = sub.add_parser("find", help="按类型和 key=value 定位唯一编号")
    p.add_argument("kind")
    p.add_argument("params", nargs="*", help="key=value，如 building=铁矿 state=威尔士")

    p = sub.add_parser("build", help="c.build(building, state) 的快捷入口")
    p.add_argument("building")
    p.add_argument("state", nargs="?")
    p.add_argument("--levels", type=int)

    p = sub.add_parser("improve", help="c.improve(country) 的快捷入口")
    p.add_argument("country")

    p = sub.add_parser("research", help="c.research(name) 的快捷入口")
    p.add_argument("name")

    p = sub.add_parser("decide", help="把编号组合成当前裁判可直接消费的决定 JSON")
    p.add_argument("picks", nargs="*", type=int)
    p.add_argument("--line", default="")
    p.add_argument("--why", default="")
    p.add_argument("--watch", default="")
    p.add_argument("--strategy", default="")
    p.add_argument("-o", "--out", help="仅显式给出时写文件；默认只打印 stdout")

    args = parser.parse_args(argv)
    try:
        cabinet = Cabinet(_read_packet(args.packet))
        handlers = {
            "summary": lambda: cabinet.summary(),
            "actions": lambda: cabinet.actions(kind=args.kind, topic=args.topic, query=args.query, limit=args.limit),
            "search": lambda: cabinet.search(args.query, kind=args.kind, topic=args.topic, limit=args.limit),
            "explain": lambda: cabinet.explain(int(args.target) if args.target.lstrip("-").isdigit() else args.target),
            "find": lambda: cabinet.explain(cabinet.find(args.kind, **_assignments(args.params))),
            "build": lambda: cabinet.explain(cabinet.build(args.building, args.state, args.levels)),
            "improve": lambda: cabinet.explain(cabinet.improve(args.country)),
            "research": lambda: cabinet.explain(cabinet.research(args.name)),
            "decide": lambda: cabinet.decision(args.picks, line=args.line, why=args.why,
                                               watch=args.watch, strategy=args.strategy),
        }
        result = handlers[args.command]()
        if args.command == "decide":
            text = json.dumps(result, ensure_ascii=False, indent=2)
            if args.out:
                Path(args.out).write_text(text + "\n", encoding="utf-8")
            print(text)
        else:
            _dump(result)
    except (CabinetLookupError, ValueError, TypeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
