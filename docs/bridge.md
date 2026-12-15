# 游戏桥与裁判

[Windows 快速开始](../README.md) · [SSH 主控](#ssh) · [模型配置](agent.md) · [多国模式](multi-agent.md) · [席位诊断与暂停预演](#controls) · [派遣](#front-research) · [海区](#sea-province) · [事件和来函](#inbox-research) · [确认窗](#confirmation-research)

## Windows 桌面开局

退出游戏后，在 Windows 桌面 PowerShell 进入仓库根目录运行（基于 1.15.3 简体中文版开发）：

```powershell
python v3.py demo --out preview
python v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python v3.py start
```

- `setup` 从安装目录提取游戏表与本地化索引，在 `runtime/` 下建立 Astra Cabinet mod，使用独立配置目录与个人存档隔离。若要同时维护多局，为各命令统一传入 `--runtime .\runtime-fra` 即可。
- `start` 在桌面以窗口、调试与文件热重载模式拉起游戏；加 `--continue` 可续玩该配置的上次存档。确认游戏已加载 **Astra Cabinet**。
- 新建简体中文、单机、非铁人局，选择登记的国家，开启本地每月自动保存。在月初 1 日暂停，在 `runtime\profile\save games` 下另存未压缩文本档 `opening.v3`，执行：

```powershell
python v3.py init --save opening.v3
```

`--save` 默认读取 `autosave.v3`。`init` 只登记席位并关闭所选国家的原生 AI，游戏日期不变。若首次登记提示需要新档，保持暂停在游戏内同日另存一个新档再 `init --save 新档名.v3`，或等游戏走到下月自动存档后再登记。

## 自动推进与分步调试

先[配置模型环境变量](agent.md)。日常直接用 `run` 连续推进：

```powershell
python v3.py run --months 1
```

`run` 自动完成扫描、投票、派发，遇监控识别出的新事件或条约来函自动停表投票并续跑，跨月后暂停在下月 1 日。推进期间不要手动走时、切国或读档。

如需逐步检查，可拆成三条命令：

```powershell
python v3.py scan
python v3.py decide
python v3.py play
```

1. `scan` 扫描当前状态与全部可选动作（默认含组阁预演，加 `--no-government` 可跳过），输出 `runtime\rounds\<回合>\<TAG>.json`。
2. `decide` 调用模型生成 `<TAG>.decision.json` 与 `orders.json`。
3. `play` 写入 `submitted.json` 并派发命令、推进时间。若因月中待办暂停，按提示执行一次投票后再 `--resume`：

| 待办 | 投票 | 继续推进 |
|---|---|---|
| 事件 | `python v3.py event` | `python v3.py play --resume` |
| 条约来函 | `python v3.py treaty` | `python v3.py play --resume` |

异常中断后先确认已暂停。若有 `issued.json` 却无 `receipt.json`，先核现场待办、派发记录和实际效果，不重发原票。残留的 `referee.lock` 会自动清理，解锁只说明可以重新访问。

<a id="controls"></a>
## 席位诊断与暂停预演

三个命令都在标准输出返回 JSON，可用 `--runtime` 选运行目录，也可在子命令前加 `--ssh game-host`。输出供裁判查看，不投给模型。三个入口均只做过离线测试，**实机预演须先获准**。

**离线核对已登记的隔离档。** `continuity` 默认读 `autosave.v3`，也可指定隔离配置下的文本档文件名。不要求游戏运行，不改存档、登记或记忆。

```powershell
python v3.py continuity
python v3.py continuity --save opening.v3
```

查看 `ok` 和 `issues`，对照 `seats` 中的登记 ID、现代码和同代码对应 ID，再看 `players` 与关闭原生 AI 的 `disabled` 名单。多条玩家记录、改代码、换 ID 或并席疑点需要人工核对。该诊断只核身份，不能代替月档审计；换国诊断只报告差异，不会自动重绑或迁移旧票与记忆，正式流程还会复核起点存档摘要和登记身份。

**在当前玩家席位暂停后预演。** 以下命令会使用裁判锁、版本检查和 GUI 热重载。单国默认本席，多国须加 `--seat TAG`，不自动切席。数字、日志键和文字都是示例，须换成本席当前对象。每次只运行所需的一行。

```powershell
python v3.py navigation
python v3.py navigation --army 7
python v3.py navigation --army 7 --front 9
python v3.py navigation --planner
python v3.py navigation --fleet 8 --sea STATE_NORTH_SEA
python v3.py confirmation
python v3.py confirmation --journal je_example --instance 12 --index 0 --name '按钮原名'
```

- [编制与路线](../bridge/navigation.py)无参数列 `before.units` 和 `before.fronts`。选军或选舰要求没有现成选择、勾选和地图交互；军团须已动员且可派遣，舰队须无现有任务。`--army` 附 `--front` 核对战线 ID、原版命令、三类列表行和地图标记，区分直达、海运、不可达与冲突；`--fleet ID --sea STATE_KEY` 对照只勾选、只选中及两者兼有时的任务候选。预演只做临时选择并复核 `restored`，不提交军令；即使 `route.direct_preview=true` 也没有派遣。海区缺运行时省份时报告 `gap`。`--planner` 仅读取已经打开的海运窗，不能根据同名目标证明战线 ID。
- [确认窗](../bridge/confirmation.py)无参数读当前普通确认窗，输出 `description`、`required`、`checked`、`checkbox_text`、`can_confirm`。带齐四个日志参数时，按日志键、实例号、按钮下标和名称核实需确认的手动按钮（`buttons[name].reason` 为“需要手动确认”），请求本票专窗并复核原命令说明。四项取自本月 `<回合>/<TAG>.json` 的 `own.journal_details`：`--journal` 是 `journal_details` 的键，`--instance` 是 `journal_details[key].instance`，`--index` 是 `journal_details[key].buttons[name].index`，`--name` 是 `buttons` 下的按钮原名；重名或缺少 `index` 时不要猜。两种情况均不勾选、不答复、不执行原命令，返回 `command_bound=false`；即使说明相同也不能证明窗口与原命令实例绑定。请求专窗可能留下待答窗口，继续前先核现场。

## 存档、审计与战报

每月完成后，`runtime\evidence\` 保存月初档副本，`runtime\rounds\<回合>\` 保存投票、派发、中断票据与回读摘要，`runtime\reports\<回合>\report.md` 自动生成。

如需对已完成回合逐条核对前后存档变化，可按需运行 `verify` 生成 `save-audit.json`，再重建战报：

```powershell
python v3.py verify
$round = Read-Host 'rounds 下的回合目录名'
python v3.py report ".\runtime\rounds\$round" --out ".\runtime\reports\$round"
```

<a id="ssh"></a>
## 可选：Linux 主控 + Windows 游戏 PC

两端保持同版代码、Python 3.12，PC 端开启 OpenSSH Server 且主控可用 `ssh game-host` 免密登录。如果 PC 仓库不在登录目录下的 `v3-agent` 或解释器不在 PATH，可在主控设置环境变量（或直接传 `--remote-dir` / `--remote-python`）：

```bash
export V3_REMOTE_DIR='D:\Projects\v3-agent'
export V3_REMOTE_PYTHON='C:\Python312\python.exe'
```

基本流程：
1. 在 Linux 初始化：`python3 v3.py --ssh game-host setup --game 'D:\Games\Victoria 3' --seat GBR`
2. 回到 Windows 桌面 PowerShell 拉起游戏 GUI：`python v3.py start`（游戏窗口须在桌面会话启动）
3. 回到 Linux 配置模型并推进：`python3 v3.py --ssh game-host init --save opening.v3 && python3 v3.py --ssh game-host run --months 1`

每次远程命令只建立一次 `ssh -T` 连接：PC 负责游戏桥、存档与锁文件，模型请求在 Linux 端发出，API 密钥只需配在 Linux 端。

<a id="front-research"></a>
## 战线派遣调研（1.15.3，已接预演，未接派遣）

**先验证选中一支本国陆军后，能否对指定战线直接预演原版命令。** 旧局已验证读数、动员和复员。1839 年 1 月英国有两场战争，其中一场已无战线，地中海军团仍驻南欧总部。没有派遣成功的回执。`assign` 只调任将领。`navigation --army ID [--front ID]` 只做暂停预演，不发送军令。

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
### 首次派舰为什么还缺一步

**静态地图能定位海区。** `map_data/state_regions/99_seas.txt` 中 106 个海区各有唯一省份，北海和英吉利海峡分别是 `3027 → x14FAFA`、`3028 → x15C8C8`（115–126 行）。`gui/sea_region_panel.gui:18` 能读当前面板的 `AccessProvince`，实际命令要的是 `Province` 对象。`OpenSeaRegionPanel` 本身已需省份，`GetNavalMissionSeaRegions` 返回海区，`SeaNodeMarker.SelectInteractionClick` 依赖已激活的交互，三者都不能按任意海区直接取省份。

`navigation --fleet ID --sea STATE_KEY` 在运行时能取到 `SeaNodeMarker.GetProvince` 时，对照只勾选、只选中、两者兼有时的任务候选；取不到就报告 `gap`，仍未接实际派舰。

- **先用已有对象。** 本方舰队 `GetCurrentSeaNode/GetTargetSeaNode`、已参战的 `War.GetInvasions → Invasion.GetSeaNode`、`NavalBattle.GetProvince` 和 `Market.GetStraits → Strait.GetFirstSeaNode/GetSecondSeaNode` 可提供局部省份。分别核 `Province.GetStateRegion.GetID`、`GetID` 和 `GetIndex`，三者不能互换。
- **缺少现成对象时，先研究不写存档的路径。** 仿照 [actions.py](../bridge/actions.py) 的 `GetStateRegion`，按 `STATE_NORTH_SEA` 或 `STATE_ENGLISH_CHANNEL` 查 `IsValid/GetID`。若标记尚未出现，可尝试用 `StateRegion.PanCamera` 移动视角，再到 `gui/map_markers.gui:3–13,273–295` 的 `SeaNodeMarker/SeaNodeMovementMarker` 上下文读省份，核所属海区。按键取海区、移镜后生成目标标记这两步都未证实。
- **脚本变量只作备选。** `event_targets.log:797–801` 能按十六进制键取省份。原版 `gui/journal_entry_widgets/tsarpoints_widgets.gui:140–146,309` 与 `common/scripted_effects/00_sgui_effects.txt:110–122` 有把人物作用域存入国家变量再取回的例子。可类推用临时变量传省份，再用 `GetPlayer.MakeScope.Var(…).GetProvince` 取回。此法**会写游戏状态**，没有海区样例。若获专项授权，仅对照两个已知海区，移除本次变量并核空，不创建任务。`TopScope.sProvince` 只取已命名的作用域。

**选中与勾选也要分辨。** 原版 `gui/military_panel_formations.gui:102–103` 用 `ToggleChecked/IsChecked`，`gui/outliner_pinnable_types.gui:795–806` 用 `Select/IsSelected`。`gui/right_click_menu.gui:2616–2618,2688–2690` 单舰操作先 `Check`，海区菜单却按已选舰队列任务。应分别对照只勾选、只选中和两者同舰时的全部成员、`GetNumSelectedFormations/GetNumSelectedFleets`、`GetSelectedFormation.GetIDString` 与同一省份的任务候选。`GetSelectedFormationsList` 只返回文字。另查 `HasSelectionEditNavalMissionInteraction`，排除其他交互。

[官方 1.15.2 热修](https://store.steampowered.com/news/app/529340/view/680767470935474875)明确支持多选，已有任务可增减海区，移除末区会取消任务，无任务则选新任务。桥接仍需证明选舰集合及传给 `Province.OnSelectedFleetsRightClick` 的控件正确。工坊已有的 `CreateNavalMissionWithPreviousArea` 样例只适用于沿用旧区。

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

### 分步实验与通过条件（须先获准）

1. **只选军再取消。** 在暂停的隔离局中记录日期、席位和待办。起始无选军、无地图交互。按 `Country.GetMilitaryFormationsArmy` 中的 ID 选择已动员、空闲且 `CanDeployToFront` 的一支陆军。下一批次要求 `GetNumSelectedFormations` 为 1，`GetSelectedFormation` 的 ID、所属国及 `IsSelected` 均匹配。只对本次选中的对象调用 `Deselect`，确认恢复零选中。取消选择不会撤回已发军令。
2. **只读对照两条路径。** 重新选军，沿 [front_desk.py](../bridge/front_desk.py) 的 `Country.AccessWars → War.AccessFronts` 核对参战身份、双方 ID、开战日及 `Front.GetID`。逐线读命令的 `IsValid`、`ShouldAskConfirmation` 和 `GetDesc`。另按 `gui/military_formation_panel.gui:7079–7080` 试开 `OnDeployToFrontClicked`，复核选择未变。按 `gui/map_list_panel.gui:3526–3660` 的 `MapListOption.GetFrontData.GetFront` 匹配唯一行，记录 `CanClick` 及 `GetMilitaryFormationData` 下的 `CanTravelTo`、`RequiresNavalTransport`，可达时再读 `GetTravelDays`。不要调用可能下令的 `OnClick`。[engine.py](../bridge/engine.py) 已支持在隔离模组内临时替换列表、地图标记和海运规划器模板，批次结束恢复。热重载和路线读数仍待实机验证。
3. **验证直达条件。** 在运行时模组的 `map_markers.gui` 副本中只记录匹配战线 ID 的标记，用陆路可达、不可达、需海运三类样本对照 `CanDeploySelectedFormationsToFront` 和 `RequiresNavalTransportForSelectedFormations`。未证明命令能独立区分三者前，保留逐行核验。选项总数、战线名称和单独的 `IsValid` 都不足以放行。海运弹窗没有可独立复核的目标战线 ID，单列待研。
4. **实际提交尚未接入。** [预演命令](#controls)不会发令。下述步骤须另行实现并获准。 仅在独立测试局复核同日、同席、同军、同战线、可直达且无需确认后，对唯一匹配项调用一次 `Execute(Front.GetDeploySelectedFormationsCommand)`。按军团 ID 读 `GetTargetFront` 与 `IsTraveling`，目标吻合只记已指派，`GetCurrentFront` 匹配才记抵达。战线消失或回执缺失记未知，不盲重发。每次实验结束只清理本次交互，按原版列表关闭顺序调用 `MapListPanelManager.CloseCurrentPanel` 和 `ResetActiveMapInteraction`（`gui/map_list_panel.gui:370–381`），再核对选军、日期、席位、待办和新增错误。

<a id="inbox-research"></a>
## 月中待办怎样识别（1.15.3，新增分支待实测）

**看送达队列，无需每周轮换国家。** [监控器](../bridge/monitor.py)在走时期间分席查看普通、立法、谈判和革命事件，以及由本席收件的条约草案。任一触发后停表，裁判核实收件国，再只给该席出票。旧局 1838 年 10 月月令后当前玩家为法国，18 日发现俄罗斯致普鲁士的草案，转到普鲁士拒绝并保留原约。这条证据只覆盖条约，不能推到所有外交信封。

游戏没有统一的每周送达日。例如，取得科技可产生通知和条件事件，首飞要求 `military_aviation`。立法检查点基础间隔为 100 天，有四类结果。意大利统一剧情另有延后 7 天的弹窗（`common/on_actions/00_code_on_actions.txt:1085–1113,2586,2606,2726,2841`、`common/defines/00_defines.txt:174`、`events/historical_events.txt:22–24`、`events/italian_unification.txt:596`）。简报只取已送达的可见内容。

### 同一席位收到两件同键事件

调试窗的 Event ID 是 `Event.GetKey`，标记事件定义。1840 年 3 月 17 日英法普各自处理了同一事件，这是三个席位各一件。查过的 52 份旧月档未见同一席同时有两件同键待办。新流程只做过离线验证。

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

**多封草案并存。** [收件](../bridge/treaty_desk.py)与[条款复核](../bridge/treaty_terms.py)按发件国、收件国和 `GetDraftTreatiesWith` 定位。不同发件国逐封出票，派发前复核本席草案总数和人情、强制、威胁标记。合法且无需确认的答复才可提交。同一对国家有多份草案时停表，不能按位置猜。新增分支尚待实测。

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

[暂停预演](#controls)已接普通窗读取和日志手动按钮专窗请求，均待实测。当前做到前两步的读取与说明复核，尚未接勾选和答复。日志专窗的日志键、`journal_details[key].instance`、`buttons[name].index` 与按钮原名取自本回合 `own.journal_details`；缺项或重名时不猜。

1. 核同日、同席、原对象、方向、`IsValid`、`ShouldAskConfirmation` 和 `GetConfirmationDesc`。按 `gui/popups.gui:156–258,3520–3549` 为本票声明专用 `default_confirmation_window` 名称，只允许本票指向它。模板回报票号用于核对来源。
2. 先只读本窗 `GetDesc`、`HasRequiredCheckbox/GetRequiredCheckboxText/IsRequiredCheckboxChecked` 和 `CanConfirm`。说明变化、同票多窗、对象不明或实例重建时停止。必勾承诺须展示给本席并得到明确同意，尚未勾选才切换一次。
3. 须证明等票期间原命令与同一窗口实例仍绑定，才可对本窗 `Self` 用 `AnswerYes/AnswerNo`，复查原对象和未选旁项。组阁确认后会切换面板状态，退役舰船确认前会关闭面板，原版专用回调必须保留。

[engine.py](../bridge/engine.py)已支持临时替换隔离模组的 `popups.gui`，每批结束恢复模板。热重载能否注册新窗名、保留已打开的命令，仍无证据。不能用上述设想代答引擎自动弹窗、专用外交窗口或读档确认。
