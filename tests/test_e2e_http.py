"""端到端：本地 aiohttp 服务器把真实 HTTP 请求转成 WebhookRequest，
验证「HTTP → 组件 → 后台投递 → send_message」整条链路。
"""

import asyncio
import base64
import json
import logging
import types

import pytest

pytest.importorskip("langbot_plugin")
pytest.importorskip("aiohttp")

import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402
from langbot_plugin.api.definition.components.webhook import (  # noqa: E402
    WebhookRequest,
    WebhookResponse,
)

from lib.config import SentryFeedConfig  # noqa: E402
from lib.dedup import Cooldown  # noqa: E402
from lib.push import FeedPush  # noqa: E402
from lib.service import SentryFeed  # noqa: E402
from lib.targets import TargetResolver  # noqa: E402

from test_payload import issue_payload  # noqa: E402

LOG = logging.getLogger("test")
TOKEN = "smoke-token"
GROUP = "aiocqhttp:GroupMessage:987654"


class Host:
    """最小宿主：记录主动发送。"""

    def __init__(self):
        self.sent = []
        self.default_bot = ""

    async def get_bots(self):
        return ["bot-1"]

    async def get_bot_info(self, uuid):
        return {"adapter": "aiocqhttp", "enable": True}

    async def send_message(self, bot_uuid, target_type, target_id, message_chain):
        self.sent.append((bot_uuid, target_type, target_id, message_chain[0].text))


def test_http_to_send_message_end_to_end():
    """Sentry 的 POST 走真实 HTTP 进来，最终落到 send_message。"""
    from components.webhooks.sentry import SentryWebhook

    async def run():
        host = Host()
        config = SentryFeedConfig.from_mapping(
            {"webhook_token": TOKEN, "group_umos": GROUP}
        )
        feed = SentryFeed(
            config,
            FeedPush(host, LOG, resolver=TargetResolver(host)),
            LOG,
            cooldown=Cooldown(config.cooldown_seconds),
        )
        component = SentryWebhook()
        component.plugin = types.SimpleNamespace(feed=lambda: _value(feed))

        async def bridge(request: web.Request) -> web.Response:
            # 与宿主一致：请求头键转小写、body 原样传递。
            wh_request = WebhookRequest(
                method=request.method,
                path=request.match_info.get("tail", ""),
                query=dict(request.query),
                headers={k.lower(): v for k, v in request.headers.items()},
                body=await request.read(),
                remote_addr=request.remote,
            )
            response = await component.handle(wh_request)
            assert isinstance(response, WebhookResponse)
            return web.Response(
                status=response.status,
                headers=response.headers,
                body=response.body,
            )

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", bridge)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]

        try:
            url = f"http://127.0.0.1:{port}/plugins/webhooks/inst/sentry"
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url, params={"token": TOKEN}, json=issue_payload()
                ) as response:
                    assert response.status == 202
                    body = await response.json()
                    # 同步投递：响应即代表发送已完成，不再是 accepted。
                    assert body["status"] == "sent"
                    assert body["targets"] == 1

                # 鉴权失败：无令牌 → 401，且不产生任何发送。
                async with session.post(url, json=issue_payload()) as response:
                    assert response.status == 401

            # 等后台任务把消息发出去。
            for _ in range(50):
                if host.sent:
                    break
                await asyncio.sleep(0.05)
            assert host.sent, "后台投递没有执行"
            bot_uuid, target_type, target_id, text = host.sent[-1]
            assert (bot_uuid, target_type, target_id) == ("bot-1", "group", "987654")
            assert "voicehub-web" in text
        finally:
            await site.stop()
            await runner.cleanup()

    asyncio.run(run())


async def _value(value):
    return value


def test_wire_round_trip_preserves_body_and_headers():
    """宿主与插件之间按 wire 格式传参时，签名校验仍能通过。"""
    from lib.auth import verify_signature

    import hashlib
    import hmac

    body = json.dumps(issue_payload()).encode()
    signature = hmac.new(b"cs", body, hashlib.sha256).hexdigest()
    wire = {
        "method": "post",
        "path": "",
        "query": {"token": TOKEN},
        "headers": {"sentry-hook-signature": signature},
        "body_base64": base64.b64encode(body).decode(),
        "remote_addr": "1.2.3.4",
    }
    request = WebhookRequest.from_wire(wire)
    assert request.method == "POST"
    assert request.body == body
    assert verify_signature("cs", request.body, request.headers["sentry-hook-signature"])
