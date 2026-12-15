# 内阁、模型与战报

## 连接模型

`demo`、`report`、`setup`、`start`、`init`、`scan`、`verify` 都不请求模型。`decide`、`event`、`treaty` 和自动推进 `run` 会在投票时发送本国简报、公开信息和本国历史摘要，可能产生费用。请使用可信服务，密钥只放在当前终端环境中。

|变量|填写内容|
|---|---|
|`V3_API_URL`|完整接口地址，例如 `https://api.openai.com/v1/responses` 或 `https://api.openai.com/v1/chat/completions`。兼容局域网 HTTP，明文传输只适合受信任的网络。|
|`V3_API_MODEL`|服务提供的模型标识，需能返回 JSON 文本。|
|`V3_API_KEY`|服务密钥。|
|`V3_API_FORMAT`|可省略。路径以 `/chat/completions` 结尾时自动使用 `chat`，其他地址默认 `responses`。自定义路由可显式设为 `chat` 或 `responses`。|

Windows 本机按[快速开始](../README.md)配置。使用 [SSH 主控](bridge.md#ssh)时，只在 Linux 主控运行以下 Bash 命令。

```bash
read -rp 'API 完整地址 ' V3_API_URL
read -rp '模型标识 ' V3_API_MODEL
read -rsp 'API 密钥 ' V3_API_KEY && printf '\n'
export V3_API_URL V3_API_MODEL V3_API_KEY
```

[客户端](../coach/responses.py)沿用系统代理设置，使用非流式请求，不附带工具或共享会话。Responses 请求设置 `store=false`，服务端的数据保留规则请向提供方确认。临时 HTTP 错误或无效答复可能触发重试。

## 模型可以做什么

- **月令**　[简报](../coach/briefing.py)一次提供本国可见资料、公开情报和本期动作编号。内阁按[通用国策](../coach/profiles/mandate.md)和国家角色返回 `picks`，附上发言、取舍、观察指标与策略。英、法、普已有[专属角色](../coach/profiles/)，其他国家使用通用角色。
- **选项**　没有固定的月令数量上限。可跨州排建，重复同一个 `build` 编号表示排建多级。其他编号不可重复。互斥选项仍需取舍，有选项的事件要逐一作答。若没有必答项，可交空票。财政和外交影响力由内阁权衡。
- **月中专会**　只给当事国投递一张事件票或来函，只能选一个编号。条约票注明月初资料日期和当日条款，不能改写已发月令。
- **历史**　裁判从已产生 `result.json` 的回合提取该国记录。[记忆模块](../coach/memory.py)检查席位与日期，整理近期记录、历史对照点、政策变化和上期目标。不要把多国合并战报塞进单国记忆。

模型无法直接操作游戏。PC 裁判核对票面，按原菜单执行。新增国策无法解锁尚未接入的动作。

## 如何读战报

执行 `python v3.py demo --out preview` 后，打开 `preview/report.md`。这份[英国历史摘录](../examples/1840-03-GBR/excerpt.json)只保留已选动作，不能用于发令。

- 改组合法性 73 来自预演，回读确认的是执政团体名单。食品厂入队时等级仍为 4。
- 奥斯曼来函获接受，双边有效条约从 1 份变为 2 份。两次事件均离开待办，只有一次找到了独立效果证据。
- 周收支从 £6,065 变为 £10,961，同期失业人数增加 1,240。两次周额无法直接解释整月国库变化，刚排队的项目也不能解释当月就业变化。

新局可按[复核步骤](bridge.md)检查月档，再重建带证据链接的战报。参见[操作验收清单](capabilities.md)。
