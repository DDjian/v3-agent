# 下一轮交接 · 2026-12-15

**本轮接口交付仍只做离线验证；另有同日私有隔离局实验（非正式月令，未推月）。** 主线是单国内阁决策、裁判执行、战报核验。英国单国 1836 年 2–3 月的固定选票只验证过执行流程；真实模型四年记录来自旧版英法普同局。其他 2–4 位国家代码与新版多国扩展尚未验证。

## 本轮交付（仅离线）

- [内阁 API](docs/agent.md#cabinet-api)：`coach.briefing.decision_view` 自动附 `atlas`、`strategy_notes`；`coach.atlas.lookup` 按中英文/别名认地名；`coach.cabinet.Cabinet` 与 `python -m coach.cabinet` 按名字查当期合法动作并生成 `decision`（`orders.json` 由调用方或示例另写）。
- [离线示例](examples/cabinet_walkthrough.py)：用同仓 `examples/1840-03-GBR/GBR.json` 跑完认地名 → 看策略 → 查动作 → 只选明确意图的 42 号（苏格兰低地食品厂）→ 写文件；公开样例票不能复制进实局。
- [`bridge/deployment.py`](bridge/deployment.py)：裁判侧海运实验 API，未接入月令，`v3.py` 无命令。
- 以上接口只有离线单元测试。

## 已有样本边界（私有隔离局实验脚本，非正式月令）

- 陆军海运 149→6 号印度洋领地 9.20 到达，改派 10 号上安达卢西亚 10.1 在途；153→8 号未到。到达只认 `GetCurrentFront`。
- 斐济殖民确认后进度 14286，暂停 1/-1、恢复 14286；`pause_colony` 按 `IsBeingColonized` 筛会漏。
- 舰队 163 任务建→换→撤 0→1→0；`GetNumSeaRegions=0`，首次派海区未通。
- 同键 4 件先选 position=4 仍 4→0（多窗误选）。
- 1837.1.2 同日：`tag` 往返 GBR→CHI→BRZ→HAI→JAP→PRU→GBR，实测大清禁/解鸦片、巴西与海地局部操作；USA 经原版面板向 GBR 发出条约草案（英国待答 3→4），4 封来函逐封拒绝 4→0、在效条约保持 7（#177 部分，未测接受、人情或复杂条款）。
- 同日建造：`arms_industry`/`naval_fortification` 入队并撤销恢复；兵营 `pmg_training` 用 `ProductionMethod.GetSwitch(Building.Self)` 切换/切回（最终六行集合一致，返回顺序不同）；`MoveUp` 3→1、`MoveDown` 回 3。
- 详见 [docs/agent.md](docs/agent.md#cabinet-api) 的“已有实测的样本边界”。

## 待处理

- 已接入未实测：席位诊断、暂停预演、同键事件、确认窗（见 [docs/bridge.md](docs/bridge.md#controls)、[月中待办](docs/bridge.md#inbox-research)）；实际派兵、派舰、代答仍未接入。
- 实局试跑：`python v3.py scan` → `Cabinet` → decision 写入 `runtime/rounds/<回合>` → 裁判 `python v3.py play`，再核回执。
- 逐行维护 [玩家操作总表](docs/capabilities.md#control-research)，本轮按 1837.1.2 私有实验补记相关行，未改核心功能。
