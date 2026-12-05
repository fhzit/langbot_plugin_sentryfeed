"""``/sentry目标``：返回当前会话的 UMO，便于填写推送目标。"""

from __future__ import annotations

from typing import AsyncGenerator

from langbot_plugin.api.definition.components.command.command import Command
from langbot_plugin.api.entities.builtin.command.context import CommandReturn, ExecuteContext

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
            bot_uuid = str(getattr(session, "bot_uuid", "") or "")
            adapter = ""
            if bot_uuid:
                try:
                    info = await self.plugin.get_bot_info(bot_uuid) or {}
                    adapter = str(info.get("adapter") or "")
                except Exception:  # noqa: BLE001 - 取不到适配器只影响展示
                    adapter = ""

            umo = build_umo(
                adapter, getattr(session, "launcher_type", None), getattr(session, "launcher_id", "")
            )
            lines = [
                "当前会话标识（复制到「默认会话」或「项目路由规则」）：",
                umo or "无法识别：机器人适配器未知",
            ]
            if umo:
                kind = "群聊" if umo.split(":", 2)[1] == "GroupMessage" else "私聊"
                lines.append(f"类型：{kind} · 机器人：{bot_uuid or '未知'}")
            yield CommandReturn(text="\n".join(lines))
