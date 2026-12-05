"""发送目标映射：UMO 拆装、适配器匹配与失败回退。"""

import asyncio
import types

from lib.targets import TargetResolver, build_umo, normalize_adapter, split_umo


def test_split_and_build_round_trip():
    assert split_umo("aiocqhttp:GroupMessage:123456") == ("aiocqhttp", "group", "123456")
    assert split_umo("qq_official:FriendMessage:u1") == ("qqofficial", "person", "u1")
    assert build_umo("aiocqhttp", "group", 123456) == "aiocqhttp:GroupMessage:123456"
    assert build_umo("qqofficial", types.SimpleNamespace(value="person"), "u1") == (
        "qqofficial:FriendMessage:u1"
    )


def test_split_rejects_bad_shapes():
    assert split_umo("aiocqhttp:GroupMessage") is None
    assert split_umo("aiocqhttp:RoomMessage:1") is None
    assert split_umo("") is None
    assert split_umo(None) is None
    assert build_umo("", "group", "1") is None
    assert build_umo("aiocqhttp", "channel", "1") is None
    assert build_umo("aiocqhttp", "group", "  ") is None


def test_adapter_aliases_are_normalized():
    assert normalize_adapter("QQ_Official") == "qqofficial"
    assert normalize_adapter("wecom_ai_bot") == "wecom"
    assert normalize_adapter("AIOCQHTTP") == "aiocqhttp"
    assert normalize_adapter(None) == ""


class FakeHost:
    """最小宿主：只实现 get_bots / get_bot_info。"""

    def __init__(self, bots, default_bot=""):
        self._bots = bots
        self.default_bot = default_bot
        self.calls = 0

    async def get_bots(self):
        self.calls += 1
        return list(self._bots.keys())

    async def get_bot_info(self, uuid):
        return self._bots[uuid]


def test_resolver_matches_adapter_and_accepts_unknown_adapter_for_single_bot():
    async def run():
        host = FakeHost(
            {
                "u-qq": {"adapter": "aiocqhttp", "enable": True},
                "u-lark": {"adapter": "lark", "enable": True},
            }
        )
        resolver = TargetResolver(host)
        assert await resolver.resolve("aiocqhttp:GroupMessage:111") == ("u-qq", "group", "111")
        assert await resolver.resolve("lark:FriendMessage:222") == ("u-lark", "person", "222")

        single = TargetResolver(FakeHost({"only": {"adapter": "dingtalk"}}))
        assert await single.resolve("aiocqhttp:GroupMessage:1") == ("only", "group", "1")

        none = TargetResolver(FakeHost({}))
        assert await none.resolve("aiocqhttp:GroupMessage:1") is None

    asyncio.run(run())


def test_resolver_honours_configured_bot_and_caches_listing():
    async def run():
        host = FakeHost({"u1": {"adapter": "aiocqhttp"}})
        host.default_bot = "forced-bot"
        resolver = TargetResolver(host)
        assert await resolver.resolve("aiocqhttp:GroupMessage:1") == ("forced-bot", "group", "1")
        assert host.calls == 0  # 固定机器人时不需要查询机器人列表

        host2 = FakeHost({"u1": {"adapter": "aiocqhttp"}})
        cached = TargetResolver(host2, cache_seconds=999)
        await cached.resolve("aiocqhttp:GroupMessage:1")
        await cached.resolve("aiocqhttp:FriendMessage:2")
        assert host2.calls == 1
        assert cached.platform_names() == ["aiocqhttp"]

    asyncio.run(run())


def test_resolver_skips_disabled_bots():
    async def run():
        host = FakeHost(
            {
                "off": {"adapter": "aiocqhttp", "enable": False},
                "on": {"adapter": "lark", "enable": True},
            }
        )
        resolver = TargetResolver(host)
        assert await resolver.resolve("aiocqhttp:GroupMessage:1") == ("on", "group", "1")

    asyncio.run(run())
