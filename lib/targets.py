"""UMO 与 LangBot 发送目标之间的映射。

配置里沿用三段式 ``adapter:MessageType:session_id``（与 AstrBot 版一致，方便两边
共用同一份目标清单）。LangBot 投递需要 ``(bot_uuid, target_type, target_id)``，
因此这里负责按适配器挑选机器人，并在没有匹配项时明确失败而不是猜一个。
"""

from __future__ import annotations

import time
from typing import Any, Callable, List, Optional, Tuple

from .config import parse_umo

# 消息类型 → LangBot 的 target_type。
LAUNCHER_BY_MESSAGE_TYPE = {"FriendMessage": "person", "GroupMessage": "group"}
MESSAGE_TYPE_BY_LAUNCHER = {value: key for key, value in LAUNCHER_BY_MESSAGE_TYPE.items()}

# 常见适配器别名：配置里允许写站点习惯的名字，匹配机器人时归一化。
ADAPTER_ALIASES = {
    "qq_official": "qqofficial",
    "qq_official_webhook": "qqofficial",
    "wecom_ai_bot": "wecom",
    "lark_webhook": "lark",
}


def normalize_adapter(name: Any) -> str:
    """把适配器名归一化（小写 + 别名），空值返回空串。"""
    text = str(name or "").strip().lower()
    return ADAPTER_ALIASES.get(text, text)


def split_umo(umo: Any) -> Optional[Tuple[str, str, str]]:
    """把 UMO 拆成 ``(适配器名, target_type, session_id)``。

    Args:
        umo: ``adapter:MessageType:session_id`` 形式的字符串。

    Returns:
        三段元组；形状不合法或消息类型未知时返回 None。
    """
    parsed = parse_umo(umo)
    if parsed is None:
        return None
    adapter, message_type, session_id = parsed
    target_type = LAUNCHER_BY_MESSAGE_TYPE.get(message_type)
    if target_type is None:
        return None
    return normalize_adapter(adapter), target_type, session_id


def build_umo(adapter: Any, target_type: Any, target_id: Any) -> Optional[str]:
    """把 LangBot 会话信息拼成 UMO。

    Args:
        adapter: 机器人适配器名（``aiocqhttp`` / ``qqofficial`` …）。
        target_type: ``person`` / ``group``（也接受枚举的 ``.value``）。
        target_id: 用户号或群号。

    Returns:
        UMO 字符串；参数不合法时返回 None。
    """
    name = normalize_adapter(adapter)
    kind = str(getattr(target_type, "value", target_type) or "").strip().lower()
    message_type = MESSAGE_TYPE_BY_LAUNCHER.get(kind)
    session_id = str(target_id or "").strip()
    if not name or message_type is None or not session_id:
        return None
    if any(char.isspace() for char in session_id):
        return None
    return f"{name}:{message_type}:{session_id}"


class TargetResolver:
    """按 UMO 选择机器人并还原发送目标。

    VoiceHub/Sentry 的一次推送可能带多个目标，逐个回查机器人信息既慢也不必要，
    因此机器人列表短期缓存；缓存只保存 ``(uuid, 适配器)``，不含会话数据。
    """

    def __init__(
        self,
        plugin: Any,
        cache_seconds: float = 60.0,
        now: Optional[Callable[[], float]] = None,
    ) -> None:
        self.plugin = plugin
        self.cache_seconds = cache_seconds
        self._now = now or time.monotonic
        self._bots_cache: Optional[Tuple[float, List[Tuple[str, str]]]] = None

    async def _bots(self) -> List[Tuple[str, str]]:
        """返回 ``[(bot_uuid, 适配器名)]``，带短期缓存。

        宿主暂不可用时返回空列表而不是抛错：调用方会把它当成「没有可用机器人」，
        告警照常记录，只是这一条发不出去。

        **契约陷阱**：SDK 的类型标注写的是 ``list[str]``（UUID 列表），但 Core 的
        ``GET_BOTS`` 从最早实现起返回的就是**机器人信息字典列表**。按标注把它当
        UUID 用会让 ``get_bot_info`` 收到整个字典，一个机器人都匹配不上
        （线上表现为每条告警都报「找不到匹配该会话的平台机器人」）。
        这里对两种形状都做兼容。
        """
        cached = self._bots_cache
        if cached is not None and (self._now() - cached[0]) < self.cache_seconds:
            return cached[1]

        bots: List[Tuple[str, str]] = []
        try:
            raw_bots = await self.plugin.get_bots()
        except Exception:  # noqa: BLE001 - 宿主异常按无机器人处理
            return []
        for entry in raw_bots or []:
            bot = await self._to_pair(entry)
            if bot is not None:
                bots.append(bot)

        self._bots_cache = (self._now(), bots)
        return bots

    async def _to_pair(self, entry: Any) -> Optional[Tuple[str, str]]:
        """把 ``get_bots()`` 的一项归一成 ``(uuid, 适配器名)``。

        entry 可能是机器人信息字典（Core 的实际行为），也可能是 UUID 字符串
        （SDK 类型标注声称的行为）。
        """
        if isinstance(entry, dict):
            uuid = str(entry.get("uuid") or entry.get("bot_uuid") or "").strip()
            if not uuid:
                return None
            adapter = normalize_adapter(entry.get("adapter") or entry.get("adapter_name"))
            enabled = entry.get("enable", True)
            if str(enabled).strip().lower() in {"false", "0", "no", "off"}:
                return None
            if not adapter:
                adapter = await self._fetch_adapter(uuid)
            return (uuid, adapter) if adapter else None

        uuid = str(entry or "").strip()
        if not uuid:
            return None
        adapter = await self._fetch_adapter(uuid)
        return (uuid, adapter) if adapter else None

    async def _fetch_adapter(self, uuid: str) -> str:
        """回查单个机器人的适配器名；失败返回空串。"""
        try:
            info = await self.plugin.get_bot_info(uuid) or {}
        except Exception:  # noqa: BLE001 - 单个机器人查询失败不影响其余
            return ""
        adapter = normalize_adapter(info.get("adapter") or info.get("adapter_name"))
        enabled = info.get("enable", True)
        if str(enabled).strip().lower() in {"false", "0", "no", "off"}:
            return ""
        return adapter

    def invalidate(self) -> None:
        """丢弃机器人缓存（配置变更或发送失败时调用）。"""
        self._bots_cache = None

    def platform_names(self) -> List[str]:
        """已缓存的机器人适配器名（未解析过目标时为空）。"""
        cached = self._bots_cache
        if not cached:
            return []
        return sorted({adapter for _, adapter in cached[1]})

    async def resolve(self, umo: str) -> Optional[Tuple[str, str, str]]:
        """把 UMO 解析为 ``(bot_uuid, target_type, target_id)``。

        Args:
            umo: 配置里的目标会话。

        Returns:
            可直接投递的目标；找不到匹配机器人时返回 None。
        """
        parts = split_umo(umo)
        if parts is None:
            return None
        adapter, target_type, target_id = parts

        configured_bot = str(getattr(self.plugin, "default_bot", "") or "").strip()
        if configured_bot:
            return configured_bot, target_type, target_id

        bots = await self._bots()
        for bot_uuid, bot_adapter in bots:
            if bot_adapter == adapter:
                return bot_uuid, target_type, target_id
        # 只有一个机器人在线时按它发送：多数部署只接一个平台。
        if len(bots) == 1:
            return bots[0][0], target_type, target_id
        return None
