# V3 Agent · 让 AI 内阁玩《维多利亚 3》

一个内阁每月读本国简报、选行动、处理事件和来函。裁判通过本地 mod 操作一局游戏，保存月档并生成战报。**默认在 Windows 游戏 PC 上直接运行，单国开局，无需 SSH。** 同一份源码也支持 [Linux 通过 SSH 主控](docs/bridge.md#ssh)和[多国同局](docs/multi-agent.md)。

[英国月报](examples/reports/report.md) · [建造力复盘](examples/reports/建造力复盘.jpg) · [四年战报](examples/reports/四年战报.jpg) · [操作验收清单](docs/capabilities.md)

新版已在 1.15.3 实测英国单国一整月。Linux 经 SSH 主控，使用固定测试选票，从 1836 年 2 月 1 日推进到 3 月 1 日。两州的建造部门均已入队，尚未完工。真实模型的策略表现仍待评估。旧三国局另有 51 个月的历史记录。**直接派兵到战线尚未接通。**

## 先看一次离线演示

使用 Python 3.12，项目只依赖标准库。在 GitHub **Code** 菜单复制仓库 HTTPS 地址，在 PowerShell 中运行以下命令。也可以下载源码，解压后直接进入含 `v3.py` 的目录。

```powershell
git clone (Read-Host '粘贴仓库地址') v3-agent
cd v3-agent
```

拿到源码后，演示无需游戏、网络或密钥。

```powershell
python v3.py demo --out preview
```

打开 `preview\report.md`，旁边的 `evidence` 存有原票和回执。1840 年 3 月，英国下令扩建食品厂。官建队列从 0 变为 1，厂房仍是 4 级。战报会将入队与完工分开记录。

## 在 Windows 玩第一个月

**1. 建立独立配置并从桌面启动。** 先退出游戏，把路径改成自己的安装根目录。`setup` 每局只做一次。默认英国，可把 `GBR` 换成游戏中存在的国家代码。

```powershell
python v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python v3.py start
```

**2. 登记新局。** 确认游戏使用 `runtime\profile` 和 Astra Cabinet。用简体中文新建单机非铁人局，选择刚登记的国家，开启本地每月自动存档。在月初 1 日暂停，在该配置的 `save games` 下另存未压缩文本档 `opening.v3`。

```powershell
python v3.py init --save opening.v3
```

`init` 不走时。若提示已请求关闭原生 AI，保持暂停，在游戏内同日另存 `ready.v3`，再执行 `python v3.py init --save ready.v3`。也可在尚未发令时[等到下月自动存档再登记](docs/bridge.md)，这会走过一个月。不要用旧三国局或个人存档开局。

**3. 配置模型，先跑一个月。** 在同一个 PowerShell 窗口中按提示输入。使用可信的 Responses 或 Chat Completions 完整地址。模型调用会发送本国简报和历史摘要，可能收费。

```powershell
$env:V3_API_URL = Read-Host 'API 完整地址'
$env:V3_API_MODEL = Read-Host '模型标识'
$env:V3_API_KEY = [Net.NetworkCredential]::new('', (Read-Host 'API 密钥' -AsSecureString)).Password
python v3.py run --months 1
```

正常结束时游戏停在下月 1 日。查看 `runtime\reports\<回合>\report.md`。要核实效果，执行 `python v3.py verify`，再按[游戏桥说明](docs/bridge.md)重建战报。也可手动分步执行 `scan`、`decide`、`play`。

## 可选的 Linux 主控

两端放同一版本的仓库，游戏始终在 Windows 桌面启动。远程执行时，只在主控配置模型。假设 `game-host` 是已配好的 SSH 主机别名，PC 登录目录下有 `v3-agent`，`python` 指向 Python 3.12。

```bash
python3 v3.py --ssh game-host demo --out preview
```

详见[远程配置、开局和续跑](docs/bridge.md#ssh) · [接口和决策规则](docs/agent.md) · [多国模式](docs/multi-agent.md) · [开发复验](NEXT_SESSION.md)。

非官方玩家实验。请自备游戏和模型服务。分享源码时排除 `runtime/`、个人存档、密钥和从游戏生成的文件。
