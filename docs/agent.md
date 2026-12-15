# 内阁、模型与战报

## 接口配置

仅 `decide`、`event`、`treaty` 和 `run` 会调用模型接口（`demo`、`report`、`setup`、`start`、`init`、`scan`、`verify` 均不请求模型）。在运行命令的终端进程中配置以下环境变量：

| 变量 | 说明 |
|---|---|
| `V3_API_URL` | 完整接口地址，如 `https://api.openai.com/v1/responses` 或 `https://api.openai.com/v1/chat/completions`。支持局域网 `http://` 地址。 |
| `V3_API_MODEL` | 模型标识，需能按指令返回 JSON 对象。 |
| `V3_API_KEY` | 接口密钥。 |
| `V3_API_FORMAT` | 可选。路径以 `/chat/completions` 结尾时自动识别为 `chat`，其余默认 `responses`，也可显式设为 `chat` 或 `responses`。 |

使用 [Linux SSH 主控](bridge.md#ssh) 时，只需在 Linux 端设置环境变量：

```bash
read -rp 'API 完整地址 ' V3_API_URL
read -rp '模型标识 ' V3_API_MODEL
read -rsp 'API 密钥 ' V3_API_KEY && printf '\n'
export V3_API_URL V3_API_MODEL V3_API_KEY
```

[客户端](../coach/responses.py)使用 Python 标准库非流式请求，沿用系统代理配置，不附带外部工具或共享会话；Responses 请求固定 `store=false`，HTTP 429/5xx 会自动退避重试。

## 决策与记忆

- **单次全量决策**：[简报模块](../coach/briefing.py)每回合一次将本国完整面板、公开情报与本期全部可选动作编号（`actions`）提交给内阁，内阁根据[通用国策](../coach/profiles/mandate.md)与国家角色返回 `picks` 及发言、理由、观察点与策略。英、法、普已有[专属角色](../coach/profiles/)，其他国家自动使用通用内阁角色。
- **不限下单数量**：月令没有固定的数量上限，支持同月跨州排建、在 `picks` 中重复同一个 `build` 编号排建多级、同月切换多处生产方式及同商品进出口关税并设；非 `build` 编号不可重复。所有有选项的当月事件均须作答。
- **月中专会**：游戏中途弹出事件或外交来函时，只向当事国投递对应票面（`event_only` 或 `treaty_only`），单选一项执行并继续走时。
- **连续记忆**：[记忆模块](../coach/memory.py)自动汇总近 6 个已完成回合（有 `result.json`）的本国指标、策略与政策变化，并按国家严格隔离。

## 战报查看

执行 `python v3.py demo --out preview` 可生成基于[英国历史摘录](../examples/1840-03-GBR/excerpt.json)的离线示例战报 `preview/report.md`。

正式对局中，每推进完一个月都会在 `runtime/reports/<回合>/report.md` 自动生成战报；若对某月执行过 `python v3.py verify` 补全存档审计，可用 `python v3.py report <回合目录> --out <输出目录>` 重建含核验细节的战报。能力范围见[支持能力清单](capabilities.md)。
