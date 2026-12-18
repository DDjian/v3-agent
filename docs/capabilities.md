# V3 Agent 玩家操作能力总览（Victoria 3 `1.15.3`）

<a id="control-research"></a>

> **已接入 162 种操作**（32 种核心、130 种插件），[Cabinet](../coach/cabinet.py) 提供 176 个公开方法用于检索和选票。实机进展见下表。

## 状态图例

| 图标 | 含义 | 判定口径 |
|---|---|---|
| ✅ | **实机可用** | 正式代码与 `Cabinet` 均已接入；1.15.3 实机下达后读到了真实状态变化 |
| 🟠 | **当前路径受阻** | 动作与命令已接入，但当前交互路径没有完成目标；**尚未证实永久不可行** |
| 🟡 | **待条件或待验** | 已接入执行器，仍需满足游戏条件或独立回读 |
| 🔵 | **缺少接口或执行器** | 已确认现有脚本接口不足，或功能尚未写成正式执行器 |
| ⛔ | **机制不开放** | 1.15.3 的游戏规则本身不向玩家开放该操作 |

## 一屏看板

| 板块 | 已接 `kind` | 实机进展 | 当前边界 |
|---|---:|---|---|
| 经济建造与内政 | 20 | 建造队列、施工与建筑停复产、自动扩建、补贴、消费税、科研队列、立法/机构停止、合并地区、PM 重置，**20 项均实机生效** | 暂无已确认的执行断点 |
| 军事陆海与将领 | 54 | 英军已按驻扎令出发、设置战略目标；舰队已指定英吉利海峡 | 驻扎抵达、目标撤销与登陆抵达待验 |
| 外交、条约与集团 | 28 | 奥地利对奥斯曼选州开局、中立、条约收发、集团进退 | 归还州、带参发送和追加要求待验 |
| 政务、人物与确认窗 | 13 | 同窗编辑并提交，英国执政集团由 3 个增至 6 个 | 只预演不提交时，关窗即丢弃草案 |
| 录屏清场 | 1 | 政治面板收起，通知 5→0 | toast 无回读，普通弹窗关闭未独立验证 |
| 内置核心链路 | 32 | 按州发现合法建筑、PM、税薪军饷、关税、科研、立法、机构、整套改组、事件、外交与动员 | 与插件共用同一份当期菜单和整数编号 |
| 州法令、所有权、公司、运动与统一 | 14 | 12 项实机通过，美国已解散并重新成立公司 | 撤权及统一待条件 |
| **合计** | **162** | **176 个公开方法** | 英国政党、普鲁士独立集团均已提交并回读 |

<a id="blocked"></a>
## ⛔ 卡点专区

### 当前路径受阻（尚未证实永久不可行）

1. **选州外交与条约**。旧版一般行动报 `AddScope` 空值，六国的 36 项条款判定误用无参接口。新版按国核对行数，并在选定条款参数后验证完整草案，尚缺实机回执。
2. **带参战争目标**。奥地利在开场可选 7 类，征服与放弃宣称的数量对账通过，另 5 类缺行或计数不符。复读巴士拉候选时游戏崩溃，未确认新增。
3. **录屏清场**。两轮后仍读不到 toast 状态。原版提示容器仅在 `ToastMessageHandler.HasMessage` 时可见，缺少回执不能算已清空。

### 缺少接口或执行器

1. **按州精确分配预备役名额**：现有导出接口未见独立数值 setter；当前可用替代是 `raise_conscripts` 的军团级征召。
2. **全局已结束海战损失复盘**：`War` 当前未导出已结束海战列表，只能读取进行中的海战与登陆战数据。
3. **自由文本或复杂多步选参界面**：舰船设计器的模板增改删、自定舰名与装饰，以及条约中需要指定公司或建筑参数的复杂条款，当前没有稳定的无界面执行器。
4. **特殊外交行动**：违反主权且需额外确认的分支尚未接入。
5. **战略利益区**。`AccessPlayer.AccessInterests` 是只读列表，按参与度分级。英国 24 区中 16 个活跃，未见手动声明或撤销绑定。

### 1.15.3 机制不开放

1. 旧版手动画贸易路线（已由世界市场机制取代）。
2. 向已提出法案自由追加任意修正案（只能从弹出事件选项中选择）。
3. 直接指定选举胜党、手动搬迁指定人口、查看他国秘密在研科技。

## 分板块能力清单

- [建设、经济与科研](#economy)（[选址与队列](#construction)）
- [内政、社会与政务](#domestic)
- [外交、条约、博弈与集团](#diplomacy)（[条约来函](#proposals)）
- [陆军、海军与战争](#military)
- [裁判控制、情报隔离与战报](#referee)

<a id="economy"></a>
<a id="construction"></a>
## 一、建设、经济与科研

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **新建与扩建** | ✅ | `build` | 按安装目录发现建筑，逐州检查排建命令。英国局 47 种可建，大本钟已排入队首 |
| **建造队列调序（置顶、置底、上移、下移、指定位置）** | ✅ | `priority` / `queue_move` / `queue_index` | 已有队列可改序，游戏回读确认顺序变化 |
| **单独撤回排队建造项目** | ✅ | `queue_cancel` | 撤销后保留其余项目顺序 |
| **暂停/恢复政府施工、暂停/恢复建筑产出** | ✅ | `construction_pause` / `construction_resume` / `construction_output_pause` / `construction_output_resume` | 施工总开关和单栋建筑产出停复产均实机生效 |
| **开关单栋建筑自动扩建、建筑降级** | ✅ | `auto_expand_on` / `auto_expand_off` / `downsize` | 自动扩建与拆减一级均有回读 |
| **切换生产方式（PM）与恢复标准 PM** | ✅ | `pm` / `pm_reset` | 工厂与军工建筑的 PM 切换、重置均已实机验证 |
| **开关单栋建筑补贴** | ✅ | `subsidy_on` / `subsidy_off` | 补贴开/关生效 |
| **调整全国税率、行政工资、军饷（5 档）** | ✅ | `tax` / `civil` / `milpay` | 五档菜单与实时回读一致；即时改档后不会沿用旧档位 |
| **开征/撤销商品消费税** | ✅ | `consumption_tax` | 商品税开/关生效 |
| **选择在研科技、增删科研队列、强制解锁检查** | ✅ | `research` / `research_enqueue` / `research_remove` / `research_unlock` | 选研、入队、出队与解锁均实机生效 |
| **进出口商品贸易补助** | ✅ | `trade_subsidy` | 按商品、方向与档位执行，已有实机回读 |
| **高风险宣布破产** | 🟡 | `declare_bankruptcy` | 执行器与确认窗联动已接；测试局未形成 `can_declare_bankruptcy` 条件 |
| **成立与解散公司** | ✅ | `company_establish` / `company_disband` | 美国解散克兰普造船厂后重扫出 7 个候选，田纳西农业行会已成立。已用槽位 1→0→1 |
| **授予公司特许权** | ✅ | `company_charter_grant` | 东印度公司投资权已生效。只支持无需另选建筑或地区的特许权 |
| **撤销公司特许权** | 🟡 | `company_charter_revoke` | 投资权有 5 年冷却，授予当日不可撤销 |
| **建筑所有权** | ✅ | `privatize_on` / `privatize_off` / `nationalize_building` | 257 栋建筑可读。私有化开关往返成功，渔港国有化后私有等级 2 → 1 |
| **外资协议** | 🔵 | — | 尚无正式执行器 |

<a id="domestic"></a>
## 二、内政、社会与政务

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **整套备选方案改组政府** | ✅ | `reform` | 内置核心路径，可直接提交推荐政府方案 |
| **逐个利益集团暂存/撤回/重置/提交组阁** | ✅ / 🟡 | `interest_group_stage` / `interest_group_unstage` / `interest_group_reset` / `interest_group_commit` | 普鲁士实业家加入军队、容克组成的内阁，提交后与草案一致；重置须单独操作 |
| **政党入阁与撤回** | ✅ | `party_stage` / `party_unstage` | 可多选，最后加 `interest_group_commit`。英国托利党加入辉格党内阁，关窗后重读一致 |
| **推进/停止立法、调整/停止机构投入** | ✅ | `law` / `law_stop` / `institution` / `institution_stop` | 已在实机撤回在审法案、停止机构升级 |
| **开始整合未整合地区** | ✅ | `incorporate_state` | 整合动作已实机生效 |
| **人物互动（扶持、退役指挥官等）** | ✅ | `character_interact` | 扶持与退役路径均已实机生效，含二次确认 |
| **主动执行国家决议** | ✅ | `decision` / `decision_take` | 决议执行后菜单刷新，回读可见状态变化 |
| **点击日志面板专属按钮** | ✅ | `journal` / `journal_button` | 日志按钮往返执行已实机验证 |
| **选择事件选项或显式延期到临期** | ✅ | `event` / `allow_expiry` | 事件扫描、到期拦截和显式延期流程已接入 |
| **通用二次确认弹窗自动回答** | ✅ | `confirm_popup_yes` / `confirm_popup_no` | 仅在已绑定同一确认窗口时自动勾选必选项并回答 |
| **州法令** | ✅ | `decree_add` / `decree_remove` | 康诺特建立传教团并撤销，撤销后权威增加 80 |
| **扶持/打压/停止政治运动** | ✅ | `movement_bolster` / `movement_suppress` / `movement_stop_bolster` / `movement_stop_suppress` | 扶持天主教信徒权利运动、打压自由主义运动后分别停止，权威均恢复 |
| **支持或执行国家组建/统一** | 🟡 | `form_country` | 一参直接组建，两参支持指定候选国。18 席未见合法目标 |
| **文化宗教互动** | 🔵 | — | 尚无正式执行器 |

<a id="diplomacy"></a>
<a id="proposals"></a>
## 三、外交、条约、博弈与集团

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **改善/恶化关系、停止改善/恶化、宿敌、禁运** | ✅ | `improve` / `damage` / `stop_improve` / `stop_damage` / `increase_relations` / `damage_relations` / `rivalry` / `embargo` | 核心外交链路已实机验证 |
| **通用外交行动** | ✅ | `foreign_action` | 可按当期合法目标执行；需要地图选州或特殊参数的分支不进入菜单 |
| **主动向他国发送条约草案** | ✅ | `treaty_send` | 只开放无需额外选品/选公司的直接条款 |
| **多封待答条约来信逐封精确接受或拒绝** | ✅ | `treaty_reply` / `treaty_accept` / `treaty_decline` | 按草案身份逐封处理，其他来信与其他条款保持不变 |
| **退出国家集团、踢出集团成员** | ✅ | `power_bloc_leave` / `power_bloc_kick` | 英国退出集团已通过；**俄国踢出黑山、普鲁士踢出不来梅**均已独立回读 |
| **升级国家集团原则** | 🟡 | `power_bloc_principle_upgrade` | 执行器已接入，测试局没有可升级原则 |
| **开始殖民、暂停/恢复殖民增长** | ✅ / 🟡 | `colonize` / `pause_colony` / `resume_colony`；`colony_growth_pause` / `colony_growth_resume` | 旧链路已有实机样本；插件按正在增长殖民地扫描的路径尚缺条件 |
| **战略利益区查询** | ✅ | `interests` / `interest_tiers` | 本国区域名、活跃标记及参与度档位；无手动声明或撤销票 |
| **发起国家级外交博弈** | ✅ | `play_start` | 普鲁士对巴登发起后，独立读到了双方和日期 |
| **外交博弈表态（支持发起方/目标方、中立、让步、首要战争目标）** | ✅ / 🟡 | `play_stance`；`play_support_initiator` / `play_support_target` / `play_declare_neutral` / `play_yield` / `wargoal_primary` | 英国、普鲁士、法国已验证中立；支持双方、让步、首要目标仍待条件 |
| **追加战争目标** | ✅ | `wargoal_add` | 普鲁士对巴登追加军事通行权，次要目标从 0 变为 1 |
| **宗主国与附属国行动** | ✅ | `overlord_action` / `subject_action` | 英国免除东印度公司兵役，契约已生效；东印度公司请求支持政权，已发出、待英国答复 |
| **指定州发起博弈** | ✅ / 🟡 | `play_start_state` / `play_start_return_state` | 奥地利对奥斯曼正式强制开局，博弈 2→3，主要求指向多布罗加 17；归还州无候选 |
| **带参追加要求** | 🟠 | `wargoal_add_state` / `wargoal_add_goods` | 巴士拉 19 只读到候选，商品未读到完整草案；均未追加 |
| **带参条约** | 🟡 | `treaty_send_state` / `treaty_send_goods` / `treaty_send_money` | 已选条款核参后才能发送。新版缺草案、提议及生效实证 |
| **单州与双州外交** | 🟡 | `foreign_action_first_state` / `foreign_action_second_state` / `foreign_action_two_states` | 命令校验与开窗调用已分开；实机扫描与执行待验 |

<a id="military"></a>
## 四、陆军、海军与战争

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **全军动员与复员、动员选项、征召、补给优先级** | ✅ | `mob_all` / `demob_all` / `mob_option` / `raise_conscripts` / `supply_priority` | 军团级征召与补给优先级均已实机生效 |
| **兵种招募、升级、设默认兵种、裁撤与解散编制** | ✅ | `recruit_unit` / `unit_type_default` / `unit_group_upgrade` / `unit_type_upgrade` / `unit_type_disband` / `disband_formation` | 既有编制与招募路径已实机通过 |
| **将领招募（常规/预备）、调任、撤职、晋升** | ✅ | `commander_recruit` / `commander_recruit_reserve` / `commander_assign` / `commander_unassign` / `commander_promote` | 条件满足时菜单给出唯一目标，执行后回读 |
| **将领作战命令** | ✅ | `commander_order` | 陆海军按可用命令出票。英国陆军从推进前线改为坚定防御并恢复 |
| **设置或取消战略目标** | ✅ / 🟡 | `strategic_objective` | 英国 150 号陆军已指定下安达卢西亚，重读时可撤销；未执行撤销 |
| **选中编制并驻扎** | ✅ | `formation_station` | 英国第 4952 票：149 号陆军前往康诺特，静止变为行军；暂停下未验抵达 |
| **和约目标与白和** | ✅ / 🟡 | `war_goal_set` / `war_white_peace` | 英葡贸易特权已勾选再撤回。动态提示名称不出票，独立白和按钮待验 |
| **和约、表态及投降** | ✅ / 🟡 / ✅ | `war_propose` / `war_accept_set` / `war_capitulate` | 英国提出和约后读到生效提议，投降后英法战争消失。接受与撤回表态待验 |
| **派兵前往指定战线（含海运）、跨战线转派、预演与在途查询** | ✅ | `deploy_preview` / `deploy_front` / `deploy_status` | **第 7 陆军已抵达西印度群岛前线并被回读确认；随后调回印度洋领地，返程已上船**。预演返回 `ready=true` 且 `submitted=false`，正式转派另起一票执行 |
| **舰队创建/切换/取消任务** | ✅ | `naval_mission_create` / `naval_mission_change` / `naval_mission_stop` | 任务状态变化已独立回读 |
| **舰队首次指定任务海区** | ✅ | `naval_mission_area` | 163 号舰队仍执行袭击补给线，海区由空变为仅含英吉利海峡 |
| **陆海军新建** | ✅ / 🟡 | `formation_create` | 英国第 3383 票在南印度新建空陆军；普鲁士在东欧用原版回调建空陆军和舰队，舰队未单独走正式票 |
| **拆分与移交** | ✅ / 🟡 | `formation_split` / `formation_transfer` | 英国 160 号舰队拆出 30 舰；150 号陆军移交 6 营给 149 号。反向军种组合待验 |
| **海军登陆** | ✅ / 🟡 | `naval_invasion` | 澳门新增登陆对象，进攻陆军 150、舰队 161；尚需筹备 14 天，未抵达 |
| **造舰队列、移位撤单、造船厂停复、默认舰队、旗舰、改装与退役** | ✅ | `ship_queue` / `ship_queue_fleet` / `ship_move` / `ship_cancel` / `shipyard_pause` / `shipyard_resume` / `shipyard_default_fleet` / `ship_flagship` / `ship_unflagship` / `ship_retrofit` / `ship_cancel_retrofit` / `ship_decommission` | 主要路径已实机回读；两个标量显示项见下一行 |
| **造船厂补给舰数量、默认舰船模板** | 🟡 | `shipyard_supply_level` / `ship_template_default` | 已接入；暂停状态下部分标量无法独立回读，因此不标为全量验证 |
| **战时修船、召回舰队、补充损失、切换速度、征用设置** | 🟡 | `ship_repair` / `fleet_recall` / `fleet_replace_lost` / `game_speed` / `borrow_setting` | 已接执行器；测试局缺受损舰、召回态或暂停下不可观测的目标变化 |
| **自定义舰船设计器、舰名输入、旗舰装饰** | 🔵 | — | 依赖自由文本或复杂装饰循环，尚无正式执行器 |

<a id="referee"></a>
## 五、裁判控制、情报隔离与战报

| 裁判能力 | 状态 | 入口 | 当前程度与说明 |
|---|---|---|---|
| **单国/多国席位管理与席校验** | ✅ | `scan` / `play` | 校验登记席位、国家 ID 与原生 AI 关闭状态 |
| **推进控制、月初自动暂停与隔离存档** | ✅ | `run` / `play` | 推进后自动停表并留存隔离月档，不触碰个人存档 |
| **月中事件与多封来函中断** | ✅ | `event` / `treaty` / `play --resume` | 到期事件拦截、逐封处理与续跑已接入 |
| **逐国情报隔离** | ✅ | 每席独立 `<TAG>.json` | 模型只收本国状态、公开信息与当期可见动作，不接收别国私有数据 |
| **回合末清屏** | ✅ / 🟠 | `screen_clear` | 政治面板关闭、通知清空；toast 未知，整项未通过。只隐藏事件，不代答 |
| **月度战报与存档审计** | ✅ | `demo` / `verify` / `report` | 支持离线样例、实机前后比较与独立审计回读 |

## 本地快速验证

离线运行全部测试与四板块交互示例；默认环境会按条件跳过 2 项需要实际席位包的检查：

```bash
cd v3-agent
python3 -B -m unittest discover -s tests -q
python3 -B examples/cabinet_walkthrough.py --out preview/cabinet-walkthrough
```

若要启用两项实际席位包检查并做到全量通过、零跳过，将当期英国包路径传给环境变量：

```bash
CABINET_REAL_PACKET=/path/to/GBR.json python3 -B -m unittest discover -s tests -q
```
