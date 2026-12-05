# Sentry 告警推送（LangBot）

把 Sentry / GlitchTip 的 Webhook 告警转发到 LangBot 的指定群聊或私聊。

与 AstrBot 版（`astrbot_plugin_sentry_notify`）语义一致：同一套载荷解析、路由规则与
文案风格。区别只在接入方式——LangBot 通过 **Webhook 组件**由宿主转发请求，
插件不占端口，也不需要额外做端口映射。

## 功能

- 支持 Sentry 的四种推送形状：内部集成 issue webhook、告警规则事件 webhook、项目旧版 Webhook、指标告警 webhook；GlitchTip 的 issue 推送同样可用。
- 按项目路由：slug / 名称 / 数字 ID 都能匹配，支持 `*` 兜底与全局默认会话。
- 鉴权三层：来源 IP 白名单 → 推送令牌 → 可选 HMAC-SHA256 签名（`Sentry-Hook-Signature`）。
- 同一 issue 冷却去重，避免错误爆发时刷屏；整批投递失败会释放冷却，便于 Sentry 重试。
- 级别阈值过滤、「已恢复」通知开关、标签与环境展示开关、单条消息长度上限。
- 两种文案风格：`markdown`（默认）与 `plain`（QQ 等不渲染 Markdown 的客户端）。
- 三条指令：`/sentry状态`、`/sentry测试`、`/sentry目标`。

## 前置条件

**Webhook 组件需要 LangBot 4.12.0 及以上**（插件 SDK ≥ 0.7.27）。4.11.x 的 SDK
没有 Webhook 组件类型，插件会加载失败；这一点已在 `manifest.yaml` 的
`metadata.compatibility.langbot.min` 里声明，面板安装时会校验。

## 安装

1. 用 LangBot 面板「插件 → 安装」上传 `.lbpkg`，或把仓库放进插件目录。
2. 在插件配置里填 `webhook_token` 与推送目标，保存后重载插件。
3. 打开插件详情页的 **Webhook 地址** 卡片，得到形如
   `{webhook_prefix}/plugins/webhooks/{安装ID}/sentry` 的地址。

> `webhook_prefix` 与机器人 Webhook 回调共用 `api.webhook_prefix` 配置，必须是外部
> 能访问到的地址；Sentry 在公网，所以这里要填公网域名（走 HTTPS 更稳妥）。

## 配置

| 字段 | 说明 |
| --- | --- |
| `webhook_token` | **必填**。随机令牌，作为 `?token=` 拼在 Webhook 地址后面；留空时组件拒绝接收。 |
| `client_secret` | 可选，内部集成的 Client Secret；填写后校验请求签名。 |
| `allowed_ips` | 可选，来源 IP 白名单，支持 CIDR。 |
| `group_umos` | 默认会话，每行一个 UMO，路由规则没命中时使用。 |
| `route_rules` | 项目路由规则，每行 `项目=会话1,会话2`，`*` 为兜底。 |
| `bot` | 可选，固定用哪个机器人发送；留空按目标会话的适配器自动匹配。 |
| `min_level` | 最低推送级别，默认 `warning`。 |
| `format_style` | `markdown`（默认）或 `plain`。 |
| `message_prefix` | 首行前缀，默认 `Sentry 告警`。 |
| `include_tags` / `include_environment` | 是否展示标签与环境。 |
| `cooldown_seconds` | 同一 issue 冷却秒数，默认 `300`，`0` 表示不去重。 |
| `max_message_chars` | 单条消息最大长度，默认 `1200`。 |
| `send_resolved` | 是否推送「已恢复」通知。 |

会话标识（UMO）形如 `适配器:消息类型:会话ID`，例如
`aiocqhttp:GroupMessage:123456789`。取法：把机器人拉进目标群，在群里发
`/sentry目标`，机器人会把整串发回来。

## 在 Sentry 里配置

1. Sentry → Settings → Developer Settings → Custom Integrations → **Internal Integration**。
2. Webhook URL 填 LangBot 给出的地址，并带上令牌：
   `{webhook_prefix}/plugins/webhooks/{安装ID}/sentry?token=<webhook_token>`
3. Permissions：`Issue & Event: Read`、`Webhooks`；想收告警规则触发的事件再勾 `Alert Rule Action`。
4. 订阅只勾需要的：
   - **问题（Issues）**：已创建、已解决（可选「未解决」即回归）
   - 其余（错误、评论、Seer、大小分析、生成分发）不要勾：插件不处理，只会多打一条忽略日志
5. 把集成里的 **Client Secret** 填进插件 `client_secret`，即可启用签名校验。
6. 需要「高优先级问题」这类阈值告警时，在项目 Alerts 里新建 Issue Alert，动作选
   「Send a notification via an integration」→ 选这个集成。

## 指令

| 指令 | 说明 |
| --- | --- |
| `/sentry状态` | 接口状态、目标数量、级别阈值与运行统计 |
| `/sentry测试` | 向当前会话发一条自检消息 |
| `/sentry目标` | 输出当前会话的 UMO；换算失败时列出机器人 UUID、适配器、会话类型与 ID 供排查 |

指令由 LangBot 全局 `command.prefix` 触发；如果你的前缀里没有 `/`，上面这些要用
实际前缀（例如 `!sentry状态`）。

## 消息示例

`format_style = markdown`：

```text
🚨 **Sentry 告警 · 新问题**
**TypeError: 'NoneType' object is not subscriptable**

`voicehub-backend` · 🔴 错误 · `production`
`app/api/voicehub.py in song_search`
累计 7 次 · 影响 2 人
`browser=Chrome 120` · `release=v1.2.3`
[查看详情](https://hellofhz.sentry.io/issues/4512345678/)
```

`format_style = plain`：

```text
🚨 Sentry 告警 · 新问题
TypeError: 'NoneType' object is not subscriptable
项目 voicehub-backend · 级别 🔴 错误 · 环境 production
位置 app/api/voicehub.py in song_search
累计 7 次 · 影响 2 人
标签 browser=Chrome 120 · release=v1.2.3
链接 https://hellofhz.sentry.io/issues/4512345678/
```

## 排障

- **Sentry 显示 401**：地址里的 `token` 与配置不一致，或令牌为空（空令牌时组件返回 503 拒绝服务）。
- **返回 202 但群里没消息**：看 `/sentry状态` 的「最近失败原因」；多为 UMO 形状不对（日志会打印被丢弃的取值）或目标平台不支持主动发送。
- **一直只收到第一条**：`cooldown_seconds` 冷却在起作用，调小或设 0。
- **403「签名校验失败」**：`client_secret` 与集成里不一致。
- **403「来源 IP 不在白名单」**：`allowed_ips` 没包含真实来源（反代后是代理地址）。
- **收不到任何请求**：Sentry 访问不到 `webhook_prefix`，确认该地址公网可达且走的是 LangBot 的 Webhook 路由。

## 开发

```sh
python3 -m venv .venv
.venv/bin/pip install langbot_plugin aiohttp pytest
.venv/bin/python -m pytest tests/ -q
python -m langbot_plugin.cli.__init__ build --output dist
```

测试覆盖载荷解析、文案渲染、鉴权、目标解析、组件发现、真实回环 HTTP 与投递。

## 许可

MIT
