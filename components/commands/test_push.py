"""``/sentry测试``：向当前会话发一条自检消息，验证投递链路。"""

from __future__ import annotations

from typing import AsyncGenerator

from langbot_plugin.api.definition.components.command.command import Command
from langbot_plugin.api.entities.builtin.command.context import CommandReturn, ExecuteContext

from lib.format import format_test_message
from lib.targets import build_umo


class SentryTest(Command):
    """向当前会话发送一条测试告警。"""

    async def initialize(self) -> None:
        await super().initialize()

        @self.subcommand(name="", help="向当前会话发送测试告警", usage="sentry测试")
        async def handler(
            self: "SentryTest", context: ExecuteContext
        ) -> AsyncGenerator[CommandReturn, None]:
            plugin = self.plugin
            feed = await plugin.feed()
            session = context.session

            bot_uuid = str(getattr(session, "bot_uuid", "") or "")
            adapter = ""
            if bot_uuid:
                try:
                    info = await plugin.get_bot_info(bot_uuid) or {}
                    adapter = str(info.get("adapter") or "")
                except Exception:  # noqa: BLE001 - 适配器未知时仍可按机器人直发
                    adapter = ""

            text = format_test_message(feed.config)
            umo = build_umo(
                adapter,
                getattr(session, "launcher_type", None),
                getattr(session, "launcher_id", ""),
            )

            if umo is not None:
                outcome = await feed.send_test([umo], text)
                ok = bool(outcome.sent)
                reason = (
                    outcome.failed[0].get("reason", "")
                    if outcome.failed
                    else "未知原因"
                )
            else:
                # 适配器名不认识时按当前会话直发：自检不该被命名差异挡住。
                target_type = (
                    "group"
                    if str(getattr(getattr(session, "launcher_type", None), "value", "")).lower()
                    == "group"
                    else "person"
                )
                ok, reason = await feed.push.send_target(
                    bot_uuid, target_type, str(getattr(session, "launcher_id", "") or ""), text
                )

            if ok:
                yield CommandReturn(text="测试告警已发送到当前会话，检查上面的消息即可。")
            else:
                yield CommandReturn(text=f"测试告警发送失败：{reason}")
