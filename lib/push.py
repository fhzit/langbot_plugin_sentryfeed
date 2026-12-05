"""消息投递：把渲染好的文本发给 LangBot 会话。

LangBot 平台没有入站推送以外的投递通道，主动发消息统一走
``BasePlugin.send_message(bot_uuid, target_type, target_id, MessageChain)``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Tuple


@dataclass
class PushResult:
    """一次批量投递的结果。"""

    sent: int = 0
    failed: List[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """是否至少成功投递到一个会话。"""
        return self.sent > 0


class FeedPush:
    """把文本投递到 LangBot 会话。"""

    def __init__(self, plugin: Any, logger: Any, resolver: Any = None):
        self.plugin = plugin
        self.logger = logger
        self.resolver = resolver

    @staticmethod
    def build_chain(text: str) -> Any:
        """构造 LangBot 消息链（延迟导入，便于无宿主环境下的单元测试）。"""
        from langbot_plugin.api.entities.builtin.platform import message as platform_message

        return platform_message.MessageChain([platform_message.Plain(text=text)])

    async def send_text(self, umo: str, text: str) -> Tuple[bool, str]:
        """向单个 UMO 投递一条文本。

        Args:
            umo: 目标会话。
            text: 已渲染的正文。

        Returns:
            ``(是否成功, 失败原因)``。
        """
        if self.resolver is None:
            return False, "未配置目标解析器"
        target = await self.resolver.resolve(umo)
        if target is None:
            return False, "找不到匹配该会话的平台机器人"
        bot_uuid, target_type, target_id = target
        return await self.send_target(bot_uuid, target_type, str(target_id), text)

    async def send_target(
        self, bot_uuid: str, target_type: str, target_id: str, text: str
    ) -> Tuple[bool, str]:
        """按 ``(机器人, 类型, 会话 ID)`` 直接投递（自检等已知目标时使用）。

        Args:
            bot_uuid: 机器人 UUID。
            target_type: ``person`` / ``group``。
            target_id: 用户号或群号。
            text: 已渲染的正文。

        Returns:
            ``(是否成功, 失败原因)``。
        """
        if not bot_uuid or not target_id:
            return False, "缺少机器人或会话标识"
        try:
            await self.plugin.send_message(
                bot_uuid=bot_uuid,
                target_type=target_type,
                target_id=str(target_id),
                message_chain=self.build_chain(text),
            )
        except Exception as exc:  # noqa: BLE001 - 失败原因回传给调用方
            return False, str(exc) or exc.__class__.__name__
        return True, ""

    async def push_text(self, umos: List[str], text: str) -> PushResult:
        """向多个会话推送同一条文本。

        Args:
            umos: 目标会话列表。
            text: 消息正文。

        Returns:
            成功计数与失败明细；单个目标失败不中断整批。
        """
        result = PushResult()
        for umo in umos:
            ok, reason = await self.send_text(umo, text)
            if ok:
                result.sent += 1
            else:
                self.logger.warning("[Sentry] 推送到 %s 失败: %s", umo, reason)
                result.failed.append({"umo": umo, "reason": reason})
        return result
