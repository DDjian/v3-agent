# 内阁、模型与战报

## 接口配置

运行 `decide`、`event`、`treaty` 或 `run` 时，在终端配置以下环境变量：

| 变量 | 说明 |
|---|---|
| `V3_API_URL` | 完整接口地址，如 `https://api.openai.com/v1/responses` 或 `https://api.openai.com/v1/chat/completions`。支持局域网 `http://` 地址。 |
| `V3_API_MODEL` | 模型标识，需支持 JSON 文本输出。 |
| `V3_API_KEY` | 接口密钥。 |
| `V3_API_FORMAT` | 可选。路径以 `/chat/completions` 结尾时自动识别为 `chat`，其余默认 `responses`，也可显式设为 `chat` 或 `responses`。 |

使用 [Linux SSH 主控](bridge.md#ssh) 时，只需在 Linux 端设置环境变量：

```bash
read -rp 'API 完整地址 ' V3_API_URL
read -rp '模型标识 ' V3_API_MODEL
read -rsp 'API 密钥 ' V3_API_KEY && printf '\n'
export V3_API_URL V3_API_MODEL V3_API_KEY
```

[客户端](../coach/responses.py)使用 Python 标准库非流式请求，支持 Responses（`store=false`）与 Chat Completions 接口，沿用系统代理，429/5xx 自动退避重试。

## 决策与记忆

- **单次全量决策**：[简报模块](../coach/briefing.py)每回合一次将本国完整面板、公开情报与本期全部可选动作编号（`actions`）提交给内阁，内阁根据[通用国策](../coach/profiles/mandate.md)与国家角色返回 `picks` 及发言、理由、观察点与策略。英、法、普已有[专属角色](../coach/profiles/)，其他国家使用通用内阁角色。
- **不限下单数量**：月令没有数量上限，支持同月跨州排建、在 `picks` 中重复同一个 `build` 编号排建多级、同月切换多处生产方式及同商品进出口关税并设；非 `build` 编号每项至多选一次，当月有选项的事件须逐一作答。
- **月中专会**：游戏中途弹出事件或外交来函时，只向当事国投递对应票面（`event_only` 或 `treaty_only`），单选一项执行并继续走时。
- **连续记忆**：[记忆模块](../coach/memory.py)自动汇总近 6 个已完成回合（有 `result.json`）的本国指标、策略与政策变化，并按国家严格隔离。

## 战报查看

执行 `python v3.py demo --out preview` 可生成基于[英国历史摘录](../examples/1840-03-GBR/excerpt.json)的示例战报 `preview/report.md`。

正式对局中，每月结束后会在 `runtime/reports/<回合>/report.md` 自动生成战报；若对某月运行过 `python v3.py verify` 补全存档审计，可用 `python v3.py report <回合目录> --out <输出目录>` 重建含核验细节的战报。能力范围见[支持能力清单](capabilities.md)。
