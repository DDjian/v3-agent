# 游戏桥与裁判

[Windows 快速开始](../README.md) · [SSH 主控](#ssh) · [模型配置](agent.md) · [多国模式](multi-agent.md)

## Windows 桌面开局

在游戏 PC 的桌面 PowerShell 里进入仓库。先退出游戏，确认安装根目录下有 `binaries`、`game` 和 `launcher`。旧局使用 1.15.3，其他版本会提示差异并继续尝试。游戏数据表、简中标签或 GUI 变化可能影响兼容性。

```powershell
python v3.py demo --out preview
python v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python v3.py start
```

- `setup` 从本机安装提取数据表，在仓库的 `runtime` 创建独立配置和 Astra Cabinet mod。默认接管英国。另开一局时，给 `setup`、`start`、`init`、`run` 等命令都加同一个 `--runtime .\runtime-fra`，首次使用游戏安装目录外的空目录。
- `start` 读取已有配置，在桌面以窗口、调试和文件热重载模式启动游戏。要继续该隔离配置中的上次存档，可用 `python v3.py start --continue`。首次启动若窗口恢复到桌面分辨率，可在游戏设置里选择较小的窗口分辨率。确认 `runtime\profile\logs` 有新日志、Astra Cabinet 已载入。
- 新建简中、单机、非铁人局，扮演登记国家，选择本地每月自动保存。月初 1 日暂停，在 `runtime\profile\save games` 下另存未压缩文本档 `opening.v3`。

```powershell
python v3.py init --save opening.v3
```

`--save` 只填文件名，默认 `autosave.v3`。`init` 核对日期、玩家和 AI，关闭登记席位的原生 AI，时间保持不变。若首次登记提示需要新档，可选以下一种方式。

- 保留当前日期。保持暂停，在游戏内同日另存 `ready.v3`，再执行 `python v3.py init --save ready.v3`。
- 等待本地自动存档。仅在首次登记未完成、尚未发令时，让游戏走到下月 1 日暂停，等自动存档写完，再执行 `python v3.py init`。**这会走过一个月。** 英国实测采用此法，1836 年 1 月不计入内阁回合，正式起点为 2 月 1 日。

## 自动或手动推进

先在运行命令的机器上[配置模型](agent.md)。日常直接用 `python v3.py run --months 1`，按需增加月数。它会扫描、投票、派发，遇到事件或来函时单独投票并续跑。期间请勿手动走时、切换国家或读档。

想先检查每一步，可以把自动推进换成以下三条命令。

```powershell
python v3.py scan
python v3.py decide
python v3.py play
```

1. `scan` 读取本国和公开资料，生成 `runtime\rounds\<回合>\GBR.json`。默认预演组阁，`scan` 或 `run` 可加 `--no-government` 跳过。
2. `decide` 只投票。可查看同目录的 `GBR.decision.json` 与 `orders.json`。裁判检查日期、席位、编号、互斥项与到期事件。
3. `play` 核对起点和投票，先写 `submitted.json` 再派发。若月中暂停，按提示选用 **一条** 投票命令，再恢复。

|待办|投票|继续同一个月|
|---|---|---|
|事件|`python v3.py event`|`python v3.py play --resume`|
|条约来函|`python v3.py treaty`|`python v3.py play --resume`|

遇到下一个待办时重复对应步骤。若网络中断或超时，先确认游戏已暂停、原裁判已退出。已存在 `submitted.json` 或票据 `issued.json` 且缺少后续回执时，保留现场并核对，勿删除文件或重复发令。

## 查存档和战报

每月结束后，`runtime\evidence` 保存月初档副本，`runtime\rounds\<回合>` 保存投票、派发、月中票据和下月回读。`runtime\reports\<回合>\report.md` 会自动生成。调用回执只能证明发生过调用。

`verify` 可在游戏关闭后按需核对当前基线与月档，生成或比对 `save-audit.json`。要把新增核验结果写入战报，填入实际回合目录名后重建。

```powershell
python v3.py verify
$round = Read-Host 'rounds 下的回合目录名'
python v3.py report ".\runtime\rounds\$round" --out ".\runtime\reports\$round"
```

`report` 直接读回合记录。缺少匹配证据时，效果显示待核。条约来函另有当日回执，月令审计无法覆盖所有条约效果。

<a id="ssh"></a>
## 可选的 Linux 主控与 Windows 游戏 PC

两端都用 Python 3.12。各自从 GitHub 克隆仓库后 `cd v3-agent`，也可下载同一版本的源码。更新时保持两端版本一致。PC 启用 Windows OpenSSH Server，主控能用 `ssh game-host` 登录。把 `game-host` 换成自己的 SSH 别名或 `用户@主机`。本机模式无需这些配置。

**1. 在 Linux 试读旧局。** 默认远端目录为 SSH 登录目录下的 `v3-agent`，解释器为 `python`。若不同，在 Bash 里设置下列两项对应的 PC 路径。使用默认值时跳过两行 `export`。

```bash
export V3_REMOTE_DIR='D:\Projects\v3-agent'
export V3_REMOTE_PYTHON='C:\Python312\python.exe'
python3 v3.py --ssh game-host demo --out preview > remote-report.md
```

PC 保存 `preview\report.md` 和配套证据。主控可直接看标准输出，示例将正文重定向到了 `remote-report.md`。回执链接以 PC 原件为准。

**2. 在 Linux 建立独立配置。** 若 PC 已完成同一局的 `setup`，跳过此步。

```bash
python3 v3.py --ssh game-host setup --game 'D:\Games\Victoria 3' --seat GBR
```

**3. 回到 Windows 桌面。** 打开 PC 仓库目录，在桌面 PowerShell 运行 `python v3.py start`。按上面的开局步骤新建游戏、暂停并另存 `opening.v3`。`start` 只在桌面执行，SSH 会话无法显示窗口。

**4. 回到 Linux 登记、投票和推进。** 先在主控 Bash [配置模型](agent.md)。登记时如需同日另存，仍在游戏中完成，再改用新文件名。

```bash
python3 v3.py --ssh game-host init --save opening.v3
python3 v3.py --ssh game-host run --months 1
```

路径也可逐次写在子命令前。以下与上面的 `run` 二选一，每次成功执行都会推进一个月。

```bash
python3 v3.py --ssh game-host --remote-dir 'D:\Projects\v3-agent' --remote-python 'C:\Python312\python.exe' run --months 1
```

手动操作、`verify` 和 `report` 同样加 `--ssh game-host`。`--runtime`、`--game`、`--save`、回合目录及 `--out` 都在 PC 端解释。Bash 的 `>` 重定向写在主控。

每条远程命令只建立一次 `ssh -T` 连接。PC 执行脚本裁判，保管原档、战报和 `referee.lock`。投票时 PC 传来各席简报和各自历史，主控用本地 `coach` 和 `V3_API_*` 分国独立请求模型，回传选票。无需把模型密钥、整份存档或运行目录拷到对端。
