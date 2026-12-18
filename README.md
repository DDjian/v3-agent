# V3 Agent · 让 AI 内阁玩《维多利亚 3》

通过本地 GUI 脚本桥直接读面板、下命令、管事件与月档，让大语言模型以玩家内阁身份游玩的《维多利亚 3》工具（无需截图或模拟鼠标点击）。默认单国开局，支持 Windows 本机运行或 Linux 经 SSH 主控，并内置可选多国模式。

[英国月报示例](examples/reports/report.md) · [建造力复盘](examples/reports/建造力复盘.jpg) · [四年战报](examples/reports/四年战报.jpg) · [玩家操作总表](docs/capabilities.md#control-research)

基于 Victoria 3 `1.15.3` 简体中文版，目前已接入 **162 种操作 `kind`**（32 种内置核心操作 + [`bridge/controls.py`](bridge/controls.py) 下 130 种插件扩展控制），并全量接入[内阁 API](docs/agent.md#cabinet-api)（[`coach/cabinet.py`](coach/cabinet.py)，176 个公开方法，支持参数校验、中文说明、主题分组与中英文地名/海域检索）。

### 当前实机进展

| 板块 | 已接 `kind` | 实机进展 | 当前边界 |
|---|---:|---|---|
| 经济建造与内政（[`bridge/domestic_controls.py`](bridge/domestic_controls.py)） | 20 | 建造队列调序/撤单、官建与建筑停复产、自动扩建、补贴、消费税、降级、吞并州、停立法/机构、科研队列、重置 PM，**20 项均实机生效** | 暂无已确认的执行断点 |
| 军事陆海、将领与战争（`military`/`command`/`formation`/`operations`/`objective`/`war`） | 54 | 动员、征召、编制新建与移交、舰队拆分与指定海区、登陆筹备、驻扎、战略目标与和约 | 未验驻扎或登陆抵达、目标撤销 |
| 外交、条约、博弈与集团（`foreign`/`diplomacy` 宗主附属/`play`/`wargoal`/`m7_diplomacy`） | 28 | 发起博弈、中立、追加次要目标、条约收发、集团进退与踢人；英国免役生效，东印度公司支持请求待答 | 选州开局仅夹具成功，追加目标无候选，带参条约未发出，选州外交读取失败；战略利益区 1.15.3 未见手动绑定 |
| 政务、组阁、人物与确认窗（`civic`/`diplomacy` 政党） | 13 | 同窗政党/独立集团组阁暂存并提交（英国 3→6、普鲁士 2→3）、人物互动、决议、日志、贸易补助、确认窗答是/否 | 只预演不提交时，关窗丢弃草案；破产待触发 |
| 州法令、所有权、公司、运动与统一（[`bridge/m4_controls.py`](bridge/m4_controls.py)） | 14 | 州法令、私有化开关、国有化、公司成立/解散/授权、政治运动，12 项已实机通过 | 撤权及国家统一待条件 |
| 录屏清场（[`bridge/screen_controls.py`](bridge/screen_controls.py)） | 1 | 收起政治面板，通知 5→0 | toast 无回读，普通弹窗关闭未独立验证 |
| 内置核心链路（[`bridge/actions.py`](bridge/actions.py)） | 32 | 全量合法建筑按州发现与排建（英国 47 种）、PM、税薪军饷、关税、科研、立法、机构、整套改组、事件、外交与动员 | 与插件共存，统一进入同一份当期菜单 |
| **合计** | **162** | **176 个公开方法** | 完整清单见[玩家操作总表](docs/capabilities.md#control-research) |

### 实机闭环与验证

- **1839.1.1 英国局全链路验证**：M6 正式采集产出 **6,182** 项英国菜单；跨板块整数票经 `Cabinet` 选票、`director` 执行并由新桥独立回读，已实机验证全建筑排建、州法令/所有权/公司/运动、将领作战命令、陆军驻扎与战略目标、同窗政党与无党籍集团组阁提交、发起外交博弈、追加战争目标及和约提议/投降。
- **`deploy_front` ✅**：第 7 陆军已从印度洋领地前线抵达西印度群岛前线；后续调回印度洋领地时，回读显示已上船。部署预演与在途查询也通过 `Cabinet` 菜单和独立回读核验。
- **M7 正式派发**：英国当期菜单共 85 类、12,047 项。内阁只选了第 3383 票，在南印度新建陆军。新桥读到新增 ID 50331742，陆军 10→11、舰队仍为 11，未增加兵力。本轮没有新增外交操作的票。
- **双包回归**：分别使用 M2、M7 英国席位包运行 `unittest`，各 **438 项通过、零失败、零跳过**。

当前证据区分三类边界：

- **当前交互路径受阻**：录屏清场时，瞬时提示（toast）缺少回读。
- **缺少可用脚本接口**：按州精确分配预备役、战略利益区手动声明/撤销、自由文本输入、已结束海战损失列表等。
- **1.15.3 机制不开放**：旧版手动商路、自由给在审法案追加任意修正案等。

完整清单见[玩家操作总表](docs/capabilities.md#blocked)。

## 离线演示

仅需 Python 3.12（零第三方依赖），无需游戏或 API 密钥：

```powershell
git clone https://github.com/DDjian/v3-agent.git
cd v3-agent
python v3.py demo --out preview
```

打开 `preview\report.md`，同目录下的 `evidence` 为配套回合数据。

## 离线查单与策略示例

[examples/cabinet_walkthrough.py](examples/cabinet_walkthrough.py) 用同仓公开的 1840 年英国样例包跑一遍完整离线流程：`coach.atlas.lookup` 按中英文认地名 → `coach.briefing.decision_view` 查看模型简报自动附带的 `atlas`、`strategy_notes` → `coach.cabinet.Cabinet` 按名字找当期合法动作 → 只选明确意图的 42 号（苏格兰低地食品厂）并写 decision 与 orders，同时演示 `domestic` / `military` / `foreign` / `civic` 四大控制组的离线调用示例。不连游戏或模型：

```bash
python -B examples/cabinet_walkthrough.py --out preview/cabinet-walkthrough
```

示例输出节选：`atlas country GBR: 大不列颠 ...`、`atlas 苏格兰低地: LOWLANDS = 苏格兰低地 ...`、`strategy industry: 产业：build 末项是既有建筑每级利润参考…`、`action 42 : 排建苏格兰低地的食品厂（现有 4 级，每级参考利润 807）`、`picks: {'GBR': [42]}`。

公开样例的票和 `orders.json` 只对应这份 1840 年样例，不能复制进实局。实局先用 `python v3.py scan` 取得当期包，再按同一流程生成 decision 和 orders，最后由裁判执行 `python v3.py play`。API 与命令行说明见[内阁 API](docs/agent.md#cabinet-api)。

## 快速开始（Windows 本机）

**1. 初始化配置并启动游戏**（先退出游戏，把路径换成你的安装目录；`--seat` 可填任意 2–4 位国家代码）：

```powershell
python v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python v3.py start
```

**2. 开局并登记存档**：在游戏内用简体中文新建单机非铁人局，选择登记的国家，开启本地每月自动存档。在月初 1 日暂停，在隔离配置的 `save games` 下另存未压缩文本档 `opening.v3`：

```powershell
python v3.py init --save opening.v3
```

若首次提示已请求关闭原生 AI，保持暂停在游戏内同日另存新档后再 `init` 一次（或等下月自动存档再登记）。

**3. 配置模型并推进游戏**（支持 Responses 与 Chat Completions 接口）：

```powershell
$env:V3_API_URL = Read-Host 'API 完整地址'
$env:V3_API_MODEL = Read-Host '模型标识'
$env:V3_API_KEY = [Net.NetworkCredential]::new('', (Read-Host 'API 密钥' -AsSecureString)).Password
python v3.py run --months 1
```

正常推进结束后游戏会自动暂停在下月 1 日，战报生成在 `runtime\reports\<回合>\report.md`。如需核验存档变化，可运行 `python v3.py verify` 后重建战报；也可分步执行 `scan`、`decide`、`play`。

## 可选：Linux SSH 主控

游戏在 Windows 桌面启动，AI 请求与主控命令放在 Linux 端（两端保持同版本代码，`game-host` 为 SSH 主机别名）：

```bash
python3 v3.py --ssh game-host run --months 1
```

## 文档导航

- [AGENTS.md](AGENTS.md)：面向 AI 编程助手的仓库导航、跑局与扩展指南
- [玩家操作总表](docs/capabilities.md#control-research)按任务列出接入状态、操作入口和回读依据
  - [建设与经济](docs/capabilities.md#economy) · [内政与社会](docs/capabilities.md#domestic) · [外交与战争](docs/capabilities.md#diplomacy) · [陆军与海军](docs/capabilities.md#military) · [裁判与战报](docs/capabilities.md#referee)
- [游戏桥与裁判](docs/bridge.md#ssh)：开局、分步命令、中断续跑与 Linux SSH 主控说明
- [controls 扩展注册契约](docs/bridge.md#controls-registry)：扩展操作所需的 `KINDS` / `scan` / `execute` / `group`
- [席位诊断与暂停预演](docs/bridge.md#controls)提供 `continuity`、`navigation`、`confirmation` 三个 JSON 输出命令
- [模型与战报](docs/agent.md)：API 变量、单次全量决策格式与记忆规则
- [内阁 API](docs/agent.md#cabinet-api)：162 种 `kind` / 176 个公开方法速查、四板块示例与 `Cabinet + director` 接管流程
- [多国模式](docs/multi-agent.md)：`--multi` 同局配置与隔离方式
- [下一轮交接](NEXT_SESSION.md)记录 2B 收口结果与下一阶段两项工作

需自备游戏本体与模型 API；`runtime/` 存放本地存档与配置，已在 `.gitignore` 中排除。

## 社区鸣谢

感谢《维多利亚 3》Steam 创意工坊的创作者分享作品。我们在研究内阁如何判断、裁判如何核验时，参考了以下模组的脚本与界面。项目不捆绑这些模组，运行时也无需安装。

- **NightChaser** 的 [Victoria 3 Automated Warfare](https://steamcommunity.com/sharedfiles/filedetails/?id=3840648811) 展示了如何选择需要增援的战线，并在派遣后复查军团状态。
- **by天草** 的 [Command Subject Armies](https://steamcommunity.com/sharedfiles/filedetails/?id=3775175102) 展示了如何从战争中选出战线，再把目标传给军团。
- **zzzwww** 的四部作品分别提供了这些思路
  - [Supply Chain Semi-Auto Builder](https://steamcommunity.com/sharedfiles/filedetails/?id=3357811223) 根据队列负荷估算建造需求，沿产业链比较扩建地点。
  - [Auto-Apply PMs](https://steamcommunity.com/sharedfiles/filedetails/?id=3353797125) 在切换生产方式前检查当地原料价格。
  - [Auto-Diplomacy And Advanced Subject Management](https://steamcommunity.com/sharedfiles/filedetails/?id=3432933121) 在安排外交行动时预留影响力。
  - [Auto-Recruit & One-Click Recruit Commanders](https://steamcommunity.com/sharedfiles/filedetails/?id=3279201462) 展示了将领招募和调任的条件检查。
- **Angel** 的 [Smarter Ai](https://steamcommunity.com/sharedfiles/filedetails/?id=3156942400) 把建造力目标与财政、技术和原料供应联系起来。
- **苍王子** 的 [The OGAS - Your build advisor](https://steamcommunity.com/sharedfiles/filedetails/?id=3092955121) 分开处理铁路、建造部门与普通扩建，并按单位建造成本比较收益。
- **邓三科** 的 [Realism Ai Historical Flavor Mod](https://steamcommunity.com/sharedfiles/filedetails/?id=2893069455) 为债务上升时暂停施工、债务回落后恢复施工设定了不同门槛。
- **Tosun Paşa** 的 [GORA UI+](https://steamcommunity.com/sharedfiles/filedetails/?id=3724865565) 展示了如何在州列表中直接颁布和撤销法令。
- **Sena Lee** 的 [Eloquent Treaties](https://steamcommunity.com/sharedfiles/filedetails/?id=3513520927) 展示了如何并列呈现缔约双方。
- **Alexedishi 及团队** 的 [\[1.15\] Community Mod Framework](https://steamcommunity.com/sharedfiles/filedetails/?id=3385002128) 展示了如何分区添加日志面板控件。

也感谢 **Angel** 的 [AutoBuilder](https://steamcommunity.com/sharedfiles/filedetails/?id=3502212709)、**ericlanbo** 的 [自动建造助手](https://steamcommunity.com/sharedfiles/filedetails/?id=3799081636) 和 **Maxim** 的 [Economic Automation - Subsidy / Privatization](https://steamcommunity.com/sharedfiles/filedetails/?id=3759272716)。我们仅读了这三部作品的工坊介绍，分别参考了控制建材成本、核对就业与在建项目、复查新建筑补贴的思路。
