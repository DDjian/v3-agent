# 游戏桥与裁判

[Windows 快速开始](../README.md) · [SSH 主控](#ssh) · [模型配置](agent.md) · [多国模式](multi-agent.md)

## Windows 桌面开局

退出游戏后，在 Windows 桌面 PowerShell 进入仓库根目录运行（测试基于 1.15.3 简体中文版，其他版本会提示差异并继续尝试）：

```powershell
python v3.py demo --out preview
python v3.py setup --game 'D:\Games\Victoria 3' --seat GBR
python v3.py start
```

- `setup` 从安装目录提取游戏表与本地化索引，在 `runtime/` 下建立隔离配置和本地 mod（不修改游戏原目录与个人存档）。若要同时维护多局，为各命令统一传入 `--runtime .\runtime-fra` 即可。
- `start` 在桌面以窗口、调试与文件热重载模式拉起游戏；加 `--continue` 可直接续玩该配置的上次存档。确认游戏已加载 **Astra Cabinet**。
- 新建简体中文、单机、非铁人局，选择登记的国家，开启本地每月自动保存。在月初 1 日暂停，在 `runtime\profile\save games` 下另存未压缩文本档 `opening.v3`，执行：

```powershell
python v3.py init --save opening.v3
```

`--save` 默认读取 `autosave.v3`。`init` 只登记席位并关闭所选国家的原生 AI，不推进日期。若首次登记提示需要新档，保持暂停在游戏内同日另存一个新档再 `init --save 新档名.v3`，或等游戏走到下月自动存档后再登记。

## 自动推进与分步调试

先[配置模型环境变量](agent.md)。日常直接用 `run` 连续推进：

```powershell
python v3.py run --months 1
```

`run` 会自动完成扫描、投票、派发，遇月中事件或来函自动停表投票并续跑，跨月后暂停在下月 1 日。期间不要手动走时、切国或读档。

如需逐步检查，也可拆成三条命令：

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

若因超时或网络异常中断，先确认游戏处于暂停状态，再决定核对现场还是重跑；进程异常残留的 `referee.lock` 会在下一次启动时自动识别死锁并清理。

## 存档、审计与战报

每月完成后，`runtime\evidence\` 保存月初档副本，`runtime\rounds\<回合>\` 保存投票、派发、中断票据与回读摘要，`runtime\reports\<回合>\report.md` 自动生成。

如需对已完成回合逐条比对前后存档状态变化，可离线按需运行 `verify` 生成 `save-audit.json`，再重建战报：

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
1. 在 Linux 初始化与试跑离线演示：`python3 v3.py --ssh game-host setup --game 'D:\Games\Victoria 3' --seat GBR`
2. 回到 Windows 桌面 PowerShell 拉起游戏 GUI：`python v3.py start`（GUI 窗口必须在桌面会话启动）
3. 回到 Linux 配置模型并推进：`python3 v3.py --ssh game-host init --save opening.v3 && python3 v3.py --ssh game-host run --months 1`

每次远程命令只建立一次 `ssh -T` 连接：PC 负责游戏桥、存档与锁文件，只把各席简报和本国历史传给 Linux 主控调模型，密钥与模型请求不经过 PC。
