# V3 Agent · 让 AI 内阁玩《维多利亚 3》

通过本地 GUI 脚本桥直接读面板、下命令、管事件与月档，让大语言模型以玩家内阁身份游玩的《维多利亚 3》工具（无需截图或模拟鼠标点击）。默认单国开局，支持 Windows 本机运行或 Linux 经 SSH 主控，并内置可选多国模式。

[英国月报示例](examples/reports/report.md) · [建造力复盘](examples/reports/建造力复盘.jpg) · [四年战报](examples/reports/四年战报.jpg) · [玩家操作总表](docs/capabilities.md#control-research)

基于 Victoria 3 `1.15.3` 简体中文版，目前已接入 **119 种操作 `kind`**（32 种内置核心操作 + [`bridge/controls.py`](bridge/controls.py) 下四大插件模块 87 种扩展控制），并全量接入[内阁 API](docs/agent.md#cabinet-api)（[`coach/cabinet.py`](coach/cabinet.py)，133 个公开方法，支持参数校验、中文说明、主题分组与中英文地名/海域检索）。

### 当前实机进展

| 模块 | 已接 `kind` | 已实机生效 | 主要已跑通能力与当前限制 |
|---|---:|---:|---|
| 经济建造与内政（[`bridge/domestic_controls.py`](bridge/domestic_controls.py)） | 20 | 20 | 建造队列调序/撤单、官建与建筑暂停/恢复、自动扩建、补贴、消费税、降级、吞并州、停立法/机构、科研队列、重置 PM |
| 军事陆海与将领（[`bridge/military_controls.py`](bridge/military_controls.py)） | 42 | 33 | 动员/复员、征召、兵种招募/升级/解散、将领招募/调任/晋升、派兵上前线（含跨战线转派上船，抵达验证中）、舰队任务建/改/撤、造舰队列/旗舰/改装；**`naval_mission_area`（首次指定海区）受引擎界面限制暂无法打开选区** |
| 外交、条约与集团（[`bridge/foreign_controls.py`](bridge/foreign_controls.py)） | 14 | 6 | 主动发条约、多封来信逐封拒绝/接受、外交行动（如设为宿敌）、退出国家集团、**踢出集团成员（俄国/普鲁士实测）**；博弈表态/战争目标/殖民增长/原则升级待造条件 |
| 政务、人物与确认窗（[`bridge/civic_controls.py`](bridge/civic_controls.py)） | 11 | 6 | 人物互动（扶持）、主动决议、日志按钮（大清鸦片禁令开关）、贸易补助、通用二次确认窗自动回答是/否；**逐个利益集团暂存组阁暂未改写草案**（内置 `reform` 整套改组可用），破产待补测 |

> 说明：内置 32 种传统核心操作（扩建 14 类建筑含军工基建、切 PM、税薪关税、科研、立法、机构、整套改组、事件选择/延期、外交与动员等）保留原有调用路径；端到端全板块实机闭环回归正在推进中。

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
- [席位诊断与暂停预演](docs/bridge.md#controls)提供 `continuity`、`navigation`、`confirmation` 三个 JSON 输出命令
- [模型与战报](docs/agent.md)：API 变量、单次全量决策格式与记忆规则
- [内阁 API](docs/agent.md#cabinet-api)：离线认地名、看策略提示、按名字查动作并生成 decision（orders 由调用方或示例写）
- [多国模式](docs/multi-agent.md)：`--multi` 同局配置与隔离方式
- [下一轮交接](NEXT_SESSION.md)列出现有证据、待解问题和获准后的验证顺序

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
