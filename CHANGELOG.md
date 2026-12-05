# Changelog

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
