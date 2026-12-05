"""会话信息解析：从命令上下文取机器人 UUID 与适配器名。

组件由 LangBot 以顶层模块导入（``sys.path`` 临时插入插件目录），组件之间不能
用相对导入互相引用，因此这段共用逻辑放在 ``lib`` 包里。

``get_bot_info`` 属于宿主能力 ``bot.read``：插件未声明或未授予该能力时调用会抛
``permission_denied``，这里统一收敛为空适配器，由调用方展示诊断信息。
"""

from __future__ import annotations

from typing import Any, Tuple


async def resolve_adapter(plugin: Any, context: Any) -> Tuple[str, str]:
    """取当前会话的 ``(bot_uuid, adapter)``。

    会话对象上的 ``bot_uuid`` 在部分宿主版本里为空，此时回落到
    ``context.get_bot_uuid()``。

    Args:
        plugin: 插件实例（提供 ``get_bot_info``）。
        context: 命令执行上下文。

    Returns:
        ``(bot_uuid, adapter)``，两者都可能是空串。
    """
    session = getattr(context, "session", None)
    bot_uuid = str(getattr(session, "bot_uuid", "") or "")

    if not bot_uuid:
        reader = getattr(context, "get_bot_uuid", None)
        if callable(reader):
            try:
                bot_uuid = str(await reader() or "")
            except Exception:  # noqa: BLE001 - 取不到按未知处理
                bot_uuid = ""

    adapter = ""
    if bot_uuid:
        try:
            info = await plugin.get_bot_info(bot_uuid) or {}
            adapter = str(info.get("adapter") or "")
        except Exception:  # noqa: BLE001 - 权限或宿主不可用时保留空值
            adapter = ""
    return bot_uuid, adapter


def launcher_type_text(session: Any) -> str:
    """返回会话类型文本（``group`` / ``person``），取不到时返回空串。"""
    launcher_type = getattr(session, "launcher_type", None)
    return str(getattr(launcher_type, "value", launcher_type) or "").strip().lower()
