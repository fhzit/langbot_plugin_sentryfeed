# Changelog

## v1.0.4 - 2026-12-06

- 修复「找不到匹配该会话的平台机器人」：`get_bots()` 在 Core 里实际返回的是**机器人信息字典列表**，而 SDK 的类型标注写的是 `list[str]`。此前按标注把字典当 UUID 传给 `get_bot_info`，一个机器人都列不出来，每条告警都发不出去。
- 现在两种形状都兼容：字典直接取 `uuid` / `adapter`（顺带省掉一次 `get_bot_info` 调用），字符串仍走回查。
- 补 2 项测试覆盖字典形态与禁用机器人跳过。

## v1.0.3 - 2026-12-06

- 修复专属 Worker 下推送全部失败：Webhook 处理函数原本先返回 202、再把 `send_message` 丢进后台任务，而处理函数一返回，这次调用的授权就被回收，后台任务抛 `Plugin invocation has ended`。改为在当前调用内直接 `await` 投递，并用 8 秒超时兜住响应窗口，超时回 500 让 Sentry 明确失败而不是无限重投。
- 响应里的 `status` 随之从 `accepted` 变为 `sent`：现在返回的是投递结果，不再只是「已受理」。

## v1.0.2 - 2026-12-05

- 修复 `/sentry目标` 回报「机器人适配器未知」：`get_bot_info` 属于宿主能力 `bot.read`，此前未在 manifest 声明，调用被拒绝后适配器名恒为空。已在 `spec.permissions.capabilities` 补上 `bot.read`。
- `/sentry目标` 无法换算时输出逐项诊断（机器人 UUID / 适配器 / 会话类型 / 会话 ID），并在适配器为空时提示去权限页授予 `bot.read`。
- 会话解析收敛到 `lib/session.py`，`bot_uuid` 为空时回落到 `context.get_bot_uuid()`（组件之间不能相对导入）。

## v1.0.1 - 2026-12-05

- 声明 `metadata.compatibility.langbot.min: 4.12.0`：Webhook 组件由 LangBot 4.12 起提供，4.11.x 无法加载本插件。

## v1.0.0 - 2026-12-05

首个版本，把 AstrBot 版 `astrbot_plugin_sentry_notify` 的告警语义带到 LangBot。

- Webhook 组件接收 Sentry / GlitchTip 推送：支持内部集成 issue、告警规则事件、项目旧版 Webhook、指标告警四种载荷。
- 按项目路由（slug / 名称 / 数字 ID，`*` 兜底），未命中回落到默认会话。
- 鉴权：来源 IP 白名单 + 推送令牌（query / 路径 / `x-sentry-token`）+ 可选 HMAC-SHA256 签名。
- 同一 issue 冷却去重；整批投递失败释放冷却，允许 Sentry 重试后再次入群。
- 两种文案风格（markdown / plain）、级别阈值、恢复通知开关、标签与环境开关、长度上限。
- 指令：`/sentry状态`、`/sentry测试`、`/sentry目标`。
