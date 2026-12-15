# V3 Agent · 让 AI 内阁玩《维多利亚 3》

通过本地 GUI 脚本桥直接读面板、下命令、管事件与月档，让大语言模型以玩家内阁身份游玩的《维多利亚 3》工具（无需截图或模拟鼠标点击）。默认单国开局，支持 Windows 本机运行或 Linux 经 SSH 主控，并内置可选多国模式。

[英国月报示例](examples/reports/report.md) · [建造力复盘](examples/reports/建造力复盘.jpg) · [四年战报](examples/reports/四年战报.jpg) · [玩家操作总表](docs/capabilities.md#control-research)

基于 Victoria 3 `1.15.3` 简体中文版，英国单国用固定选票实测过一个月。新接入的[席位诊断与暂停预演](docs/bridge.md#controls)、[同键事件和多封条约](docs/bridge.md#inbox-research)只做过离线检查。暂不支持实际派兵、派舰或代答确认窗。

## 离线演示

仅需 Python 3.12（零第三方依赖），无需游戏或 API 密钥：

```powershell
git clone https://github.com/DDjian/v3-agent.git
cd v3-agent
python v3.py demo --out preview
```

打开 `preview\report.md`，同目录下的 `evidence` 为配套回合数据。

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
