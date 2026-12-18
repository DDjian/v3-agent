# 游戏桥与裁判

[Windows 快速开始](../README.md) · [Linux 主控](#ssh) · [内阁 API](agent.md#cabinet-api) · [多国模式](multi-agent.md) · [诊断与预演](#controls) · [插件注册契约](#controls-registry) · [战线调研](#front-research) · [海区](#sea-province) · [事件和来函](#inbox-research) · [确认窗](#confirmation-research)

## Windows 桌面开局

退出游戏后，在 Windows 桌面 PowerShell 进入仓库目录：

```powershell
python -B v3.py demo --out preview
python -B v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python -B v3.py start
```

- `setup` 从游戏安装目录提取表与本地化索引，在 `runtime/` 建立隔离的运行配置与模组。多局可统一传入 `--runtime` 使用不同目录。
- `start` 在桌面会话启动游戏并启用脚本桥；确认游戏已加载 Astra Cabinet。
- 新建简体中文、单机、非铁人局，开启本地每月自动保存。在月初 1 日暂停，于隔离配置的 `save games` 中另存未压缩文本档 `opening.v3`。

```powershell
python -B v3.py init --save opening.v3
```

`init` 登记席位并关闭所登记国家的原生 AI，不推进日期。若首次登记要求关闭 AI 后重新存档，保持暂停，在游戏内同日另存一个新档后再登记。

## 回合推进与边界

日常连续跑局：

```powershell
python -B v3.py run --months 1
```

`run` 自动完成扫描、模型投票、派发与跨月停表。分步使用时：

```powershell
python -B v3.py scan
python -B v3.py decide
python -B v3.py play
```

1. `scan` 读取实时面板与菜单，写出 `runtime/rounds/<回合>/<TAG>.json`。每席一份，包含本席状态、游戏内公开信息和当期可见动作。
2. `decide` 或外部 [Cabinet API](agent.md#cabinet-api) 只能从当期 `actions` 返回整数编号，生成 `<TAG>.decision.json` 和 `orders.json`。
3. `play` 校验日期、席位、编号、同帧互斥与到期事件，再串行派发。月中事件或条约来函会停表；处理对应专会后以 `play --resume` 续跑。

模型的权限边界很窄：只能返回现有编号，不能提供国家标签、游戏对象、脚本原文或任意命令。存档、桥对象、隐藏冲突组和实际执行只留在裁判侧。`director.dispatch_orders()` 在写入 `submitted.json` 之前完成校验，派发后由独立回读或月档核验确认结果。

推进期间不要手动走时、切国或读档。若出现 `issued.json` 而无 `receipt.json`，先停表核对待办、派发记录和现场效果，不重发原票。

<a id="controls"></a>
## 诊断与只读预演

三个命令都向标准输出返回 JSON，并在 `--runtime` 指定的隔离目录工作。它们本身不提交军令，也不能代替执行后的状态回读。

| 命令 | 用途 | 实机检查 |
|---|---|---|
| `python -B v3.py continuity` | 检查登记席位、国家 ID 与原生 AI 关闭状态 | 不要求游戏运行，不改存档 |
| `python -B v3.py navigation` | 读取编制、舰队、战线与可选路线，报告 `restored` | `--army ID [--front ID]`、`--fleet ID --sea KEY`、`--planner` 只做预演 |
| `python -B v3.py confirmation` | 读取当前确认窗、必选框与命令绑定 | 日志专窗需同时提供 `--journal`、`--instance`、`--index`、`--name`；绑定不明时不回答 |

`navigation` 的“选中”与“勾选”分开核验。`--planner` 只读取已经打开的海运规划器，不凭同名标题推断战线 ID。`confirmation` 只有在命令、窗口实例和目标仍匹配时才可进入回答步骤；说明相同不足以证明绑定。

## 存档、审计与战报

每月完成后会生成：

- `runtime/evidence/`：月初隔离存档副本；
- `runtime/rounds/<回合>/`：每席包、选票、派发回执、专会票据与回读摘要；
- `runtime/reports/<回合>/report.md`：默认战报。

按需补做逐项存档审计并重建报告：

```powershell
python -B v3.py verify
python -B v3.py report ".\runtime\rounds\<回合>" --out ".\runtime\reports\<回合>"
```

`verified=true` 只表示本次回读确认了对应事实。“命令已点击”“对象已创建”或“存档日期已推进”都不能替代结果核验。

宗主与附属行动须按行动类型、本席和对象重新取 `GetCountryDiplomaticAction`。例如英国免除东印度公司兵役后，双方的 `IsActivePact` 由假变真；换席请求支持政权后，`GetDesc(DiplomaticAction.ExecuteAction)` 显示提议等待回应。后者只证明请求已送出。菜单里的其他行动也可能同时消失，不能据此判定请求获批。

公司菜单分别给出 `slots`（已用、上限、空位）、`available`（当前可成立）和 `established`（已成立，含 `can_disband`）。英国两家公司均持有国家，不能解散。美国解散克兰普造船厂后，已用槽位从 1 降为 0，重扫才出现 7 个可成立选项。成立田纳西农业行会后，槽位回到 1，按公司键重读到新公司。调用标记只证明命令已经发出，这一局没有观察到单独的排队期。

事件用 `ToString_int32(Event.GetState.GetID)` 读取州号。登陆先读 `War.GetInvasions` 主行，再在每支陆军和舰队的上下文下读防御资格，按战争对账。release3 英国包中两件普通事件均读到州号 5，三场战争的登陆数与明细逐项一致（0、1、1）；两类旧报错均无新增。

选州博弈从 `State.GetPotentialDiploPlays` 锁定州和类型。1.15.3 确认窗不提供目标州 ID，普通确认也可能只送出索求。两张带州博弈票显式走 `ToggleForceDiplomaticPlay` 再 `ConfirmAction`，按双方、博弈类型和新增要求中的目标州核对。`CanAddWarGoal` 只决定能否开面板，`AccessShownWarGoalTypes` 决定有无可选类型，选定类型后才能读 `AccessShownWarGoals`。追加目标按前后对象数量做差分，既有同名目标不算新增。选州外交要按双方重读所选州；以领土变化验证交换时，两边都要转到对方名下。

release3 在奥地利对奥斯曼的征服博弈中重读到新主目标多布罗加 17。`m7wt_play` 记录双方、日期、博弈类型、升级值、阶段、是否发起方或目标方、是否能追加。该局开场升级 0，`m7wt_count=7`。转让属国与羞辱分别出现“计数 0 却读到 3/2 行”，此时必须判为读取不全。复读征服草案时游戏异常退出，未下达追加命令。遇到无应答应先确认进程状态，不得重发。

本机 release3fix 尚未上机。读取战争目标时，只有 `HoldsArticle` 且条款要求对应输入才读取州号或商品键，避免为普通征服目标创建空的 `ArticleDraft` 子上下文。新行只保留标识，兼容旧行；缺失或重复的条款、州或商品行不能用于差分。追加面板延后到明细回调后再取总数，读行和执行均校验目标类型。这些调整已离线验证，崩溃原因未定。

带参条约按 `stage` 区分结果：`draft-read` 表示在草案中读到所选参数，`called-unverified` 表示已调用发送但没有独立回执，`proposed` 需要匹配的新增提议，`in_force` 需要匹配的新增有效条约。单看 `GetDraftTreaties` 新增一行不能判定对方已收到或已同意。`quantity_milli` 为千分之一单位，不能与滑条上的整数直接比较。

M7 正式英国包列出 279 个可签约对象，每个对象又要逐条款、逐商品开窗。常规扫描只列对象；在采集进程中设置 `V3_TREATY_TARGETS`（逗号分隔国家代码，`*` 为全部）展开参数。已存在双方草案时跳过。`V3_STATE_ACTIONS=1` 才读取 `Country.GetAllGeneralDiploActions`。每国选州行和跳过行之和必须等于原生列表长度。用 `IsValid(DiplomaticAction.ExecuteAction)` 校验命令，`ExecuteWithConfirmation` 只打开选州窗。各分支独立读取，失败记入 `own.m7_diplomacy.errors`。

原版带参条款先打开 `ToggleArticleTypeInput`，输入完整后才检查 `CanIncludeArticleDraft`。无参条款的 `CanIncludeArticleType=false` 不能判定州或金额不可选。商品要先 `SetGood` 再核数量范围；滑条和文本框回调读取控件自身的值。脚本用 `SetQuantity` 输入可编辑数量。`AddArticleDraft` 后从已选列表的 `ArticleDraft` 重新核对条款、双方、州或商品及实际数量，匹配才执行 `SendProposal`。发出后按提议或生效条约内的 `Article` 校验，已有同名提议不计入增量。

采集时，事件队列、确认窗和监视器统一按十进制州 ID 匹配，无州为 `-`。登陆明细由 `War.GetInvasions` 读取。`can_defend_army`、`can_defend_fleet` 各表示本席至少一支相应编制可防御该次登陆。核对 `own.military_controls.wars[].invasions` 与 `own.military_controls.invasions` 时按战争分别计数，防止缺行被当作没有登陆。

<a id="controls-registry"></a>
## `controls` 插件注册契约

扩展操作统一进入 [`bridge/controls.py`](../bridge/controls.py) 的注册器。注册器按 `GROUPS` 顺序加载 15 个 `<group>_controls.py` 模块。`operations` 处理编制和登陆，`military` 保留舰队任务海区，`m7_diplomacy` 处理带参数的外交操作。

注册器在导入时检查模块是否存在。未写的模块会被跳过，已存在模块的导入错误不会被吞掉；因此新组应先在自己的模块里通过测试，再让 `GROUPS` 发现它。

每个组模块导出四项契约：

```python
from collections.abc import Hashable

KINDS: set[str] | frozenset[str]

def scan(bridge, turn, seat) -> None: ...

def execute(bridge, tag, date, action) -> dict: ...

def group(action) -> Hashable | None: ...
```

### `KINDS`

`KINDS` 是该模块拥有的操作类型集合。注册器会把全部扩展模块并成总集合供 `controls.is_custom(kind)` 判断：

- `scan()` 只允许追加 `KINDS` 内的动作；
- `execute()` 必须能处理 `KINDS` 内的每一个类型；
- 一个 `kind` 只归属一个模块，避免“扫描由 A 给出、执行被 B 抢先处理”；
- 新增 `kind` 时同步补充 `coach/cabinet.py` 的字段映射、显示文案与测试，才能让 `Cabinet.find()`、`explain()` 和中文检索同样可用。

当前 130 个插件类型分布为：domestic 20、military 42、operations 4、m7_diplomacy 10、foreign 14、civic 11、m4 14、war 5、diplomacy 4、command 1、formation 1、objective 1、play 1、screen 1、wargoal 1。

### `scan(bridge, turn, seat)`

`scan` 在裁判侧收集完核心菜单后由 `director.collect()` 调用。它必须原地修改：

- `seat.choices`：追加 `bridge.actions.Action(kind, args_tuple)`；
- `seat.status`：写入本模块给模型看的当期状态与摘要。

要求：

1. **只读游戏状态**：不能在这里点击、执行或修改游戏状态；只允许通过桥读取并解析结果。
2. **只列当前可执行项**：每个动作都要带执行前身份校验；不能根据历史列表、同名文本或固定 ID 猜选项。
3. **绑定席与日期**：读取按 `seat.tag` 与 `turn.date` 加门，防止换席或跨日污染。
4. **参数可重现**：`args` 保存稳定 ID、枚举值或扫描得到的纯值，不保存展示名作为唯一身份；`Action.args` 必须是 tuple。
5. **不制造重复项**：相同 `kind` 与 `args` 不能重复追加。全部模块扫描完成后，注册器会检查 `seat.choices` 无重复，发现歧义直接抛错。
6. **状态可序列化**：`seat.status` 只放 JSON 可序列化的摘要，不把私有对象或不可见字段塞进包。

### `execute(bridge, tag, date, action)`

`director.dispatch_orders()` 在票面校验通过后调用 `controls.execute()`。`action` 是 `bridge.actions.Action`，带有 `action.kind` 与 `action.args`。

执行器必须：

1. **再次核对身份**：重新校验日期、席位、目标存在性、当前状态与 `IsValid`。对象已消失或目标变化时，不发原命令。
2. **避免重复下令**：执行前检查条件，执行后记录调用回执。需要确认窗时，确认窗必须与同一条命令、同一目标和同一说明绑定。
3. **返回可序列化字典**：裁判读取 `called` 和 `verified`，并自动记录 `kind`、`args` 和票序。建议附上 `before`、`after` 等回读证据。
4. **区分三类结果**：
   - `called=true`：观察到原生执行成功标记；
   - `verified=true`：读出目标状态确实改变；
   - `called=false` / `verified=false` / `verified=None`：未调用、回读不符或暂时无法判定。

`director` 把 `called` 与 `verified` 写入 `dispatch.json` 和 `<TAG>.controls.json`。当前只有返回 `ready` 字段的 `deploy_preview` 和返回非空 `verdict` 的 `deploy_status` 会跳过缺回执告警。新增只读动作若返回 `called=false`，需在 `dispatch_orders()` 中明确如何识别其回执，并补测试。

示例返回：

```python
return {
    "kind": "my_action",
    "called": called,
    "verified": verified,
    "before": {"enabled": before},
    "after": {"enabled": after},
}
```

### `group(action)`

`group()` 定义**同一帧内物理互斥**的冲突键：

- 返回可哈希、稳定的键（如 `("my_action", target_id)`），会让同一批准票中的两个动作在 `referee.Seat.select()` 被拒绝；
- 返回 `None` 表示该动作可以与其他动作共存（例如只读查询）；
- 键必须包含目标 ID，不能用展示名；不同目标不应误用同一个键；
- 同一个动作的“只读预演”和“正式提交”若共享目标且不能同票选择，应返回同一键。

`group()` 不负责执行顺序或事务回滚；它只阻止同一帧中会互相覆盖的命令。

### 最小模块骨架

以下文件只有接入结构，不能直接当作可运行插件；`scan` 和 `execute` 需补上本游戏的读取、门控与回读函数：

```python
"""bridge/example_controls.py — 需把 example 加入 GROUPS 才会被加载。"""

from .actions import Action

KINDS = frozenset({"example_action"})


def scan(bridge, turn, seat):
    # 读取当前席状态，只追加本席当前合法动作
    if can_example(bridge, seat.tag, turn.date):
        seat.choices.append(Action("example_action", ("target-1",)))
        seat.status["example_control"] = {"available": 1}


def execute(bridge, tag, date, action):
    # 重新核对目标身份，发出一次原生命令，再读回结果
    before = read_example(bridge, tag, date, action.args[0])
    called = issue_once(bridge, tag, date, action.args[0])
    after = read_example(bridge, tag, date, action.args[0])
    return {
        "kind": action.kind,
        "called": called,
        "verified": called and before != after,
        "before": before,
        "after": after,
    }


def group(action):
    return ("example_action", action.args[0]) if action.args else None
```

### 接入检查清单

- [ ] `KINDS` 覆盖本模块 `scan()` 会产生的全部类型，且 `execute()` 能处理每个类型；
- [ ] 不与其他模块重复拥有同一个 `kind`；
- [ ] `scan()` 只读、按席与日期加门、只输出当前合法项；
- [ ] `execute()` 重查目标、最多执行一次、真实回读并返回 `called` / `verified`；
- [ ] `group()` 只挡同一帧冲突，目标键使用数值或稳定 ID；
- [ ] 同步 `Cabinet` 字段和文案，并补充离线单测与 `Action.group()` 冲突测试。

<a id="ssh"></a>
## 可选：Linux 主控 + Windows 游戏端

两端保持同一版本代码与 Python 3.12。游戏端开放 OpenSSH，主控端可用 `ssh game-host` 免密登录；如安装目录或解释器不在默认位置，可设置 `V3_REMOTE_DIR`、`V3_REMOTE_PYTHON`。

1. 在主控端初始化：`python3 -B v3.py --ssh game-host setup --game 'D:\Games\Victoria 3' --seat GBR`
2. 在 Windows 桌面启动游戏：`python -B v3.py start`
3. 在主控端执行：`python3 -B v3.py --ssh game-host init --save opening.v3 && python3 -B v3.py --ssh game-host run --months 1`

每条远程命令只建立一次 `ssh -T` 连接；游戏桥和存档留在游戏端，模型请求在主控端发出。游戏窗口必须在桌面交互会话启动，不能从纯远程会话直接拉起。

<a id="front-research"></a>
## 战线派遣调研（1.15.3，已接预演与派遣）

`deploy_preview`、`deploy_front` 与 `deploy_status` 已接入当期菜单，由裁判复核日期、席位、军团、战线和运输舰队后执行。1839.1.1 英国局的 5 票实机闭环同时选择了不同军团的预演与正式转派：两项各自执行，正式转派经独立回读进入在途。同一 `army_id` 的预演与正式转派共享冲突组，不能同票；不同军团可以同票。第 7 陆军也从印度洋领地抵达西印度群岛前线并被回读确认，返程状态已上船。到达只认目标战线的 `GetCurrentFront`，发令或 `IsTraveling` 只证明已指派或在途。

### 原版提供了哪些入口

下列 `gui/`、`map_data/` 和 `common/` 路径相对游戏的 `game/`，类型表和效果表来自同版引擎导出。

- **玩家命令。** `gui/outliner_pinnable_types.gui:799–807` 用 `MilitaryFormation.Select` 选中编制。导出表 `data_types_uncategorized.txt:54758,57032` 还列出配对的 `Deselect`，二者都返回 `void`，要另读选择结果。`gui/map_markers.gui:3605,3668–3689` 从 `FrontMovementMarker.GetFront` 取得战线，直达分支执行 `Front.GetDeploySelectedFormationsCommand`，需海运则打开运输规划器。命令消费全局选中的编制。类型表未见从 `Front` 反查该标记的方法。
- **脚本效果。** `docs/effects.log:1227–1232,5912–5916` 列出战争下的 `every_scope_front` 和军团作用域的 `deploy_to_front`，后者接受战线及可选的扎营省份。下面两个工坊模组都有直接传战线作用域的调用。能否从 GUI 传入指定战线、效果是否遵守玩家通行与海运条件，仍待实测。
- **原生 AI 的取舍。** `common/defines/00_ai.txt:597–639` 给出本方战线和无人防守地点的权重（各 ×2）、调动收益随行程下降的系数（每天 0.02），以及补给路线和运输舰队失败的记忆期（30、7 天）。可把缺兵、在途、行程和运输代价交给内阁比较。权重不决定玩家命令是否合法，文件也未给出完整选兵算法。

### 不靠地图标记，能走到哪一步

**取军团与列表。** 从本席 `Country.GetMilitaryFormationsArmy/GetMilitaryFormationsFleet` 直接用行内对象，重新扫描时复核 `GetCountry/GetIDString/IsValid`。将领的 `Character.GetMilitaryFormation` 或舰船的 `Ship.GetFleet` 也能指向编制，但调任后可能已换对象。未找到按军团 ID 直接取对象的全局函数。

原版 `gui/ingame_hud.gui:63,107–109,145–146` 挂载目的地、战略目标和战线列表。`MapListPanelManager` 能查当前交互和可见性，未见从管理器取当前面板的方法。需在对应面板内按 `MapListPanel.AccessValidOptions/AccessFailedOptions/AccessInvalidOptions` 分别计数并查目标。没有面板、列表空、目标无效三种情况要分开。屏上可见行可能只是部分选项（`gui/map_list_panel.gui:632,661–717,3460–3469,3588–3660`）。

战线对象本身已能给出派遣命令，列表负责核路线。`GetDestinationData` 与 `GetMilitaryFormationData` 返回同类型，原版却分别取补给船变化与行程。按 `localization/english/interfaces_l_english.yml:10340–10346`，先看 `CanTravelTo`，为真才读天数，否则按 `RequiresNavalTransport` 分海运和无路。保留两项原值，有矛盾时暂停核对。列表行 `OnClick` 可能直接下令，不用来探路。

**驻地和归属。** 总部未导出独立 ID。先看所属国、战略区、陆海及临时标志，再对照 `Hq.GetStates`，在同一上下文用 `MilitaryFormation.IsCurrentHQ/IsTargetHQ` 核对对象。候选来源有军团的常驻、当前和目标总部、`Building.GetHQ` 或目的地行。`CanStation/OnStationClicked` 改驻扎，`OnRehomeClicked` 改常驻归属，驻到同一总部不能证明到了某个州（`gui/military_formation_panel.gui:7051–7069,7144–7162`）。

**海运规划器。** 从 `TransportPlannerPopup.GetFleetsForTransport` 逐舰查 `CanFleetTransport`，用 `GetTransportCommand` 的说明核拒绝原因。选舰后核 `GetArmyFormation/GetSelectedFleet`、`ShouldReturnToHomeHQ/ShouldStayAtDestination`，最终提交另看 `StartTransport`。候选和最终命令不能都当提交按钮。非战线标题可读 `GetTargetState`，战线标题只读 `GetTargetName`（英文界面文案 1696–1697）。规划器和命令都没有导出目标战线或总部对象（`data_types_uncategorized.txt:23620–23668,85089–85256`），同名、重组或窗口跨帧后无法独立核实目标时应停在预演。

[官方日志 #191](https://store.steampowered.com/news/app/529340/view/703281660030877912)说明分批海运抵达后会重组，取消时留下的部队返回总部。[1.15 正式版 #196](https://store.steampowered.com/news/app/529340/view/680766201707627231)还修正了运输中断与舰队改令。战报应对照出发前、抵达重组后或取消回营后的编制、兵力、驻地与舰队去向。单次登舰或一批抵达不能代表全军到位。

<a id="sea-province"></a>
### 指定海区、编制和登陆的回读

**已有舰队任务。** 对还有海区余量的任务，选中并勾选同一舰队，在 `map_markers.gui` 的 `sea_node_movement_marker` 内检查 `SeaNodeMovementMarker.GetSeaNode.WouldAddSeaRegionToSelectedFleetMissions`。扫描只给可新增且名称唯一的海区出票；收到整数票后才调用 `OnSelectedFleetsRightClick(PdxGuiWidget.AccessSelf)`。这条路径不要求开启旧版地图编辑态。英国 163 号舰队的“袭击补给线”任务未变，`GetNavalMissionSeaRegions` 从空变为仅含英吉利海峡（节点 `x15C8C8`）。只看海区数无法排除选错地区。

**新建、拆分和移交。** `PanelMilitary.OnClickRecruitArmyFormation` 和 `OnClickRecruitFleetFormation` 只打开地图交互，还需选择合法总部并调用 `MapListOption.OnClick`。普鲁士在东欧新建的陆军和舰队起初都为空。移交则在 `TransferFormationPopup` 中核对左右编制，暂存并执行 `Confirm`。右侧为空时拆出新编制，有目标时移交给现有编制。按 ID 比较两端兵力与总数，避免把列表重排、空壳或暂存当成移交完成。原版按单位类型分配，50% 档不一定恰好移走半数。

**海军登陆。** 按目标州打开 `ShowInvasionPlannerPopup`，在规划器中依次选择可用舰队和陆军，复核已选成员后提交 `StartInvasion`。从 `War.GetInvasions` 找出新增对象，核对 `GetTargetState`、`GetInvadingArmies` 和 `GetInvadingFleets`。澳门实测新增对象含陆军 150 与舰队 161，剩余准备 14 天、登陆进度为零；只能确认进入筹备。

<a id="travel-alerts"></a>
### 战时怎样发现旧令落空

`common/on_actions/00_code_on_actions.txt:4736–4778` 和 `common/messages/00_messages.txt:1865–1913` 把赴战线、驻总部、赴海区、跟随编制、赴州五种取消消息归在同组。可按 `gui/notifications.gui:143–150,464–498` 展开 `MessageFeedHandler.GetItems`，合并选中项及其前后成员。用 `PlayerMessageItem.GetTopScope.GetRootScope.GetMilitaryFormation` 定位编制，再按消息核旧目标。前四种的 `target` 指当前目的地，旧目标另存。失效对象保留未知。

通知可能折叠、过期或在切席后丢失。还需定期比较本席的战线集合、入侵、路线和补给，确认旧令失效后只把受影响的编制交回内阁。目前事件票不能承担军情改令。

### 工坊实读与鸣谢

感谢 [Victoria 3 Automated Warfare](https://steamcommunity.com/sharedfiles/filedetails/?id=3840648811) 和 [Command Subject Armies（征调附属国军队）](https://steamcommunity.com/sharedfiles/filedetails/?id=3775175102) 的作者提供两种派遣样例。以下为下载版静态核对，未加载模组或运行游戏。路径相对各自的 `workshop/content/529340/<工坊 ID>/`，下文单列的 `v3aw_*.txt` 效果文件均在 `common/scripted_effects/`。

**Victoria 3 Automated Warfare 1.0.0（声明支持 1.15.*）**

- **开关与调度。** `gui/v3aw_window.gui:93–135,221–231` 以玩家国家为根调用 `common/scripted_guis/v3aw_sguis.txt:11–22,67–78,186–198`。派遣开关只切换 `v3aw_opt_deploy`，逐军排除才用 `AddScope` 传入 `MilitaryFormation.MakeScope`（参数名为 `v3aw_fleet`）。见 `v3aw_50_gui.txt:1–19,67–84`、`v3aw_00_state.txt:1393–1408`。启用后次日首轮，随后每 7 天自调度，月度检查补排。仅玩家国家在战时进入军团处理，不能假设关了 AI 的三个席位都满足 `is_player`。见 `v3aw_10_scheduler.txt:1–126`、`common/on_actions/v3aw_on_actions.txt:1–35`。
- **选军、选线、下令。** `v3aw_20_reconcile.txt:1063–1155,1268–1288` 遍历本国陆军，空闲分支要求已动员、无战线、有当前总部。`v3aw_30_planner.txt:85–343` 通过 `every_scope_war → every_scope_front` 优先找涉及本国领土、脆弱且未获增援的战线，后续考虑兵力与可选盟军战线，把结果暂存为 `v3aw_target_front`。返回军团作用域后，`v3aw_act_deploy_effect` 检查目标、冷却和每轮最多三次的限制，再把 `scope:v3aw_target_front` 交给 `deploy_to_front`。见 `common/scripted_triggers/v3aw_10_sensors.txt:332–363,491–517`、`common/scripted_triggers/v3aw_20_guards.txt:25–73,188–193`、`v3aw_40_actuators.txt:55–100`。
- **回读。** 下令后立即把军团记为待确认并冷却 21 天。后续按有无 `front`、`current_hq` 推断在前线、在途或空闲，监听 `on_travel_to_front_cancelled`，空闲未生效时最多重试两轮再阻止派遣。见 `v3aw_20_reconcile.txt:532–584,659–724,732–851`、`v3aw_10_scheduler.txt:171–210`。这条路径没有逐军核对目标战线 ID，`v3aw_90_log.txt:45–259` 的派遣日志只记目标类别和重试情况。
- **另有真正的 GUI 命令样例。** `gui/v3aw_probes.gui:766–808` 枚举 `Country.GetAssignedGenerals → Character.AccessOrders`，按基本命令及进攻行为筛选，控件显示时执行 `Character.SelectOrder`，再把将领传回 scripted GUI。`v3aw_50_gui.txt:3367–3553` 用 `has_commander_order` 检查实际命令，`v3aw_70_orders.txt:339,519` 安排三天超时。舰队任务也有原生命令示例（`gui/v3aw_probes.gui:104–133`）。两个 GUI 文件均未用 `Front.MakeScope` 或 `GetDeploySelectedFormationsCommand` 派遣。

**Command Subject Armies（征调附属国军队）**

`common/diplomatic_actions/90_cam_subject_army_command.txt:1–67` 通过宗主国外交契约每周先用 `join_war` 让附属国加入宗主国尚未共同参与的战争，再切到附属国调用 `cam_subject_army_weekly_control`。`common/scripted_effects/cam_subject_army_effects.txt:3–47` 随机选一场共同战争，优先随机选有宗主国军团的战线，否则随机选线。用 `save_scope_as` 保留目标，切回附属国，对所有未在战线的陆军先 `fully_mobilize_army` 再以 `scope:cam_command_front` 调用 `deploy_to_front`。未见零战线时的目标存在检查、逐军在途判断或派后回读。只参考跨作用域保留目标的做法，避免引入参战、批量动员和随机选线的副作用。

**最短验证路径。** 要精确控制一军一线，先做下面原版步骤 1–2，直接从已有战线对象预演命令。若单独验证脚本传参，可另建无效果的 scripted GUI，以玩家国家为根，分别用 `AddScope` 传军团和战线，在 `saved_scopes` 声明两者。用 `is_valid` 检查军团归属及目标是否属于本国参战的战争，界面只读 `IsValid`。用本国军团和本国参战战争中的唯一目标做正例，省略目标做反例，核对两次判定与错误日志，均不调用效果。即使传参成功，仍需原版步骤 3 的通行与海运对照。原生命令拒绝或条件不明时，不用脚本效果补发。

### 分步实验与通过条件

1. **只选军再取消。** 在暂停的隔离局中记录日期、席位和待办。起始无选军、无地图交互。按 `Country.GetMilitaryFormationsArmy` 中的 ID 选择已动员、空闲且 `CanDeployToFront` 的一支陆军。下一批次要求 `GetNumSelectedFormations` 为 1，`GetSelectedFormation` 的 ID、所属国及 `IsSelected` 均匹配。只对本次选中的对象调用 `Deselect`，确认恢复零选中。取消选择不会撤回已发军令。
2. **只读对照两条路径。** 重新选军，沿 [front_desk.py](../bridge/front_desk.py) 的 `Country.AccessWars → War.AccessFronts` 核对参战身份、双方 ID、开战日及 `Front.GetID`。逐线读命令的 `IsValid`、`ShouldAskConfirmation` 和 `GetDesc`。另按 `gui/military_formation_panel.gui:7079–7080` 试开 `OnDeployToFrontClicked`，复核选择未变。按 `gui/map_list_panel.gui:3526–3660` 的 `MapListOption.GetFrontData.GetFront` 匹配唯一行，记录 `CanClick` 及 `GetMilitaryFormationData` 下的 `CanTravelTo`、`RequiresNavalTransport`，可达时再读 `GetTravelDays`。不要调用可能下令的 `OnClick`。[engine.py](../bridge/engine.py) 已支持在隔离模组内临时替换列表、地图标记和海运规划器模板，批次结束恢复。
3. **验证直达条件。** 在运行时模组的 `map_markers.gui` 副本中只记录匹配战线 ID 的标记，用陆路可达、不可达、需海运三类样本对照 `CanDeploySelectedFormationsToFront` 和 `RequiresNavalTransportForSelectedFormations`。未证明命令能独立区分三者前，保留逐行核验。选项总数、战线名称和单独的 `IsValid` 都不足以放行。海运弹窗没有可独立复核的目标战线 ID，单列待研。
4. **当前提交与回读。** [预演命令](#controls)不会发令。`deploy_front` 只在同日、同席、同军团、同战线且运输舰队仍匹配后执行一次；按军团 ID 读 `GetTargetFront` 与 `IsTraveling`，目标吻合只记已指派，`GetCurrentFront` 匹配才记抵达。战线消失或回执缺失记未知，不盲重发。同一 `army_id` 的预演与正式转派共享互斥组，不同军团可以同票；1839.1.1 英国局的 5 票实机闭环正是两个不同军团的预演与正式转派。每次实验结束只清理本次交互，按原版列表关闭顺序调用 `MapListPanelManager.CloseCurrentPanel` 和 `ResetActiveMapInteraction`（`gui/map_list_panel.gui:370–381`），再核对选军、日期、席位、待办和新增错误。

<a id="inbox-research"></a>
## 月中待办怎样识别（1.15.3）

**看送达队列，无需每周轮换国家。** [监控器](../bridge/monitor.py)在走时期间分席查看普通、立法、谈判和革命事件，以及由本席收件的条约草案。任一触发后停表，裁判核实收件国，再只给该席出票；事件与来函的专会入口、到期拦截和续跑已接入。旧局 1838 年 10 月月令后当前玩家为法国，18 日发现俄罗斯致普鲁士的草案，转到普鲁士拒绝并保留原约。这条证据只覆盖条约，不能推到所有外交信封。

游戏没有统一的每周送达日。例如，取得科技可产生通知和条件事件，首飞要求 `military_aviation`。立法检查点基础间隔为 100 天，有四类结果。意大利统一剧情另有延后 7 天的弹窗（`common/on_actions/00_code_on_actions.txt:1085–1113,2586,2606,2726,2841`、`common/defines/00_defines.txt:174`、`events/historical_events.txt:22–24`、`events/italian_unification.txt:596`）。简报只取已送达的可见内容。

### 同一席位收到两件同键事件

调试窗的 Event ID 是 `Event.GetKey`，标记事件定义。1840 年 3 月 17 日英法普各自处理了同一事件，这是三个席位各一件。查过的 52 份旧月档未见同一席同时有两件同键待办。正式入口已接入，同键多件仍按以下边界逐件处理。

1. [月初出票](../bridge/referee.py)逐行保留余日。同键多件标 `separate_review`，不合成一张到期票。单件月令在提交前也要重查原事件和选项。
2. [走时监控](../bridge/monitor.py)按分类计数、位置、到期标签、定位州及可安全比较的标题识别变化。已看过的旧件只抵一行。[逐件专会](../bridge/eventdesk.py)将同键行与日内时段存入 `target.json`。同日同席的不同事件票使用不同编号。
3. 派发前重查日期、时段、同键行、选项和可见效果，窗口须能用分类、余日与定位州唯一定位。答复后只允许目标减少一件，保留其余同键行及重复数。定位州不一定是受影响州。同日同席同键多张票共用的月末效果不能逐票归因。

**仍有边界。** 分类、余日与定位州都相同的并存件会停表。可见字段完全相同的无痕替换仍可能漏报。后续可在 `EventWindow.GetOptions` 下重列原队列，尝试用 `ObjectsEqual(Event.Self, EventWindow.GetEvent)` 比对。必须只有目标行匹配，同键其余行均不匹配，再核窗口内序号和 `IsEnabled`。原版 `gui/country_panel.gui:3450–3501` 只证明可比较法律对象，未证明事件实例可分。重排或重载后放弃旧位置。`Event.GetTooltipTag` 和 `Proposal.GetTooltipTag` 都是字符串，也未证明唯一。答复后应只减少目标一行，其余同键实例仍在。

**默认项、到期与后果。** `gui/eventwindow.gui:263–328` 分开判断高亮、默认与可选。`events/cholera.txt:77–116` 有两项都标默认，科技条件不同且都添加同一州修正，不能固定选第一项或仅凭共有后果归因。`00_defines.txt:1829` 的 30 天是自动开窗提前量。`execute_event_option` 仅承诺执行效果，未证明会清掉指定待办。`referee.py` 用公历月长，`treaty_desk.py:16–30` 按每年 365 天推算，闰年二月需用游戏余日和存档日期校准。

旧档 `events.generic_events` 的数字记录号、`event`、根对象、`creation_date/expiry_date` 可供裁判核实。`audit.py:48–56` 未保留该编号和两日期，编号跨读档稳定性未知。存档不能代替月中即时定位，未送达事件和隐藏作用域不进入简报。

<a id="mail-identity"></a>
### 一封信、信中对象与答复结果

**当前席。** 从 `gui/ingame_hud.gui:259` 挂载的 `gui/topfrontend.gui:38–46,555–573` 同读可见及隐藏提案，先对齐 `GetMetaPlayer.GetPlayedOrObservedCountry`、`GetPlayer` 和 `Proposal.GetRecipient`，换席中或观察模式不派票。核 `GetActor`、类型、根对象、方向和附加条件。原版右键是拒绝。暂收用 `HideProposal`，再确认原件在哪个列表。详见[来函和时限](capabilities.md#proposals)。

**不要混用三类编号。** 旧月档 `proposals.database` 的数字行键才是该档提案号。`type/date`、`scope.root` 和 `scope.event_targets.actor/recipient` 用来查对象与方向。条约的根是 `treaty`，拉拢是 `dp`，普通外交行动是 `da`。后两类只有结构证据，未见送达旧局托管席的对应样本。拉拢可能另有 `target` 和 `notification_target`，只按 `recipient` 认收件人。`Proposal.GetDiplomaticAction.GetID` 是行动号。待答记录里也有 `treaty_declined` 回调名，不能据此判拒绝。

**多封草案并存。** [收件](../bridge/treaty_desk.py)与[条款复核](../bridge/treaty_terms.py)按发件国、收件国和 `GetDraftTreatiesWith` 定位。不同发件国逐封出票，派发前复核本席草案总数和人情、强制、威胁标记。合法且无需确认的答复才可提交。同一对国家有多份草案时停表，不能按位置猜；该分支已接入并覆盖逐封答复。

[裁判](../bridge/letterdesk.py)用 `queue.json` 冻结全席草案，内阁只收当封票面。答复后用 `observed.json` 对照队列，发、收两席看到同一草案时都要移除对应行，其他行和重复数不变才记 `other_drafts_preserved=true`。相同身份无痕替换仍无法区分。其他外交信封和 `Proposal.GetTreaty` 的实例对照尚未接入。

**可选多国模式。** 非当前席的集团邀请、申请可尝试按国家查 `HasPendingInvitationForCountry/HasPendingRequestToJoinFromCountry`（`gui/power_bloc_panel.gui:317–353,517`），已知博弈可查 `GetIncomingSway`。空结果不能排除来函。另一个设想是在原版 `post_proposal` 所在回调只向裁判提示“重查收件箱”（`common/on_actions/00_code_on_actions.txt:1691–1758,1865–1869,2451–2462,2500–2504`），保留原投递且不重发。普通日志不会让游戏停车，非当前席是否触发回调也未知。备选是短暂停表逐席查顶栏，仍可能漏掉间隔内撤回或已自动答复的信。

<a id="treaty-outcomes"></a>
### 从条款原文核到实际履行

旧局 1838 年 5 月 7 日法国拒绝的草案中有两条同向“商品输送”，艺术品和咖啡各 10。新版[签后比较](../bridge/letterdesk.py)除名称、方向和重复数外，另核商品键及千分单位数量，两项都变成咖啡会判不符。其他参数仍须逐份约保留 `Treaty.GetAllArticles` 的重复项，按 `Article.HasType/RequiresInput` 取参数，另核 `GetFirstOrSourceCountry/GetSecondOrTargetCountry/GetMaintenancePayer`。`GetArticleNumber` 只作本次排列依据。

| 条款 | 草案、有效约与后果如何对照 |
|---|---|
| 周款、商品输送、贸易限制 | `GetQuantity` 保留原值，不取缩写金额。另核 `GetGoods.GetKey`。禁贸、免关税和禁补贴看具体商品及受限方向 |
| 州、港口、战略区、附属国 | `gui/treaty_panel.gui:1217–1274,1354–1356` 按州或国家 ID、战略区索引核目标。分州后要查原州地区、实际州主及港口性质 |
| 公司垄断、立法承诺 | 同面板 1443–1494 行核公司所属国、公司类型和建筑类型。`GetLaw` 已是法律类型，分查承诺、启动和现行法 |
| 自由文本、交船 | `GetText` 留原文，自由文本没有生效脚本。多船展示会折叠，按 `GetShipTransferBundle` 展开，逐项查 `GetShip` 与新归属。同型重名仍需额外对象证据 |

**一次性条款要看当场变化。** `common/treaty_articles/` 下编号为 04、06、09、29、30、37、38 的条款和 `31_ship_transfer` 有 `is_one_time` 标志，分别核债务、州主、集团成员、承认修正、宗主、保护国、朝贡关系及船主。不能一律要求有效约加一。混合约另查持续部分，修约另核原约替换或改写。新版 `outcome` 对纯一次性约检查有效约列表未变，对混合约按新增一份有效约比对持续部分。这两类即使比对通过也只记 `terms_check=pending_immediate_effects`。`matched` 不证明长期履行，`mismatch` 会留下观察记录并停表。

**持续约要查履行。** 从分组通知的 `PlayerMessageItem.GetTopScope.GetRootScope.GetTreaty` 取约，核有效且非草案（`gui/notifications.gui:797–825`）。缺通知不能判未签。再看 `GetStartGameDate/IsBindingPeriodPending/GetBindingDaysLeft`、`GetNonFulfilledArticlesFromSource` 和 `HasContraventions`。`common/alert_types/00_alert_types.txt:722–747,1104–1127` 区分条款濒危、计划退出、未履行和违约。月档 `treaty_article_manager` 的 `inputs` 可补具体输入，`current_contraventions` 另记履行问题。

<a id="confirmation-research"></a>
## 通用确认窗能证明什么

**专用窗名可以识别模板，不能证明窗口里仍是原命令。** `PopupManager.AskConfirmationCustom` 的第二参数指定已声明的窗口名。`gui/companies_panel.gui:725,1157` 创建和撤销公司共用同一窗口。`ConfirmationWindow` 导出未见原命令、来源、对象号或票号（`data_types_uncategorized.txt:24984–25035`）。另存字符串或检查上下文存在都不足以绑定原对象。

[暂停预演](#controls)已接普通窗读取和日志手动按钮专窗请求。[`confirm_popup_yes` / `confirm_popup_no`](../bridge/civic_controls.py)已接入执行器；只有确认说明与预读一致、窗口仍存在且命令边界未变化时，才勾选必选项并调用 `AnswerYes/AnswerNo`。说明变化、实例不明或同票多窗时不回答。日志专窗的日志键、`journal_details[key].instance`、`buttons[name].index` 与按钮原名取自本回合 `own.journal_details`；缺项或重名时不猜。

1. 核同日、同席、原对象、方向、`IsValid`、`ShouldAskConfirmation` 和 `GetConfirmationDesc`。按 `gui/popups.gui:156–258,3520–3549` 为本票声明专用 `default_confirmation_window` 名称，只允许本票指向它。模板回报票号用于核对来源。
2. 先只读本窗 `GetDesc`、`HasRequiredCheckbox/GetRequiredCheckboxText/IsRequiredCheckboxChecked` 和 `CanConfirm`。说明变化、同票多窗、对象不明或实例重建时停止。必勾承诺须展示给本席并得到明确同意，尚未勾选才切换一次。
3. 须证明等票期间原命令与同一窗口实例仍绑定，才可对本窗 `Self` 用 `AnswerYes/AnswerNo`，复查原对象和未选旁项。组阁确认后会切换面板状态，退役舰船确认前会关闭面板，原版专用回调必须保留。

[engine.py](../bridge/engine.py)已支持临时替换隔离模组的 `popups.gui`，每批结束恢复模板。热重载能否注册新窗名、保留已打开的命令，仍无证据。不能用上述设想代答引擎自动弹窗、专用外交窗口或读档确认。
