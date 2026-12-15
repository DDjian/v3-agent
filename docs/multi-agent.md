# 可选多国模式

默认单国，`setup --seat GBR` 可接受任意 2–4 位国家代码。需要让多个内阁同局博弈时，在新运行目录用 `--multi` 指定参与国家即可（使用仓库内置的 [多国扩展](../extensions/multi_agent.py)，无需额外安装）。

## 启动多国对局

在 Windows 桌面 PowerShell 运行：

```powershell
python v3.py setup --game 'D:\Games\Victoria 3' --multi GBR FRA PRU --runtime .\runtime-multi
python v3.py start --runtime .\runtime-multi
```

在游戏内新建单机非铁人局，任选其中一个国家开局并在月初 1 日暂停另存文本档，随后登记并推进（[Linux 主控](bridge.md#ssh)把 `python v3.py` 换为 `python3 v3.py --ssh game-host`，`start` 仍在桌面运行）：

```powershell
python v3.py init --runtime .\runtime-multi --save opening.v3
python v3.py run --runtime .\runtime-multi --months 1
```

## 隔离与当前状态

- 投票时按国家并发请求模型，每个请求仅包含本国简报、本国历史和游戏内公开信息。
- 月中事件和外交来函仅投递给当事国；裁判在同一游戏内串行换席执行并保存。
- 旧版曾跑过英/法/普三国 51 个月；新版单仓库 `--multi` 流程已通过离线单测，尚待实机复测。
