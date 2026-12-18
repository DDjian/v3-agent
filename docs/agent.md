# 内阁 API 与外部接管

`Cabinet` 只读一席当期菜单，`director` 负责扫描、校验、派发和回读。外部 LLM、Python 或自建策略服务可以只靠这两个边界接管决策，不必使用内置的 `coach.decide`、`coach.responses` 或 `v3.py run`。

## 接口配置

需要内置模型调用时，为 `decide`、`event`、`treaty` 或 `run` 设置：

| 变量 | 说明 |
|---|---|
| `V3_API_URL` | 完整接口地址，例如 Responses 或 Chat Completions 端点；支持局域网 `http://` |
| `V3_API_MODEL` | 模型标识 |
| `V3_API_KEY` | 接口密钥 |
| `V3_API_FORMAT` | 可选：`responses` 或 `chat`；未设置时按 URL 判断 |

外部控制器接管时不必设置这些变量。模型只需要拿到 `<TAG>.json`，返回当期菜单里的整数编号。

<a id="handoff"></a>
## 只靠 `Cabinet + director` 接管

```text
director.collect()
  -> 每席 <TAG>.json（状态 + 当期 actions）
  -> Cabinet(packet)
  -> decision / orders
  -> director.dispatch_orders()
  -> 新 Bridge 独立 collect() / result.json 回读
```

1. **扫描**：裁判侧运行 `python -B v3.py scan`，它会调用 `director.collect()`，把每席合法包写到回合目录，并保留隐藏的裁判状态。
2. **决策**：外部程序读取 `<TAG>.json`，构造 `Cabinet(packet)`，按名称或当前参数找唯一编号，再用 `decision()` 生成选票。不要读取或传入其他席位的私有包。
3. **写回**：在回合目录写入 `<TAG>.decision.json` 和 `orders.json`。`orders.json` 只含回合名与整数编号：

   ```json
   {"turn": "<回合目录名>", "picks": {"GBR": [42, 137]}}
   ```

4. **执行**：裁判侧运行 `python -B v3.py play`。核心入口是 `director.dispatch_orders()`：它用 `referee.validate()` 复核编号、同帧互斥、到期事件等隐藏规则，再交给原生命令编译器或 `controls.execute()`。
5. **回读**：`result.json` 记录执行结果；需要独立证明时，新建 `Bridge` 再调用 `director.collect()`，对比前后席位、日期和公开字段，不把“已点击”当作成功。

对方需要答复的提议，先记为待答，等契约生效后再调整策略。公司操作也要重新采集：解散后按新菜单选择 `company_establish`，空槽只代表容量，候选公司仍须满足游戏条件。不得复用旧菜单编号。

`Cabinet` 不连接游戏、不联网，也不发命令。它检查的是当期可见菜单；隐藏冲突组、存档日期和游戏身份仍由 `director` 与 `referee` 在提交时复核。

### 最小决策代码

下面的写法适用于任意当前包；方括号里的变量应来自本期 `actions()` 结果或当期简报：

```python
import json
from pathlib import Path
from coach.cabinet import Cabinet, CabinetLookupError

round_dir = Path("runtime/rounds/<turn>")
packet = json.loads((round_dir / "GBR.json").read_text(encoding="utf-8-sig"))
c = Cabinet(packet)

# 先看菜单，再按当期实际存在的编号选择
print(c.summary())
for item in c.search("食品厂", kind="build", limit=5):
    # search() 和 actions() 都返回 dict：id / kind / args / action / text / topic
    print(item["id"], item["topic"], item["args"], item["text"])

# build(building, state=None, levels=None, profit=None)
# 四个参数可按名称传入；只传当前意图所需字段，唯一匹配才返回编号
picks = [c.build("食品厂", "苏格兰低地")]
decision = c.decision(
    picks,
    line="本月在苏格兰低地续建食品厂。",
    why="食品厂是本期明确给出的合法扩建项。",
    watch="下月核对是否入队开工、就业和利润参考。",
    strategy="先处理当前瓶颈，再按新一期简报调整。",
)

(round_dir / "GBR.decision.json").write_text(
    json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(round_dir / "orders.json").write_text(
    json.dumps(
        {"turn": round_dir.name, "picks": {decision["seat"]: decision["picks"]}},
        ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
```

示例使用实际包时，`build()` 在找不到或多条匹配时都会抛出 `CabinetLookupError`，不会替你猜编号。仓库内的[离线游走示例](../examples/cabinet_walkthrough.py)使用公开的 1840 年英国包跑完 `Cabinet → decision → orders`，不连接游戏或网络。

<a id="cabinet-api"></a>
## `Cabinet` API 速查

`Cabinet(packet)` 提供 **176 个公开方法**，覆盖全部 **162 种 `kind`**（32 种内置核心 + 130 种插件）。其中 147 个是独立实现（含 4 个布尔包装），29 个是函数别名。除 `decision()`、`check()` 和查询方法外，动作方法都返回本期整数编号；查找失败、参数不合法或匹配不唯一时会抛出异常。

### 查询、匹配与出票

| 方法 | 用途 |
|---|---|
| `actions(kind=None, topic=None, query=None, limit=None)` | 列出可见动作，返回 `id/kind/args/action/text/topic` |
| `search(query, kind=None, topic=None, limit=None)` | 全文搜索，多个词需同时命中 |
| `summary()` | 席位、日期、总数、`kind` 与 `topic` 统计 |
| `explain(target)` | 解释编号、原始动作数组、搜索结果或一个 `kind` |
| `find_all(kind, **params)` | 返回某类动作的全部匹配项 |
| `find(kind, **params)` | 只返回唯一匹配的编号；零条或多条都抛 `CabinetLookupError` |
| `check(picks)` | 复核可见编号、重复与到期事件规则 |
| `decision(picks=(), *, line="", why="", watch="", strategy="")` | 生成与 `v3.py play` 兼容的 decision 字典 |

参数名可用中文或英文别名（例如 `building` / `建筑`、`state` / `州`、`country` / `国家`），具体字段以 `explain(kind)` 的 `fields` 为准。

### 内置核心：32 种 `kind`

| `kind` | 快捷方法 |
|---|---|
| `build` | `build(building, state=None, levels=None, profit=None)` |
| `pm` | `pm(building, state=None, new=None, old=None)` |
| `improve` | `improve(country)` |
| `research` | `research(name)` |
| `priority` | `find("priority", **fields)` |
| `tariff` / `tax` / `civil` / `milpay` | `find(kind, **fields)` |
| `law` / `institution` / `reform` / `assign` / `promote` | `find(kind, **fields)` |
| `damage` / `stop_improve` / `stop_damage` / `increase_relations` / `damage_relations` / `rivalry` / `embargo` | `find(kind, **fields)` |
| `mobilize` / `demobilize` / `colonize` / `pause_colony` / `resume_colony` | `find(kind, **fields)` |
| `journal` / `decision` / `event` / `allow_expiry` / `treaty_reply` / `play_stance` | `find(kind, **fields)` |

没有独立快捷方法的 `kind` 仍可用 `find()`、`find_all()` 或直接使用当前编号。

### 经济与内政：20 种插件 `kind`

| `kind` | 方法 |
|---|---|
| `queue_move` | `queue_move(position, building_id, move)`；别名 `move_queue` |
| `queue_index` | `queue_index(position, building_id, index)`；别名 `move_queue_to`、`queue_to` |
| `queue_cancel` | `queue_cancel(position, building_id)`；别名 `cancel_queue` |
| `construction_pause` | `pause_construction()`；别名 `construction_pause` |
| `construction_resume` | `resume_construction()`；别名 `construction_resume` |
| `auto_expand_on` / `auto_expand_off` | `auto_expand(building_id, enabled=True/False)`；同名布尔包装 |
| `construction_output_pause` / `construction_output_resume` | `construction_output(building_id, enabled=True/False)` |
| `downsize` | `downsize(building_id)` |
| `subsidy_on` / `subsidy_off` | `building_subsidy(building_id, enabled=True/False)`；同名布尔包装 |
| `pm_reset` | `reset_pm(building_id)` |
| `consumption_tax` | `consumption_tax(good)` |
| `research_unlock` / `research_enqueue` / `research_remove` | `unlock_research(category, name)`、`enqueue_research(category, name)`、`remove_research(category, name)`，或 `research_action(action, category, name)`；别名 `research_unlock` / `research_enqueue` / `research_remove` |
| `institution_stop` | `stop_institution(institution)`；别名 `institution_stop` |
| `law_stop` | `stop_law(law=None)`；别名 `law_stop` |
| `incorporate_state` | `incorporate_state(state_id=None, state=None)` |

### 陆军、海军与将领：46 种插件 `kind`

英国实测中，`formation_create("army", "南印度")` 对应当期第 3383 票。新桥读到新增陆军 50331742，兵力为零。需要调入现役部队时，应重新采集，再按新编制 ID 查询移交票。

| `kind` | 方法 |
|---|---|
| `deploy_front` | `deploy_front(army_id, front_id, fleet_id)`；别名 `deploy` |
| `deploy_preview` / `deploy_status` | `deploy_preview(army_id, front_id, fleet_id)` / `deploy_status(army_id, front_id=None)` |
| `disband_formation` | `disband_formation(service, formation_id)` |
| `formation_create` | `formation_create(service, hq)`，军种为 `army` 或 `fleet`，按总部创建空编制 |
| `formation_split` / `formation_transfer` | `formation_split(source_id, percent)` / `formation_transfer(source_id, target_id, percent)`；按当期比例票选择，以实际转移数为准 |
| `naval_invasion` | `naval_invasion(state_id, state_name, army_id, fleet_id)`；提交后还需筹备 |
| `mob_all` / `demob_all` | `mobilize_all()` / `demobilize_all()`；别名 `mob_all` / `demob_all` |
| `mob_option` | `mobilize_option(army_id, group, option)` |
| `raise_conscripts` / `supply_priority` / `borrow_setting` | 同名方法，参数为 `army_id` 及其目标值 |
| `commander_recruit` / `commander_assign` / `commander_unassign` / `commander_promote` / `commander_recruit_reserve` | 同名方法；前两项需 `character_id`、`formation_id`、`service`，后三项只需 `character_id` |
| `unit_type_default` / `unit_group_upgrade` / `unit_type_upgrade` / `unit_type_disband` / `recruit_unit` | 同名方法；按 `army_id`、`group`、`unit_type`、`service` 等字段精确匹配 |
| `naval_mission_create` / `naval_mission_change` / `naval_mission_stop` / `naval_mission_area` | 同名方法；创建另有别名 `naval_mission` |
| `ship_queue` / `ship_queue_fleet` | `ship_queue(template, fleet_id=None)`；传入舰队 ID 时选择 `ship_queue_fleet` |
| `ship_cancel` / `ship_move` | `ship_cancel(index)` / `ship_move(index, move)` |
| `shipyard_pause` / `shipyard_resume` / `shipyard_supply_level` / `shipyard_default_fleet` / `ship_template_default` | 同名方法；`shipyard_supply_level` 有别名 `shipyard_supply` |
| `ship_flagship` / `ship_unflagship` / `ship_repair` / `ship_decommission` / `ship_retrofit` / `ship_cancel_retrofit` | 同名方法，或统一用 `ship_action(action, fleet_id, ship)` |
| `fleet_recall` / `fleet_replace_lost` / `game_speed` | 同名方法 |

### 外交、条约、博弈与集团：24 种插件 `kind`

`play_start_state` 和 `play_start_return_state` 会尝试**强制发起博弈**，跳过普通索求，不调用人情。只在愿意立即进入博弈时选票；发令后须核对新增博弈与要求中的州。

月度扫描默认读取州博弈、追加要求和可签约对象。默认简报以及包含外交或军事专题的简报都会保留 `own.m7_diplomacy`。即使没有票，也可查看其中的 `signable` 和 `errors`，区分没有候选和读取失败。带参条约会逐个打开编辑器；采集前设置 `V3_TREATY_TARGETS=NET,BEL` 可展开指定对象，`*` 展开全部可签约对象。`V3_STATE_ACTIONS=1` 单独启用尚未实机跑通的选州外交读取。两项均须重新采集；缺票时不能自行填入参数或沿用上轮编号。

| `kind` | 方法 |
|---|---|
| `treaty_send` | `treaty_send(country, article, side="mutual", *, country_id=None, region=None, title=None)` |
| `play_start_state` / `play_start_return_state` | `play_start_state(target, state, play)` / `play_start_return_state(target, state, subject, play)` |
| `wargoal_add_state` / `wargoal_add_goods` | `wargoal_add_state(play, type, state)` / `wargoal_add_goods(play, type, goods)` |
| `treaty_send_state` / `treaty_send_goods` / `treaty_send_money` | 同名方法，依次传目标国、条款名和州名、商品或金额。用 `side` 区分方向，`quantity` 对应菜单中的 `quantity_milli`（千分之一单位） |
| `foreign_action_first_state` / `foreign_action_second_state` / `foreign_action_two_states` | 同名方法，传行动名、目标国、州；双州票按本国州、对方州的顺序传入 |
| `treaty_accept` / `treaty_decline` | `accept_treaty(name, fingerprint=None)` / `decline_treaty(name, fingerprint=None)`，或 `treaty_reply(name, reply="accept", fingerprint=None)`；别名 `reply_treaty` |
| `play_support_initiator` / `play_support_target` / `play_declare_neutral` / `play_yield` | `support_initiator(...)` / `support_target(...)` / `declare_neutral(...)` / `yield_play(...)`，或 `play_action(action, ...)`；前三项另有与 `kind` 同名的函数别名，`play_yield` 无同名别名 |
| `wargoal_primary` | `wargoal_primary(name=None, play_fingerprint=None, fingerprint=None)` |
| `foreign_action` | `foreign_action(type, country=None, *, country_id=None, region=None, title=None)`；别名 `diplomatic_action` |
| `colony_growth_pause` / `colony_growth_resume` | 同名方法；别名 `pause_colony_growth` / `resume_colony_growth` |
| `power_bloc_leave` / `power_bloc_kick` / `power_bloc_principle_upgrade` | 同名方法；别名 `leave_bloc` / `kick_member` / `upgrade_bloc_principle` |

### 政务、人物、确认窗与贸易：11 种插件 `kind`

| `kind` | 方法 |
|---|---|
| `interest_group_stage` / `interest_group_unstage` / `interest_group_reset` / `interest_group_commit` | 同名方法 |
| `character_interact` | `character_interact(character_id, index, interaction)` |
| `decision_take` | `decision_take(name, index=None, asks=None)`；别名 `take_decision` |
| `journal_button` | `journal_button(name, key=None, instance=None, index=None, asks=None)`；别名 `press_journal` |
| `trade_subsidy` | `trade_subsidy(good, side, level)` |
| `confirm_popup_yes` / `confirm_popup_no` | `confirm_popup_yes(description)` / `confirm_popup_no(description)`，或 `confirm_popup(description, accept=True/False)`；别名 `answer_confirmation` |
| `declare_bankruptcy` | `declare_bankruptcy()` |

### 州法令、所有权、公司、运动与统一：14 种插件 `kind`

| `kind` | 方法 |
|---|---|
| `decree_add` / `decree_remove` | `decree_add(state_id, decree_key)` / `decree_remove(state_id, decree_key)` |
| `privatize_on` / `privatize_off` / `nationalize_building` | `privatize_on(building_id)` / `privatize_off(building_id)` / `nationalize_building(building_id, levels)` |
| `company_establish` / `company_disband` / `company_charter_grant` / `company_charter_revoke` | 同名方法 |
| `movement_bolster` / `movement_suppress` / `movement_stop_bolster` / `movement_stop_suppress` | 同名方法 |
| `form_country` | `form_country(formation_id, candidate_id=None)` |

### 战令、驻扎、目标、外交战争与清屏：15 种插件 `kind`

| `kind` | 方法 |
|---|---|
| `commander_order` | `commander_order(character_id, order_name)` |
| `formation_station` / `strategic_objective` | `formation_station(selection, state_id, state_name)` / `strategic_objective(selection, state_id, state_name, desired)` |
| `party_stage` / `party_unstage` | `party_stage(party_name)` / `party_unstage(party_name)`（同轮配 `interest_group_commit` 一次提交） |
| `overlord_action` / `subject_action` | `overlord_action(action_type, other_tag, other_country_id, title=None)` / `subject_action(...)` |
| `play_start` / `wargoal_add` | `play_start(other_tag=None, country_id=None, region=None, ...)` / `wargoal_add(play_fp=None, type_name=None, target_tag=None, draft_name=None)` |
| `war_goal_set` / `war_propose` / `war_white_peace` / `war_accept_set` / `war_capitulate` | 同名方法 |
| `screen_clear` | `screen_clear()` |

### 29 个别名一览

`answer_confirmation=confirm_popup`、`cancel_queue=queue_cancel`、`pause_colony_growth=colony_growth_pause`、`resume_colony_growth=colony_growth_resume`、`construction_pause=pause_construction`、`construction_resume=resume_construction`、`take_decision=decision_take`、`play_declare_neutral=declare_neutral`、`demob_all=demobilize_all`、`mob_all=mobilize_all`、`deploy=deploy_front`、`diplomatic_action=foreign_action`、`research_enqueue=enqueue_research`、`institution_stop=stop_institution`、`press_journal=journal_button`、`kick_member=power_bloc_kick`、`law_stop=stop_law`、`leave_bloc=power_bloc_leave`、`move_queue=queue_move`、`move_queue_to=queue_index`、`queue_to=queue_index`、`naval_mission=naval_mission_create`、`play_support_initiator=support_initiator`、`play_support_target=support_target`、`upgrade_bloc_principle=power_bloc_principle_upgrade`、`research_remove=remove_research`、`reply_treaty=treaty_reply`、`research_unlock=unlock_research`、`shipyard_supply=shipyard_supply_level`。

## 四板块高频代码示例

下面用同一个 `c = Cabinet(packet)`；实际调用前，先用 `actions()` / `find_all()` 确认当期确有对应选项。`Cabinet` 只返回整数编号，`decision()` 才把编号收成票。

### 经济与内政

```python
# 建设、财政、科研与队列
build_item = c.actions(kind="build")[0]
building, state, levels, profit = build_item["args"]
build_id = c.build(building, state, levels=levels, profit=profit)
pause_id = c.pause_construction()
tax_level = c.actions(kind="tax")[0]["args"][0]
tax_id = c.find("tax", level=tax_level)
tech_name = c.actions(kind="research")[0]["args"][0]
tech_id = c.research(tech_name)

# 队列位置和建筑 ID 从当前动作的 args 读取
queue_item = c.actions(kind="queue_move")[0]
queue_position, queued_building = queue_item["args"][:2]
move_id = c.queue_move(queue_position, queued_building, "top")

pm_item = c.actions(kind="pm")[0]
building, state, _, old_pm, new_pm, _ = pm_item["args"]
pm_id = c.pm(building, state, new=new_pm)
target_building_id = c.actions(kind="subsidy_on")[0]["args"][0]
subsidy_id = c.building_subsidy(target_building_id, enabled=True)
picks = [build_id, pause_id, tax_id, tech_id, move_id, pm_id, subsidy_id]
```

### 军事

```python
# 军团、战线与舰队 ID 从当前 deploy_front 动作的 args 读取
deploy_item = c.actions(kind="deploy_front")[0]
army_id, front_id, fleet_id = deploy_item["args"][:3]
preview_id = c.deploy_preview(army_id, front_id, fleet_id)  # 只读预演

# 同一 army_id 的预演与正式转派互斥，不能同票；不同军团可同票
deploy_id = c.deploy_front(army_id, front_id, fleet_id)

# 在途查询有自己的一组合法军团/战线，不能从另一项转派动作拼参数
status_army, status_front = c.actions(kind="deploy_status")[0]["args"][:2]
status_id = c.deploy_status(status_army, status_front)
supply_army, supply_level = c.actions(kind="supply_priority")[0]["args"][:2]
supply_id = c.supply_priority(supply_army, supply_level)

# 舰队与任务的合法组合同样以当期菜单为准
mission_fleet, mission = c.actions(kind="naval_mission_create")[0]["args"][:2]
mission_id = c.naval_mission_create(mission_fleet, mission)
picks = [deploy_id, status_id, supply_id, mission_id]
```

### 外交

```python
# 对当期对象执行外交、条约或集团操作；raw 值从 c.actions(...) 的 args 读取
foreign_item = c.actions(kind="foreign_action")[0]
foreign_type, target_country, country_id, region, title = foreign_item["args"]
foreign_id = c.foreign_action(
    foreign_type, country=target_country, country_id=country_id,
    region=region, title=title)

treaty_item = c.actions(kind="treaty_send")[0]
target_country, country_id, region, side, article, title = treaty_item["args"]
treaty_id = c.treaty_send(
    target_country, article, side=side, country_id=country_id, region=region, title=title)

reply_item = c.actions(kind="treaty_decline", limit=1)[0]
reply_id = c.treaty_reply(
    reply_item["args"][0], "decline", fingerprint=reply_item["args"][1])

stance_item = c.actions(kind="play_support_initiator")[0]
play_name, initiator, target, play_fp = stance_item["args"][:4]
stance_id = c.support_initiator(
    play=play_name, initiator=initiator, target=target, fingerprint=play_fp)

kick_item = c.actions(kind="power_bloc_kick")[0]
kick_id = c.power_bloc_kick(
    kick_item["args"][0], member_id=kick_item["args"][1],
    member_name=kick_item["args"][2])
picks = [foreign_id, treaty_id, reply_id, stance_id, kick_id]
```

### 政务与确认窗

```python
# 人物、决议、日志按钮、贸易补助与确认窗
person_item = c.actions(kind="character_interact")[0]
character_id, index, interaction = person_item["args"][:3]
person_id = c.character_interact(character_id, index, interaction)
decision_item = c.actions(kind="decision_take")[0]
decision_name, decision_index, decision_asks = decision_item["args"][:3]
decision_id = c.decision_take(
    decision_name, index=decision_index, asks=decision_asks)
journal_item = c.actions(kind="journal_button")[0]
journal_key, button_name, instance, button_index = journal_item["args"][:4]
journal_id = c.journal_button(
    button_name, key=journal_key, instance=instance, index=button_index)
subsidy_good, subsidy_side, subsidy_level = c.actions(
    kind="trade_subsidy")[0]["args"][:3]
subsidy_id = c.trade_subsidy(subsidy_good, subsidy_side, subsidy_level)
confirm_description = c.actions(kind="confirm_popup_yes")[0]["args"][0]
confirm_id = c.confirm_popup(confirm_description, accept=True)
picks = [person_id, decision_id, journal_id, subsidy_id, confirm_id]
```

所有示例最后都交给同一条边界：

```python
bad = c.check(picks)  # 可见菜单与到期规则检查
decision = c.decision(
    picks,
    line="本月按当前合法菜单执行已选政策。",
    why="编号来自当期扫描，目标与意图一致。",
    watch="下月回读结算、队列、财政或外交变化。",
    strategy="先处理眼前瓶颈，再按新一期简报调整。",
)
```

## 外部模型与内存边界

- **单次全量**：每回合把本国状态、公开信息和全部合法 `actions` 交给模型。允许同月多次排建同一 `build` 编号；非 `build` 编号不能重复。
- **逐席隔离**：每席只读自己的 `<TAG>.json`。其他席位的私有简报、存档、隐藏编号和 `referee.json` 不进入模型上下文。
- **月中专会**：事件或条约来函会把菜单缩成 `event_only` / `treaty_only`，票号可能不从 1 开始。只能选该票面给出的编号。
- **记忆边界**：内置 [记忆模块](../coach/memory.py)只汇总同一登记席位近 6 个已完成回合；席位、国家 ID 或日期不符时不得沿用旧票。
- **可选辅助**：`coach.atlas.lookup(query, kind)` 可按中英文认国家、州和海域；`coach.briefing.decision_view(packet, history)` 自动附带 `atlas` 与 `strategy_notes`。这两项是提示，不替代本期 `actions`。

## 战报

离线样例：

```bash
python -B v3.py demo --out preview
```

实机月报写入 `runtime/reports/<回合>/report.md`。运行过 `python -B v3.py verify` 后，可用 `python -B v3.py report <回合目录> --out <输出目录>` 重建含前后审计的战报。能力边界见[玩家操作总表](capabilities.md)。

<a id="industry-research"></a>
## 建设调研：先找瓶颈，再比较利润

建议让内阁每月先判断**哪里运不出去、建造力够不够、扩建后缺什么**，再比较选址和利润。下文是针对原版 1.15.3 的研究建议，未改动现行提示词、菜单或裁判，也未实机验证模组兼容性。

### 社区方案做了什么

- **已读实现**。[OGAS 自动和面机](https://steamcommunity.com/sharedfiles/filedetails/?id=3092955121) 的本地关键脚本与[公开仓库快照](https://github.com/CangNiMa/OGAS/tree/00bae615582d38aa561e6b5504a462dcb4a9f65d)一致，内部版本为 `20261112`，元数据未指定游戏版本。[每周调度](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/journal_entries/cnm_construct_manager.txt)按开关分别处理建造部门、铁路和普通扩建。[建造部门](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/scripted_effects/cnm_auto_construction_sector_manager.txt)看净收入、扩一级的成本和队列时长，优先扩建已有部门。[铁路](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/scripted_effects/cnm_auto_railway_manager.txt)看州基建缺口、可用生产方式和已排等级。[自动化调整](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/scripted_effects/cnm_pm_manager_scripted_effects.txt)在缺工时释放劳力、失业严重时增加岗位。
- **已读排序规则**。普通扩建按[每级周利润除以建造成本](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/script_values/cnm_construct_script_values.txt)比较，还可考虑州建造效率和[行业权重](https://github.com/CangNiMa/OGAS/blob/00bae615582d38aa561e6b5504a462dcb4a9f65d/common/scripted_effects/MANUAL_building_weight_config.txt)。例如钢厂、稻田、鸦片种植园分别取 1.5、0.6、0.8。作者说明配方以原版为准，其他模组改过投入产出时可能算错。
- **仅据作者介绍**。[AutoBuilder](https://steamcommunity.com/sharedfiles/filedetails/?id=3502212709) 优先压低建材成本，作者也提醒小国容易超支。可借鉴判断顺序，保留各国自己的财政取舍。
- **中文工坊对照**。[自动建造助手](https://steamcommunity.com/sharedfiles/filedetails/?id=3799081636) 的作者标注 v0.6.4、适配 1.15.x。可借鉴扩建前核对就业率和在建项目的做法。95% 就业率和队列上限是该模组的设置，无需移植到裁判，也不采用提高资源上限的功能。

### 工坊脚本核对与鸣谢

感谢 zzzwww（前两项）和 Angel（第三项）分享方案。路径从各模组的 `common/` 起算。前两项工坊页面标注 1.13，三份本地元数据都未声明支持的游戏版本。

- [Supply Chain Semi-Auto Builder](https://steamcommunity.com/sharedfiles/filedetails/?id=3357811223) 的 `journal_entries/zw_scsab_je.txt` 在 1 月和 7 月检查建造部门。`scripted_effects/zw_scsab_effects_1_construction_sector.txt` 先看队列是否够忙，用固定净收入和投资池流入估算可负担总等级，再扣已有、已排等级，按接入和劳力筛州。普通产业另走 `zw_scsab_effects_5_supply_chains.txt`，在所选产业链内筛就业率至少 95% 且盈利的建筑，按每级周利润和州建造效率排序。在建、接入不足或缺料会扣分。内阁可沿用这套排查顺序，再用 OGAS 的单位建造成本收益比较不同工期的项目。投资池流入不能直接当国库结余。
- [Auto-Apply PMs](https://steamcommunity.com/sharedfiles/filedetails/?id=3353797125) 的 `journal_entries/zw_aap_je.txt` 可将每批上限设为 1 或 3 处。`scripted_effects/zw_aap_effects_13_building_construction_sector.txt` 优先挑等级低的部门，先查生产方式能否启用，再查州价。铁框架看铁和工具，钢框架看钢、玻璃、炸药和工具。这里的州价门槛来自 `zw_value_price_3`，当前简报没有州价，不能照搬。
- [Smarter Ai](https://steamcommunity.com/sharedfiles/filedetails/?id=3156942400) 在 `ai_strategies/00_default_strategy.txt` 的 `wanted_construction_output` 中，随收入、投资池、储备和技术调整目标建造力。`goods_stances` 把蒸汽机技术和铁、煤供应联系起来，`technology/technologies/SA_production.txt` 给大气式蒸汽机和铁路很高的科研权重。**成本必须按原版重算。** 其 `buildings/SA_construction.txt` 引用的成本键在原版 `game/common/script_values/building_values.txt` 中为 100 点，原版 `game/common/buildings/13_construction.txt` 采用的键为 25 点。这是建造一级所需的建造点，另算投产后的每周材料费。

<a id="investment-research"></a>
### 投资池在涨，先查什么

**先分清等资金、等施工和找不到合适的州。** `construction_queue.gui:71,79` 与原版英文 `interfaces_l_english.yml:6648–6657` 把近期交易、预计收购、扩建和等待原因分开。原版交易历史最多 20 项、保留 365 天（`common/defines/00_ai.txt:932–933`）。等前一个项目完工、建造力长期用满且财政承受得住时，扩建部门才有依据。若无合适州，先检查劳力、资格和基建。

| 想判断什么 | 读数和算法 | 容易混淆的地方 |
|---|---|---|
| 私建拿到多少施工能力 | 优先份额看 `country_private_construction_allocation_mult`，实际用量看 `private_use`，另查活跃队项和工期 | 优先份额不能代替实际使用量 |
| 资金积压了多久 | 用 `GetInvestmentPool` 取余额。同期周总流入为正时，余额除以周总流入得到积压周数 | `GetInvestmentPoolChange` 是净变化。总流入减净变化还可能包含收购，不能都算施工费 |
| 还能按当前速度支撑多久 | 周净变化持续为负时，余额除以周净流出粗估耗尽周数 | 国库的 `GetInvestmentIncome` 不能代替投资池再投资。`triggers.log:14109–14128` 有 `investment_pool_gross_income/net_income` 脚本值，GUI 数字入口尚待核定 |

**三种判断应分列。** 原版玩家[重要行动](capabilities.md#construction)只在 `has_sufficient_construction_capacity_for_investment` 为否且 `investment_pool_net_income` 至少 40,000 时报警。原生 AI 则会在积压达到 52 周流入且实际建造产出不足目标 75% 时优先扩建（`common/defines/00_ai.txt:739–742,752–753`）。目标还受人口、收入、法律和战略等影响，`common/ai_strategies/00_default_strategy.txt:5552–5687` 的 `investment_pool_income` 不能直接认作总流入或净流入。内阁应结合本国财政和排队原因作决定，无须套用这两套门槛。

版本背景见[官方经济设计 #185](https://store.steampowered.com/news/app/529340/view/676255623445217326)、[公测修正 #191](https://store.steampowered.com/news/app/529340/view/703281660030877912)和[正式版 #196](https://store.steampowered.com/news/app/529340/view/680766201707627231)。公测曾因高估当地商品需求而过建铁路，正式版明确加入按投资池利用情况扩建的行为。

### 估算投产后的变化

- **先扣在建项目。** 建造部门每级基准占 2 点基建（`common/building_groups/00_building_groups.txt:633–640`）。州余量 +3，已排一级又拟加一级，其他条件不变时投产后余量为 −1。官建、私建都要计入。用 `State.GetConstructionEfficiencyForBuildingType` 比工期，完工再看实雇、基建和市场接入。
- **比较多种补基建办法。** 按 `common/production_methods/11_private_infrastructure.txt:18–35,96–143`，满员早期列车每级耗发动机 5、煤 2，提供基建 20。换普通蒸汽列车仅多 5 基建，多耗煤 3，机械师多 100、劳工少 100。基础港口耗帆船 6，提供基建 3。城市中心从无路灯换煤气灯每级耗煤 2、基建 +1（`06_urban_center.txt:83–110`），当前桥尚未解析该文件或纳入城市中心。
- **判断招工为什么停了。** 按英文界面文案 4619–4624 行依次查 `IsActivelyDownsizing`、`ShouldShowAsUnableToHire`、`ShouldShowAsUnwillingToHire`、`ShouldShowAsHiring`，均否就记未标示。结合 `GetHiringAnalysisDesc/GetExpensesAnalysisDesc` 和当地职业资格。失败后可能等 4 周，涨薪或招工率变化可提前重试。缺料惩罚逐日变化，供应恢复后仍需观察（`common/defines/00_defines.txt:421–427,611–614`）。
- **判断大学还能带来多少收益。** `common/static_modifiers/00_code_static_modifiers.txt:7–10,834–844` 的基础周创新上限为 50、传播为 25。识字率按 0–1 缩放分别增加最多 150 和 75，每点未用创新可给传播增加 0.2，其他修正另算。传播需要已有别国取得的候选，按类每周随机。研究已达上限且没有可传播目标时，不能按新增创新等量缩短工期。

### 怎样用现有简报选址

1. **找出受阻的州。** 参考[原版建议](../bridge/adviser.py)的 `native_advice` 基建和债务提示，比较 `regions` 的基建余量、接入率、失业人口，用 `site_jobs` 查候选建筑是否招满，结合 `industry_signals.input_shortages` 找断料点。若基建不足，比较当期可选的铁路、港口及能增加基建的 `pm`，再查在建项目。仅凭接入率低还不能断定缺铁路。
2. **估算扩建的代价。** 对照 `construction.unused`、`queue_weeks`、官私用量与 `weeklyDiff`、利息和信用余量。建造力偏紧时，用 `construction.one_level` 的满负荷材料费除以新增建造力，粗比单位成本，另留工资和涨价余量。按当前配方查 `market_orders`。木结构看木材和布料，铁框架再看铁和工具，钢框架转看钢、玻璃、炸药和工具。铁贵时也检查矿场是否缺工具，避免再建一座同样缺料的矿。需要加建造部门时，按地图对照各州已有建造部门、可用建筑格位与铁煤木原料：先看原料与接入有保障的州，别只看 `one_level` 的材料费。
3. **用需求解释盈利项目。** `build` 的利润来自已有建筑，新建显示的零不代表预期亏损；它只是当期参考，不是新建筑承诺收益。原版农场的果园是生产方式，比较 `pm` 的水果增量、粮食变化和岗位变化。稻田可缓解粮荒，鸦片种植园可补有证据的需求。不要按单项利润盲建；先比较它们与原料、建材、交通项目争用的人手和工期。保留全部合法编号和多级建造能力，模型可因国策调整先后，无需禁建名单或固定配额。
4. **把科研和换产放在同一笔账里。** 铁长期短缺时，比较扩矿的 `build` 与现有矿场的 `pm`。按原版 `game/common/production_methods/03_mines.txt`，铁矿从“镐和铲”换为“大气蒸汽机泵”，满员每级每周多产铁 20、多耗煤 10 和工具 5。切换影响该州整座铁矿，须用[菜单](../bridge/actions.py)的每级差额乘现有等级。若煤和工具充足，可选较小的矿先换，下月核对招工和缺料再扩大。若尚未解锁且当期有对应 `research`，可先研究“大气式蒸汽机”（`atmospheric_engine`），同步补煤和工具，等后续简报出现合法 `pm` 再下令。

**月度复盘示例（假设值）。** 甲州基建余量 −6、接入 84%，已有铁路在建。乙州余量 +12、接入 100%，铁矿满员且当地仍有失业人口。铁框架部门用满建造力，首都市场铁买单 120、卖单 90。原版铁框架建造部门满员满负荷时，每级基准增加 5 点建造力，每周耗铁 50、木材 40、布料 20、工具 10。若已排一级又拟加一级，按两级投产合计估算，建造力将增加 10 点，每周新增铁需求 100。现有铁缺口 30 在其他供需不变时会扩大到 130。内阁可在乙州扩铁矿，甲州先看铁路进度，把“铁买卖差 30、甲州接入 84%、周结余 +2,000”写进 `watch`。下月用 `cabinet_archive.last_month` 和新简报核对。若铁矿只进了队列，不能算已增产。若投产后铁缺口收窄、结余可承受，再考虑增设建造部门。若接入仍低，复查铁路招工和投入。

读数边界见[产业面板](../bridge/industry_desk.py)、[建造成本](../bridge/mechanics.py)、[队列](../bridge/queue_evidence.py)和[内阁记忆](../coach/memory.py)。`market_orders` 是首都市场数据，不能代替州价。`construction.projects` 只展示官建前 12 项，未显示的项目仍可能在排队。

**下一轮只读实验（待验证）。** 原版 1.15.3 的 `gui/map_markers.gui` 第 5694、5699 行先给商品指定州，再取州价。选本国同一市场中铁价不同的两个州，在同一暂停时点对照原版地方价格面板。尝试用 `Goods.WithStateContext(State.Self)` 逐州读取 `Goods.GetStatePrice`，核对返回的州、商品键、州产量和消费量（`GetStateProduction`、`GetStateConsumption`），另记同一市场的 `GetMarketPrice`。两州读数应分别与面板显示精度一致，市场价应相同。若州或商品错位、两州都返回市场价，先保留州价未知，不用于选址。
