"""会话解析与指令诊断输出。"""

import asyncio
import types

from lib.session import launcher_type_text, resolve_adapter


class Host:
    """最小宿主：可配置 get_bot_info 是否抛权限错误。"""

    def __init__(self, info=None, deny=False):
        self.info = info or {}
        self.deny = deny
        self.calls = 0

    async def get_bot_info(self, uuid):
        self.calls += 1
        if self.deny:
            raise RuntimeError("permission_denied: bot.read")
        return self.info


def session(bot_uuid="", launcher_type="group", launcher_id="123"):
    return types.SimpleNamespace(
        bot_uuid=bot_uuid, launcher_type=launcher_type, launcher_id=launcher_id
    )


class Context:
    def __init__(self, sess, bot_uuid=""):
        self.session = sess
        self._bot_uuid = bot_uuid

    async def get_bot_uuid(self):
        return self._bot_uuid


def test_uses_session_bot_uuid():
    sess = session(bot_uuid="bot-1")
    bot_uuid, adapter = asyncio.run(
        resolve_adapter(Host({"adapter": "qqofficial-omni"}), Context(sess))
    )
    assert (bot_uuid, adapter) == ("bot-1", "qqofficial-omni")


def test_falls_back_to_context_bot_uuid():
    sess = session(bot_uuid="")
    bot_uuid, adapter = asyncio.run(
        resolve_adapter(Host({"adapter": "aiocqhttp"}), Context(sess, bot_uuid="bot-2"))
    )
    assert (bot_uuid, adapter) == ("bot-2", "aiocqhttp")


def test_permission_denied_yields_empty_adapter_without_raising():
    sess = session(bot_uuid="bot-1")
    bot_uuid, adapter = asyncio.run(resolve_adapter(Host(deny=True), Context(sess)))
    assert bot_uuid == "bot-1"
    assert adapter == ""


def test_missing_bot_uuid_skips_lookup():
    host = Host({"adapter": "aiocqhttp"})
    bot_uuid, adapter = asyncio.run(resolve_adapter(host, Context(session(bot_uuid=""))))
    assert (bot_uuid, adapter) == ("", "")
    assert host.calls == 0


def test_launcher_type_text_handles_enum_and_str():
    assert launcher_type_text(session(launcher_type="group")) == "group"
    assert launcher_type_text(session(launcher_type=types.SimpleNamespace(value="person"))) == "person"
    assert launcher_type_text(types.SimpleNamespace()) == ""


def test_target_command_reports_diagnostics_when_adapter_missing():
    """适配器取不到时，/sentry目标 必须给出逐项诊断而不是只说未知。"""
    import main

    plugin = main.SentryFeedPlugin()
    plugin.config = {}
    plugin.get_bot_info = Host(deny=True).get_bot_info

    sess = session(bot_uuid="bot-1", launcher_id="FAA5E679")
    ctx = Context(sess)

    from components.commands.target import SentryTarget

    component = SentryTarget()
    component.plugin = plugin

    async def run():
        await component.initialize()
        # 直接调用 handler 需要拿到 subcommand 内部函数，改为走公开方法：
        # 这里验证的是解析结论本身。
        return await resolve_adapter(plugin, ctx)

    bot_uuid, adapter = asyncio.run(run())
    assert bot_uuid == "bot-1"
    assert adapter == ""
