# 玩家操作总表 · Victoria 3 1.15.3

<a id="control-research"></a>
## 按玩家任务查找

先找想办的事，再看**状态**。内阁根据本国情报和玩家可见的公开信息做决定，裁判复核对象和条件、执行并回读，战报记录下令与后果。主线是单国内阁，多国同局为可选扩展。

- [建设与经济](#economy) · [选址与队列](#construction) · [生产、用工与补贴](#production) · [预算与税收](#budget) · [产权与公司](#companies) · [外资、市场与贸易](#trade) · [科研](#technology)
- [内政与社会](#domestic) · [法律与机构](#laws) · [政府与选举](#government) · [人物](#characters) · [人口与移民](#population) · [州、法令与殖民](#states) · [成立国家与统一](#formation) · [日志、决议与事件](#journal) · [国别机制与 DLC](#special)
- [外交与战争](#diplomacy) · [情报与区域利益](#interests) · [双边行动](#bilateral) · [附属与释放](#subjects) · [来函](#proposals) · [条约](#treaties) · [国家集团](#blocs) · [博弈与目标](#plays) · [议和与投降](#peace) · [海峡](#straits)
- [陆军与海军](#military) · [编制与指挥官](#formations) · [扩编、动员与补给](#mobilization) · [战线、运输与登陆](#fronts) · [造舰与海区](#navy) · [战况与损失](#battles)
- [裁判与战报](#referee) · [席位与时间](#clock) · [中断与确认](#interrupts) · [月档与审计](#evidence) · [工坊实读与鸣谢](#workshop)

**状态只对应本行写明的分支。** 表中“结果回读”写的是验收依据。能看到按钮、能列入菜单、已发出命令、目标已实现，要分开记录。

- 🟢 实测　已有实机样本和对应回读。样本只证明该条件下的结果。
- 🟡 已接　代码已有入口，这个分支仍待实机核验。
- 🔵 有方案　从静态资料能说明如何定位、操作和核对，尚未接入。
- 🟠 部分　只读到部分情报，或在选对象、确认、提交、回读等环节仍有断点。
- 🔴 未找到　在所查版本和资料中尚未定位可靠入口，不能据此断定不可行。

**容易看错的操作。** [旧版宣告利益](#interests)和[手动贸易路线](#trade)已被新版机制替代。博弈中[“改变立场”](#plays)涉及玩家换国。[支持度降至零](#peace)不会自动投降。月中[同键事件](bridge.md#inbox-research)可能漏报。

**范围与依据。** 以 Windows 简体中文、单机非铁人、调试模式下的 1.15.3 为准。未发现官方完整操作清单。日文社区的[系统索引](https://vic3.paradoxwiki.org/?各種データ)、[外交](https://vic3.paradoxwiki.org/?各種データ/外交)和[军事](https://vic3.paradoxwiki.org/?各種データ/軍事)含旧版资料，仅供查漏。以下用同版原版界面、规则、引擎导出对照[游戏桥](../bridge/)及已有回合记录。`.gui` 文件相对 `game/gui/`，规则文件相对 `game/common/`，行号会随版本变化。

同一任务可有面板、地图和右键等多个入口，按目标合并。查询类只读，招工、贸易撮合等自动结算只追踪条件与后果。调试作弊、菜单设置和纯视图切换不列为治国命令。国家专属内容、扩展包和剧情分支须以本局实际可见、合法的选项为准。当前仅整理静态方案与既有证据，**用户明确确认后才开始操作验证**。

**核验原则。** 按同一日期、席位、对象和方向复核原版资格、`IsValid` 与确认要求。命令前后分别留证。回执缺失记未知，尤其不能盲目重发撤单、拨款、提案或切换操作。详见[产业发展与选址](agent.md#industry-research)、[战线派遣](bridge.md#front-research)、[同键事件与多封来件](bridge.md#inbox-research)和[确认窗](bridge.md#confirmation-research)。

**2026-12-15 补充。** 新增的[内阁 API](agent.md#cabinet-api)只在离线包上跑过单元测试，未实机验证。下面少数行附了前轮英国局与 1837.1.2 同日私有隔离局实验脚本的观察（均非正式月令）：只证明该样本的边界，不能据此外推整类；294 条操作的行序不变。

<a id="economy"></a>
## 建设、经济与科研

[返回任务导航](#control-research)

<a id="construction"></a>
### 建设选址与施工队列

按**出资者**判断谁能调度，按**所在地**判断能建什么。只有本国政府项目显示调序和撤单按钮（`construction_queue.gui:832–904`）。简报里的官建进度只列前 12 项，核单用完整队列。入队、开工、投产分别记录。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 在本国各州新建、扩建或跨州分配项目 | 🟢 实测 | 州、现有及在建等级、资源与耕地、接入、劳力、工期 | `build` → `Building.QueueConstruction`（`building_details_panel.gui:3719`）。限 `intel.py` 的 `BUILD_TYPES` 和 `industry_desk.py` 的 `EXTRA`，逐州筛掉需确认项。实测样本含食品厂、铁矿、铁路和建造部门，跨州样本是英国低地与约克郡的建造部门 | 按州和类型对新增队项，再查完工等级。新建时无历史利润 |
| 排建菜单中尚无实机回执的其他建筑 | 🟡 已接 | 当前合法类型、州内上限和特殊前置 | `build` 的类型表还包括农场、种植园、电厂、港口、大学和贸易中心等，逐州检查建造资格 | 按建筑类型、州和出资者核新增队项，完工再核等级 |
| 同州同建筑一次排多级 | 🟡 已接 | 目标等级、含在建的余量、边际成本 | `build` 允许重复同一编号，逐次排建。同州重复待实测。原版指定数量另见 `construction_amount_menu.gui:80` 的 `ConstructionAmountMenuItem.GetCommand` | 比较同州同类型增加的队项和已完工等级，逐级列出差额 |
| 排建军工类工厂 | 🟠 部分 | 州、解锁条件、投入品和需求 | `buildings/01_industry.txt:665–730` 的 `arms_industry`、`artillery_foundry` 需 `gunsmithing`，`munition_plant` 需 `percussion_cap`。未列入 `BUILD_TYPES`，须补存档识别，逐州查 `Building.QueueConstruction` | 分类型核对官建新增项和完工等级。1837.1.2 同日 `arms_industry` 实入队并撤销恢复，`artillery_foundry`/`munition_plant` 只读候选 |
| 建海防工事或海军行政建筑 | 🟠 部分 | 各自科技、地理条件、等级上限和用工 | `buildings/05_military.txt:50–76,109–127` 海防要求沿海且限级，海军行政查 `admiralty` 和水手招募，须逐州核资格。同文件 145、167 行的两种后勤中心不可直接建造 | 对照入队和实有等级。海军行政满员每级基准增加 1,000 水手上限，按用工缩放（`production_methods/05_military.txt:526–539`）。1837.1.2 同日 `naval_fortification` 实入队并撤销恢复；`naval_administration` 只读候选 |
| 建运河 | 🟠 部分 | 对应地区、科技、勘测及控制范围 | 普通 `build` 尚未枚举。`buildings/10_canals.txt:12–28,61–77,110–120` 苏伊士与巴拿马分别需 `colonization`、`civilizing_mission`，都要勘测，州主须有当地条约港或控制整区。基尔需 `ironclad_tech` 和整个石勒苏益格-荷尔斯泰因 | 逐州查 `Building.QueueConstruction`，核实际出资者、入队和竣工 |
| 建摩天楼、纪念建筑和分期工程 | 🟠 部分 | 指定州、选址修正、日志、扩展内容和工程阶段 | `buildings/07_government.txt:186–194` 摩天楼须选址且禁私建。`08_monuments.txt:922–938,973–984,1121–1140,1173–1186` 皇帝广场和圣家堂首期另查钢筋混凝土及对应日志，圣家堂还须接受项目 | 核正确州和阶段入队、竣工。下一期另查前期完成标记、当期未完成及建造资格 |
| 缩减已建等级或拆到零 | 🔵 有方案 | 允许缩减的等级、产权、失业和损失提示 | `building_details_panel.gui:3555,3572,3589` 分开处理 `Building.Downsize` 的直接、确认分支和撤建分支。逐级复判能否继续 | 实有等级减少，另查在建等级，避免把撤单当拆楼 |
| 开关自动扩建，按类型批量设置 | 🟠 部分 | 现有开关、扩建条件、同类混合状态 | `right_click_menu.gui:1389,1412` 按目标选 `ToggleAutoExpandOn/Off`。同类用 `building_details_panel.gui:2994–3028` 的 `ToggleAllAutoExpand` | 逐栋查 `IsAutoExpanding`，以后是否入队另记。1837.1.2 同日单栋 port `ToggleAutoExpandOn` 0→1、`ToggleAutoExpandOff` →0；`ToggleAllAutoExpand` 未测 |
| 查看、置顶官建项目 | 🟢 实测 | 原序号、州、项目、进度、剩余周数 | `priority` → `ConstructionQueueElement.MoveToTop`（`construction_queue.gui:847`）。现有菜单只收能定位到本国州的非首项 | `queue_evidence.py` 暂停时对完整前后顺序。重复等级无法唯一识别时保留待核 |
| 上移、下移、置底、拖到指定位置 | 🟠 部分 | 项目身份、原位、目标位、筛选条件 | `construction_queue.gui:616,846,867–868` 用 `MoveToIndex`、`MoveUp`、`MoveDown`、`MoveToBottom`。拖放取目标 `GetIndex`，不要直接填简报序号 | 目标位置吻合，其余项目相对顺序不变。1837.1.2 同日 `MoveUp` 3→1、`MoveDown` 回 3；其余未测 |
| 撤销一项，或清空筛选出的官建 | 🟠 部分 | 被撤项目、已投入进度、筛选范围 | `construction_queue.gui:878,558` 单项用 `ConstructionQueueElement.CancelConstruction`。批量先列全匹配集，再确认 `ConstructionPanel.ClearFilteredConstructionQueue` | 比对完整队列差集，保留筛选外项目和私建。1837.1.2 同日多次 `CancelConstruction` 后队列恢复；批量未测 |
| 暂停、恢复全国官建 | 🟢 实测 | 当前暂停状态、官私用量、国库压力 | `building_browser_panel.gui:198,206` 用 `Country.PauseConstruction` 或 `ResumeConstruction` | `IsConstructionPaused` 翻转，队项保留，另查官建用量。1837.1.2 同日 `Country.PauseConstruction`→1、`ResumeConstruction`→0，队列不变 |
| 暂停、恢复某州建造部门产出，统一调节施工方式 | 🟠 部分 | 各州部门、当前生产方式、材料与工资 | 单栋用 `production_methods.gui:805,827` 的 `PauseConstructionOutput/ResumeConstructionOutput`。预算页 `budget_panel.gui:483,495,508–521` 另有全局暂停、恢复和按生产方式选 `ChangeAllConstructionSpeed` | 分别核对各栋 `IsConstructionOutputPaused`、生产方式、总建造力和材料支出。1837.1.2 单栋 `Building.PauseConstructionOutput`→1、`ResumeConstructionOutput`→0；`ChangeAllConstructionSpeed` 未测 |
| 看私人投资、私建队列与预计下一项 | 🟠 部分 | 投资池、私建用量、等钱或等施工、拟收购或扩建 | 已有 `priv` 和 `private_use`。补 `Country.AccessPrivateConstructionQueue`，按 `GetNumPrivateConstructionsInQueue` 核总数，另取活跃数及 `EstimatedPrivateConstructionQueueDuration`。分页对照 `construction_queue.gui:71,79,577–581` | 近期交易和 `GetInvestmentPoolPredictedNextBuildingDesc` 分列。收购核产权，扩建核队项。私营投资者自主选择 |
| 查投资池是否因施工能力不足而积压 | 🔵 有方案 | 周流入、净变化、优先份额、实际用量和停滞原因 | `alert_types/00_alert_types.txt:635–647` 的 `insufficient_construction_for_investment` 需原版判定建造力不足且 `investment_pool_net_income` 至少 40,000，列在重要行动 | 无警报仍可能有短板。按[投资池与扩建判断](agent.md#investment-research)核等待原因、官私用量和预算 |

城市中心、金矿场（有别于可建的金矿）、自给建筑、庄园宅邸、金融区和公司总部由游戏规则生成。原版 `common/buildings/06_urban_center.txt:20`、`03_mines.txt:181`、`12_subsistence.txt:14`、`11_private_infrastructure.txt:511,784`、`14_companies.txt:18,41` 禁止直接排建。已有地标也须逐项查可建标记。

<a id="production"></a>
### 生产方式、用工与建筑补贴

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 在一州切换某建筑的生产方式 | 🟢 实测 | 生产方式组、现役与目标、每级投入产出和岗位差额 | `pm` → `ProductionMethod.GetSwitch(Building.Self)`。限本国有效建筑、旧方式匹配、配方差额可解析且无确认的选项。作用于该建筑全部等级。样本含铁矿、小麦农场、铁路，以及 1840 年 5 月法兰西岛建造部门由铁框架改木构 | 同一建筑同组换为目标方式，再看用工、缺料与实际产出 |
| 切换军事建筑生产方式 | 🟠 部分 | 实际挂接的方式组、固定与每级效果、岗位比例 | `production_method_groups/05_military.txt:1–79` 对照同名建筑文件，兵营、征兵中心、海防有多选，海军行政及两类后勤中心各仅一项。未见海军理论组挂接。`mechanics.py:9–17` 未解析 05，空差额会漏选 | 按建筑实际列出的可切换项，分核固定、按等级或按雇员缩放的效果与职业比例。自动生成的建筑也要能观测。1837.1.2 同日兵营 `pmg_training` 用 `ProductionMethod.GetSwitch(Building.Self)` 切到 `pm_no_organization` 再切回；最终六行集合相等，返回顺序不同；只测训练组 |
| 同类建筑跨州统一换产，处理例外 | 🔵 有方案 | 各州当前方式、可切换集合、不合条件的建筑 | `production_methods.gui:677` 选类型和组，`switch_production_method_menu.gui:117` 提交菜单项。若弹窗，按 `popups.gui:3309–3331` 选择取消、豁免或继续 | 逐州核对新方式与豁免名单，单列未变更原因 |
| 恢复单栋或同类建筑的标准生产方式 | 🔵 有方案 | 当前组合、标准方式和影响范围 | `right_click_menu.gui:1575,1597,2003` 分建筑或建筑类型调用 `ResetProductionMethodsToStandard` | 逐组对照恢复前后，不假定回到上一次组合 |
| 查空岗、招不到人的原因和投入短缺 | 🟠 部分 | 实雇、容量、工资、资格、缺料与利润 | 已有 `site_jobs` 和 `industry_signals`。按 `building_details_panel.gui:953–978,4057–4079` 补 `GetHiringPoolDesc/GetNotHiringReasonDesc/GetAverageAnnualWage`，另查州 `GetPotentialQualifications` | 分清[裁员、招不到、不愿招和招聘](agent.md#investment-research)。同时读 `HasAnyInputShortage` 和 `GetInputShortagePenalty`，缺料解除后惩罚仍可能存在 |
| 开关建筑补贴，按同类或筛选结果批量补贴 | 🔵 有方案 | 法律许可、当前补贴、亏损、预计财政负担 | `right_click_menu.gui:1527,1550` 定向用 `ToggleSubsidiesOn/Off`。同类见 `building_details_panel.gui:2928–2962`，筛选批量见 `building_browser_panel.gui:3230`，先核对混合状态 | 逐栋查 `IsSubsidized`，再看 `GetSubsidies`、就业与预算支出 |

<a id="budget"></a>
### 财政、税收与工资

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 将全国税率调到高档 | 🟢 实测 | 现行税制、可选档、税收和生活水平 | `tax` → `Country.SetTaxLevel…`（`budget_panel.gui:2060–2193`），1836 年 6 月普鲁士有高档回执 | `tax_level` 命中目标，后续另看实收 |
| 将行政工资或军饷调到低档 | 🟢 实测 | 两类现行工资、可选档和预计支出 | `civil`、`milpay` 分别走 `budget_panel.gui:636–656,761–781` 的两组命令。1836 年 6 月法国两项均有低档回执 | 分读 `salaries`、`mil_salaries` 与两项工资支出 |
| 选择税率、行政工资或军饷的其他档位 | 🟡 已接 | 税制、当前档、可用档和预算余量 | `actions.py` 按税收与两类工资分别筛选五档，尚缺上述样本以外各档的回执 | 逐项核对目标档、未调整项和实际周收支 |
| 对某商品开征、撤销消费税 | 🔵 有方案 | 现征商品、所需权威力、潜在税入、消费群体 | `add_consumption_tax_menu.gui:17–19`、`right_click_menu.gui:13477–13497` 先查 `Goods.IsTaxed`，按目标只切一次 `Goods.ToggleTaxation`。成本用 `CalcConsumptionTaxAuthorityCost` | 核对商品征税标志、权威力余量及实际消费税收入 |
| 查周收支、储备、信用、利息和违约风险 | 🟠 部分 | 当前和预计周结余、负债、剩余信用和利息 | 已读 `cash`、`weeklyDiff`、`credit` 及 `resources.current_week`（`GetWeeklyBalance`）。按 `budget_panel.gui:1016,1283–1294,1354,1544,1573` 补利息、分州收支、储备、本金 `GetPrincipal`、信用上限及 `InDefault` | 同期 `GetWeeklyIncome/GetWeeklyExpenses` 对账。月档 `weeklyDiff`、当前值和 `PredictWeeklyBalance` 分列，勿用预测收入减实际支出 |
| 宣布破产 | 🔵 有方案 | 是否允许、预计余额、激进化和持续惩罚 | `budget_panel.gui:1417–1429` 检查 `Country.DeclareBankruptcy`，展示后果再走确认窗 | 查 `declared_bankruptcy` 限时修正、信用、余额和违约状态 |

<a id="companies"></a>
### 所有制、公司与特许权

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查建筑产权、公司经营与威望商品 | 🔵 有方案 | 各类持有人、所属国、等级份额、生产率和繁荣度 | `building_details_panel.gui:1890` 读 `GetBuildingOwnerships`，`companies_panel.gui:329` 按本国公司取 `GetProductivity`、`GetProsperity`、`GetPrestigeGoods` | 对照产权比例、公司持有建筑与商品清单 |
| 比较公开公司排行、所属国、行业和利润 | 🔵 有方案 | 玩家可见公司、国家、各行业持有量和利润 | `companies_panel.gui:510–590` 的 `CompaniesPanel.GetCompanies` 列公司，按 `Company.GetCountry`、`GetBuildingTypes`、`GetProfit` 补公开字段 | 同期对照排名、公司、所属国和利润。仅用面板公开值，不取外国经营队列 |
| 允许或停止出售国有等级，配置持续私有化 | 🔵 有方案 | 国有份额、强制规定、国家垄断和混合状态 | 单栋 `building_details_panel.gui:3124–3144` 先读 `CanBePrivatized` 再 `TogglePrivatization`。按类型或筛选批量见 `right_click_menu.gui:4181–4343,4403–4477`，区分当前出售和始终出售 | 查出售开关、`IsAlwaysPrivatized`，再追踪实际成交及产权 |
| 设立或解除国家对某行业的垄断 | 🔵 有方案 | 扩展功能、行业、强制私有化和现有出售设置 | `right_click_menu.gui:4108–4166` 检查 `mp1_monopolies`。视当前状态先停同类出售，再用 `BuildingType.ToggleMonopoly` | 查 `HasCountryMonopoly` 和同类出售状态，另核产权 |
| 对单栋或一批建筑国有化，选持有人、等级与补偿 | 🔵 有方案 | 可收购的持有人、等级、外资归属、补偿与后果 | `building_details_panel.gui:2785` 或 `building_browser_panel.gui:3169` 开窗，`right_click_menu.gui:3854–4018` 选持有人类别，`popups.gui:1957,2191,2247` 选等级、核补偿、确认 | 按原持有人核对转移等级、国有份额、付款及未选对象 |
| 成立或解散公司 | 🔵 有方案 | 可用名额、候选类型、行业条件、既有特许和解散影响 | `Country.GetAvailableCompanies` 取候选，`companies_panel.gui:1157–1159,725–726` 各自检查 `CreateCompany/RemoveCompany` 并确认 | 本国公司名单和占用名额变更，另核特许与持股 |
| 重命名公司 | 🔵 有方案 | 目标公司、当前名称和拟用名称 | `companies_panel.gui:697,62,91–92` 开改名窗、编辑、校验并确认 | 用同一公司身份核对显示名 |
| 给威望商品改名 | 🔵 有方案 | 商品、关联公司、当前名和新名称 | `market_panel.gui:1773,2584,2621,2651` 打开改名窗，以 `PrestigeGoodChangeNamePopup.GetPrestigeGood` 核商品，再经 `OnEditName` 和有效的 `Confirm` 提交 | 重开同一商品，核对显示名称及关联公司 |
| 授予或撤销投资、贸易特许 | 🔵 有方案 | 功能可用性、免费名额、权威力、冷却和当前授权 | `company_panel.gui:178–209,2287–2304` 按类型查现状，`Company.ToggleCharter` 走对应确认。投资、行业、贸易特许的五年冷却见 `common/company_charter_types/00_company_charter_types.txt:6,124,183` | 分查 `HasAnyInvestmentCharterActive`、`HasAnyTradeCharterActive` 和权威力 |
| 授予或撤销行业、垄断特许 | 🔵 有方案 | 公司、可选建筑类型、已有排他权与代价 | `CompanyCharterType.GetPotentialBuildings` 枚举目标，`right_click_menu.gui:3309–3328,3430,3525` 按分支提交 `Company.ToggleBuildingCharter` | 对照 `GetActiveCharters` 的类型与目标建筑，垄断另查 `Company.HasMonopoly` |
| 授予或撤销殖民特许 | 🔵 有方案 | 合法州地区、公司、国家资格和代价 | `GetPotentialRegions` 取候选，`right_click_menu.gui:3343,3629` 用 `Company.ToggleRegionCharter`。原版特许规则 `00_company_charter_types.txt:249–253` 排除未受承认国家 | 核对特许对应的州地区，后续殖民进度另记 |

<a id="trade"></a>
### 外资、市场与贸易

从 [1.9 贸易改版（官方日志 #151）](https://store.steampowered.com/news/app/529340/view/550115608635643969)起，由世界市场撮合贸易。玩家能影响商品进出口条件和州贸易能力，旧版逐国手开、升级、撤销贸易路线不再是独立操作。世界市场的枢纽选择只筛选视图（`right_click_menu.gui:13360,13404`）。投资权、通商条约和禁运另见外交。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 在有投资权的外国州新建或扩建 | 🟠 部分 | 投资方向、东道国、目标州、建筑和投资权 | 从 `diplomatic_overview.gui:1705` 的可见国家查 `GetPlayer.HasForeignInvestmentRights(东道国)`，单列该国 `AccessStates`，核州主及 `Building.QueueConstruction`（`states_panel_buildings.gui:294`）。现有 `build` 仅枚举本国州 | 本席队项核 `GetInvestorCountry/GetState.GetOwner/IsPrivatelyFundedConstruction`。`GetInvestorState` 不能代替项目州。完工后对照 `GetBuildingOwnerships` 的持有者及份额 |
| 查外国在本国施工的项目 | 🔵 有方案 | 投资来源、所在地、官私出资、项目进度 | `construction_panel.gui:934,1061,1120` 从 `GetPotentialInvestors` 按投资国读 `GetConstructionsInCountry`，范围锁在本国 | 按投资者和本国州汇总，区分有权投资、实际在建和已持有 |
| 查商品供需、州价、市场接入和粮食安全 | 🟠 部分 | 首都市场买卖单、短缺、州价差、当地收成 | 已有 `market_orders` 和州接入。按 `market_panel.gui:2116,2134` 同州取 `GetStatePrice/HasShortageInState`。`goods_local_prices_panel.gui:496` 显示相对基准价的偏差，与所属市场价之差须另算 | 国、市场、州分读 `GetFoodSecurity`，按 `market_food_security_panel.gui:24,149,429` 核收成。另查[饥饿与饥荒](#population) |
| 比较世界市场进出口、贸易优势与枢纽余量 | 🔵 有方案 | 商品、市场、进出口方向、贸易能力和使用量 | `goods_world_market_panel.gui:297–382` 按市场读流量和相对优势，`world_market_panel.gui:837,874` 查主要参与者。按枢纽补 `Market.GetWorldMarketHubTradeCapacityBalance` | 区分本市场进出口与全球总量，比较枢纽余量和实际流量 |
| 调节贸易中心的贸易量 | 🟡 已接 | 所在州、贸易中心等级、当前方式、能力缺口 | `pm` 用 `ProductionMethod.GetSwitch(Building.Self)` 切换贸易量组，较高档受科技限制（`common/production_methods/11_private_infrastructure.txt:396–452`）。通用菜单已有离线样例，但 `mechanics.py` 未读 `state_trade_quantity_mult`，仅此项变化时可能漏选。扩建另走 `build`，须过 `common/scripted_triggers/00_building_triggers.txt:1–43` 的贸易法、指定州与等级限制 | 查目标方式及 `State.GetTradeCapacityUsage`，实际成交量随后观察 |
| 按商品设进口零关税或出口高关税 | 🟢 实测 | 商品、方向、当前档、法律允许的档位 | `tariff` → `budget_panel.gui:1752–1812,1898–1958`，旧局英国分别有 `ImportTariffsNone` 和 `ExportTariffsHigh` 回执 | 对商品分别读 `HasImportTariffs…`、`HasExportTariffs…`，再看净收入 |
| 调整进口、出口关税的其他档位 | 🟡 已接 | 商品、方向、现状、贸易法和条约限制 | `tariff` 分方向枚举无、低、高、最高四档，逐商品检查合法性。上述样本以外的档位待验 | 查该商品对应方向的档位与另一方向原值，再核关税收入 |
| 同一商品在同月同时改进口、出口关税 | 🟡 已接 | 两个方向各自的当前档和目标档 | `actions.py` 的 `group()` 按商品和方向分组，允许同商品双向并设。尚缺同月成对回执 | 同期核对该商品两个方向是否各自命中目标，逐项记录结果 |
| 分商品设置或撤销进口、出口贸易补助 | 🔵 有方案 | 方向、现行关税或补助、财政余量和目标流量 | `budget_panel.gui:1832–1873,1978–2019` 的 `SetExportSubventions…`、`SetImportSubventions…` 有低、高、最高三档。撤销用同方向零关税档（1812、1958）。现有 `tariff` 未枚举补助档 | 查同向 `Has…Subventions…` 和关税标志，另一方向不变，另读补助开支 |

<a id="technology"></a>
### 科研与技术传播

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 开始或改研当前可选科技 | 🟢 实测 | 当前项目、已投入点数、可研究项、解锁收益 | `research` 枚举 `Country.AccessResearchableTechnologies…`，复核后用 `Technology.Research(Country.Self)`，只收当下可直研项 | 查 `GetCurrentlyResearchedTechnology`、已投入和已取得科技，区分切换与完成 |
| 直接选远期目标，连同前置改排研究 | 🔵 有方案 | 缺少的前置、已有队列、受影响顺序 | 从 `TechTreePanel.GetProductionTechTreeItems` 等三棵树取目标，`tech_tree.gui:920,937,1063,1087` 的主操作是 `ResearchWithUnlocks` | 重读在研和完整队列，确认前置、目标及原队列去留 |
| 在队尾追加科技及所需前置 | 🔵 有方案 | 目标、已有前置、当前队尾 | `tech_tree.gui:921,1231–1236` 用 `Technology.AddToQueueWithUnlocks`。查队列须合并 `GetResearchQueueTop` 与 `GetResearchQueueBottom`（207、1364） | 按 `GetResearchQueuePosition` 核对目标和前置顺序，查重 |
| 取消当前研究或移除排队科技 | 🔵 有方案 | 目标是在研还是待研、依赖它的后项及已投入 | `tech_tree.gui:1241–1246` 在研项和 `145–146,1276–1277` 队列项均用 `Technology.RemoveFromQueue`，分别判合法 | 复查当前项目、完整队列与 `Technology.GetProgress`，不预设自动续研、连带移除或进度清零 |
| 查看创新力、研究进度与自动技术传播 | 🟠 部分 | 周创新、上限、识字率、在研与传播目标 | 已有 `research_invested`、已取得科技与识字率。补 `GetWeeklyInnovation/GetWeeklyMaxInnovation`。按 `tech_tree.gui:500,535,570,786–789` 的 `ShouldShow` 取三棵树可见科技，对照 `GetCurrentlySpreadingTechsDesc/GetWeeklyTechnologySpreadForTechDesc` | 按项比 `GetProgress/GetCost`、`IsResearching`、`HasResearchedTech`。旧进度也显示进度条，主动研究与传播可同时贡献。见[大学边际收益](agent.md#investment-research) |

<a id="domestic"></a>
## 内政、社会与国家发展

[返回任务导航](#control-research)

<a id="laws"></a>
### 法律、修正案与机构

立法分三步核对。先看哪条法案已进入议程，再看检查点和挫折，最后看同一法律组的现行法。启动成功只证明第一步。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 比较现行法、替代法和被卡住的改革 | 🟠 部分 | 替代关系、效果差值、赞反集团、激进化风险和解锁条件 | `politics_desk.py:95–96,251–254` 从 `AccessLawsWithGovernmentOrMovementSupport` 取候选，受阻仅示例前四项。补 `politics_panel_reform_government.gui:1084` 的 `AccessLawsWithoutGovernmentOrMovementSupport` 和 `ChangeLawPanel.GetLawAlternatives` | 对照同组现行法、`Law.IsVisible` 和 `Law.GetLawType.GetBlockingRequirements(GetPlayer.Self)`（`politics_panel_change_law.gui:59,164`） |
| 启动一项立法 | 🟢 实测 | 目标法、替代对象、支持与反对、合法性预估、检查点概率 | `law` → `Law.StartEnacting`（`politics_panel_change_law.gui:782`）。只发本国候选中名称唯一且有效的法案。样本包括英国公立学校、法国比例税制 | 查 `Country.GetLawBeingEnacted` 和立法起始日。名称未映射时存档核验待复核 |
| 跟踪立法，处理推进、辩论、停滞和挫折 | 🟡 已接 | 阶段、剩余天数、四类概率、挫折上限、各方态度 | `actions.py` 读 `GetCheckpointRemainingDays` 等，`politics_desk.py` 读阶段和挫折。检查点由游戏结算，有选择时走 `event` | 比较阶段、挫折、修正与下次检查点。议程消失后用 `active_laws` 核对是否通过 |
| 停止正在制定的法案 | 🔵 有方案 | 正在制定的法案、撤回对各运动的影响、冷却提示 | `politics_panel_change_law.gui:545` 的 `AskConfirmation(Law.StopEnacting)`。先读 `PredictRadicalismChangesFromCancellationDesc`，确认时重核法案 | 该法案退出议程，原现行法仍有效，再查运动活跃度 |
| 就在审法案与指定利益集团谈判 | 🔵 有方案 | 剩余次数、可谈集团、已谈对象、预期代价 | `politics_panel_change_law.gui:722` 选集团，`right_click_menu.gui:15999–16000` 校验并调用 `Country.StartNegotiationWith(InterestGroup.Self)` | 查 `GetNegotiatingInterestGroup`、`IsNegotiating`、`HasNegotiated`、剩余次数及新谈判事件 |
| 对谈判条件作答，接受附带修正案或承诺 | 🟠 部分 | 提案集团、附加效果、履约任务、期限 | `forms.py` 已收 `negotiation` 与 `enactment` 类事件。只选实际给出的 `EventOption`。修正案定义见 `common/amendments/00_amendments_generic.txt:56,86,116`，未找到自由添加任意修正案的玩家命令 | 分查 `Law.GetActiveAmendments`、`Amendment.GetSponsor` 和新增日志。选了条件不代表已履约 |
| 履行、放弃或延长谈判承诺和政府请愿 | 🟠 部分 | 实际目标、期限、违约代价、已延期与否 | 依 `journal_entries/00_negotiation_quests_je.txt` 的建造、生活水平等目标采取政策。除减税外六类可各延一次，增加 1,095 天。放弃或延期走 `journal` 的 `06_negotiation_buttons.txt:1,68–98`，请愿另见 `06_government_petition_buttons.txt:1,81–116`，已实现的法律诉求不能再延 | 同一日志查进度、余日、按钮、集团修正与请愿奖励。事件放任到期另记 |
| 履行减税承诺，或主动放弃 | 🟠 部分 | 约定税档、持续月数及违约代价 | `journal_entries/00_negotiation_quests_je.txt:709–718,743–822` 仅有放弃按钮，不能申请延期。承诺程度 ≤1 需 24 个月，否则 48 个月。程度 ≤2 可取低或极低，否则须极低。用 `tax` 达标后剩余月数每月减一，超档可直接失败 | 以本席可见承诺文字、实际税档及日志结局核对。原版按剩余月数判断，不能用普通到期天数代替 |
| 查看并废除现有修正案 | 🔵 有方案 | 所附法律、提案方、受益者、冷却与失效日、废除效果 | `politics_panel_types.gui:4050,4143,4331` 从 `Law.GetAllAmendments` 定位有效项，读 `GetOnRepealEffectsDesc` 后确认 `Amendment.Repeal` | 目标退出 `GetActiveAmendments`，同法其他修正案及法律本身分别核对 |
| 向符合条件的他国施压立法 | 🔵 有方案 | 目标国、可施压法律组、候选与外交影响 | `country_politics_panel.gui:705` 开 `ShowForImposeLaw`，`right_click_menu.gui:6347–6356` 选当地可见替代法，确认 `Law.StartImposing` | 先核本方可见的施压状态，再看对方公开法制变化。不得读取另一内阁的私有事件 |
| 收到外部立法要求后执行或拒绝 | 🟠 部分 | 指定法、被打断的本国议程、拒绝后果 | `00_impose_law.txt:28–29` 与 `04_india_british_dictates.txt:281,314–315` 共用两个按钮。放弃或实行后隐藏，已在审不重复启动。按 `04_law_imposition_buttons.txt:25–35,113–146`，执行可能取消原案，拒绝也可能中止指定法。仅通用 `journal` 已接 | 查本国立法对象、干预修正、日志状态和后续事件 |
| 将执法机构投资目标从现级 1 调至 2 | 🟢 实测 | 现级、目标、法定上限、行政力成本和各级效果 | `institution` → `Institution.StartChangingLevelTo`（`politics_panel_institutions.gui:571`），1840 年 1 月英国和普鲁士均有回执 | 次月目标为 2，实际仍为 1。只证实设置目标，升级完成须另查等级与行政力 |
| 调低执法投入、改到其他档位，或调整其他机构 | 🟡 已接 | 当前等级、现目标、法定上限和行政力 | `institution` 列出 1–5 级内合法且不同于现级和原目标的档位，下调和其他机构缺少实测回执 | 按机构核对目标档、实际等级与进度，避免把设置目标当成投资完成 |
| 中止机构扩张或缩减 | 🔵 有方案 | 当前方向、已完成等级、剩余时间 | `politics_panel_institutions.gui:258,315` 检查并执行 `Institution.StopSizeChange`。现有选级菜单排除了当前等级 | `IsChangingLevel` 关闭，对照 `GetInvestmentLevel` 和 `GetTargetInvestmentLevel` |

<a id="government"></a>
### 政府、政党、选举和国内政治

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 看执政联盟、在野集团与党派构成 | 🟠 部分 | 权势、支持度、党籍、领袖立场、革命风险、合法性档位 | `politics_desk.py` 已列 `AccessAllInterestGroups`、执政标记与党籍。补 `InterestGroup.GetLeaderIdeology`、`GetApprovalValueDesc`、`Party.GetMembers` | 对照 `IsInGovernment`、实际合法性、集团支持度和政党成员 |
| 采用面板推荐的改组方案 | 🟢 实测 | 预演名单、合法性、激进派和忠诚派增减、免费改组剩余天数 | `reform` 只取原版前三个推荐位。按 `forms.py` 重置、选位、核预估，限有变化且无需确认的 `ReformGovernment.Confirm` | 对照预演与实际执政集团，再查实际合法性。旧记录缺预演名单时只能证明成员有变 |
| 自选政党或利益集团入阁、退阁，重置草案 | 🔵 有方案 | 必须整党出入的成员、可加入对象、改组代价、合法性变化 | `politics_panel_types.gui:201,267,360,638` 分别用 `StageParty`、`UnstageParty`、`StageInterestGroup`、`UnstageInterestGroup`。用 `ReformGovernment.Reset` 放弃预演，提交分确认与直接两支（`politics_panel_reform_government.gui:143,165`） | 提交前核 `GetAllStagedInterestGroups`，提交后查实际名单和合法性。重置只清草案 |
| 查看竞选、民调、党势和上届得票 | 🟠 部分 | 下次选举、选民、投票率、政党动量、预测与上届票数 | 已有 `next_election` 和免费改组天数。竞选期按 `election_panel.gui:214–215,251–324,396–428` 取 `Election.GetParties/GetEligibleVoters/GetVoterTurnout` 及 `Party.GetCurrentPollVotingPowerShare/GetCurrentPollNumVoters/GetMomentum` | 上届另用 `AccessPlayer.AccessLastElectionParties`、`GetCurrentVotingPowerShare/GetNumVotersLastElection`（515–543）。票权占比、人数分列，再核改组期 |
| 改变选举制度、回应竞选事件 | 🟠 部分 | 可用选举法、受益群体、实际事件选项 | 走 `law` 和 `event`。选举法见 `common/laws/00_distribution_of_power.txt:606,745,886,1017,1484`。选举面板 462、501 行只展开明细，未找到直接指定胜党或提前开选命令 | 查生效法律、选民范围、选举日期与实际结果 |
| 查看运动诉求、受影响集团和起义风险 | 🟠 部分 | 支持度、活跃度、目标值、支持人群、分离或革命倾向 | 现有 `politics.movements` 读支持、活跃和起义标志。`political_movement_panel.gui:332,929,1110,1192` 补 `GetInfluencedInterestGroups/GetAffectedLawsStall/GetAffectedLawsSuccess`。`GetSupportingPops` 经 `PopList.GetItems` 下钻 `PopListItem.GetPops` | 依 `PoliticalMovement.GetCivilWar` 区分革命和分离。对照 `CivilWar.GetProgress`、`GetMaxProgress`、`GetUprisingStatesString`、`HasBrokenOut`，按本国实际事件处理 |
| 扶持或停止扶持政治运动 | 🔵 有方案 | 指定运动、现有扶持、权威力、效果与冲突 | `political_movement_panel.gui:229,261` 读 `IsBolstered` 和 `GetBolsteringEffectDesc`，需要变更才执行 `PoliticalMovement.ToggleBolstering` | 核本运动扶持状态和权威力，再追踪支持度趋势 |
| 镇压或停止镇压政治运动 | 🔵 有方案 | 运动、镇压状态、成本、法定限制 | `political_movement_panel.gui:168,200` 读 `IsSuppressed` 和 `GetSuppressionEffectDesc`，按目标状态用 `ToggleSuppression` | 核镇压状态与权威力，另查活跃度及对集团的影响 |
| 查看亲外或排外游说集团，响应其机会和要求 | 🔵 有方案 | 目标国、成员、总权势、满意度及变动原因、期限 | `politics_panel_overview.gui:1678` 取 `GetPoliticalLobbies`。按 `common/journal_entries/03_lobbies.txt:1,150,296,461` 找实际日志，对应外交行动或事件另行选择。面板置顶只影响显示 | 查 `GetAppeasement`、`GetAppeasementChangesDesc`、成员与日志结局，未找到直接创建或解散本国游说集团的面板命令 |

<a id="characters"></a>
### 人物、统治者与煽动者

人物互动共用 `right_click_menu.gui:6044–6050`。先按人物 ID 从 `Character.GetInteractions` 找可见项，读 `GetRequirements`、`GetEffects`、`GetCooldownRemaining`，再按 `CharacterInteraction.IsCommandValid(Character.Self)` 决定能否调用 `ExecuteCommand(Character.Self)`。下表脚本在 `common/character_interactions/`。出现在脚本里不保证本国、本局或当前 DLC 可用。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 看统治者、集团领袖、煽动者及其主张 | 🟠 部分 | 身份、集团、意识形态、人气、特质、支持的运动 | 已有部分将领身份。补 `Country.GetRuler`、`InterestGroup.GetLeader/GetAgitators`，按人物取 `GetIdeology`、`GetPopularity`、`AccessTraits`、`GetPoliticalMovement` | 用人物 ID 合并兼任身份，分别核对国家、集团和运动 |
| 筛选全球或地区流亡者，邀请煽动者 | 🔵 有方案 | 可用席位、允许来访者、入境条件、将加入或发起的运动 | `politics_panel_overview.gui:1602,2135,2169,2232` 选空位与流亡池。`politics_panel_types.gui:5513–5516` 取 `GetInteraction('invite_exile')`，实际邀请见 `00_character_interactions.txt:1071` | 同一人物离开流亡池、归本国且为煽动者，核对已用席位和实际运动 |
| 让煽动者领导利益集团或担任指挥官 | 🔵 有方案 | 人物、原领袖、所属集团、政治资格与兼任限制 | `00_character_interactions.txt:108,234` 分别选 `grant_leadership_to_agitator`、`grant_command_to_agitator` | 前者查集团 `GetLeader`，后者查人物 `IsCommander`，另查原煽动者席位 |
| 流放人物，或让外国煽动者返回祖国 | 🔵 有方案 | 原籍、现职、可否回国、角色损失和政治反应 | `00_character_interactions.txt:475,1543` 的 `exile_character`、`return_to_home_country`。后者会转移人物并触发归国事件 | 分查 `IsInExilePool`、`GetExileReturnDate`、新归属与空缺职位。名单消失不能单独证明流放 |
| 授予或解除统治者军职 | 🔵 有方案 | 兼任身份、所属编制、卸任影响和可替补者 | `00_character_interactions.txt:16,70` 的 `grant_command_to_ruler`、`remove_command_from_ruler`。将领退休见[编制与指挥官](#formations) | 核人物军职、统治者身份、原编制缺额和后续政治职务 |
| 君主退位、元首辞职 | 🔵 有方案 | 政体、继承人、本人资格、预期政治代价 | `00_character_interactions.txt:319` 的 `abdicate_monarch` 和 `01_additional_interactions.txt:455` 的 `resign_from_office` 可转入事件，后续另选 | 先查 `resignation` 等事件，再核 `Country.GetRuler`、政府与合法性 |
| 资助、排挤人物或授予爵位 | 🔵 有方案 | 目标身份、权威力、预期人气、集团与特质影响 | `01_additional_interactions.txt:806,1098,1534` 分别为 `patronize`、`ostracize`、`grant_peerage` | 对照人物限时修正、人气或贵族身份，以及本国权威力 |
| 监禁、安排意外或流放西伯利亚 | 🔵 有方案 | 可见对象、限制、风险与可能的后续事件 | `01_additional_interactions.txt:615,15,1707` 的 `send_to_jail`、`arrange_accident`、`exile_to_siberia`。按实际选项处理 `jail.1` 或 `siberia.1` 等分支 | 分查事件、角色状态、继任和政治修正，不预设随机分支 |
| 任命或撤换宠臣 | 🔵 有方案 | 在任者、人选、争议、集团反应和事件限制 | `02_favorite_interactions.txt:1,265` 的 `appoint_favorite`、`revoke_favorite`。新任命可自动解除前任 | 核对新旧人物的 `character_role_favorite`、争议修正及后续事件 |
| 法国争取王朝支持、伊比利亚拥立摄政、日本令大名隐退 | 🔵 有方案 | 当前国家剧情、目标人物、王朝派别、继承资格 | `00_french_interactions.txt:1,71,137` 对应波拿巴、正统、奥尔良派。`00_iberian_interactions.txt:1` 为 `proclaim_regent_monarch`，`01_additional_interactions.txt:1410` 为 `retire_daimyo` | 分别查人物政治倾向、君主与继承关系、隐退修正和相关日志进度 |

<a id="population"></a>
### 人口、文化、宗教和移民

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 按州和阶层查看人口增长、就业、识字与生活水平 | 🟠 部分 | 人口、失业、出生、死亡、生活水平低于预期的人口占比 | `intel.py` 有全国人口、失业、生活水平和识字率，`actions.py` 有分州失业。补 `State.GetPopBirthrate/GetPopMortality/GetPopNetGrowth`、`GetLiteracy`、`GetAverageStandardOfLivingPoor` 等分层字段 | 对照州人口、自然增长和净迁移，再查 `GetPopulationRatioBelowExpectedStandardOfLiving` |
| 按职业、文化、宗教下钻收入和消费 | 🔵 有方案 | 收入来源、必需品支出、抚养人口、期望与实际生活水平 | 从本国 `State.GetPops` 按 `Pop.GetPopType/GetCulture/GetReligion` 分组，读 `pop_details_panel.gui:877,988` 的 `GetIncomeDesc/GetExpensesDesc` 和 `GetNeedsDesc` | 查同组 `GetIncomeExpensesBalanceDesc`、`GetCurrentStandardOfLiving` 和 `GetExpectedStandardOfLiving` |
| 区分饥饿预警和已经发生的饥荒 | 🔵 有方案 | 饥饿人数、轻度和重度人口占比、州内饥荒状态 | `states_panel.gui:1216–1217,1808–1840` 先查 `State.HasFamine`。尚无饥荒时，`GetFoodSecurity.GetPercentageStarvingPopsSevere` 超过 2% 显示更高预警。按 `map_list_panel.gui:5260,5290` 分读轻重比例 | 查 `GetFamineDesc`、`FoodSecurity.GetNumStarvingPops` 和后续比例。2% 是显示分界，不能据此判定饥荒触发 |
| 定位激进派、忠诚派、动乱与文化分离风险 | 🟠 部分 | 哪些州和群体风险最大、触发效果、是否已有分离运动 | 已读集团激进派人数。州列表限本国（`map_list_panel.gui:4650–4685`），补 `State.GetNumRadicals/GetNumLoyalists/CalcTurmoil/GetTurmoilEffects`、`culture_panel.gui:1380,1384` 的 `CalcCulturalTurmoil` 和 `HasSecessionMovement` | 按州和文化分别比趋势，另查对应运动是否进入起义阶段 |
| 调整公民权、宗教政策，观察接纳、同化和皈依 | 🟠 部分 | 主流文化、国教、族群接纳度、法律替代效果 | 具备支持时可经 `law` 提案。见 `common/laws/00_citizenship.txt:232–737`、`00_church_and_state.txt:5–639`，补 `LawType.GetDeltaAcceptanceRuleDesc` 与人口明细 | 查 `Pop.GetAcceptanceStatus/GetAcceptanceValue`、`GetNumAssimilatingIndividuals`、`GetNumConvertingIndividuals`。后两者是月人数，先查 `IsAssimilating/IsConverting` 与目标文化或宗教（`pop_details_panel.gui:342,378`） |
| 分州查文化社群与当地接纳差异 | 🔵 有方案 | 本州有哪些社群、各自相对接纳差异 | `states_panel.gui:2530,2560–2567` 用 `State.GetCulturalCommunities`，按 `CulturalCommunity.GetCulture` 读 `GetLocalAcceptanceDifference/Desc`。零差异时界面隐藏数值 | 同州同文化对照本地差异和实际人口接纳度。社群存在不证明当周有新移民 |
| 开放、限制或关闭边境，比较各州对移民的吸引力 | 🟠 部分 | 现行移民法、州吸引力、迁入迁出、可接受人群 | 法律见 `common/laws/02_migration.txt:1,25,82`，走 `law`。补 `states_panel.gui:2510` 的 `State.GetMigrationPull` 及 `GetMigrationPullDesc`。州招徕另用法令 | 查生效法律、州 `GetWeeklyImmigration/GetWeeklyEmigration/GetWeeklyPopNetMigration`，另列 `GetWeeklySlaveImport/GetWeeklySlaveExport` 和年度 `GetAnnualPopNetMigration` |
| 查看大规模移民目标与来源，参与地区招徕活动 | 🔵 有方案 | 资格、来源国、文化、终止日期、地区日志及花费 | 读 `State.IsEligibleForMassMigration/IsMassMigrationTarget`。南美特例见 `common/scripted_buttons/southamerica_migration_button.txt:1,79–86`，可触发 `sa_migration.1`。未找到任意搬迁指定人口的通用命令 | 查 `GetMassMigrationCulture/GetMassMigrationOriginCountry/GetMassMigrationEndDate` 和实际净迁入，活动启动与人口到达分开记 |

<a id="states"></a>
### 州整合、法令、首都与殖民

迁都和迁移市场中心共用地图选州流程。`lens_toolbar.gui:622,742–743,764,775` 从 `LensToolbar.GetOptions` 取 `LensOption.GetKey`，分别匹配 `map_interaction_types/map_interaction_types.txt:58–69` 的 `move_capital` 和 `move_market_capital`。检查 `CanActivate`，尚未激活时才用 `LensOption.Toggle`。在原面板内从 `MapListPanel.AccessValidOptions` 按 `MapListOption.GetStateData.GetState` 的州主和 ID 唯一匹配。查 `GetTooltip/CanClick`，行操作是 `OnClick`，内层控件只打开州面板或菜单（`map_list_panel.gui:16–20,632,1048,4437–4478`）。两种模式实际绑定的列表及确认分支仍待核对。

两种迁移的冷却与惩罚见 `defines/00_defines.txt:21–22`、`static_modifiers/00_code_static_modifiers.txt:311–321`。国别[迁都决议](#journal)另查各自条件。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 整合一个州 | 🔵 有方案 | 所属国、当前整合状态、行政力、所需年限和阶段效果 | `states_panel.gui:1513` 的 `State.IncorporateState`，先读 `GetYearsToIncorporate` 和 `GetIncorporationPartialEffectsDesc` | 先查 `IsIncorporating`、`GetIncorporationProgress`、`GetIncorporationTimeLeft`，完成看 `IsIncorporated` |
| 取消正在进行的州整合 | 🔵 有方案 | 进度、剩余时间、退出代价 | `states_panel.gui:1523,1548–1551` 在整合中显示取消按钮，确认 `State.UnincorporateState`。未找到反转已完成整合的同等入口 | 整合中标志消失，核对州仍为未整合、行政力变化与已保留进度 |
| 颁布州法令，改善道路、救济、社会流动、民族认同或移民吸引力 | 🔵 有方案 | 州内可选法令、权威力、冲突、效果与有效期 | `State.GetPotentialDecrees` → `DecreeType.GetErrors/GetTooltipForState` → `GetSetCommand(State.Self)`（`right_click_menu.gui:6872`）。原版 `common/decrees/00_decree.txt:10,132,196,254,670,2214` 还包括镇压 | `State.AccessDecrees` 增加指定类型，核对实际成本和州修正，人口变化另追踪 |
| 鼓励制造、农业、资源产业，推动征募或设立传教区 | 🔵 有方案 | 受益产业、资格、可用权威力、是否有专属变体 | 同一颁令入口，`00_decree.txt:1499,1712,1957,2492,2671`。限定实际候选，沙皇版本等单独匹配 | 对照该州法令类型、对应行业或人口修正及权威力 |
| 撤销某州的指定法令 | 🔵 有方案 | 当前法令、所属州、收回权威力和失去的效果 | 按 `Decree.GetState/GetType` 匹配，`right_click_menu.gui:6845` 或 `states_panel.gui:2309` 用 `Decree.GetRemoveCommand` | 仅目标项消失，再查权威力和州效果 |
| 迁都 | 🟠 部分 | 本国已整合、属主要文化本土且并非现都的州，战争、外交博弈与冷却 | 简中 `interfaces_l_simp_chinese.yml:4998,7201–7208` 对照目标州 `GetCapitalEffectsDesc` 与全国 `GetMoveCapitalEffectsDesc`。冷却 5 年，初始行政力、影响力、权威力各 −10%，逐渐衰减 | `Country.GetCapital`、新旧州 `IsCapitalState` 与 `moved_capital_recently`，另查市场中心 |
| 迁移市场中心 | 🟠 部分 | `Country.GetMarket.GetOwner` 是本国、目标州已整合且非旧中心，战争、外交博弈与冷却 | 简中 `interfaces_l_simp_chinese.yml:4999,7202,7204,7209–7212` 对照州 `GetMarketCapitalEffectsDesc` 与全国 `GetMoveMarketCapitalEffectsDesc`。冷却 5 年，全国建筑吞吐量初始 −10%，逐渐衰减 | 同一市场 `GetMarketCapital`、新旧州 `IsMarketCapital` 与 `moved_market_capital_recently`，再查接入 |
| 更改州名及城市、港口、农场、矿场和林场名称 | 🔵 有方案 | 州 ID、旧名、可改的聚落类型 | `states_panel.gui:376` 打开 `ShowStateChangeName`，按 71–291 行对应文本回调修改，316 行 `StateNameChangePopup.Confirm`。需接入输入框上下文 | 按原州 ID 核对 `GetName` 和各 `Get…HubName`，未选名称保持原值 |
| 选择殖民制度、投入机构并发起殖民 | 🟡 已接 | 殖民法和机构、当地利益、州地区、准入阻碍及竞争者 | 制度见 `common/laws/01_colonial_affairs.txt:70,163,279,386`。现有 `colonize` 按 `REGIONS` 取无需弹窗的 `StateRegion.Colonize`。原版 `right_click_menu.gui:6790` 还可转确认 | `audit.py` 按本国与州地区查新增殖民州 ID，再读 `IsBeingColonized` 和进展。殖民完成另核。私有实验脚本只到 STATE_FIJI 原版确认窗同意：新州 `IsGrowingColony=1`、`IsBeingColonized=0`（进度 14286），未测殖民法/机构 |
| 暂停或恢复指定殖民地扩张 | 🟡 已接 | 殖民州 ID、暂停状态、增长进度 | `pause_colony` / `resume_colony` 共用 `State.TogglePauseColonization`（`states_panel.gui:1626,1637`），执行前重核方向，仅限仍在殖民的本国州 | 同州 `IsColonizationPaused` 切到目标值，再比较 `GetColonyProgressAsDays`。私有实验脚本（1837.1.2，未推月）：斐济 16778354 暂停 → 1、-1，恢复 → 0、14286；但增长州是 `IsGrowingColony=1`，现有 `pause_colony` 按 `IsBeingColonized` 筛会漏 |
| 放弃殖民地 | 🔵 有方案 | 具体殖民州、保留或丧失的领土、影响提示 | `states_panel.gui:1648` 需确认 `State.AbandonColony`，不能用暂停替代 | 核原州的殖民标志、归属和实际领土变化，区分自然完成 |
| 设立或扩展殖民政府 | 🟠 部分 | 塞内加尔、赞吉、南非或刚果的合资格州、移交对象和冷却 | `common/scripted_buttons/00_colonial_administration_buttons.txt:1,130,259,388` 为设立，520、612、703、794 行为扩展。通用 `journal` 需另核具体移交清单 | 查新旧附属国、宗属关系、逐州归属和后续事件 |
| 以塞内加尔为例，核对实际移交区域 | 🟠 部分 | 西非持州、每个州地区最大州、殖民进度与同类附属 | `journal_entries/00_establish_colonial_administration.txt:10–27,58–67` 先查非附属、撒哈拉以南持州及科技。`00_colonial_administration_buttons.txt:5–108` 设立至少需两个不同州地区内最大的州，和平、未承诺参战且无近期新设限制。移交本国在西非的全部州，优先在有招徕移民法令的州中随机定首府 | 扩展见 524–606 行，移交非殖民进行中的西非州给随机合格附属，多个同类附属还可能合并。核实际接收方、逐州移交、首府和宗属。两按钮各冷却 90 天，设立另有 3 个月标记 |
| 建立或解散哥萨克军团 | 🔵 有方案 | 本国 `CanFoundCossackHost`、州内既有组织和预留耕地 | `states_panel.gui:1719–1776` 建立用 `State.EstablishCossackHost`，解散需确认 `State.DisbandCossackHost` | 查该州 `HasBuilding('building_cossack_host')` 和 `GetNumArableLandReservedForCossackHost` |

<a id="formation"></a>
### 成立国家与统一

从本国领土释放独立国、建立新附属国、保留本土和改玩新国家见[附属与释放](#subjects)。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查看可成立国家、缺少的州和候选资格 | 🔵 有方案 | 文化、所需控制州数、缺口、支持国、是否为主要统一候选 | `culture_panel.gui:1431` 进入成立面板，按 `CountryFormation.AccessFormationStateRegions`、`ControlsStateRegion`、`GetFormDesc` 比对。主要统一见 `common/country_formation/00_major_formables.txt:1,54,117,149,202` | 列出已控和缺失州，核 `CanFormCountry`、`IsCandidateForFormation` |
| 支持或撤回对统一候选国的支持 | 🔵 有方案 | 本国是否候选、现支持对象、目标国 | `country_formation_panel.gui:236–260` 非候选国使用同一个 `SupportCandidate(GetPlayer, Country.Self)`，按 `IsSupportingCandidate` 选择方向 | 查 `GetSupportedCandidateCountry`、`IsSupportingAnyCandidate` 及候选方支持数 |
| 发起领导权博弈或统一博弈 | 🔵 有方案 | 竞争候选、统一范围、潜在参战方、要求 | `country_formation_panel.gui:47,249` 分别查 `CanLaunchUnificationPlay`、`CanLaunchLeadershipPlay`，开 `ShowUnificationPlayConfirmation` 或 `ShowLeadershipPlayConfirmation`。还需对接外交确认窗 | 先查实际博弈类型、双方和目标，结束后复查候选资格或领土 |
| 正式成立新国家 | 🔵 有方案 | 国家定义、可吸纳成员、保留领土和席位变化 | `country_formation_panel.gui:62,83` 执行 `CountryFormation.FormCountry(GetPlayer)`，新国家成立后需重新匹配内阁和国家标识 | 查 `Country.GetDefinition/GetTagName`、国家 ID、玩家席位与逐州归属，旧简报不再沿用 |
| 区分改名、改国家代码和换玩家 | 🟠 部分 | 显示名、国家 ID、主代码、玩家与可能合并的席位 | 法国改称帝国或共和国仍可沿用 FRA（`dynamic_country_names/00_dynamic_country_names.txt:3913–3946`）。伊比利亚联合按威望选非附属参与国改为 IBE，其他玩家可能转玩该国，原国家被吞并（`scripted_buttons/06_iberia_buttons.txt:87–97,141–155`） | 同日核 `GetPlayer.GetIDString/GetTagName/GetNameNoFormatting`、存档 `definition` 和[托管范围](#clock)。仅改名可保持绑定，换代码、换国、并席时停发旧票，不能自动合并记忆。1837.1.2 同日 `tag` 往返 GBR→CHI→BRZ→HAI→JAP→PRU→GBR，验证玩家三字段分层（#113 部分） |
| 忽略或恢复成立国家提醒 | 🔵 有方案 | 目标国家、当前提醒状态 | `country_formation_panel.gui:119` 的 `Country.ToggleIgnoreCountryFormation` | `IsIgnoringCountryFormation` 翻转，统一资格另查 |

<a id="journal"></a>
### 日志、决议与事件

原版 `journal_entry.gui:381–409,970–1023` 把普通手动按钮、自动目标和专用容器分开。`common/scripted_buttons/` 还含测试定义。按本国活跃日志、可见性、条件、冷却和确认筛选，避免将全游戏脚本清单当作本月可点菜单。`IsSelected` 反映选中外观，能否重按另查有效性。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查活跃日志的目标、进度、期限与可用按钮 | 🟡 已接 | 本国可见日志、共享目标、余日、成本、冷却和禁用原因 | `journal_desk.py` 从 `Country.AccessActiveJournalEntries` 提取 `journal_details`，共享日志按本国列表收录。可唯一定位的日志含 `instance`，其唯一按钮含 `index`，供 `confirmation` 定位日志专窗；缺实例或同类型重复时不开放操作 | 对同一实例比较 `GetStatusDesc/GetProgressDesc/GetTimeoutDaysLeft`。从活跃表消失仍须找结局 |
| 逐项查多条进度与自动目标 | 🔵 有方案 | 各进度条含义、周期增减、已达成条件 | 现有 `journal_desk.py` 只收普通进度描述，手动候选跳过自动项。补 `journal_entry.gui:427–483` 的 `GetScriptedProgressBars`、`ScriptedProgressBar.GetDesc/GetPeriodicProgressBreakdown`，按条取 `JournalEntry.GetCurrentBarProgress(ScriptedProgressBar.Self)` | 同一日志逐条对比进度。自动目标查 `ScriptedButton.IsSelected`，实际完成另查日志结局 |
| 查潜在、已完成或失败日志，追踪开启条件 | 🔵 有方案 | 前置、失效条件、结束日期与结果 | `journal.gui:353,374,395,1397` 分页。补 `JournalPanel.GetFilteredInactiveJournalEntryTypes` 与 `GetFilteredConcludedJournalEntries`，前者读 `JournalEntryType.GetActivationDesc` | 比较活跃、潜在与结束列表，读 `ConcludedJournalEntry.GetConclusionDesc/GetConclusionDateDesc` |
| 点击日志中的手动按钮 | 🟡 已接 | 日志实例、可见按钮、代价、冷却、效果 | `journal` → `ScriptedButton.ExecuteEffect`（`journal_entry.gui:1023`）。按日志类型、实例 ID、按钮位置及名称复核。跳过自动项、专用按钮容器、冷却中、重名和需确认项；需确认项只走 `confirmation` 预演 | 重读目标、按钮冷却、修正或后续事件。通用调用记录不足以核实每种脚本效果 |
| 采取主动决议，包括特定国家的迁都决议 | 🟡 已接 | 决议名称、资格、代价、效果与目标州 | `decision` 从 `Country.GetDecisions` 按唯一名称及位置匹配，执行无需确认的 `Decision.TakeDecision`（`journal.gui:1528`）。迁往罗马须和平且控制整个拉齐奥，迁往布达须持有中匈牙利且不属王冠领，两者均排除现都和用过的决议。见 `common/decisions/rome_decision.txt:1–24`、`austro_hungarian_decisions.txt:69–105` | 按决议核首都、修正、新日志或事件，另看是否可重复。菜单消失不能单独证明效果 |
| 置顶或取消追踪日志，忽略或恢复决议提醒 | 🔵 有方案 | 当前置顶、忽略状态和目标对象 | `journal.gui:1194,1219,1485` 用 `JournalEntry.TogglePinInOutliner` 或 `Country.ToggleIgnoreDecision` | 核 `IsPinnedInOutliner` / `IsIgnoringDecision`，仅改变提醒 |
| 月初或月中选择事件选项 | 🟢 实测 | 标题、余日、可选文本和各选项效果 | `event` 读取普通、立法、谈判、革命四类待办。`forms.py` 在 `EventWindow.GetOptions` 按事件键和序号复核 `IsEnabled`，调用 `EventOption.Select`（`eventwindow.gui:279,305`）。同键多件不并入月令，转下一行的逐件专会 | `audit.py` 分核待办消失和选项专有效果，月中还查即时回执与下一存档。只看到共有后果时不能判定具体选项 |
| 处理同一事件键下的多条待办 | 🟡 已接 | 每个实例的期限、目标、选项与独立标识 | 月初 `referee.py` 逐行保留同键待办并标 `separate_review`；`monitor.py` 按分类计数、位置、到期标签、定位州和标题识别变化；`eventdesk.py` 逐件专会冻结同键队列与时段，派发前核日期、选项和可见效果。分类、余日、定位州都相同的并存行无法唯一定位时停表，无痕替换仍可能漏报 | [按实例复核](bridge.md#inbox-research)，保留其余同键行和重复数，答复只能移出目标一件。同日同键多票不能共用一份月末效果。私有实验脚本：同键 4 件时先选 position=4 仍 4→0 全清（多窗误选）；未预开窗时 2→1 仅部分成功，正式 `separate_review` 仍拦 |
| 暂时关闭事件窗口，稍后重新查看 | 🔵 有方案 | 事件键、剩余天数、是否仍在待办 | `eventwindow.gui:38` 用 `PopupManager.HideOpenEvent`，现有 `forms.py` 已用 `OpenEvent` 读取。关窗不选择选项 | 同一事件仍在 `GetEventsByCategory`，截止时间照常流逝 |
| 明确允许本轮到期事件自行结算 | 🟡 已接 | 哪些事件会在下轮前到期、放弃主动选择的后果 | `allow_expiry` 是裁判记录。`referee.py:66–68,253` 接受该答复，`director.py:47,89` 不向原版发命令，不延长时限，也不主动选默认项 | `audit.py:657–659` 记 `deferred`，实际是否到期、触发何种效果另查，不能算已选 |

<a id="special"></a>
### 各国特殊机制与 DLC

下列为原版脚本中能定位的具体操作，按当前国家、已启用内容和实际可见日志筛选。文件名默认相对 `common/scripted_buttons/`，带 `journal_entries/` 或 `decisions/` 的路径从 `common/` 起算。标为“部分”的条目只接了通用日志、事件或政策入口，尚缺各条剧情的专门回读。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 普鲁士等推进德意志统一，意大利推动复兴运动 | 🟠 部分 | 石勒苏益格与荷尔斯泰因问题、南北德进度、意大利运动目标 | `common/journal_entries/00_german_unification.txt:1,131,336,413,493` 是阶段目标，条件由游戏判定。意大利 `00_italian_unification.txt:57–58` 另挂两个手动按钮，对应 `00_scripted_buttons.txt:478,628` | 核各阶段日志、支持国和运动变化，正式成立另查国家定义 |
| 法国选择王朝路线、应对巴黎公社 | 🟠 部分 | 王朝派系、支持者、当前公社事件与阵营 | `00_scripted_buttons.txt:1,22,43,107,172` 有公社两项及三条王朝路线。人物争取另走人物互动 | 查路线进度、实际政体、后续事件和当前玩家国家 |
| 法国、西班牙通过语言政策增列主要文化 | 🟠 部分 | `ip4_content`、国家沿革、铁路、重叠本土、民族主义和学校机构 | `journal_entries/06_language_policy.txt:12–25,70–117` 有九个按钮，须学校至少 4 级、对应重叠本土至少四州。以加泰罗尼亚为例，整合路线还查接纳等级、该文化人口及一州制造业或两州社会流动法令配合建设条件（`06_vernacular_buttons.txt:7–81`） | 对照 `Culture.IsPrimaryCultureIn(GetPlayer.Self)`、主要文化名单和具体人口接纳变化 |
| 日本宣布王政复古、决定幕府策略、推动皇室联姻 | 🟠 部分 | 幕府、天皇、婚姻前置、当前路线与冷却 | `common/journal_entries/00_meiji_restoration.txt:10–23` 定制图标与展示区，三项手动按钮仍按标准 `journal` 筛选，见 `07_meiji_buttons.txt:1,136,253`。`ep2_japan_widgets.gui:540` 的 `on_finish` 是自动回调 | 查维新进度、联姻日志、幕府策略冷却和后续事件。展示刷新不作下令证据 |
| 日本处理天保改革、北方开发、召回岩仓使团 | 🟠 部分 | 粮食危机、北海道相关条件、使团状态 | `07_japan_buttons.txt:1,51,96,199,232,323` 涵盖米粮、节俭、土地、殖民及教育。`07_iwakura_buttons.txt:1` 为召回 | 分查对应修正、当地殖民与建筑、使团日志和后续事件 |
| 日本发布“大教宣布” | 🟠 部分 | 神佛分离日志、神道教人口至少 20%、虔信者不强势、未用过 | `journal_entries/07_japanese_religion.txt:15`、`07_japan_religion_buttons.txt:5–40`。由 `journal` 直接改国教和国教法，并改变宗教集团 | 分查 `Country.GetStateReligion`、现行法、集团意识形态和领袖宗教 |
| 俄国花费沙皇点数，按统治者、宠臣或继承人解锁敕令 | 🔵 有方案 | 角色、点数、九项敕令、支持者与冷却 | `journal_entries/08_tsarpoints.txt:29–32,162–170` 替换了按钮容器，`journal_desk.py` 跳过。须接 `journal_entry_widgets/tsarpoints_widgets.gui:140–190,359–365,469` 的角色、列表与 `ScriptedButton.ExecuteEffect`。首项须正在立法、点数足且沙皇或宠臣赞成（`08_tsarpoints_buttons.txt:36–88`） | 查本国 `tsarpoints_var`、`IsSelected`、冷却及实际立法阶段。“推进两阶段”是效果预览，`on_finish` 只刷新人物 |
| 俄国完成大改革分项 | 🟠 部分 | 农奴制、军事、官僚和地方自治四项条件 | `08_tsarpoints_buttons.txt:681,723,810,854` 均为自动目标。例见 687–716 行，佃农制或商业化农业且脱离传统主义后计一次进度。通过相应政策满足条件，不派发 `journal` 点击 | 查目标选中、大改革进度增加和现行法 |
| 俄国推进五年计划或内战选边 | 🟠 部分 | 计划指标、剩余时间、是否会切换玩家 | `00_ip5_04_buttons.txt:164–513` 可选产业目标、收尾或调低指标。`russia_civil_war_buttons.txt:68,94,120,146` 会切换国家，需单独处理席位 | 查分项指标和日志结局。改玩其他国家时重建玩家身份与简报 |
| 清朝处理传教士、禁烟或解禁 | 🟠 部分 | 自有市场、鸦片日志、贸易法、战败标记 | `china_buttons.txt:1,50–74,94–111` 有驱逐传教士、禁烟和解禁。禁烟排除自由贸易及战败标记。有日志时从日志解禁，日志消失后才可能用 `common/decisions/goods_ban_decisions.txt:63–85`，两者互斥 | 查禁令及 `opium_ban_authority`。决议分支还会移除已有 `china_welfare`，另查后续事件。1837.1.2 同日大清日志按钮「取消鸦片禁令」↔「禁止鸦片贸易」原版点击往返成功；传教士前置未激活 |
| 禁止烈酒或撤销禁令 | 🟠 部分 | 禁酒日志进展、市场所有者、贸易法、现有禁令 | `journal_entries/00_prohibition_laws.txt:49,70–73`、`decisions/goods_ban_decisions.txt:1–18,36–49`。禁酒须已触发禁酒变量、自有市场、尚未禁止且非自由贸易。撤禁须有禁令并拥有市场。走 `decision` | 查烈酒禁令及权威力修正 `liqour_ban_authority` 的增减，另核日志 |
| 英属印度救荒、争取自治、邀请土邦加入联邦 | 🟠 部分 | 本国扮演哪一方、饥荒程度、费用、自治和土邦资格 | `04_indian_famines_buttons.txt:1,69,137` 为赈济、工营、防疫。`04_india_buttons.txt:1,131,340,544,676` 涵盖请求、英方回应、联邦方案和邀请 | 查灾情与效果期限，自治请求、对方答复、土邦实际加入分开记 |
| 大博弈中寻求英俄援助，选择阿富汗边界方案 | 🟠 部分 | 本国目标、候选支持者、边界和代价 | `04_great_game_buttons.txt:1,160,317,488,714,809,961,1077` 选择求援或不同边界方案，波斯求援见 `04_persia_buttons.txt:319,433` | 核本国收到的答复、协议、边界归属和日志得分变化 |
| 奥地利推行二元制或整合王冠领，匈牙利提出十二条 | 🟠 部分 | 自治程度、民族关系、政体与当前革命进度 | `05_austria_buttons.txt:3,79,158,227` 为政体或领地路线，`05_hungary_buttons.txt:3,140,322` 包含特兰西瓦尼亚、十二条和国民军 | 查政体、自治修正、领土、相关日志与事件 |
| 巴西推动废奴、压制或停止压制奴隶贸易 | 🟠 部分 | 当前奴隶制、法律条件、利益集团与外交压力 | `03_brazilian_slavery_scripted_buttons.txt:2,130,184,223` 对应黄金法案、阿伯丁法案和压制开关。普通立法另走 `law` | 分查现行法、贸易压制修正、政治态度和事件。1837.1.2 同日巴西「选择性执行禁令」点击生效；黄金法未点（#139 部分） |
| 列强投资夏威夷 | 🟠 部分 | 夏威夷剧情已开放、列强身份、大洋洲利益与已有影响 | `journal_entries/00_hawaii.txt:98–123`、`usa_buttons.txt:1–30`。文件名虽含美国，按列强及地区利益筛选，已有影响时不可重复 | 查日志修正 `influence_over_hawaii`、选中状态与进度，另核后续宗属 |
| 宣布灵龟岛成立、组织部族或提出邦联 | 🟠 部分 | 北美独立、非分权、主要文化有美洲原住民传承，本局有无 TIS | `journal_entries/00_turtle_island.txt:10–12,31–50`。成立须民族主义、相邻北美分权国家且 TIS 不存在，按钮直接改代码。组织部族另查共同传承、行政力大于 150，按 GDP 排序选目标（`turtle_island_buttons.txt:5–56,82`） | 先重新核席位，再核 TIS 专属选项与实际领土，不能预设任意邻国 |
| 伊比利亚联合或放弃统一，加拿大、澳大利亚推进联合 | 🟠 部分 | 地区身份、联合条件、准备吸纳的成员和领土 | `06_iberia_buttons.txt:1,176,235,286` 涵盖联合、维持、语言和放弃路线。`06_canada_australia_buttons.txt:1,92` 为两地联合按钮 | 核联合日志、国家定义、成员与领土。国家标识变更后重核席位 |
| 海地重谈、分期偿还或停止对法赔款 | 🟠 部分 | 欠款档、储备、对法关系、战争与义务 | `journal_entries/01_hispaniola.txt:14–16`、`00_hispaniola_buttons.txt:5–41,47–110,152–225`。单次偿还须未与法国交战、有未清档且储备至少 50 万。重谈和拒付另核各自资格 | 每次付款核国库减少 50 万和欠款降一档。拒付另查惩罚，不能记为偿清。1837.1.2 同日海地「单方面取消债务」点击后日志按钮消失（#143 部分） |

<a id="diplomacy"></a>
## 外交与战争

[返回任务导航](#control-research)

<a id="interests"></a>
### 外交情报与战略区域利益

只给本席看本国收件、可见的外国面板和本国参与的局势。区域目标、州价值与恶名地图、部分条款意向见[官方 1.15 发布说明 #196](https://store.steampowered.com/news/app/529340/view/680766201707627231)。下文外交行动文件相对 `common/diplomatic_actions/`，条款相对 `common/treaty_articles/`。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 看各国排名、级别、威望、对我关系及双向行动 | 🟢 实测 | 名次、关系、谁在对谁改善、恶化、设敌或禁运 | `intel.py:149–181,221–234` 的 `public(seat)` 只覆盖预设公开名单与本局席位。关系缺失时当前回填 0，可能与真实中立混淆 | 按日期、主国家代码和行动方向对 `country_rankings`、`relations`、`pacts`。缺记录与确知中立分列 |
| 从国家浏览器比较各国公开军力、经济和人口指标 | 🔵 有方案 | 观察国、常备营、可征召营、舰数、GDP 排名、人口、识字率和生活水平 | 按 `diplomatic_overview.gui:1705,1739,1784,1795` 的 `DiplomaticOverviewPanel.GetCountries` 扩展固定名单，逐国只读 `country_panel.gui:872–1057` 中本席可见项 | 按国家与日期核对面板，区分现役和潜在兵力、绝对值与排名，识字率按已整合地区口径 |
| 看外国态度、恶名、休战、人情和公开外交网络 | 🔵 有方案 | 对我态度、恶名等级、双方停战期限、谁欠谁、现有约束 | `country_panel.gui:1164–1191,1281–1311,3772–3877` 取 `GetAttitudeTowards(GetPlayer)`、`GetInfamyLabel`、`GetObligationsOwedFrom/To`，另按可见范围取 `AccessTruces`、`GetTruceDate`、`AccessActiveDiplomaticPacts`。未找到外国在研项目的公开显示依据 | 复核观察国、目标国、关系方向、到期日与可见性。外国科研队列及未公开提案留空 |
| 查战略区利益强度、升降趋势和可用行动 | 🟠 部分 | 参与度、周变化、来源和当地利益国 | `actions.py:84` 只列活跃区名。可按 `common/strategic_regions/` 的键用 `GetStrategicRegion` 补零参与区。照 `strategic_region_panel.gui:995–1007` 读 `GetCurrentInvolvementIn/GetTargetInvolvementIn/GetInvolvementGrowth/GetCurrentInterestTierTypeIn` | 以当前等级核行动资格，另看 `GetTargetInvolvementDescIn/GetLocalityIn` 与 `StrategicRegion.GetCountriesWithInterest` |
| 查外国原生 AI 在某区的公开立场和目标 | 🔵 有方案 | 立场、目标国或州、活跃或已结束 | `strategic_region_panel.gui:712–719,931–938` 限 `Country.IsAI`。排除全部托管席位，从区内利益国取可见的 `GetAIStrategicRegionStanceTypeIn/GetRegionalObjectiveIn`，见 `custom_tooltip.gui:10482–10638,11239–11555` | 若 `HasTargets`，展开 `GetTargetCountries/GetTargetStates` 含折叠项。区分活跃、完成、失败。交好、保护、收复声索等目标不代表已行动 |
| 从某国视角比较州价值和恶名 | 🔵 有方案 | 两张地图的观察国、州主、州价值、基础恶名 | `right_click_menu.gui:7862` 可用 `Country.SetAsStateValuePerspective`。按 `map_list_panel.gui:4541–4563` 分核 `GetStateValuePerspective/GetStateInfamyPerspective` 后取 `State.GetStateValue/GetStateInfamy` | 逐州核 `IsStateValueStronglyDesired`，实际战争目标另查 `GetInfamyAmount`。强烈偏好不代表愿意派兵 |
| 增加某区投入，或撤掉维持参与度的行动 | 🟠 部分 | 关系、条约、驻军等来源及撤离代价 | 可启停改善关系，按 `interfaces_l_simp_chinese.yml:10363` 和 `ArticleDraft.GetInvolvementEffectsDesc` 比较其他来源。`00_relations_actions.txt:28–29` 改善关系仅发起方上限 1,000，防约和联盟双向上限分别为 2,000、3,000（`01_defensive_pact.txt:8`、`00_alliance.txt:8`） | 贡献受地域权重影响。先核行动、目标值和周变化，随后看实际等级。撤一项未必降级 |

**旧版的“宣告利益”按钮已被持续参与机制替代。** 见[官方日志 #175](https://store.steampowered.com/news/app/529340/view/503978984819655097)与 [1.13 发布说明 #182](https://store.steampowered.com/news/app/529340/view/535507353628312574)。旧教程文件名仍含 `declare_interest`，简中 `tutorial_l_simp_chinese.yml:762,765` 已讲参与度。判断何时能行动要看三件事。

- **当前等级。** `interest_tier_types/interest_tier_types.txt:1,17,33,59,94,132` 的六档从 0、100、1,000、2,500、5,000、9,000 起，依次为无、边缘存在、积极参与、颇具影响、无孔不入、霸权支配，最高 10,000。后三档向相邻陆区的目标值贡献 300、600、1,200，只取最高邻居，见 [1.15.3 更新说明](https://store.steampowered.com/news/app/529340/view/680768104678034493)。
- **到达时间。** 按 `defines/00_defines.txt:1262–1282`，每周向上追赶差值的 2%，至少 10 点，下降每周 20 点。升档后有 30 天降档宽限。刚签约时先看目标值。
- **实际资格。** `script_values/00_diplomacy_values.txt:1174–1183` 中发起或加入博弈、防约、投资权的基准是等级 2（积极参与），联盟是等级 3（颇具影响）。条约还看双方最高重叠等级与例外，最后以原版逐项判定为准。

<a id="bilateral"></a>
### 双边关系、人情、领土和特殊行动

单方行动先用 `GetCountryDiplomaticAction` 核对双方、动作键、已有契约、资格和费用。`country_panel.gui:4064` 的 `DiplomaticAction.ExecuteWithConfirmation` 可能转入弹窗，需选州或人情时由 `popups.gui:1405` 的 `DiplomaticActionWindow.ExecuteAction` 提交。需对方批准的操作分开记发出、答复、生效。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 改善关系、停止改善 | 🟢 实测 | 目标、当前关系、每周影响力、同时进行的行动 | `improve` / `stop_improve` → `increase_relations`。`partner_desk.py` 复核目标编号、国家代码和报价，只放行无需批准或确认的分支 | `audit.py:710–724` 核有方向的契约增减与起始日，1838 年 6 月法国对比利时新增改善，1839 年 3 月法国执行停止改善。关系数值可稍后变化 |
| 恶化关系、停止恶化 | 🟡 已接 | 同一对象的当前契约和维持费 | `damage` / `stop_damage` → `damage_relations`（`00_relations_actions.txt:224`），已接同一菜单与核验，旧局只见候选 | 比对双方、行动类型及契约日期，再跟踪关系下降或停止 |
| 设为宿敌、结束宿敌关系 | 🔵 有方案 | 国家级别、关系、影响力收益和限制 | `12_rivalry.txt:1–5` 的 `rivalry`。已有常量和审计分支，`partner_desk.DIRECT` 未开放，需接本方确认 | `IsActivePact` 与有向 `rivalry` 同步，再看影响力 |
| 禁运、解除禁运 | 🔵 有方案 | 禁运方向、成本、现有贸易约束 | `13_embargo.txt:1–5` 的 `embargo` 也缺菜单与确认流程。按施加国查，不替对方解禁 | 查有向 `embargo` 与 `IsActivePact`，贸易量另跟踪 |
| 驱逐外交官，兑现对方欠的人情 | 🔵 有方案 | 关系代价、被终止行动、人情归属与到期 | `01_expel_diplomats.txt` 的 `expel_diplomats`、`02_obligation_actions.txt` 的 `redeem_obligation` 为独立即时行动。后者要求对方欠本国人情 | 核关系变化及受影响契约。兑现后对方 `OwesObligationTo` 应清除 |
| 在提议中动用或许诺人情 | 🔵 有方案 | 欠付方向、拒绝后果、接受意愿 | `popups.gui:1012,1035` 的 `ToggleCallInObligation`、`ToggleOweObligation` 仅限允许该选项的行动，先核 `WillCallInObligation/WillOweObligation` 再提交 | 查提议实际附带条件，答复后复核双方欠付与期限 |
| 赠地、索地、交换两州 | 🔵 有方案 | 双方候选州、州归属、附加人情与接受度 | `04_trade_states.txt:6–17` 的 `trade_states` 至少选一侧。按 `popups.gui:1096,1164,1350` 分侧 `SetStateSelectionTarget` 和 `SelectState`，复核两州后提交 | 先记待批。通过后逐州查新所有者、分州范围和人情 |
| 战时要求第三国允许侵犯主权 | 🔵 有方案 | 涉及的战争、第三方、过境请求、拒绝后果 | `03_violate_sovereignty.txt:5–25` 的 `violate_sovereignty` 需批准，可附人情。先排除同侧、交战对象等不符条件者 | 核回复、实际战争参与方及通行状态 |
| 资助外国院外集团，停止资助 | 🔵 有方案 | 目标、维护费、现有亲疏关系 | `30_fund_lobby.txt` 的 `fund_lobbies` 走持续契约。只按原版可选国家发起 | 查契约起止、费用，再跟踪可见院外集团变化 |
| 支持分离主义、策划政变 | 🔵 有方案 | 解锁条件、国家级别、可见的政治条件和代价 | `52_nationalism_actions.txt` 的 `support_separatism` 与 `57_orchestrate_coup.txt:1–30` 的 `orchestrate_coup`。后者要求特定扩展和条件，需接后续日志或事件 | 先核行动契约，再查后续可见事件和结局。遇到政变事件不能倒推出谁发了命令 |
| 请求王室联姻、对具体州提出殖民声索 | 🔵 有方案 | 双方统治者和继承人资格，或目标州及本区利益 | `45_seek_royal_marriage.txt` 的 `seek_royal_marriage` 需批准，后接 `wedding.1`。另用 `56_stake_colonial_claim.txt:7` 的 `da_stake_colonial_claim` 选对方州 | 分别查答复、婚姻事件和最终配偶，或指定州声索归属。声索、建殖民地分开记 |

赔款、羞辱和殖民权的 `17_war_reparations.txt`、`18_humiliation.txt`、`25_colonization_rights.txt` 禁止直接新建。《黑山劫掠》相关的 `50_raiding.txt`、`51_disapproval.txt` 也禁止从面板直接选择。这些契约只追溯对应的博弈、日志或事件。

<a id="subjects"></a>
### 宗主国、附属国和释放国家

按席位分别列出 `Country.GetAvailableOverlordDiploActions` 和 `GetAvailableSubjectDiploActions`。`19–24` 和 `48–50` 开头的 `subject_*` 契约定义将 `potential` 设为不可直接发起，仅用于追踪结果。下表键名沿用原版，各项仍需按扩展、身份、附属类型和冷却筛选。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查宗属层级和独立倾向 | 🔵 有方案 | 直属与最高宗主、附属类型、独立倾向及周变化 | `GetOverlord`、`GetTopOverlord`、`GetSubjects`、`GetSubjectType`，另见 `country_panel.gui:1772–1906` 的 `GetLibertyDesireRaw` 和 `GetWeeklyLibertyDesireChange` | 按可见国家重建直属关系，区分一级和间接附属 |
| 从本国领土释放独立国或新附属国 | 🔵 有方案 | 可释放国家、移交州、是否保留本土、是否切换玩家 | `diplomatic_overview.gui:1600` 按 `CountryCreation` 选对象，`popups.gui:1468–1615` 用 `ToggleMakeIndependent/ToggleMakeOwnSubject`、`ToggleKeepHomelandStates`，最后 `ReleaseCountryWindow.ReleaseCountry`。另有 `TogglePlayAsReleased`，会改变席位 | 核新国家编号、州归属、宗属及当前玩家。切换后原席位简报失效 |
| 放走现有附属，或争取独立 | 🔵 有方案 | 当前宗属契约、是否已承诺参战、停战代价 | 宗主按 `GetSubjectPact` 查解除资格，如 `19_subject_protectorate.txt:7–36` 只许合格宗主解除，附属需走 `dp_independence` 或独立条款 | 查宗属契约消失、独立身份和停战日期。提出要求仅记待决 |
| 增减自治，附属主动请求提高自治 | 🔵 有方案 | 当前类型、下一档、独立倾向、拒绝后果 | `37_subjects_decrease_autonomy.txt` 的 `da_decrease_autonomy`，`38_subjects_increase_autonomy.txt:1,120` 的 `da_increase_autonomy_of_subject` 和需批准的 `da_increase_autonomy_of_self` | 核直接宗主、附属类型、独立倾向及必要的答复 |
| 调高或调低上缴款，恢复正常缴款 | 🔵 有方案 | 适用附属类型、原缴款、互斥项、锁定期 | `32_subjects_raise_payments.txt`、`33_subjects_decrease_payments.txt` 的 `raise_payments/decrease_payments`。恢复时查当前契约能否解除 | 查契约和双方收支中实际转移额，不能同时保留相反调整 |
| 豁免附属参战、恢复义务，战时强制参与 | 🔵 有方案 | 现有豁免、各场战争、附属参战状态 | `34_subjects_exempt_from_service.txt` 的 `exempt_from_service` 为持续契约。`44_enforce_military_access.txt:13–28` 的 `enforce_military_access` 会对战争执行 `join_war`，需列受影响各战 | 分别查豁免契约、每场战争的阵营与独立倾向 |
| 给予独立市场，附属请求市场控制权 | 🔵 有方案 | 当前市场、宗主和市场首都、接受条件 | `36_subjects_grant_own_market.txt` 用 `grant_own_market`，`42_subjects_request_market_control.txt` 用需批准的 `request_market_control` | 查生效契约、市场归属与市场首都对应国家 |
| 给予或请求投资权 | 🔵 有方案 | 谁向谁开放、现有投资权、批准与人情 | `54_subjects_investment_rights.txt:1,94` 用 `da_subject_request_investment_rights`、`da_overlord_grant_investment_rights`。请求方与实际权利方向需分别判定 | 按受权国和投资目的国查契约及投资资格 |
| 赐州、收州、向宗主索州 | 🔵 有方案 | 哪一侧持有该州、合法候选、拒绝代价 | `43_subjects_handle_states.txt:1,280,451` 的 `grant_state` 必选第一方州，`take_state` 和需批准的 `demand_state` 必选第二方州 | 核州归属、宗属和独立倾向变化 |
| 支持政权或共享知识，附属请求支援 | 🔵 有方案 | 双方身份、维持费、效果、锁定期 | `39_subjects_support_regime.txt:1,268` 的 `da_support_regime/da_request_support_regime` 与 `40_subjects_knowledge_sharing.txt:1,285` 的 `da_knowledge_sharing/da_request_knowledge_sharing`。请求须答复 | 查生效契约及合法性或知识共享修正，期满后再核是否可停 |
| 任命或请求殖民总督、另立附属统治者 | 🔵 有方案 | 国家专属条件、当前统治者、后续人选 | `35_subjects_appoint_governor.txt` 的 `da_appoint_colonial_governor`、`55_subjects_request_governor.txt` 的 `da_request_colonial_governor` 分别接 `subject_interactions.1/.3`。另有 `58_tsarpoints_install_subject_ruler.txt` 的 `da_tsarpoints_install_subject_ruler` | 将启动事件和后续选人分列，最后核目标统治者身份 |
| 传教、改变主体文化、援引失权原则 | 🔵 有方案 | 宗教、主体文化、适用地区、政治代价 | `41_subjects_evangelize.txt` 的 `da_evangelize`、`53_subjects_change_culture.txt` 的 `da_change_culture`、`46_doctrine_of_lapse.txt` 的 `invoke_doctrine_of_lapse`，最后一项接 `raj.2` | 分别核持续契约、主体文化，或后续事件与领土结果 |

<a id="proposals"></a>
### 外交来函与答复

`monitor.py` 可分席监控四类事件和条约草案。其他来函要从**当前玩家**顶栏取，尚未证明非当前席能收到所有提议。需要分清信封、信中指向的对象和执行后的变化，详见[来件身份与验收](bridge.md#mail-identity)。

`common/proposal_types/00_proposal_types.txt:3–75` 和 `defines/00_defines.txt:949,954–955,1013` 中，一般行动、解约、条约各 30 天，正反拉拢和外交要求各 14 天。行动和条约逾期自动拒绝，外交要求逾期还会启动博弈。拉拢只查到时长。`AccessTimeoutTimer` 给出图形分片，不能直接当余日。发出时间不明时只记发现日。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 拆阅、暂时收起来函，找回隐藏提案 | 🔵 有方案 | 收件人、发件人、所涉第三国、类型、分支与期限 | `TopFrontend.AccessProposals` 和 `AccessHiddenProposals` 分读，`topfrontend.gui:555–573` 左键 `OpenProposal`，**右键会调 `DeclineProposal`**。暂收用 `popups.gui:2446,2518,2662,2790,3352` 的 `HideProposal`。另有 `Proposal.IsHidden/MarkAsHidden/Unhide`，未证实关窗即移入隐藏列表 | 复核原件在哪个列表、底层命令是否仍有效。答复后再核原件从两表移出及对应结果 |
| 接受或拒绝收到的条约 | 🟢 实测 | 发件方、各条款方向、约束期、维持费、立即效果 | `treaty_reply` 的 `accept/decline` → `Treaty.AcceptTreatyProposal/DeclineTreatyProposal`（`popups.gui:3460,3509`）。旧局 1838 年 5 月法国拒绝含两种商品及投资权的草案，1839 年 10 月英国接受防约和免通行费，1840 年 3 月接受含双向通行的组合 | `census` 查原函移出，`letterdesk.verify_live` 比对有效约。拒绝应保留旧约，接受还要核新增条款名称、方向及重复项。签后标题可能改变 |
| 用通用流程答复非标准或多条款组合 | 🟡 已接 | 条款名称、方向、数量、商品及本国市价 | `treaty_terms.py` 的 `expand/compound_command` 对商品另核键和数量，未识别的条款按位置、双方和可编码的显示名匹配。名称无法编码时会跳过名称核对（98–111 行）。新版通用分支待验 | 比对有向条款集合，另核商品数量、州、法律等实际输入。现有签后核验只比名称和双方 |
| 在多封并存、附人情、强制、威胁或另需确认时逐封回复 | 🟡 已接 | 提议标识、剩余时间、额外义务、真实确认内容 | 收件与条款入口按发件国、收件国和 `GetDraftTreatiesWith` 定位，不同发件国逐封出票；派发前复核本席草案总数及强制、威胁、人情标记，`queue.json` 冻结全席草案、`observed.json` 核对余件。同一对国家有多份草案时停表，不能按位置猜；需确认的答复停在预演 | 只移出选定来函，余件与数量不变才记 `other_drafts_preserved=true`。另核人情、约束、处罚及[一次性条款](bridge.md#treaty-outcomes)。私有实验 1837.1.2：USA 经原版面板向 GBR 发出条约草案，英国 4 封待答（含 3 封调试遗留）逐封拒绝 4→3→2→1→0，在效条约保持 7、余件逐次保留；结束待答 0。只覆盖单条款逐封拒绝，未测接受、人情、强制/威胁、复杂条款（#177 部分）；未用 create_treaty 绕过 |
| 同意或拒绝一般外交行动、解除契约请求 | 🔵 有方案 | 新订还是解除、行动类型、许诺或索取的人情、期限 | `00_proposal_types.txt:3–42` 含两类各三种人情分支。`popups.gui:2742–2835` 由 `Proposal.GetDiplomaticAction` 调 `AcceptActionProposal/DeclineActionProposal` | 原提议移出，查对应契约方向、即时效果、人情状态或原状保留 |
| 答复正向或反向拉拢 | 🔵 有方案 | 参与博弈、报价方向、人情、立即或战后兑现 | `popups.gui:2456–2497` 在 `Proposal.GetDiplomaticPlay` 下用 `GetIncomingSwayByTargetAndSwayer(发件方,收件方)` 展示，`GetIncomingSway` 同序取答复对象。核 `IsReverseSway/GetSwayOffer`、索取人情和拒付后果再 `AcceptSway/RejectSway` | 展示与执行对象须一致。核报价消失、`HasAcceptedSway`、阵营及兑现项目，拒绝时不新增承诺 |
| 接受或拒绝外交要求 | 🔵 有方案 | 要求目标、拒绝后果、恶名与人情 | `Proposal.GetDiplomaticDemand.GetDemandedWarGoal` 取具体要求。`popups.gui:2611–2638` 用 `AcceptDiplomaticDemand` 或可能需确认的 `RejectDiplomaticDemand` | 核原函移出、要求效果或新博弈及双方。到期消失另记 |

<a id="treaties"></a>
### 主动拟约、谈判、履约与毁约

先按 `TreatyDraft.GetPotentialMutualAgreements/GetPotentialOffers/GetPotentialDemands` 区分共同约定、我方付出和对方付出。下表拟定条款的操作只改草案，最终由内阁决定是否发送。按[条款输入及实际效果](bridge.md#treaty-outcomes)分别核签署、一次性承诺和持续履行。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查看有效约、违约与到期风险 | 🟠 部分 | 缔约方、条款方向、费用、剩余约束期、未履行项 | `staff.py` 已读 `GetInForceTreaties` 和条款名称，会合并同名项。补 `GetAllArticles`、`GetBindingDaysLeft`、`GetNonFulfilledArticlesFromSource`、`IsFrozenFor` | 分约核来源、受益方、重复项、冻结、违约和计划退出天数 |
| 先看哪些国家愿意谈某项条款 | 🔵 有方案 | 具体条款、观察国、可显示的接受度 | 条约地图见 `map_mode_defaults/00_map_mode_defaults.txt:67`、`map_list_panel.gui:2983–3057`。从 `MapListOption.GetTreatyArticleData.GetCountry` 定位对象，区分 `IsPlayerControlled`、`HasAcceptance` 和未知，再读可见的 `GetAcceptance` | 只适用于部分条款。与完整草案评分、发出后实际答复分列。玩家控制或隐藏的意向留空 |
| 新拟条约、修改收到的草案、重谈生效条约 | 🟠 部分 | 双方、原约、可重谈条款、当前承诺 | 新约由 `country_panel.gui:280` 开草案。来函和旧约分别见 `popups.gui:3497`、`treaty_panel.gui:128` 的 `OpenTreatyDraftPanel`。核 `IsRenegotiation/GetAmendedTreaty` 后编辑，另行发送。1837.1.2 同日 USA 经原版 `InformationPanelBar.OpenTreatyDraftPanelForNewDraft` → `TreatyDraft.AddArticle` → `IsValid(TreatyDraft.SendProposal)` → `Execute(TreatyDraft.SendProposal)` 发出，GBR 待答 3→4 | 对草案双方、原约引用与修改差异。重谈成功前跟踪旧约是否仍在生效。仅新拟链路实测，修改/重谈未测 |
| 增删条款、清空单侧或整份草案 | 🔵 有方案 | 方向、互斥条款、重复上限 | `treaty_draft_panel.gui:1879,1885,1150` 用 `AddArticle/RemoveArticle`。需输入时走 `right_click_menu.gui:9752` 的 `AddArticleDraft`，重置用 `8782–8812` 的 `ResetAll/ResetLeftSide/ResetRightSide` | 复查 `GetSelectedMutualAgreements/GetSelectedOffers/GetSelectedDemands` 和费用，保留未改侧 |
| 拟同盟、防约、保障或支持独立、军事援助与通行 | 🔵 有方案 | 互保或单向、维护方、参战与通行条件 | `00_alliance`、`01_defensive_pact`、`02_guarantee_independence`、`03_support_independence`、`12_military_assistance`、`15_military_access` 按草案可选类型添加 | 按签约双方及条款受益方向核对，查生效保障或通行权 |
| 拟加入集团、互设使馆、开放投资、过境及贸易特权 | 🔵 有方案 | 谁加入、谁接纳、谁获得权利 | 分别看 `09_join_power_bloc`、`10_host_power_bloc_embassy`、`11_offer_embassy`、`07_foreign_investment_rights`、`24_transit_rights`、`25_trade_privilege` | 核实际成员、使馆与受权国。单向许可不能推成双向 |
| 承担债务、转钱、按量移交商品 | 🔵 有方案 | 付款方、金额、商品、数量、运输和市场负担 | `04_take_on_debt`、`05_transfer_money`、`13_goods_transfer`。商品用 `right_click_menu.gui:10813` 的 `ArticleDraft.SetGood`，数量用 `SetQuantity` 并查 `GetMinValidQuantity/GetMaxValidQuantity` | 核 `Article.GetGoods/GetQuantity`、付款方向及后续债务、转账或运输实际值 |
| 转让州、开条约港、约定区域不殖民 | 🔵 有方案 | 州、战略区、主权和限制对象 | `06_transfer_state`、`14_treaty_port`、`16_non_colonization_agreement`。对应 `right_click_menu.gui:9964,10595` 的 `SetState/SetStrategicRegion` | 核条款区域与实际州归属、港口或殖民限制 |
| 限制特定商品的全球贸易、关税、补贴，授予公司垄断 | 🔵 有方案 | 商品、受限方向、指定公司和建筑类型 | `17_prohibit_trade_with_global_market`、`21_no_tariffs`、`26_no_subventions` 用 `SetGood`。`18_acquire_monopoly_for_company` 需 `SetCompany` 加 `SetBuildingType`（`right_click_menu.gui:11186,11314`） | 核实际商品、公司、建筑类型和限制效果，不能只比条款名 |
| 约定立法、修改继承安排、附文字条款 | 🔵 有方案 | 法律、专属国家条件、文字原文 | `20_law_commitment` 用 `SetLaw`（`right_click_menu.gui:11621,11768`）。`27_amend_succession` 限特定巴葡条件。`28_free_text` 用 `SetText`，其生效脚本为空 | 核 `Article.GetLaw/GetText` 及履约状态。承诺立法和法律通过分开记 |
| 承认独立、转交附属、建立保护国或朝贡关系 | 🔵 有方案 | 第三国、宗属方向、排他条款 | `29_recognize_independence`、`30_transfer_subject`、`37_establish_protectorate`、`38_establish_tributary`。转交对象用 `right_click_menu.gui:10120` 的 `SetCountry`，后两项为一次性条款 | 查第三国归属、实际宗主和附属类型，保留一次性效果证据 |
| 转让指定舰船、撤掉整组转让项 | 🔵 有方案 | 可选船只、所属方和接收方、每艘资格 | `31_ship_transfer` 用 `right_click_menu.gui:10280,10373` 的 `SelectShip` 逐艘选，`8840` 用 `RemoveShipTransferBundle` 整组移除 | 核草案与 `Article.GetShip` 对应名单及实际所有者 |
| 谈免通行费、全面停收、海峡准入、不封锁或反海盗条款 | 🔵 有方案 | 受益国、是否普遍适用、限制和期限 | `31_toll_exemption`、`32_no_tolls`、`33_strait_access`、`34_no_strait_closure`、`35_non_piracy_agreement`、`36_abandon_piracy` 按原版可选项添加 | 核方向、可收费用、通行限制和履约。单国豁免与全面停收分列 |
| 定约束期、到期退出、附带人情或海上威胁 | 🔵 有方案 | 年限、退出计划、欠付方向、威胁及恶名 | `right_click_menu.gui:8872–8967,9018` 的 `SetBindingDays/ToggleAutomaticWithdrawal`。`treaty_draft_panel.gui:2522,2577,2731,476` 用 `ToggleOweObligation/ToggleCallInObligation/ToggleAskForObligation/ToggleThreatenNavalHostilities` | 核 `GetBindingDays`、各 `Will…` 标志及实际人情，检查签后约束截止日 |
| 让游戏尝试平衡报价，再发送最终方案 | 🔵 有方案 | 接受度拆分、调整前后条款、影响力、立即代价 | 可选 `treaty_draft_panel.gui:628` 的 `MakeThisWork`。重新核整份草案和 `GetAcceptance/GetCost`，再用 `561` 的 `TreatyDraft.SendProposal`。界面随后重置 | 查 `GetDraftTreatiesWith` 及待答状态，再核生效约或即时效果。接受预测和草案清空都不足以证实签署 |
| 切换自动退出、提前毁约或到期退出 | 🔵 有方案 | 强制约束、剩余时间、毁约与退出两类处罚、受影响条款 | `treaty_panel.gui:338` 调 `Treaty.ToggleAutomaticWithdrawal`。查 `GetCanWithdrawDesc`、`GetBreakPenaltiesDesc/GetWithdrawPenaltiesDesc`，`111` 确认 `WithdrawFromTreaty` | 查本方 `WillAutomaticallyWithdraw`、`GetPlannedWithdrawalDaysLeft`，最后核有效约、权利消失及处罚 |

<a id="blocs"></a>
### 国家集团

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查集团成员、凝聚力、影响杠杆和授权 | 🟠 部分 | 领袖、身份、成员、凝聚力、对目标优势、授权进度 | `staff.py` 已读本集团名称、领袖、凝聚力和成员数。按 `power_bloc_panel.gui:773,2184,2225,2440` 补成员和身份。逐国取 `Country.GetLeverageAdvantage/GetLeverageAdvantageTarget`，集团取 `GetCohesionWeeklyChange/GetCurrentMandateProgress/GetWeeklyMandateProgress` | 按目标核优势和趋势，按集团核成员、`GetNumMandates/GetNextMandateDate` |
| 创立集团，选身份、初始原则与外观 | 🔵 有方案 | 身份解锁、原则兼容、名称、纹章、地图样式和雕像 | `power_bloc_formation_panel.gui:1597–1598` 选身份后重置原则，`principle_selection_window.gui:357` 提交初选。外观 `ConfirmClicked`（1259）只保存自定义，最后确认 `PowerBlocFormation.Confirm`（642） | 核新集团、领袖、身份、原则与外观 |
| 申请入团、邀请他国、处理邀请 | 🔵 有方案 | 目标集团、领袖、杠杆差距、待批邀请 | `26_join_power_bloc.txt` 的 `join_power_bloc`、`28_invite_to_power_bloc.txt` 的 `invite_to_power_bloc` 均需批准。参见 `power_bloc_panel.gui:279,321,853,900`，打开邀请后仍需按来函答复 | 查待批项，再核 `PowerBloc.IsMember` 和目标国 `GetPowerBloc` |
| 退出集团、踢出成员 | 🔵 有方案 | 本国身份、退出代价、被移除国 | `power_bloc_panel.gui:424,479,2330` 分别确认 `Country.LeavePowerBloc` 或 `PowerBloc.Kick(Country.Self)` | 按原集团核成员差集、领袖和目标国归属，不能把退出当作解散 |
| 增设、更换或升级原则 | 🔵 有方案 | 槽位、授权、冷却、互斥项及下一等级 | `power_bloc_panel.gui:2711,3299` 选槽与原则，`principle_selection_window.gui:321` 执行 `SubmitPrincipleSelection`。升级另有 `PowerBlocPrinciple.UpgradeToNextLevel`，原面板 2679 只查资格 | 核 `GetPrinciples`、槽位实际原则、授权扣减与冷却 |
| 领袖要求成员成为附属、改政体、改国教或增加文化 | 🔵 有方案 | 领袖特权、成员资格、目标及后果 | 从 `GetAvailablePowerBlocLeaderDiploActions` 取 `31_power_bloc_*` 三项 `force_become_subject/force_regime_change/force_state_religion` 和 `56_power_bloc_add_culture.txt` 的 `add_power_bloc_culture`，接双边确认 | 按请求逐项核宗属、法律、国教或主体文化及成员状态 |

<a id="plays"></a>
### 外交要求、博弈、阵营与战争目标

支持统一候选人、撤回支持、发起领导权或统一博弈见[成立国家与统一](#formation)。发起类型见 `common/diplomatic_plays/00_diplomatic_plays.txt`，追加目标见 `common/war_goal_types/`。从本国原版可选项取候选。革命、分离、土著起义等有脚本定义，不能据此开放为任意国家可发起的外交命令。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 看博弈进度、身份、已承诺阵营和可拉拢国家 | 🟠 部分 | 双方、起始日、阶段、升级值、我方身份、余下行动点 | `staff.py`、`front_desk.py` 已读 `AccessActiveDiplomaticPlays`、角色和 `CanSwayCountry`。按 `diplomatic_play_panel.gui:396,439,684,762,980,1407,1578` 补 `GetConfidenceDesc`、`GetNumManeuversRemaining(GetPlayer.Self)`，双方分别取 `AccessInitiatorBackers/AccessTargetBackers`、`AccessInitiatorLeaning/AccessTargetLeaning`，另取 `AccessUndecided` | 以发起方、目标方、起始日定位，复核阶段与身份，转为战争后查 `HasEscalatedIntoWar` |
| 按国家提出开放市场、改变政权、废奴、羞辱、国有化或投资权要求 | 🔵 有方案 | 目标国、类型、恶名、潜在参与方、接受与拒绝后果 | `00_diplomatic_plays.txt:29,54,78,848,877,1512`。核 `GetStartCommandCountry`，由 `country_panel.gui:4128` 的 `ShowConfirmationCountry` 进入下述确认步骤 | 核草案类型与对象，提交后查对应要求或博弈，最后核法律、市场或权利 |
| 按州征服、要求归还、为附属索回州或取得条约港 | 🔵 有方案 | 州及分州所属、实际受益国、恶名 | `00_diplomatic_plays.txt:104,129,155,396`。按 `country_panel.gui:4161,4198` 调 `ShowConfirmationState` 或 `ShowConfirmationStateWithDefinition` | 核目标州、国家定义、受益国和首要目标。州归属待执行后另核 |
| 要求独立、增减自治、建立或转让附属、吞并、解放国家 | 🔵 有方案 | 现宗主、目标、待释放国家、拟建立的附属种类 | `00_diplomatic_plays.txt:188–335,424–507`。需要第三国定义时按 `popups.gui:2942` 的 `SetCountryDefinition` 从 `AccessCountryCreations` 选，复核 `GetCountryDefinition` | 查要求及首要目标中具体第三国，结局核新国家、宗属类型或吞并范围 |
| 要求“削减多余领土” | 🔵 有方案 | 本国列强资格、对方恶名是否达“国际弃民” | `00_diplomatic_plays.txt:735–765` 的 `dp_contain_threat` 不要求地区利益，发起方不能再追加目标。核 `GetStartCommandCountry` 与确认窗 | `04_contain_threat.txt:6–26` 要求对方同意或投降。核实际执行及领土变化，不能按占领计时推定 |
| 吞并非直属附属的弱国，或按剧情恢复共主邦联 | 🔵 有方案 | 目标级别、直属宗属关系、君主制及剧情资格 | `00_diplomatic_plays.txt:1064–1082,1693–1705` 的 `dp_annex_war` 限最高弱小政权且双方非彼此直属附属。`dp_restore_union` 另需君主制与剧情标记，目标限巴西（`29_restore_union.txt:28–44`）。逐国核启动命令 | 分核整国吞并或共主邦联及实际宗主。`00_annex_country.txt:6–26` 不允许随意把整国吞并当作追加目标 |
| 要求加入或退出集团、获得海峡权限或限制收费 | 🔵 有方案 | 目标国及集团、受益方、通行与收费要求 | `dp_leave_power_bloc/dp_join_power_bloc`（287、822），另有 `dp_demand_strait_access`、`dp_demand_toll_exemption`、`dp_demand_no_tolls`、`dp_demand_no_strait_closure`（908–1005），按可用目标走确认窗 | 核具体目标，生效后查集团成员或强制条约及适用对象 |
| 发送外交要求，或选择直接发起博弈 | 🔵 有方案 | 确认窗双方、类型、州、第三国、人情、拒绝效果 | `popups.gui:3166,3209,3267` 的 `ToggleForceDiplomaticPlay`、`ToggleCallInObligation` 选条件，核 `WillForceDiplomaticPlay/WillCallInObligation` 后仅提交 `DiplomaticPlayConfirmation.ConfirmAction` 一次 | 区分 `proposal_diplomatic_demand`、直接满足和新建博弈。按双方与日期查首要目标，不同时发两条命令 |
| 倾向发起方 | 🟢 实测 | 本国尚未承诺、当前倾向、阶段和升级值 | `play_stance` 的 `lean_initiator` → `LeanTowardsInitiator`（`diplomatic_play_panel.gui:2731`）。1840 年 5 月 1 日英国执行，限无需确认分支 | `play_stance.match` 按当日双方、起始日与升级值核 `IsInitiatorLeaning`，仍未承诺参战 |
| 倾向目标方、恢复观望 | 🟡 已接 | 当前倾向、是否仍属未决定参与者 | `play_stance` 的 `lean_target/on_the_fence` → `LeanTowardsTarget/BeOnTheFence`（`diplomatic_play_panel.gui:2852,2792`）。恢复观望要求先有倾向，需确认分支未接 | 查 `IsTargetLeaning` 或 `IsOnTheFence`，且 `IsBacker` 仍为假 |
| 正式支持发起方或目标方 | 🔵 有方案 | 承诺代价、当前立场、双方目标 | `sway_country_panel.gui:124–184` 的 `SupportInitiator/SupportTarget` 各有直接和确认分支。现有 `play_stance` 不提交承诺 | 核 `IsBacker` 和 `IsInitiatorBacker/IsTargetBacker`，升级后另查实际参战 |
| 第三国正式宣布中立 | 🔵 有方案 | 当前身份、能否中立、会破坏的条约 | `diplomatic_play_panel.gui:1088` 先核 `CanDeclareNeutrality`、`GetTreatiesBrokenFromNeutralityDesc`，再确认 `DeclareNeutrality` | 核未决定名单、剩余行动和受损条约。观望仍有机会参与 |
| 身为目标方，改玩博弈发起国 | 🟠 部分 | 当前玩家、发起国是否由原生 AI 控制、激化度及门槛 | `diplomatic_play_panel.gui:1072–1088` 的 `SwitchSide(GetPlayer)` 中文按钮写“改变立场”，说明是扮演发起国。仅目标方在门槛以下核 `IsValid`。见简中 `interfaces_l_simp_chinese.yml:7433,7445`、`diplomatic_plays_l_simp_chinese.yml:33–35` | 这是玩家换国，不能据此让第三国倒戈。停止旧票，按[席位变动](#clock)复核玩家、托管范围与新简报 |
| 主动拉拢，或向某方开价换取本国支持 | 🔵 有方案 | 报价方向、支持对象、许诺条件、行动点、接受度 | `sway_country_panel.gui:341,371,425` 判 `IsReverseSway`，选 `SetSwayOfferType/SetSwayOfferWarGoalType`。按 `83,89,95` 直接或确认 `CreateSway(本国,对方,SwayOffer)` | 先查 `GetOutgoingSway` 和行动点，答复后查 `GetAcceptedSway`、实际支持方和承诺 |
| 用具体条款、州或第三国作为拉拢条件 | 🔵 有方案 | 权利方向、目标州、第三国、立即或战后兑现 | 核 `SwayOffer.GetState/GetThirdPartyCountry/GetOfferedWarGoal` 和 `TakesEffectImmediately`。条款参数由 `right_click_menu.gui:9773–9774` 的 `SetArticleInputsFromDraft` 传入再 `CreateSway` | 核报价中的状态、受益国和目标，接受后按约定时点查契约或目标 |
| 追加战争目标、附加可强制执行的条款 | 🔵 有方案 | 目标类型、持有人、目标国及州、行动点、恶名、可执行条款 | `add_wargoal_panel.gui:576,465` 选 `SetSelectedWarGoalType` 后对具体 `WarGoalDraft` 调 `AddWarGoal`。`05_enforce_treaty_article.txt` 的参数走 `right_click_menu.gui:9688–9689`，只提交一次 | 比对 `GetAllWarGoalsOfInitiatorSide/GetAllWarGoalsOfTargetSide` 中新增类型、`GetHolder/GetTarget/GetTargetState/GetArticleDraft` 和行动点 |
| 将次要目标提升为首要要求 | 🔵 有方案 | 当前次要目标、所需行动点、恶名、退让后果 | `diplomatic_play_panel.gui:1893` 的 `WarGoal.MakeWarGoalPrimaryDemand(GetPlayer.Self)`，需先核目标持有人和所属博弈 | `IsPrimaryDemand` 翻转，核所属一侧首要目标和剩余行动点 |
| 在开战前退让 | 🔵 有方案 | 本国身份、对方首要要求、实际损失 | `diplomatic_play_panel.gui:1058,1068` 核 `CanYield/GetYieldValidTooltip` 后确认 `DiplomaticPlay.Yield` | 核博弈结局、已执行目标和实际让步，未升级为战争时不记作战时投降 |

<a id="peace"></a>
### 议和、白和与投降

**战争支持度降到 0 不会自动投降。** [1.15 正式版](https://store.steampowered.com/news/app/529340/view/680766201707627231)改用僵局规则。还要单独追踪占领计时，部分目标在战争结束前就可能生效。

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查看参战身份、议和资格和双方接受度 | 🟠 部分 | 战争领袖、谈判国、须批准者、支持度、剩余时间 | `front_desk.py` 已读参战方和领袖。按 `war_panel.gui:1698–1798` 补 `AllowsNegotiatedPeace`、`IsPeaceNegotiator`、`MustRatifyPeaceDeal`、`GetDaysUntilPeaceDealFails` 和接受度 | 分战争核领袖与谈判国。预测和已投票状态分列 |
| 比较和议草案和正在表决的方案 | 🔵 有方案 | 当前有无在审方案、谈判国、批准资格 | `war_panel.gui:1992–2019,2047–2068` 无在审方案时，对非本地谈判国读 `GetProposedPeaceDealAcceptanceScore(对方,本席)`。有在审方案时对须批准国读 `GetActivePeaceDealAcceptanceScore(对方)` | 按同一提案分别核预测、实际表决与是否生效 |
| 判断僵局何时结算 | 🔵 有方案 | 双方领袖支持度、战争类型、受控目标和剩余天数 | `defines/00_defines.txt:1153–1163,2159–2168` 支持度 ≤25% 时出现作战惩罚和激进化风险。除革命、分离、起义等例外，双方领袖连续为 0 六个月结算，任一恢复则重计。查 `WarParticipant.GetWarSupportChangeDesc`、`War.IsInStalemate/GetDaysUntilStalemateEnds`（`war_panel.gui:873–875`） | `popups.gui:4622` 看 `DiplomaticPlay.HasEndedInStalemate`。只执行各持有人已控制的目标，按项核实 |
| 跟踪战时按占领计时执行的目标 | 🔵 有方案 | 持有人、争夺状态、执行进度和反向目标 | `war_goal_types/war_goal_types.md:155–156,295–308` 对 `WarGoal.IsTimerEnforceable` 项读 `IsContested/GetEnforcementProgress`，默认每周增减 5，达到 100 可执行 | 按 `popups.gui:4885–5034` 区分计时、投降、和议三种来源，核实际州主及对方反向目标（`no_mirror` 例外）。执行后另查战争是否仍在继续 |
| 勾选或撤下和议中的双方战争目标 | 🔵 有方案 | 每项持有人、受让方、目标州、当前草拟条件 | `add_wargoal_panel.gui:233,309` 按 `WarGoal.IsPressedInPotentialPeaceDeal` 的现值决定是否切换 `ToggleIsPressedInPotentialPeaceDeal` | 核本国草案完整集合及 `GetPeaceDealValidationDesc`。未删除原战争目标 |
| 提出有条件和议 | 🔵 有方案 | 本国是否领袖、完整条件、可否提案、各方接受预测 | `war_panel.gui:1824–1834` 由领袖对有效草案执行 `War.ProposePeaceDeal` | 查 `HasActivePeaceDeal`、`GetCountryProposingPeace`、`IsPressedInCurrentPeaceDeal` 和期限，另核最终停战 |
| 改为白和方案 | 🔵 有方案 | 领袖资格、清除哪些条件、白和接受度 | `war_panel.gui:1849–1859` 执行 `War.SetWhitePeace`，检查仍需提出和议还是已成有效提案 | 分别查 `HasProposedWhitePeaceDeal` 和 `HasActiveWhitePeaceDeal`，结局再核 `DiplomaticPlay.IsWhitePeace` |
| 赞成、反对或改变和议表决 | 🔵 有方案 | 当前提案、本国现有立场、期限、批准要求 | `war_panel.gui:1566–1569,1633–1636` 两按钮共用 `War.ToggleAcceptPeace`，先核 `WouldAcceptActivePeaceDeal`，目标一致时不切换 | 同一提案核新立场，若已结算则查 `HasExecutedWarGoalsByPeaceDeal` 及实际停战 |
| 本国投降、退出战争 | 🔵 有方案 | 本国参战资格、会被执行的目标、盟友影响 | `war_panel.gui:1874–1884` 复核 `War.IsParticipant` 和 `WarParticipant.GetCanCapitulateDesc` 后确认 `War.Capitulate` | 核本国退出与 `WarGoal.IsExecutedByCapitulation`，另查其他参战国是否继续作战 |

<a id="straits"></a>
### 海峡收费与通行规则

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 调整本国控制海峡的收费档位 | 🔵 有方案 | 海峡、两岸控制者、免收费承诺、预测利润 | `strait_panel.gui:903,926,949,972` 按控制国调 `Strait.SetControllerTollRateNoTolls/LowTolls/MediumTolls/HighTolls` 对应命令。已签过免收费条约，手动调档另需接入 | 核 `GetTollRateValueForController`、两岸 `GetStateTollStatus`、具体国家 `GetTollsFor`，以后查收入 |
| 开放、禁军通行或关闭本岸 | 🔵 有方案 | 所控州、另一岸限制、强制通行条款 | `strait_panel.gui:1000,1019,1038` 按州调 `SetStateAccessOpen/SetStateAccessNoMilitary/SetStateAccessClosed`。国别接口另有 `SetControllerAccessStatus…` | 查 `GetStateStraitAccessStatus` 和全海峡 `GetActiveStraitAccessStatus`，再核目标国 `GetAccessStatusFor` |
| 按国别限制海峡准入 | 🔵 有方案 | 是否排除敌国、仅盟友或仅本国，适用哪一岸 | `strait_panel.gui:1062,1081,1114` 对州用 `SetStateAllowedCountriesNoEnemies/OnlyAllies/OnlyController` 对应命令。控制国级另有 `SetControllerAccessPermissionsAll` 等，未见州级全放行同名命令 | 核两岸 `GetStateAllowedCountriesStatus`，按具体国家核实际可通行范围和例外 |

<a id="military"></a>
## 陆军、海军与战时调度

[返回任务导航](#control-research)

玩家先决定军队怎么编、由谁带、从哪里征兵，再决定何时动员、向哪里调动、用什么命令作战。舰队还要分配造修能力、任务海区和运输力量。下表中的编制指本国军团或舰队。涉及全局选军的命令，先核对选中集合与席位，不能把列表勾选、地图选中和已发军令混为一谈。详见[战线派遣调查](bridge.md#front-research)。`navigation` 可在暂停时预演选军/取消、战线路线、已打开的海运窗和海区任务候选，结束时复核 `restored`，不提交军令。

<a id="formations"></a>
### 编制与指挥官

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 新建陆军军团或舰队，选总部 | 🟠 部分 | 拟建类型、总部所属国与战略区、现有编制 | `panel_military.gui:989,1036` 分别以 `PanelMilitary.OnClickRecruitFleetFormation/OnClickRecruitArmyFormation` 发起。核实是否进入 `ingame_hud.gui:107` 的编制列表，再按 `map_list_panel.gui:3304–3306,3466` 逐行核总部。尚未确定新建使用哪一种列表及确认分支 | 对比同席同类型编制集合，唯一新增者的 `GetHomeHQ` 须与目标一致。人数、舰数另核 |
| 更改常驻总部或母港 | 🟠 部分 | 旧归属、现驻地、目标总部及类型 | `right_click_menu.gui:14089–14103,14197–14211` 核本席、`CanRehome` 和选项数后由 `OnRehomeClicked` 发起。若有总部行，按 `GetDestinationData.HasHQ/GetHQ` 和 `CanClick` 匹配，不能凭列表标题认定已迁 | 同一编制 `GetHomeHQ` 对象变更，再核 `GetCurrentHQ/GetTargetHQ` 与行军状态 |
| 改编制名称、旗帜、颜色及单位命名规则 | 🔵 有方案 | 当前标识、可用样式、按州或文化命名 | `military_formation_panel.gui:148,175,262,396,488,690` 打开指定编制的改名窗，选择样式后 `MilitaryFormationChangeNamePopup.Confirm` | 重开同一 ID，核对名称、旗帜和所选规则 |
| 拆出新编制、在两军或两舰队间转编 | 🔵 有方案 | 双方容量、来源州、常备营、预备营或具体舰只 | `transfer_formation.gui:531,564,956,1082,1368,1631,1725,1789` 选单位、按组或对半调拨，右侧可新建。核对草案两边后按 647、667 的确认分支提交 | 双方 ID、每类数量与具体单位归属，新编制单独核对 |
| 合并同类编制 | 🔵 有方案 | 待合并名单、将领和单位去向 | `military_formation_panel.gui:1237,1256` 检查所选对象及 `MergeSelectedFormations` 是否有效，不能预设保留哪支 | 存续 ID、合并前后营或舰只清单及将领归属 |
| 解散整支编制 | 🔵 有方案 | 所属单位、将领、在途任务及确认代价 | `military_panel_formations.gui:247` 对指定编制确认 `MilitaryFormation.Disband` | 原 ID 消失，逐项核对人员和单位去向 |
| 招募陆军将领、海军将领，直接带队或待命 | 🔵 有方案 | 本国候选人、特质、派系、统率上限与空缺 | `right_click_menu.gui:17183–17240` 从两类 Offer 选人，核验 `Character.GetRecruitCommand` 的编制。待命走 `generate_character.gui:514–515` 的无编制招募 | 新人进入本国名册，核对军种及 `Character.GetMilitaryFormation` |
| 调任现役陆军将领 | 🟡 已接 | 将领是否忙碌，原军团与目标军团 | `assign` 按将领和军团 ID 调 `Character.AssignToFormation`，限无需确认的本国陆军组合 | 同一将领的编制 ID 与两军将领名单 |
| 晋升陆军将领 | 🟡 已接 | 现军衔、下一级统率与成本 | `promote` 从 `Country.AccessGenerals` 取人，入口为 `Character.GetPromoteCommand` | `GetCommanderRank` 与晋升前的 `GetNextCommanderRank` 对照 |
| 调任或晋升海军将领 | 🔵 有方案 | 提督名册、舰队空位、军衔与可用性 | `right_click_menu.gui:17118–17135,6027` 从本国海军将领取人，指定舰队调任或按晋升确认处理。现有两个动作只枚举陆将 | 舰队 ID、提督名单或新军衔 |
| 撤下、换人或令将领退役 | 🔵 有方案 | 撤职后指挥缺口、接任者、退役的政治影响 | `right_click_menu.gui:6007,6050` 卸任用 `UnassignFromFormation`，再按空缺调入。退休后可能转为政治人物。退役另核 `00_character_interactions.txt:1303` 的 `retire_commander` 及交互有效性 | 分别查无编制、新任者到位或 `Character.IsRetired` |

<a id="mobilization"></a>
### 陆军扩编、动员与补给

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 选步兵、炮兵、骑兵或海军陆战队的默认兵种 | 🔵 有方案 | 各组已解锁型号、装备和成本 | `00_combat_unit_groups.txt:5–21` 列分组，`military_formation_panel.gui:4271` 用 `GetSetDefaultUnitTypeCommand` 设指定型号 | `GetSelectedUnitTypeForGroup`，存量单位另查 |
| 指定州招募常备营、扩建兵营 | 🔵 有方案 | 编制、兵种、州内人力与建设队列 | `military_formation_panel.gui:3545` 进入选址，`map_list_panel.gui:1397–1400` 同项取州、建筑、军团与型号。直达候选为 `Building.QueueMilitaryConstruction(MilitaryFormation.Self, CombatUnitType.Self)`，先核 `IsValid`，批量另走右键数量菜单（`building_details_panel.gui:3755–3759`） | `GetIncomingNumRegularsOfUnitType`、来源兵营、实际营数和人力 |
| 按州编入预备役名额 | 🔵 有方案 | 征兵上限、兵种、已计划营数 | `military_formation_panel.gui:3618` 开征兵选址，`map_list_panel.gui:4910–4984` 由 `GetActivateConscriptionCenterData` 匹配军团、州和上限，再选有效项 | `GetNumExpectedConscriptsCombatUnitsOfTypeFromState`，实际征召另查 |
| 裁减常备营或预备役编额 | 🔵 有方案 | 是否要求精确裁撤某营、来源州与兵种 | `military_formation_panel.gui:3509,3568,7814` 分常备、预备按型号减员，指定单位用 `GetDisbandUnitCommand` | 指定营 ID 或该兵种计划数减少，其他编制不变 |
| 升级常备、预备兵种或整组换装 | 🔵 有方案 | 可升级对象、替代型号、物资和过渡期 | `military_formation_panel.gui:3483,5703,5829` 分组、常备型号或预备型号升级。全国升级另走 `panel_military.gui:1056` | 升级中标志、旧新型号数量及最终到位数 |
| 设置动员方案和军需品 | 🔵 有方案 | 给养、补充品、运输、侦察、特殊装备、医疗的成本和供给 | `00_mobilization_option_groups.txt:1–26` 按组列选项。核对当前开关后按 `military_formation_panel.gui:5163,5197` 的确认分支调用 `MobilizationOption.Toggle` | `GetMobilizationOptions`、预计动员费与新增商品需求 |
| 动员或复员指定军团 | 🟢 实测 | 兵力缺口、预计军费、征召和在途状态 | `mobilize` / `demobilize` 对应 `MilitaryFormation.Mobilize` / `Demobilize`。旧局有英国地中海军团动复员回读，复员仅接无需确认的组合 | `IsMobilized` 或存档 `is_mobilized`。是否满员、是否到前线分开看 |
| 批量动员或复员 | 🔵 有方案 | 拟选名单、全国覆盖面和总成本 | `military_formation_panel.gui:1293,1313` 针对选军，`panel_military.gui:1196,1231` 针对全国，后者走确认窗 | 逐军核对动员标志、例外和进度 |
| 实际征召预备役入伍 | 🔵 有方案 | 已编名额、已征召数、到员进度 | `military_formation_panel.gui:7517,1275` 单军 `RaiseConscripts`，多军先复核选中名单 | `HasRaisedConscripts`、`GetNumFullyMobilizedConscripts` 与征召人力 |
| 设置借兵规则与补给优先级 | 🔵 有方案 | 当前借兵选项、短缺程度、运输能力、其他军团需求 | `military_formation_panel.gui:4452–4453` 从 `GetBorrowSettings` 选借兵设置。6769、6790、6811 用 `SelectSupplyPriority` 选低、中、高 | 借兵项 `IsSelected`、`IsSupplyPrioritySelected`，再看 `HasFullSupplyPath` 和 `GetSupplyRatio` |

<a id="fronts"></a>
### 驻扎、战线与跨海行动

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 查前线、己军驻地、目的地与行程 | 🟢 实测 | 本国参战的战争、各线己军、在途天数和候船状态 | [front_desk.py](../bridge/front_desk.py#L28) 由 `War.AccessFronts` 与本国陆军关联。只读，旧局曾出现战争尚在而原战线消失 | 战线 ID，当前与目标总部、战线，`IsTraveling` 和余日 |
| 核对战线优势和各国战争支持度 | 🔵 有方案 | 具体战争、战线、观察方与参战国 | `front_panel.gui:198` 取 `Front.GetPlayerAdvantageRaw`，`war_panel.gui:2113` 按参战国取 `War.GetWarSupport` | 同日逐线记本方优势，逐国记支持度，保留变化方向 |
| 驻扎、回撤至总部或改驻另一州 | 🔵 有方案 | 本国目标州、所属总部、通行及海运 | 总部见 `map_markers.gui:4776–4806` 的 `Hq.GetStationSelectedFormationsCommand`。按州 ID 从 `Country.AccessStates` 取对象，照 `right_click_menu.gui:6712–6741` 核 `State.GetStationSelectedFormationsCommand` 的 `IsPotential/IsValid` 与 `State.RequiresNavalTransportForSelectedFormations`，直达时另核是否要确认，海运由州打开规划器。指定总部须另证州与总部对应 | 先看 `GetTargetHQ`，抵达看 `GetCurrentHQ`。多个州共用总部时只凭总部不能证明具体州 |
| 派军增援指定战线、转线 | 🟠 部分 | 参战身份、选中军团、战线 ID、路线和行程 | 可从 `War.AccessFronts` 直接取得 `Front.GetDeploySelectedFormationsCommand`，另用 `map_list_panel.gui:3588–3660` 同一战线行判路径。直达候选不必反查移动标记，列表与标记判定能否互代待对照，见[派遣调查](bridge.md#front-research)。`navigation --army ID [--front ID]` 只预演选中恢复、路线、列表与地图标记，不提交 | 比对同军 `GetTargetFront` 与 `GetCurrentFront`，区分下令与抵达。目标消失重查。私有实验脚本：5.6 规划器 149→6 号印度洋领地，9.20 `GetCurrentFront`=6 才记到达；同日改派 10 号上安达卢西亚，10.1 在途。153→8 号卡纳提克未到，战线中途消失 |
| 指定、改换或取消战略目标州 | 🔵 有方案 | 已选军团、现目标、可设或可取消的州 | `right_click_menu.gui:6661–6689` 先区分设置与取消资格，再调用同一 `SetStrategicObjectiveForSelectedFormations`，避免重复切换 | 逐军 `GetStrategicObjective` 指向目标州或已清空 |
| 令将领进攻、防守或改用特殊命令 | 🔵 有方案 | 将领特质、有效命令、当前战况与切换延迟 | 从 `Character.AccessOrders` 选 `00_advance.txt`、`00_defend.txt` 对应可用项，`right_click_menu.gui:5154` 调 `Character.SelectOrder`。选军批量见 `military_formation_panel.gui:1384` | 分开核对 `GetNextOrderType` 与 `GetOrderType`，再跟踪战线优势 |
| 让部队登舰随行或下舰 | 🔵 有方案 | 可登舰部队、目标舰队、装载限制 | `right_click_menu.gui:2392,4733,2415` 配对被载部队和舰队，用 `MilitaryFormationWrapped.EmbarkFormation` 或 `DisembarkFormation` | `IsAttachedToFleet`、舰队 `GetAttachedFormations`，与临时海运分开 |
| 海运至州、总部或战线，安排舰队返航或留驻 | 🟠 部分 | 目标、待运军团、可承运舰队、补给船、返航选择 | 州可直接 `State.ShowTransportPlannerForSelectedFormation`。按 `right_click_menu.gui:4836–4866` 逐舰核 `CanFleetTransport` 和 `GetTransportCommand`，选舰后按 `transport_planner.gui:201–251` 核返航或留驻与 `StartTransport`。战线和总部仍缺弹窗内同一目标的独立标识；`navigation --planner` 只读已打开的海运窗 | 核目标州、军团与所选舰队，再查候船、海运、到达及舰队去向。运到同区不等于已上指定战线。私有实验脚本：149 由舰队 160 海运 9.20 到 6 号，同日改派 10 号选 162，10.1 仍在途；返航/留驻只读到 `ShouldReturnToHomeHQ=1`，未试 |
| 策划登陆，选择陆军、舰队与登陆后任务 | 🔵 有方案 | 合法目标州、防御、运力、进攻将领、预计效率 | `right_click_menu.gui:6766–6768,4785,4928` 开目标州规划器并选军舰。`invasion_planner.gui:375–436` 选返航、就近驻扎或保护补给，复核名单后 `StartInvasion` | `Invasion.GetTargetState`、实际参战编制及行动阶段，另查登陆成败 |
| 派陆军或舰队抵御入侵、取消己方入侵 | 🔵 有方案 | 具体行动、攻守方、可增援部队、取消代价 | `right_click_menu.gui:5034,5095` 按行动选 `DeployFleetToDefend` 或 `DeployArmyToDefend`。己方取消见 `invasion_panel.gui:148` 的 `Invasion.Cancel` 确认 | `GetDefendingArmies`、`GetDefendingFleets` 或行动结束及原部队去向 |
| 月中遇战线变化、入侵、缺补给时改令 | 🟠 部分 | 变化日期、受影响编制、未完成旧令、可选新目标 | [campaign.py](../bridge/campaign.py#L131) 的事件票仅选事件。可用[行军取消消息](bridge.md#travel-alerts)定位编制，定期核 `War.AccessFronts/GetInvasions` 与本军 `GetSupplyRaw`。需另接军情中断，仅重议受影响的旧令 | 同日旧目标、新回执、后续到达或失败原因及月令无重复 |

<a id="navy"></a>
### 造舰、维修与海域任务

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 新建、编辑、删除舰船模板 | 🔵 有方案 | 船型、可用改装槽、造价、是否连带改装现舰 | `right_click_menu.gui:15349,15429` 选船型或现有模板，`ship_designer_popup.gui:1062,583,639,667` 选组件和改装开关，再创建或编辑。删除单独确认 `ShipTemplate.DeleteTemplate` | 模板清单、船型、槽位和实际新增改装队列 |
| 设全国或舰队默认模板、指定新舰接收舰队 | 🔵 有方案 | 各舰种现用方案、接收舰队和母港 | `right_click_menu.gui:16518,14979` 分别设全国、舰队默认模板。14340、14402 清除或设 `Country.SetDefaultConstructionFleet` | `GetDefaultTemplateOfType`、`GetDefaultTemplateForFleetOfType` 与 `GetDefaultConstructionFleet` |
| 按模板造舰、撤回订单 | 🔵 有方案 | 船厂能力、模板、数量、拟接收舰队 | `right_click_menu.gui:14948–14957,16381–16396` 选 `QueueConstructionForFleet` 或全国 `QueueConstruction`，同处有对应撤单命令。特定在建项目另按队列处理 | 匹配模板、舰队和新增或减少的订单，完工后核对新船 ID |
| 单独暂停或恢复全国造舰 | 🔵 有方案 | 造舰是否暂停、现有订单和投入 | `production_methods.gui:1127,1149` 用 `Country.PauseShipConstruction` 或 `ResumeShipConstruction`，独立于全国官建暂停 | 核 `IsShipConstructionPaused`、订单保留和后续进度 |
| 调整造舰或维修改装队列顺序，取消具体项目 | 🔵 有方案 | 队列位置、开工进度、项目属性、取消损失 | `construction_panel.gui:497,688–727` 取具体 `ShipConstruction`，上移、下移、置顶、置底或按确认分支取消 | `GetPlaceInQueue`、`GetProgress`，区分 `IsRepair` 与 `IsRetrofit` |
| 调整补给船建造投入、退役富余补给船 | 🔵 有方案 | 现有、可用和所需补给船，建造与维护费 | `construction_panel.gui:122–158,245` 选 `SetSupplyShipConstructionLevel` 的五档之一。退役先核数量和上限，再走 `popups.gui:2380` 的确认 | 建造档位和补给船队列，`GetNumAvailableSupplyShips` 与 `GetNumRequiredSupplyShips` |
| 选旗舰、撤销旗舰或改舰名 | 🔵 有方案 | 所属舰队、现任旗舰、候选船只 | `ship_panel.gui:91,186,233,245` 指定舰只后确认改名，或按当前状态选 `AssignAsFlagship` / `UnassignAsFlagship` | 同舰 ID 名称、`Ship.IsFlagship` 及原旗舰状态 |
| 更换旗舰装饰、开关信号旗 | 🔵 有方案 | 舰只、旗舰资格、现有装饰和模板是否支持信号旗 | `ship_panel.gui:426–471` 调 `Ship.SetPrevFlagshipOrnament` 或 `SetNextFlagshipOrnament`，按当前状态决定是否 `ToggleFlagshipSignalFlags` | 对同一舰只读 `GetFlagshipOrnamentName` 和 `HasFlagshipSignalFlags` |
| 召回舰队维修、单舰或批量维修 | 🔵 有方案 | 受损舰、修理费、当前海区覆盖缺口 | `right_click_menu.gui:14228` 用 `RecallForRepairs` 召回。单舰见 `ship_panel.gui:267`，批量见 `combat_unit_types.gui:1562,1230` 的选舰和 `ShipSelection.Repair` | `IsRecalledForRepairs`、`Ship.GetRepair` 和 `GetFleetRepairProgress`，另核修复完成 |
| 换模板、改装、撤销改装 | 🔵 有方案 | 兼容模板、选舰清单、费用、是否回港 | `right_click_menu.gui:15954,15251` 单舰或批量换模板。单舰改装、取消见 `ship_panel.gui:285,299`，整队可用 `RetrofitShipsAndStation` 或 `RetrofitShips`，取消见 `military_panel_formations.gui:1501,1528` | 每舰 `GetTemplate`、`IsToRetrofit`、改装队列和完工型号 |
| 退役舰只、设置战损自动补舰 | 🔵 有方案 | 拟退役舰只、现有补舰开关与预算 | `ship_panel.gui:389` 或 `combat_unit_types.gui:1188` 确认单舰或批量退役。另在 `military_formation_panel.gui:7235` 按需切换 `ToggleReplaceLostShips` | 退役船 ID 从名册移除，复读补舰选项，实际补单另核 |
| 选择海军任务种类 | 🔵 有方案 | 各舰队可用任务、实力、效率、补给与目标资格 | 按 `MilitaryFormation.GetPotentialMissionsTypes` 过滤 `00_naval_mission_types.txt:1–122` 的力量投射、拦截、护补给、袭补给、封锁、港口炮击、反海盗、海盗及私掠。由 `right_click_menu.gui:2690` 选择，海区另定 | `HasNavalMissionType` 与任务海区，未选区不能认定在执行。私有实验脚本：8 类任务可读；162 建“拦截”→换“封锁”→撤 0；163 单舰 0→1→0，其余 9 舰队不变；6.15 曾误赋 9 舰队，已逐支清回 |
| 在地图定位海区与对应省份 | 🟠 部分 | 海区定义、对应省份键、当前可取得的省份对象 | `game/map_data/state_regions/99_seas.txt` 中 106 个海区各有唯一省份。先从本方舰队、海战、入侵或海峡取省份，缺项可尝试按海区键移动视角、从地图标记取省份，详见[海区定位](bridge.md#sea-province)。`navigation --fleet ID --sea STATE_KEY` 在运行时标记可取时核对省份键，缺对象报告 `gap` | 逐一核 `Province.GetStateRegion.GetID`、`Province.GetID`，另记 `GetIndex`，三者不可混用。私有实验脚本：selection 编辑态扫出 89 条 SeaNodeMovementMarker，英吉利海峡已定位（`IsSelectionEditingNavalMission=1`、`WouldAdd=1`）；未读 Province 对象 |
| 首次派舰到指定海区 | 🟠 部分 | 唯一选舰、目标省份、任务、航程和补给 | `right_click_menu.gui:5782–5815` 在目标 `Province` 下枚举 `GetSelectedFleetsPotentialAndPossibleMissions`，预览 `AssignSelectedFleetsToNewMissionInRegion(NavalMissionType.Self)` 的有效性、说明和确认。尚待核定选中与勾选对命令的作用；`navigation --fleet ID --sea STATE_KEY` 只预演只勾选、只选中及两者兼有的任务候选，不提交 | 本舰队 `HasNavalMissionType`、`GetNavalMissionSeaRegions` 的成员和 `IsActiveInNavalMission` 分别核对，旁舰应不变。私有实验脚本：已定位英吉利海峡 marker 且 `WouldAdd=1`，`AssignSelectedFleetsToNewMissionInRegion` 后 163 的 `GetNumSeaRegions=0`，首次实派失败 |
| 保留原海区改令，或停止任务 | 🔵 有方案 | 当前任务、旧海区、可替代类型与改令成本 | `right_click_menu.gui:2618,2623` 旧区存在时用 `CreateNavalMissionWithPreviousArea`，停止用 `RemoveNavalMission`。无旧区转首次派舰 | 新类型与原海区集合逐项对照，停止后核 `HasNavalMission`。私有实验脚本：162 换类型后 `HasNavalMission=1`、`RemoveNavalMission`→0；`GetNumSeaRegions=0` 无原海区，未验“保留原海区” |
| 扩大、缩小或重划巡弋海区 | 🟠 部分 | 已选与已勾的舰队、当前海区集合、上限、补给、是否末区 | `map_markers.gui:289–325` 在目标 `Province` 上判新增、减区、撤销和新建，候选为 `OnSelectedFleetsRightClick`。去掉末区会取消任务（[官方 1.15.2 热修](https://store.steampowered.com/news/app/529340/view/680767470935474875)），尚缺实际控件与选舰验证 | 比较 `NavalMission.GetMaxSeaRegions` 和具体集合。末区先查 `WouldCancelSelectedFleetMissions`，再核 `HasNavalMission` 为假，旁舰任务不变。私有实验脚本：编辑海区后 selection=True 但节点数 0，无原海区可重划 |

<a id="battles"></a>
### 战况与损失

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 复盘陆战胜负、双方阵亡和负伤 | 🔵 有方案 | 战争、战役、时间、攻守双方和胜方 | `war_panel.gui:1025` 的 `War.GetEndedBattles` 取已结束战役，读 `Battle.GetWinner`。按 `battle.gui:514,517,1069,1099` 分读防守方和进攻方阵亡、负伤 | 按战役去重，分别汇总双方阵亡和负伤。对照战线变化，不用伤亡多少推算胜方 |
| 复盘海战胜负与双方损失舰船 | 🔵 有方案 | 战斗地点、攻守舰队和所属战争 | `map_markers.gui:2975` 与引擎导出的 `NavalBattle.GetWinner`、`GetAttackerLostShips`、`GetDefenderLostShips` 提供胜负和损失 | 同场战斗核对攻守方和损失舰只，另查战后舰队，区分损失、维修和调拨 |

<a id="referee"></a>
## 裁判与战报

[返回任务导航](#control-research)

新版英国单国实机样本由 Linux 经 SSH 主控，Windows 桌面运行游戏，1836 年 2 月 1 日至 3 月 1 日使用固定选票，覆盖跨州排建、月初与月中事件、拒绝条约、月档审计和战报。真实模型的四年基线来自旧版英法普同局，见[英国月报示例（1840 年 3 月）](../examples/reports/report.md)、[四年战报](../examples/reports/四年战报.jpg)和[建造力复盘](../examples/reports/建造力复盘.jpg)。两组证据分别用于核对执行流程和复盘策略。

<a id="clock"></a>
### 席位与时间

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 登记单国、关闭该国原生 AI、扫描并提交当月选票 | 🟢 实测 | 国家、日期、当前档和本席合法选项 | [开局与主控](bridge.md#ssh)中的 `init`、`scan`、`decide`、`play`。英国样本首次关 AI 后用新月档复核，再登记 | 核国家 ID、当前玩家、原生 AI 标志与本月选票。单国模式不会自动换国 |
| 暂停、恢复并推进至下月初 | 🟢 实测 | 当前日、停表状态、是否有中途待办 | [engine.py](../bridge/engine.py) 的 `advance` 设速度参数 4，按 `TimeKeeper.IsPaused` 判断是否需 `TogglePause`，月初或遇待办停表 | 月中停表查触发日和待办。跨月查下月 1 日、暂停状态和新档日期 |
| 自选游戏速度 | 🔵 有方案 | 原速度、目标档、是否暂停 | `timemanip.gui:30–70,177` 分别提供 `TimeKeeper.SetGameSpeed` 参数 0 至 4 与暂停开关。当前推进固定设 4 | 核速度档和暂停标志，续跑后检查是否被覆盖 |
| 以其他 2–4 位国家代码开局 | 🟡 已接 | 国家代码、实际存在的国家及其身份 | `setup --seat` 接受该长度，格式合法仍需和本局国家匹配 | 逐席核玩家、存档国家 ID 和选票归属，英国单例不覆盖所有代码 |
| 多国内阁同局、隔离投票及串行换席 | 🟡 已接 | 每席自己的简报、记忆与公开情报 | 新版 [`--multi`](multi-agent.md) 扩展切换席位，裁判分席派发。旧局四年记录不能证明新版流程已通过 | 每次换席确认当前玩家，逐席对照选票、AI 状态及可见信息，排查跨国串单 |
| 核对隔离档席位、国家 ID 与原生 AI 关闭集合 | 🟡 已接 | 登记席位、玩家、国家代码和名单差异 | `continuity [--save 文件]` 只读隔离文本档，输出 `ok`、`issues`、`seats`、`players`、`disabled`；不改存档、登记或记忆。发现换国、并席、多条玩家记录或名单变化时只报告，不会自动迁移旧票与记忆 | `ok=true`；异常项人工核对，正式流程仍须复核起止月档 |
| 退出托管，交回原生 AI | 🟠 部分 | 是交还非当前国家、保留其他席位，还是结束单国托管 | `right_click_menu.gui:7008–7013` 的 `Country.HandToAI` 仅主机且已离席可见。单人非铁人且无大厅时有 `PauseMenu.SwitchCountry`（`frontend/frontend_ingame_menu.gui:294–295`），`ToggleObserveCountry` 仅供已在观察者模式的人使用 | 先结束旧回合，换至保留席或结束托管。核实际玩家和完整 AI 关闭集合，按新名单重建基线后才能发票。现版未接交还流程 |

**换国或并席须单独停表。** `director.py:47–51,80–82` 会合批派发普通动作，不能靠次月检查保护同批剩余命令。发生[国家变更](#formation)时，先比主国家代码、玩家 ID 和席位名单，也可先跑 `continuity` 查 `ok` 与 `issues`；该诊断不会自动重绑或迁移旧票与记忆。`campaign.py:49–60`、`saves.py:18–27` 不接受沿用不匹配的旧名单。记忆归属也须重新核定。

**旧档能证明的范围。** 同版隔离实验中，1840 年 5、6、7 月三份存档显示非当前国家 BEL 的 `ai.enabled` 依次为 `yes → no → yes`，与历史 `disable_ai BEL`、`enable_ai BEL` 记录相符。英法普始终关闭。这只证实非当前国家的引擎开关。旧档虽标单人，`player_manager` 有两条记录，不能套用现版 `intel.py:105` 的单条假设来认定当前玩家已交还。

<a id="interrupts"></a>
### 中途停表、提醒与确认

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 月中处理本国事件或条约来函，再继续本月 | 🟢 实测 | 日期、触发原因、对象、截止期和本席选项 | [monitor.py](../bridge/monitor.py) 触发停表，由 `event` 或 `treaty` 单独投票，再 `play --resume`。英国样本有 2 月 17 日事件及奥斯曼来函 | 对照专会票据、待办移出和实际效果。原月令只发一次，最后停在下月初 |
| 汇总重要行动、警报和被隐藏的提醒 | 🟠 部分 | 分组、成员、紧迫程度及实际可办事项 | `important_actions_list.gui:46–94,171,275–286` 的 `TopFrontend.AccessImportantActions`，单项取 `ImportantAlert.GetAlert`，分组取 `GetAlerts/GetNumAlerts`。补 `AccessHiddenImportantActions/AccessAlerts/AccessHiddenAlerts` 与[来函](#proposals) | 分核总项、组员和未读数。悬停可标已读，右键可隐藏，`Alert.GetAction` 只返回文字，须回原面板查处置结果 |
| 处理通用确认窗、必勾选项或取消 | 🟠 部分 | 原动作、目标、代价、确认说明及勾选要求 | `popups.gui:198–252` 读说明和必勾框，核对 `ConfirmationWindow.CanConfirm`，再按选择走 `PopupManager.AnswerYes` 或 `AnswerNo`。`confirmation` 只读普通窗，或用 `journal_details[key].instance` 与 `buttons[name].index` 请求日志专窗，输出 `description/required/checked/checkbox_text/can_confirm` 且 `command_bound=false`；未证明窗口与原命令绑定，不勾选、不回答，窗口名不能证明原命令 | 核原对象是否按所选分支变化，其他待办是否保留。弹窗关闭只证明界面变化 |

<a id="evidence"></a>
### 月档、独立审计与战报

| 玩家操作 | 状态 | 内阁需要知道 | 裁判入口与缺口 | 结果回读 |
|---|---|---|---|---|
| 保存月初检查点并生成战报 | 🟢 实测 | 起止日期、选择理由、派发与即时结果 | 游戏生成月档，裁判留存副本及回合票据，`report` 汇总。英国样本中低地、约克郡各增一项建造部门 | 比对起止月档和战报所引票据。两项均已入队，尚未完工 |
| 对照两个月档独立审计、重建战报 | 🟢 实测 | 哪些命令可从月档证明，哪些需要当日回执 | [audit.py](../bridge/audit.py) 由 `verify` 按需运行，独立于推进循环。生成 `save-audit.json` 后用 `report` 重建 | 按国和动作逐条核对前后字段。月内已消失的对象还需即时回执。无法归因的变化保留待核 |

<a id="workshop"></a>
## 工坊实读与鸣谢

**已查本地实现。** [GORA UI+](https://steamcommunity.com/sharedfiles/filedetails/?id=3724865565) 的 `0_gora_decree_map_list_panel.gui` 直接按州颁撤法令，拉拢面板则需补全报价参数。[Eloquent Treaties](https://steamcommunity.com/sharedfiles/filedetails/?id=3513520927) 的 `treaty_panel.gui` 可借鉴左右缔约方展示，不能据此推断主动发约已通。[Community Mod Framework](https://steamcommunity.com/sharedfiles/filedetails/?id=3385002128) 的 `gui/com_journal_injects/` 可参考如何分区注入日志控件。其 `gui/00_com_topfrontend.gui` 保留原版顶栏右键拒绝的行为，[兼容日月河山的RA](https://steamcommunity.com/sharedfiles/filedetails/?id=3470660450) 的同名文件第 525–526 行改用 `CloseProposal`。后者元数据未声明支持版本，判断来函操作要看实际绑定。

**以下作品已核对下载版脚本，未加载模组。** 路径相对各模组的 `common/`。这些做法可用于设计简报和回读，操作仍由本国内阁逐项决定。

- **战线派遣。** NightChaser 的 [Victoria 3 Automated Warfare](https://steamcommunity.com/sharedfiles/filedetails/?id=3840648811) 用 `deploy_to_front` 派军，后续按军团状态复查。可借鉴在途检查，仍须按军团和目标战线 ID 核验。by天草 的 [Command Subject Armies](https://steamcommunity.com/sharedfiles/filedetails/?id=3775175102) 跨作用域保存战线，但新增的宗主国协定还会让附属国参战并动员军队。两者都不能证明原版玩家可对指定战线直接下令。详见[派遣源码与验证步骤](bridge.md#front-research)。
- **改善关系。** zzzwww 的 [Auto-Diplomacy And Advanced Subject Management](https://steamcommunity.com/sharedfiles/filedetails/?id=3432933121) 先检查哪些改善关系行动该停，再按影响力余量筛选新目标。排序以威望为基础，给附属国、同集团成员和有特定条约的国家加权（`scripted_effects/zw_adnasm_effects_auto_dipl.txt:1–128,134–232`）。可在简报里列出影响力预留和条约依据。现有 `improve` / `stop_improve` 只对指定国家启停改善关系。
- **将领缺额。** zzzwww 的 [Auto-Recruit & One-Click Recruit Commanders](https://steamcommunity.com/sharedfiles/filedetails/?id=3279201462) 每周检查，本国已承诺参与外交博弈时跳过自动招募和调任（`journal_entries/zw_recruit_generals_je.txt:49–59`）。可借鉴它为缺将陆军查找空闲、未分配将领的筛选方式。找不到人时脚本会用 `create_character` 生成将领，再用 `transfer_to_formation` 调入（`scripted_effects/zw_recruit_generals_effects.txt:1–46`）。这条路径绕过原版招募面板。现有 `assign` / `promote` 仅调任或晋升已有将领，均待实机验证。

**仅据作者介绍，未核源码。** Maxim 的 [Economic Automation](https://steamcommunity.com/sharedfiles/filedetails/?id=3759272716) 提供了一个复查时机。新建筑完工后，可提醒内阁重新评估补贴。

完整作者名单、作品链接和参考范围见[社区鸣谢](../README.md#社区鸣谢)。
