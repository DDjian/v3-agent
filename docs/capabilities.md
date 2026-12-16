# V3 Agent 玩家操作能力总览（Victoria 3 `1.15.3`）

<a id="control-research"></a>

> 一句话总结：**已接入 119 种可执行操作 `kind`**（32 种内置核心 + 87 种插件控制），并全部接通 [`Cabinet`](../coach/cabinet.py) 的 **133 个公开方法**（含 29 个别名）。操作经游戏脚本桥执行并回读；当前版本带实际英国席位包运行 **260 项测试，全部通过、零跳过**。

## 状态图例

| 图标 | 含义 | 判定口径 |
|---|---|---|
| ✅ | **实机可用** | 正式代码与 `Cabinet` 均已接入；1.15.3 实机下达后读到了真实状态变化 |
| 🟠 | **当前路径受阻** | 动作与命令已接入，但当前交互路径没有完成目标；**尚未证实永久不可行** |
| 🟡 | **已接，待条件或复测** | 扫描、校验和执行器已接好，当前测试局缺触发条件或部分字段无法独立观测 |
| 🔵 | **缺少接口或执行器** | 已确认现有脚本接口不足，或功能尚未写成正式执行器 |
| ⛔ | **机制不开放** | 1.15.3 的游戏规则本身不向玩家开放该操作 |

## 一屏看板

| 板块 | 已接 `kind` | 实机进展 | 当前边界 |
|---|---:|---|---|
| 经济建造与内政 | 20 | 建造队列、施工与建筑停复产、自动扩建、补贴、消费税、科研队列、立法/机构停止、合并地区、PM 重置，**20 项均实机生效** | 暂无已确认的执行断点 |
| 军事陆海与将领 | 42 | 动员/征召、兵种与将领、舰队任务、造舰与旗舰；**`deploy_front` ✅ 实机可用**，`deploy_preview` / `deploy_status` 同步通过；**第 7 陆军已抵达西印度群岛前线，返程已上船** | `naval_mission_area` 当前打不开首次海区选择；修船、召回、补充损失、游戏速度等待触发或独立回读 |
| 外交、条约与集团 | 14 | 条约发送与逐封答复、一般外交行动、退出集团；**俄国踢出黑山、普鲁士踢出不来梅** | 博弈表态、战争目标、殖民增长、集团原则升级尚缺可执行条件 |
| 政务、人物与确认窗 | 11 | 人物互动、主动决议、日志按钮、贸易补助、通用确认窗答是/否 | 逐个集团暂存组阁当前不改写草案；整套 `reform` 可用；破产待触发 |
| 内置核心链路 | 32 | 14 类建筑扩建、PM、税薪军饷、关税、科研、立法、机构、整套改组、事件、外交与动员 | 与插件共用同一份当期菜单和整数编号 |
| **合计** | **119** | **`Cabinet` 133 个公开方法覆盖全部 kind；260 项回归通过** | 1839.1.1 英国菜单 4,031 项（插件 2,572 项）→ 5 张跨板块整数票 → 执行 → 独立回读已验证 |

<a id="blocked"></a>
## ⛔ 卡点专区

### 当前路径受阻（尚未证实永久不可行）

1. **逐个利益集团暂存组阁**（`interest_group_stage` / `unstage` / `reset` / `commit`）：菜单和命令路径已接入，但当前调用后改革草案没有变化。现有结论仅限这条交互路径受阻；**替代方案**是使用已实机可用的内置 `reform` 直接提交整套备选政府方案。
2. **舰队首次指定海区**（`naval_mission_area`）：舰队任务的创建、切换、停止可用，也能读取 89 个海区节点；但当前测试中地图海区编辑入口没有打开，舰队的任务海区数仍为 0。不能据此断言引擎永久没有解法，后续可继续验证交互入口。

### 缺少接口或执行器

1. **按州精确分配预备役名额**：现有导出接口未见独立数值 setter；当前可用替代是 `raise_conscripts` 的军团级征召。
2. **全局已结束海战损失复盘**：`War` 当前未导出已结束海战列表，只能读取进行中的海战与登陆战数据。
3. **自由文本或复杂多步选参界面**：舰船设计器的模板增改删、自定舰名与装饰，以及条约中需要指定商品、公司或建筑参数的复杂条款，当前没有稳定的无界面执行器。
4. **需要额外地图选择的特殊外交行动**：只开放目标数据完整的一般外交行动；需要选州或突破主权的分支尚未接入。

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
| **扩建各类建筑**（建造部门、工厂、矿农、基建、军工等 14 类） | ✅ | `build` | 多级连续排建已实机验证，含军工厂、炮兵厂、弹药厂、海防工事等 |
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
| **公司成立/解散/特许权、国有化与私有化、外资协议** | 🔵 | — | 尚无正式执行器 |

<a id="domestic"></a>
## 二、内政、社会与政务

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **整套备选方案改组政府** | ✅ | `reform` | 内置核心路径，可直接提交推荐政府方案；这是当前组阁的可用替代 |
| **逐个利益集团暂存/撤回/重置/提交组阁** | 🟠 | `interest_group_stage` / `interest_group_unstage` / `interest_group_reset` / `interest_group_commit` | 当前路径可发出命令，但草案未改写；**未证实永久不可行** |
| **推进/停止立法、调整/停止机构投入** | ✅ | `law` / `law_stop` / `institution` / `institution_stop` | 已在实机撤回在审法案、停止机构升级 |
| **开始整合未整合地区** | ✅ | `incorporate_state` | 整合动作已实机生效 |
| **人物互动（扶持、退役指挥官等）** | ✅ | `character_interact` | 扶持与退役路径均已实机生效，含二次确认 |
| **主动执行国家决议** | ✅ | `decision` / `decision_take` | 决议执行后菜单刷新，回读可见状态变化 |
| **点击日志面板专属按钮** | ✅ | `journal` / `journal_button` | 日志按钮往返执行已实机验证 |
| **选择事件选项或显式延期到临期** | ✅ | `event` / `allow_expiry` | 事件扫描、到期拦截和显式延期流程已接入 |
| **通用二次确认弹窗自动回答** | ✅ | `confirm_popup_yes` / `confirm_popup_no` | 仅在已绑定同一确认窗口时自动勾选必选项并回答 |
| **州法令、成立国家/统一按钮、文化宗教互动** | 🔵 | — | 尚未接入独立执行器 |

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
| **外交博弈表态（支持发起方/目标方、中立、让步、首要战争目标）** | ✅ / 🟡 | `play_stance`；`play_support_initiator` / `play_support_target` / `play_declare_neutral` / `play_yield` / `wargoal_primary` | 核心 `play_stance` 已有实机样本；插件端等待真实博弈场景复测 |
| **附属国独立/自主权、详细条约谈判、海峡控制** | 🔵 | — | 尚未接入 |

<a id="military"></a>
## 四、陆军、海军与战争

| 玩家操作 | 状态 | 入口 / `kind` | 当前程度与说明 |
|---|---|---|---|
| **全军动员与复员、动员选项、征召、补给优先级** | ✅ | `mob_all` / `demob_all` / `mob_option` / `raise_conscripts` / `supply_priority` | 军团级征召与补给优先级均已实机生效 |
| **兵种招募、升级、设默认兵种、裁撤与解散编制** | ✅ | `recruit_unit` / `unit_type_default` / `unit_group_upgrade` / `unit_type_upgrade` / `unit_type_disband` / `disband_formation` | 既有编制与招募路径已实机通过 |
| **将领招募（常规/预备）、调任、撤职、晋升** | ✅ | `commander_recruit` / `commander_recruit_reserve` / `commander_assign` / `commander_unassign` / `commander_promote` | 条件满足时菜单给出唯一目标，执行后回读 |
| **派兵前往指定战线（含海运）、跨战线转派、预演与在途查询** | ✅ | `deploy_preview` / `deploy_front` / `deploy_status` | **第 7 陆军已抵达西印度群岛前线并被回读确认；随后调回印度洋领地，返程已上船**。预演返回 `ready=true` 且 `submitted=false`，正式转派另起一票执行 |
| **舰队创建/切换/取消任务** | ✅ | `naval_mission_create` / `naval_mission_change` / `naval_mission_stop` | 任务状态变化已独立回读 |
| **舰队首次指定巡逻/袭击海区** | 🟠 | `naval_mission_area` | 能读 89 个海区节点；当前地图海区编辑入口打不开，任务海区数维持 0；**未证实永久不可行** |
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
| **月度战报与存档审计** | ✅ | `demo` / `verify` / `report` | 支持离线样例、实机前后比较与独立审计回读 |

### 本次端到端闭环证据

测试局为 1839.1.1 暂停的英国席位。正式采集得到 **4,031** 个选项，其中四个插件共 **2,572** 个：domestic 455、military 1,383、foreign 390、civic 344。`Cabinet` 从当前菜单选出 5 个跨板块整数编号：核心薪资调整、domestic 暂停施工、military 补给优先级、military 转派预演、military 正式转派。`director` 派发后，新建桥独立重扫确认：

- 薪资升到所选档位、政府施工暂停、目标军团补给优先级提高；
- 预演没有提交军令；
- 正式转派使目标军团进入海运在途状态，15 天后仍以 `current_front=null` 与目标战线区分；
- 游戏保持英国、1839.1.1、暂停。

同一轮还记录了第 7 陆军从印度洋领地抵达西印度群岛前线的实机回读，以及其返程上船状态。

## 本地快速验证

离线运行全部 260 项测试与四板块交互示例；默认环境会按条件跳过 2 项需要实际席位包的检查：

```bash
cd v3-agent
python3 -B -m unittest discover -s tests -q
python3 -B examples/cabinet_walkthrough.py --out preview/cabinet-walkthrough
```

若要启用两项实际席位包检查并做到 260 项全过、零跳过，将当期英国包路径传给环境变量：

```bash
CABINET_REAL_PACKET=/path/to/GBR.json python3 -B -m unittest discover -s tests -q
```
