# 可选多国模式

默认单国，`setup --seat GBR` 可省略席位参数。国家代码为 2 至 4 位大写字母或数字，需在所选存档中实际存在。若要让两个或更多内阁同局，在新的运行目录用 `--multi` 指定不同的国家。无需另装扩展。

## 用三个国家开一局

先退出游戏，在 Windows 桌面 PowerShell 的仓库根目录运行。

```powershell
python v3.py setup --game 'D:\Games\Victoria 3' --multi GBR FRA PRU --runtime .\runtime-multi
python v3.py start --runtime .\runtime-multi
```

按[游戏桥说明](bridge.md)新建单机非铁人游戏，扮演所列国家之一，月初暂停并另存文本档。登记成功后[配置模型](agent.md)，再推进一个月。

```powershell
python v3.py init --runtime .\runtime-multi --save opening.v3
python v3.py run --runtime .\runtime-multi --months 1
```

[Linux 主控](bridge.md#ssh)使用同一套命令，在主控把 `python v3.py` 换为 `python3 v3.py --ssh game-host`，运行目录可写成 `--runtime runtime-multi`。`start` 仍在 Windows 桌面执行。切回单国时使用对应的运行目录和该局存档。

## 信息与操作边界

[多国扩展](../extensions/multi_agent.py)按国家并发投票，每个模型请求只带本国简报、本国历史和公开信息。月中事件或来函只发给有关国家。PC 裁判在同一局暂停时串行换席、执行和保存。操作者能读取合并记录，内阁之间的隔离依靠分国投递。

旧三国局的验收数据见[操作清单](capabilities.md)。新版本的多国流程和新增国家尚待实机复验。
