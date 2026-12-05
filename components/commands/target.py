"""``/sentry目标``：返回当前会话的 UMO，便于填写推送目标。"""

from __future__ import annotations

from typing import AsyncGenerator

from langbot_plugin.api.definition.components.command.command import Command
from langbot_plugin.api.entities.builtin.command.context import CommandReturn, ExecuteContext

from lib.session import launcher_type_text, resolve_adapter
from lib.targets import build_umo


class SentryTarget(Command):
    """显示当前会话的 UMO，可直接复制到配置里。"""

    async def initialize(self) -> None:
        await super().initialize()

        @self.subcommand(name="", help="取当前会话的 UMO", usage="sentry目标")
        async def handler(
            self: "SentryTarget", context: ExecuteContext
        ) -> AsyncGenerator[CommandReturn, None]:
            session = context.session
            bot_uuid, adapter = await resolve_adapter(self.plugin, context)

            launcher_id = getattr(session, "launcher_id", "")
            umo = build_umo(adapter, getattr(session, "launcher_type", None), launcher_id)

            lines: list[str] = []
            if umo:
                lines.append("当前会话标识（复制到「默认会话」或「项目路由规则」）：")
                lines.append(umo)
                kind = "群聊" if umo.split(":", 2)[1] == "GroupMessage" else "私聊"
                lines.append(f"类型：{kind} · 机器人：{bot_uuid}")
            else:
                # 换算失败时逐项列出原始值：能区分「拿不到适配器」与
                # 「会话 ID 不对」，而不是只回一句未知。
                lines.append("无法换算成推送目标，诊断信息：")
                lines.append(f"- 机器人 UUID：{bot_uuid or '未取到'}")
                lines.append(f"- 适配器：{adapter or '未取到（插件需要 bot.read 能力）'}")
                lines.append(f"- 会话类型：{launcher_type_text(session) or '未取到'}")
                lines.append(f"- 会话 ID：{launcher_id or '未取到'}")
                lines.append(
                    "适配器为空时先在插件权限页授予 bot.read 再重试；"
                    "会话 ID 为空则确认机器人已在该群内。"
                )
            yield CommandReturn(text="\n".join(lines))
