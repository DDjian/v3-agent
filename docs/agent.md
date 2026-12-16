# 内阁、模型与战报

## 接口配置

运行 `decide`、`event`、`treaty` 或 `run` 时，在终端配置以下环境变量：

| 变量 | 说明 |
|---|---|
| `V3_API_URL` | 完整接口地址，如 `https://api.openai.com/v1/responses` 或 `https://api.openai.com/v1/chat/completions`。支持局域网 `http://` 地址。 |
| `V3_API_MODEL` | 模型标识，需支持 JSON 文本输出。 |
| `V3_API_KEY` | 接口密钥。 |
| `V3_API_FORMAT` | 可选。路径以 `/chat/completions` 结尾时自动识别为 `chat`，其余默认 `responses`，也可显式设为 `chat` 或 `responses`。 |

使用 [Linux SSH 主控](bridge.md#ssh) 时，只需在 Linux 端设置环境变量：

```bash
read -rp 'API 完整地址 ' V3_API_URL
read -rp '模型标识 ' V3_API_MODEL
read -rsp 'API 密钥 ' V3_API_KEY && printf '\n'
export V3_API_URL V3_API_MODEL V3_API_KEY
```

[客户端](../coach/responses.py)使用 Python 标准库非流式请求，支持 Responses（`store=false`）与 Chat Completions 接口，沿用系统代理，429/5xx 自动退避重试。

## 决策与记忆

- **单次全量决策**：[简报模块](../coach/briefing.py)每回合一次将本国完整面板、公开情报与本期全部可选动作编号（`actions`）提交给内阁，内阁根据[通用国策](../coach/profiles/mandate.md)与国家角色返回 `picks` 及发言、理由、观察点与策略。英、法、普已有[专属角色](../coach/profiles/)，其他国家使用通用内阁角色。
- **不限下单数量**：月令没有数量上限，支持同月跨州排建、在 `picks` 中重复同一个 `build` 编号排建多级、同月切换多处生产方式及同商品进出口关税并设；非 `build` 编号每项至多选一次，本月到期的单件事件须选择或显式允许到期。标有 `separate_review` 的同键行转交专会。
- **月中专会**：监控识别新事件或条约草案后，只向当事国投递对应票面（`event_only` 或 `treaty_only`），每张票只选该票 `actions` 中的一项。编号可能不从 1 开始。答复后重查待办，逐件办完才续走。[同键事件和不同发件国的条约草案](bridge.md#inbox-research)已接入，正式月令入口尚待实测。无法唯一定位时停表，其他外交来函尚未接入。
- **连续记忆**：[记忆模块](../coach/memory.py)自动汇总近 6 个已完成回合（有 `result.json`）的本国指标、策略与政策变化，并按国家严格隔离。国家 ID 或登记席位不符时禁止沿用旧票和历史记忆。[席位诊断](bridge.md#controls)、`queue.json`、`observed.json` 仅供裁判核对，不发给内阁。

<a id="cabinet-api"></a>
## 内阁 API：合法包 → 地名 → 策略 → 月令

`python v3.py scan` 会把本席的合法包写到 `runtime/rounds/<回合>/<TAG>.json`；`actions` 是当期唯一下令菜单，不必自己记编号。下面 API 都只读这份包。

### 简报自动带入：atlas 和 strategy_notes

`coach.briefing.decision_view(packet, history)` 是 `coach.decide` 提交给模型的载荷。普通月令在 `brief` / `cabinet_memory` / `plan` / `limits` 之外自动多两块：

- `atlas`：`kind -> 代号 -> [名称, 现代参照, 历史背景]`，只收筛选后 `brief` 里出现的国家、州、海。
- `strategy_notes`：每个可见动作组一条提示，另可有 `one_level`、`shortages`；数字只取自本期简报。

`event_only` / `treaty_only` 专会不附 `atlas`，`strategy_notes` 只给对应的一句专会提示。两块都是给模型的思考提示，不是硬规则；`modern` 与 `context` 不代表 1836 年主权或本局状态，当前归属和可做动作只看本期 `brief` / `actions`。文案以最新 [coach/strategy.py](../coach/strategy.py) 为准。

### 按中文、英文认地点

`coach.atlas.lookup(query, kind=None)` 按代号、中文名、英文名或别名精确匹配，返回全部候选；没匹配返回 `[]`，重名时全列（不默认取第一条）。`kind` 可为 `country` / `state` / `sea`，`STATE_` 前缀只查 state/sea。

```python
import json
from coach.atlas import glossary, lookup

lookup("YORKSHIRE", "state")[0]["key"]    # 'YORKSHIRE'
lookup("约克郡", "state")[0]["name"]      # '约克郡'
lookup("低地")                            # LOWLANDS 与 FRENCH_LOW_COUNTRIES 两条
packet = json.loads(open("examples/1840-03-GBR/GBR.json", encoding="utf-8").read())
glossary(packet)                          # 仅本期包内出现的 country / state / sea 记录
```

`modern` 是今天的参照，`context` 是历史背景，都不能替代游戏现状：`PRU` 的参照跨今德国北部、波兰西部和加里宁格勒，但 1836 年并没有今天的德国国界；`LOWLANDS` 是“苏格兰低地”，不是“低地国家”；`lookup("直布罗陀")` 只落到州 `UPPER_ANDALUSIA` 的港口锚点，不等于整个州；`INDIAN_OCEAN_TERRITORY` 是跨西印度洋诸岛的游戏州地区。主权、州主和可选动作永远读本期 `brief` / `actions`。

### 查操作、拼 decision 和 orders

`coach.cabinet.Cabinet(packet)` 只读一个合法包，给出与 `coach.decide` 相同的可见编号检查，并生成 `v3.py play` 接受的 decision。`find` 找不到或匹配多条都抛 `CabinetLookupError`（附候选），不猜。

```python
import json
from pathlib import Path

from coach.cabinet import Cabinet

round_dir = Path("examples/1840-03-GBR")   # 真局换成本轮 scan 的 Path("runtime/rounds/<回合>")
packet = json.loads((round_dir / "GBR.json").read_text(encoding="utf-8"))
c = Cabinet(packet)

c.summary()                            # 动作数、kind/topic 统计
c.search("食品厂", kind="build")        # 搜中文、英文、原始参数和编号
c.explain(42)                           # 解释一个编号（公共样例）
c.build("食品厂", "苏格兰低地")          # 按中文名取唯一编号，样例里也是 42

picks = [c.build("食品厂", "苏格兰低地")]  # 只选明确意图的食品厂（样例 42），不捎带 309 组阁
decision = c.decision(picks, line="本月在苏格兰低地续建食品厂。", why="…", watch="…", strategy="…")
out = Path("preview/cabinet-walkthrough")  # 真局写到 round_dir
out.mkdir(parents=True, exist_ok=True)
(out / "GBR.decision.json").write_text(
    json.dumps(decision, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(out / "orders.json").write_text(
    json.dumps({"turn": round_dir.name, "picks": {decision["seat"]: decision["picks"]}},
               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
```

```bash
python v3.py play
```

`decision` 含 `seat/date/provided_ids/picks/chosen/line/why/watch/strategy`，`chosen` 是包内原动作数组。`orders.json` 的 `turn` 必须是回合目录名；多国时每席各写一份 `<TAG>.decision.json`，再把各席 picks 放进同一份 `orders.picks`。`Cabinet` 只做可见编号检查，隐藏互斥组仍由 `bridge/referee.py` 在 `play` 时复核——本地 `check()` 通过不等于能提交。

命令行不手写编号也可用 `build` / `improve` / `research` / `find` 先拿编号，`decide` 打印或写 JSON：

```bash
python -m coach.cabinet examples/1840-03-GBR/GBR.json summary
python -m coach.cabinet examples/1840-03-GBR/GBR.json search 食品厂 --kind build
python -m coach.cabinet examples/1840-03-GBR/GBR.json explain 42
python -m coach.cabinet examples/1840-03-GBR/GBR.json build 食品厂 苏格兰低地
python -m coach.cabinet examples/1840-03-GBR/GBR.json find build building=食品厂 state=苏格兰低地
python -m coach.cabinet examples/1840-03-GBR/GBR.json decide 42 --line "…" --why "…" --watch "…" --strategy "…" --out preview/cabinet-walkthrough/GBR.decision.json
```

上面代码以公开样例跑通，落盘在 `preview/cabinet-walkthrough`。公开样例票只对应 `examples/1840-03-GBR`，不能复制进实局；实局要先运行 `python v3.py scan` 取得当期包，把 `round_dir` 指向 `runtime/rounds/<回合>` 重走同一流程，decision 与 orders 写回该回合目录后由裁判运行 `python v3.py play`。`python -m coach.cabinet ... decide` 只生成 decision，不写 `orders.json`，要按上面的字典由调用方或示例另写。可直接跑 `python -B examples/cabinet_walkthrough.py --out preview/cabinet-walkthrough` 看完整流程：只用同仓公开的 `examples/1840-03-GBR/GBR.json` 样例包，不读游戏、不联网，也不是实机结果。

示例终端输出（节选）：

```text
packet: seat=GBR date=1840.3.1 actions=2
atlas country GBR: 大不列颠 | 今英国（大不列颠及北爱尔兰联合王国）
atlas 苏格兰低地: LOWLANDS = 苏格兰低地 | 今苏格兰中部偏南，格拉斯哥、爱丁堡一带
strategy industry: 产业：build 末项是既有建筑每级利润参考（levels 为 0 是新建），不是保证收益；结合 regions 失业、market_orders 的[单价,买单,卖单,短缺标记]与原料供给再扩产。下月复查 site_jobs 实际就业、利润参考与短缺。
action 42 : 排建苏格兰低地的食品厂（现有 4 级，每级参考利润 807）
picks: {'GBR': [42]}
```

### 策略提示里的扩建与约束

`strategy_notes['construction']` 把 `capacity`、`unused`、`queue_weeks` 与 `regions` 的[基建余量, 市场接入%, 失业]放在一起；`one_level` 列出每级新增建造力、满负荷投入和按时价材料。扩建建造部门的好处是直接加建造力、缩短排队周数；是否值得先对照 `construction.one_level` 的“材料费 / 新增建造力”、`unused`、`queue_weeks`、`weeklyDiff` 和 `market_orders`，不必等积压持续才扩——提前为后续项目预留建造能力也是合理策略，缺铁煤木先补原料或换 PM。`shortages` 只在有 `industry_signals` 时出现。提示不硬性排序，下月要复查；细节见[建设调研](#industry-research)。

### 已有实测的样本边界

以下来自前轮英国局和 1837.1.2 同日换国/来函的**私有实验脚本**，不是正式月令，也不是本轮 `coach.*` 代码的实机结果：

- 陆军海运：1836.5.6 从规划器选 149→6 号印度洋领地前线，9.20 `GetCurrentFront` 回读 current=target=6（到达）；同日改派 10 号上安达卢西亚，10.1 仍在途。153→8 号卡纳提克未到（战线中途消失）。到达只认 `GetCurrentFront`，发令或 `IsTraveling` 不算。
- 殖民：1837.1.2 的 `STATE_FIJI` 原版确认窗同意后新增州 `IsGrowingColony=1`、`IsBeingColonized=0`（进度 14286）；`TogglePauseColonization` 暂停 → `IsColonizationPaused=1` 且进度 -1，恢复 14286。产品 `pause_colony` 按 `IsBeingColonized` 筛会漏这种州。
- 海军：163 单舰“拦截”建→换→撤 0→1→0，其余舰队不变；曾无 ID guard 误赋 9 舰队后逐支清回。`GetNumSeaRegions=0`，首次派海区失败（nsea 仍 0）：建了任务不等于派到海区。
- 同键事件：`victoria.1` 4 件并存时先选 position=4 仍 4→0（多窗误选）；未预开窗时 2→1 仅部分成功，正式 referee 仍用 `separate_review` 拦。
- 条约来函：1837.1.2 同日英国收到 4 封待答草案（3 封调试遗留，1 封 USA 经原版面板 `InformationPanelBar.OpenTreatyDraftPanelForNewDraft` → `TreatyDraft.AddArticle` → `Execute(TreatyDraft.SendProposal)` 发出，英国待答 3→4）。逐封 `Treaty.DeclineTreatyProposal` 后 4→3→2→1→0，在效条约保持 7、待答事件保持 2，结束后 `GetDraftTreaties=0`、`TopFrontend.AccessProposals=0`。仅覆盖单条款的逐封拒绝（#177 部分），未测接受、人情、强制/威胁或复杂条款，也未用 `create_treaty` 绕过。
- 同日换国：`tag` 往返 GBR→CHI→BRZ→HAI→JAP→PRU→GBR（1837.1.2，未推月）；`GetPlayer.GetTagName/GetIDString/GetNameNoFormatting` 三层可区分。大清「取消鸦片禁令」↔「禁止鸦片贸易」原版按钮往返；巴西「选择性执行禁令」点击生效；海地「单方面取消债务」点击后日志按钮消失。仅证明这些分支（#113/#134/#139/#143 部分）。
- 同日建造：`arms_industry` 与 `naval_fortification` 实入队并撤销恢复；兵营 5927 的 `pmg_training` 用 `ProductionMethod.GetSwitch(Building.Self)` 切到 `pm_no_organization` 再切回 `pm_general_training`，最终六行集合相等但返回顺序不同（`RESTORED False`）；临时队项 `MoveUp` 3→1、`MoveDown` 回 3；`Country.PauseConstruction/ResumeConstruction`、`Building.PauseConstructionOutput/ResumeConstructionOutput`、`Building.ToggleAutoExpandOn/Off`、`ConstructionQueueElement.CancelConstruction` 均当日往返。

### 裁判专用海运实验 API

[bridge/deployment.py](../bridge/deployment.py) 的 `Deployment(bridge, tag, date)` 只用于裁判侧海运实验，**未接入月令**，`v3.py` 没有对应命令，单测使用脚本化回读：`discover()` 读军团/舰队/战线；`status(army, front=None)` 给 `verdict` 和 `arrived`（只认 `GetCurrentFront == front`）；`preview(...)` 走完选舰队后关闭、不执行 `StartTransport`；`commit(...)` 是唯一会 `Execute(TransportPlannerPopup.StartTransport)` 的方法。本轮只有离线测试，不能写进 `decision.json`。

## 战报查看

执行 `python v3.py demo --out preview` 可生成基于[英国历史摘录](../examples/1840-03-GBR/excerpt.json)的示例战报 `preview/report.md`。

正式对局中，每月结束后会在 `runtime/reports/<回合>/report.md` 自动生成战报；若对某月运行过 `python v3.py verify` 补全存档审计，可用 `python v3.py report <回合目录> --out <输出目录>` 重建含核验细节的战报。能力范围见[支持能力清单](capabilities.md)。

同日同席同键的事件按专会票号展示。即时出队与月末效果分开核，不能逐票归因时保留待核。条约回执另记其余草案是否保留。`terms_check=matched` 只说明当场比对结果，持续履行仍待核。`pending_immediate_effects` 表示一次性后果未核实，混合约还需跟踪持续部分。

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
