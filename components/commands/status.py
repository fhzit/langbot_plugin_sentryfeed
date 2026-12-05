"""``/sentry状态``：查看 Webhook 组件状态、目标数量与运行统计。"""

from __future__ import annotations

from typing import AsyncGenerator

from langbot_plugin.api.definition.components.command.command import Command
from langbot_plugin.api.entities.builtin.command.context import CommandReturn, ExecuteContext


class SentryStatus(Command):
    """输出插件当前的运行状态。"""

    async def initialize(self) -> None:
        await super().initialize()

        @self.subcommand(name="", help="查看 Sentry 告警推送状态", usage="sentry状态")
        async def handler(
            self: "SentryStatus", context: ExecuteContext
        ) -> AsyncGenerator[CommandReturn, None]:
            plugin = self.plugin
            feed = await plugin.feed()
            config = feed.config
            stats = feed.stats

            lines = [
                "Sentry 告警推送状态",
                f"- 通道：{plugin.channel_text()}",
                f"- 默认会话：{len(config.group_umos)} 个；路由规则：{len(config.route_rules)} 条",
                f"- 级别阈值：{config.min_level}；冷却：{config.cooldown_seconds}s；"
                f"恢复通知：{'开' if config.send_resolved else '关'}",
                f"- 签名校验：{'开' if config.client_secret else '关'}；"
                f"IP 白名单：{'开' if config.allowed_ips else '关'}",
                f"- 统计：收到 {stats['received']} · 推送 {stats['sent']} · 忽略 {stats['ignored']}"
                f" · 去重 {stats['deduped']} · 目标失败 {stats['failed']}",
            ]
            if stats["last_error"]:
                lines.append(f"- 最近失败原因：{stats['last_error']}")
            lines.append(
                "- Webhook 地址：LangBot 面板 → 本插件 → Webhook 地址卡片，"
                "把 token 作为 ?token= 参数拼在后面"
            )
            yield CommandReturn(text="\n".join(lines))
