# AGENTS.md

面向在本仓库开发、测试或直接接管跑局的 AI Agent 操作指南。

## 1. 项目定位与开发原则

- **运行机制**：通过本地 GUI 脚本桥（`astra.gui` 热重载 + `debug.log` 回流）让 AI 内阁游玩《维多利亚 3》（Windows、简体中文、单机非铁人、调试模式），无截图、无模拟鼠标点击。
- **轻架构分工**：程序只管纯机械事务（读状态、菜单编号映射、发命令、月度停表、多国上下文隔离），**决策权完整留给模型**。不要新增月令数量上限、同类建造限 1、选址/PM 截断、强制两段式选专题或输出字数硬控；仅拦截同帧物理互斥与非法 ID。
- **隔离边界**：不修改游戏原安装目录、不读取或覆盖用户个人存档。所有运行期文件写入 `--runtime`（默认 `runtime/`），绝不提交 `runtime/`、密钥或本机私密路径。

## 2. 代码地图

| 模块 / 文件 | 职责 |
|---|---|
| [v3.py](v3.py) | CLI 主入口（`setup` / `start` / `init` / `scan` / `decide` / `play` / `event` / `treaty` / `run` / `verify` / `demo` / `report` / `continuity` / `navigation` / `confirmation`），支持 `--ssh <host>` 双机主控 |
| [bridge/engine.py](bridge/engine.py) | GUI 热重载脚本桥、日志窗口读取、月初自动停表 |
| [bridge/actions.py](bridge/actions.py) · [forms.py](bridge/forms.py) · `bridge/*_desk.py` | 各系统面板扫描、命令编译与物理互斥 `group()` 定义 |
| [bridge/referee.py](bridge/referee.py) · [director.py](bridge/director.py) · [campaign.py](bridge/campaign.py) | 菜单生成、选票校验、串行派发与月度主循环 |
| [bridge/monitor.py](bridge/monitor.py) · [eventdesk.py](bridge/eventdesk.py) · [letterdesk.py](bridge/letterdesk.py) · `bridge/treaty_*.py` | 月中事件与外交来函监听、停表及专会派发 |
| [bridge/continuity.py](bridge/continuity.py) · [navigation.py](bridge/navigation.py) · [confirmation.py](bridge/confirmation.py) | [席位诊断和本席暂停预演](docs/bridge.md#controls)，仅离线测试过。实机检查须先获准 |
| [bridge/remote.py](bridge/remote.py) | 单 `ssh -T` 连接主控协议（PC 跑裁判，主控跑模型） |
| [bridge/audit.py](bridge/audit.py) | 离线存档审计（`verify` 按需复核月档，战报仅复用同日同键票据的去重检查） |
| [coach/](coach/) | [briefing.py](coach/briefing.py)（单次全量简报）、[memory.py](coach/memory.py)（近 6 月隔离记忆）、[responses.py](coach/responses.py)（Responses / Chat Completions 客户端）、[profiles/](coach/profiles/)（`mandate.md` 与国家角色） |
| [presentation/](presentation/) | Markdown 战报生成与[中文标签映射](presentation/labels.py) |
| [extensions/multi_agent.py](extensions/multi_agent.py) | 多国模式换席与并发投票（`setup --multi` 启用） |

## 3. 跑局标准流程

1. **离线自检**（改代码后必跑）：
   ```sh
   python -B -m unittest discover -s tests -v
   python -B v3.py demo --out preview
   ```
2. **桌面会话约束**：`victoria3.exe` 必须在 Windows 桌面交互会话启动（`python v3.py start`），不能在 SSH Session 0 拉起游戏 GUI。使用 `--ssh <host>` 时，在 PC 桌面执行 `start`，其余命令在主控端运行。
3. **开局与自动跑局**：
   - `python v3.py setup --game <游戏安装目录> --seat <TAG>`（`<TAG>` 为任意 2–4 位国家代码）
   - 桌面运行 `python v3.py start` → 游戏内简中单机非铁人开局、开本地每月自动存档、月初 1 日暂停另存 `opening.v3`
   - `python v3.py init --save opening.v3`（首次若提示已请求关闭原生 AI，保持暂停在游戏内同日另存新档再 `init`，或等下月自动存档再登记）
   - 设置 `V3_API_URL` / `V3_API_MODEL` / `V3_API_KEY`，执行 `python v3.py run --months N`
4. **Agent 直接充当内阁（免外部 API 分步跑局）**：
   - 执行 `python v3.py scan`，读取 `runtime/rounds/<回合>/<TAG>.json`（完整状态与 `actions` 编号）
   - 在回合目录写入 `<TAG>.decision.json` 与 `orders.json`，再执行 `python v3.py play`：
     - `orders.json`：`{"turn":"<回合目录名>","picks":{"<TAG>":[1,2]}}`
     - `<TAG>.decision.json`：`{"seat":"<TAG>","date":"<日期>","provided_ids":[...],"picks":[...],"chosen":[...],"line":"...","why":"...","watch":"...","strategy":"..."}`（其中 `build` 类编号可在 `picks` 中重复以一次排建多级）
   - 若月中因事件或来函暂停，读取对应 `interrupts/` 或 `letters/` 票据目录下的 `<TAG>.json`，在该票据目录写入 `<TAG>.decision.json` 后执行 `python v3.py play --resume`。

## 4. 扩展游戏操作与提交规范

- **查阅原版绑定**：只读参考游戏安装目录下的 `game/gui/*.gui` 和 `game/common/`，优先走原生 `IsValid(...)` / `Execute(...)`，不引入截图与鼠标点击。
- **新增动作四步**：
  1. [bridge/actions.py](bridge/actions.py)（扫描输出、动作编译及同帧互斥 `group()`）；
  2. [bridge/referee.py](bridge/referee.py)（接入 `Seat.choices`）；
  3. [presentation/labels.py](presentation/labels.py)（补充战报中文说明）；
  4. [tests/](tests/)（补充离线单测）。
- **提交前检查**：跑通全部单元测试与 `v3.py demo`，同步更新 [docs/capabilities.md](docs/capabilities.md)（严格区分“已实测可用”与“已接入，待实机验证”）。
