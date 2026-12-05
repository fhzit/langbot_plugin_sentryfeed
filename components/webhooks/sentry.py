"""Sentry Webhook 组件：接收告警并推送到配置的会话。

地址由 LangBot 分配：``{webhook_prefix}/plugins/webhooks/{安装ID}/sentry``。
外部只能通过该地址进来，插件本身不需要监听端口，也就不必做端口映射。
"""

from __future__ import annotations

import asyncio
from typing import Any

from langbot_plugin.api.definition.components.webhook import (
    Webhook,
    WebhookRequest,
    WebhookResponse,
)

from lib.auth import ip_allowed, parse_networks, token_matches, verify_signature
from lib.service import STATUS_FAILED

# 投递超时：Sentry 的 Webhook 期望 1 秒内响应，但平台侧网络往返通常更久。
# 取 8 秒作为折中——超时即回 500 让 Sentry 标记失败，不让请求无限挂着。
DELIVER_TIMEOUT_SECONDS = 8.0


class SentryWebhook(Webhook):
    """Sentry 告警接收入口。"""

    async def handle(self, request: WebhookRequest) -> WebhookResponse:
        """处理一条 Sentry 推送。

        鉴权顺序为「来源 IP → 推送令牌 → 签名」，任一环节失败立即拒绝；业务层
        过滤（级别、冷却、路由）返回 202，避免 Sentry 因「被忽略」而反复重投。
        """
        feed = await self.plugin.feed()
        config = feed.config

        if not config.enabled:
            return WebhookResponse.json(
                {"status": "disabled", "reason": "插件未配置推送令牌"}, status=503
            )

        if not ip_allowed(request.remote_addr, parse_networks(config.allowed_ips)):
            return WebhookResponse.json(
                {"status": "forbidden", "reason": "来源 IP 不在白名单"}, status=403
            )

        supplied = (
            request.query.get("token")
            or request.headers.get("x-sentry-token")
            or (request.path or "").strip("/")
        )
        if not token_matches(supplied, config.webhook_token):
            return WebhookResponse.json({"status": "unauthorized"}, status=401)

        if not verify_signature(
            config.client_secret, request.body, request.headers.get("sentry-hook-signature")
        ):
            return WebhookResponse.json(
                {"status": "forbidden", "reason": "签名校验失败"}, status=403
            )

        try:
            payload = request.json_body()
        except ValueError:
            return WebhookResponse.json(
                {"status": "error", "reason": "请求体必须是合法 JSON"}, status=400
            )
        if not isinstance(payload, dict):
            return WebhookResponse.json(
                {"status": "error", "reason": "请求体必须是 JSON 对象"}, status=400
            )

        # Sentry 要求 1 秒内响应，但**不能**把投递丢进后台任务：
        # 专属 Worker 里处理函数一返回，本次调用的授权就被回收，
        # 后台任务再调 Host API 会抛 `Plugin invocation has ended`。
        # 因此改成在当前调用内 await 投递，用超时兜住 Sentry 的响应窗口。
        outcome, text = feed.evaluate(payload)
        if text:
            try:
                outcome = await asyncio.wait_for(
                    feed.deliver(outcome, text), timeout=DELIVER_TIMEOUT_SECONDS
                )
            except asyncio.TimeoutError:
                # 超时也要给 Sentry 一个明确结果，避免它判定失败后无限重投。
                outcome.status = STATUS_FAILED
                outcome.reason = f"投递超时（>{DELIVER_TIMEOUT_SECONDS}s）"

        status = 202 if outcome.status != STATUS_FAILED else 500
        return WebhookResponse.json(outcome.to_response(), status=status)

    def get_plugin_config(self) -> dict[str, Any]:  # pragma: no cover - 兼容旧接口
        """返回当前配置字典（SDK 老版本会调用）。"""
        return dict(getattr(self.plugin, "get_config", lambda: {})() or {})
