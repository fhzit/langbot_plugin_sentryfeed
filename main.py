"""LangBot 版 Sentry 告警推送插件主程序。

职责：
- 读取插件配置并构造服务对象（渲染、投递、去重）；
- 为 Webhook 组件与指令组件提供统一的「配置快照 + 去重器」。

导入约定：插件主模块由运行时以顶层模块 ``main`` 导入（不含包前缀），组件也以
``components.webhooks.sentry`` 形式导入，因此这里一律使用绝对导入
``from lib.xxx import ...``；``lib`` 自身是普通包，内部用相对导入。

与 AstrBot 版的差异只在「怎么收消息」：AstrBot 版本自己起 aiohttp 监听，LangBot
则通过 Webhook 组件由宿主转发请求进来，插件不再占用端口，也就不需要端口映射。
"""

from __future__ import annotations

from typing import Any, Optional

from langbot_plugin.api.definition.plugin import BasePlugin

from lib.config import SentryFeedConfig
from lib.dedup import Cooldown
from lib.log import logger
from lib.push import FeedPush
from lib.service import SentryFeed
from lib.targets import TargetResolver


class SentryFeedPlugin(BasePlugin):
    """Sentry 告警推送插件。"""

    def __init__(self):
        super().__init__()
        self._config = SentryFeedConfig()
        self._signature: Optional[tuple] = None
        self._resolver: Optional[TargetResolver] = None
        self._push: Optional[FeedPush] = None
        self._feed: Optional[SentryFeed] = None
        # 配置里可固定用某个机器人发送；留空时按目标会话的适配器匹配。
        self.default_bot = ""

    async def initialize(self) -> None:
        """插件启动：读一次配置并预热服务对象。"""
        self.refresh()

    def refresh(self) -> SentryFeedConfig:
        """按当前生效配置重建服务对象。

        配置在每次组件调用时都能读到最新值，但对象重建有成本，因此用配置指纹
        判断是否需要重建；去重器随冷却时间变化才重建，避免清空冷却窗口。
        """
        raw = self.get_config() or {}
        config = SentryFeedConfig.from_mapping(raw)
        signature = self._config_signature(raw, config)
        if signature == self._signature and self._feed is not None:
            return self._config

        previous_cooldown = None
        if self._feed is not None and self._config.cooldown_seconds == config.cooldown_seconds:
            previous_cooldown = self._feed.cooldown

        self._config = config
        self._signature = signature
        self.default_bot = str(raw.get("bot") or "").strip() if isinstance(raw, dict) else ""
        self._resolver = TargetResolver(self)
        self._push = FeedPush(self, logger, resolver=self._resolver)
        self._feed = SentryFeed(
            config,
            self._push,
            logger,
            cooldown=previous_cooldown or Cooldown(config.cooldown_seconds),
        )

        if config.dropped_targets:
            logger.warning(
                "[Sentry] 以下默认会话形状非法，已忽略：%s。"
                "正确格式示例：aiocqhttp:GroupMessage:123456789"
                "（在目标群发送 /sentry目标 取值）。",
                config.dropped_targets,
            )
        if config.dropped_rules:
            logger.warning(
                "[Sentry] 以下路由规则无法解析，已忽略：%s。"
                "格式示例：voicehub-backend=aiocqhttp:GroupMessage:123456789",
                config.dropped_rules,
            )
        return config

    @staticmethod
    def _config_signature(raw: Any, config: SentryFeedConfig) -> tuple:
        """配置指纹：值变化时才重建服务。"""
        items = tuple(sorted((key, str(value)) for key, value in vars(config).items()))
        bot = raw.get("bot") if isinstance(raw, dict) else ""
        return items + (str(bot or ""),)

    async def feed(self) -> SentryFeed:
        """返回最新的推送服务（组件入口统一走这里）。"""
        self.refresh()
        assert self._feed is not None
        return self._feed

    @property
    def config_snapshot(self) -> SentryFeedConfig:
        """最近一次解析出的配置。"""
        return self._config

    def channel_text(self) -> str:
        """给 /sentry状态 展示的通道文案。"""
        config = self._config
        if not config.webhook_token:
            return "未启用（缺少推送令牌，任何人都能伪造告警，因此拒绝接收）"
        if not config.has_targets:
            return "未启用（未配置任何推送目标）"
        return f"Webhook 组件已就绪，目标 {len(config.group_umos)} 个 / 路由 {len(config.route_rules)} 条"
