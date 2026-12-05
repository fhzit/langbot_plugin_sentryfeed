"""Webhook 端到端：用真实 WebhookRequest 走一遍鉴权、路由与投递。"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import types

import pytest

pytest.importorskip("langbot_plugin")

from langbot_plugin.api.definition.components.webhook import WebhookRequest  # noqa: E402

from lib.config import SentryFeedConfig  # noqa: E402
from lib.dedup import Cooldown  # noqa: E402
from lib.push import FeedPush  # noqa: E402
from lib.service import SentryFeed  # noqa: E402
from lib.targets import TargetResolver  # noqa: E402

from test_payload import issue_payload  # noqa: E402

LOG = logging.getLogger("test")
GROUP_A = "aiocqhttp:GroupMessage:111"
GROUP_B = "aiocqhttp:GroupMessage:222"
TOKEN = "s3cret-token"


class FakeHost:
    """最小宿主：记录 send_message 调用，供断言。"""

    def __init__(self, bots=None):
        self._bots = bots or {"bot-1": {"adapter": "aiocqhttp", "enable": True}}
        self.default_bot = ""
        self.sent = []
        self.fail = False

    async def get_bots(self):
        return list(self._bots.keys())

    async def get_bot_info(self, uuid):
        return self._bots[uuid]

    async def send_message(self, bot_uuid, target_type, target_id, message_chain):
        if self.fail:
            raise RuntimeError("平台发送失败")
        text = message_chain[0].text if message_chain else ""
        self.sent.append((bot_uuid, target_type, target_id, text))

    def get_config(self):
        return dict(self._config)


def build(raw=None, host=None):
    """装配真实服务对象，返回 (feed, host, component)。"""
    from components.webhooks.sentry import SentryWebhook

    host = host or FakeHost()
    mapping = {"webhook_token": TOKEN}
    mapping.update(raw or {})
    host._config = mapping

    config = SentryFeedConfig.from_mapping(mapping)
    push = FeedPush(host, LOG, resolver=TargetResolver(host))
    feed = SentryFeed(config, push, LOG, cooldown=Cooldown(config.cooldown_seconds))

    component = SentryWebhook()
    component.plugin = types.SimpleNamespace(
        feed=_async_return(feed), config_snapshot=config
    )
    return feed, host, component


def _async_return(value):
    async def _inner():
        return value

    return _inner


def request(body=None, query=None, headers=None, path="", remote="1.2.3.4"):
    raw = json.dumps(body if body is not None else issue_payload()).encode()
    return WebhookRequest(
        method="POST",
        path=path,
        query=query or {},
        headers=headers or {},
        body=raw,
        remote_addr=remote,
    )


def call(component, req):
    return asyncio.run(component.handle(req))


def test_token_from_query_header_and_path():
    feed, host, component = build({"group_umos": GROUP_A})

    resp = call(component, request(query={"token": TOKEN}))
    assert resp.status == 202
    assert json.loads(resp.body)["status"] == "accepted"

    # 组件返回后投递在后台任务里完成：用同步入口确认目标与文案都对。
    payload = issue_payload()
    payload["data"]["issue"]["id"] = "111"
    asyncio.run(feed.handle_payload(payload))
    assert host.sent[-1][:3] == ("bot-1", "group", "111")

    payload["data"]["issue"]["id"] = "222"
    assert call(component, request(body=payload, path="/" + TOKEN)).status == 202

    payload["data"]["issue"]["id"] = "333"
    assert call(component, request(body=payload, headers={"x-sentry-token": TOKEN})).status == 202


def test_missing_or_wrong_token_is_unauthorized():
    _, host, component = build({"group_umos": GROUP_A})

    assert call(component, request()).status == 401
    assert call(component, request(query={"token": "nope"})).status == 401
    assert host.sent == []


def test_disabled_when_no_token():
    _, _, component = build({"webhook_token": "", "group_umos": GROUP_A})
    resp = call(component, request(query={"token": ""}))
    assert resp.status == 503
    assert json.loads(resp.body)["status"] == "disabled"


def test_signature_required_when_secret_set():
    _, host, component = build({"group_umos": GROUP_A, "client_secret": "cs"})

    assert call(component, request(query={"token": TOKEN})).status == 403

    body = json.dumps(issue_payload()).encode()
    signature = hmac.new(b"cs", body, hashlib.sha256).hexdigest()
    req = WebhookRequest(
        method="POST",
        path="",
        query={"token": TOKEN},
        headers={"sentry-hook-signature": signature},
        body=body,
        remote_addr="1.2.3.4",
    )
    assert asyncio.run(component.handle(req)).status == 202


def test_ip_allowlist_blocks_other_sources():
    _, _, component = build({"group_umos": GROUP_A, "allowed_ips": "10.0.0.0/8"})
    resp = call(component, request(query={"token": TOKEN}, remote="1.2.3.4"))
    assert resp.status == 403
    assert json.loads(resp.body)["reason"] == "来源 IP 不在白名单"


def test_bad_json_is_400():
    _, _, component = build({"group_umos": GROUP_A})
    req = WebhookRequest(
        method="POST", path="", query={"token": TOKEN}, headers={}, body=b"not-json", remote_addr=None
    )
    assert asyncio.run(component.handle(req)).status == 400


def test_project_route_and_cooldown():
    feed, host, _ = build(
        {"group_umos": GROUP_A, "route_rules": f"voicehub-web={GROUP_B}"}
    )

    outcome = asyncio.run(feed.handle_payload(issue_payload()))
    assert outcome.status == "sent"
    assert host.sent[-1][:3] == ("bot-1", "group", "222")

    again = asyncio.run(feed.handle_payload(issue_payload()))
    assert again.status == "ignored"
    assert "冷却" in again.reason
    assert len(host.sent) == 1


def test_failure_releases_cooldown_and_reports_stats():
    host = FakeHost()
    host.fail = True
    feed, host, _ = build({"group_umos": GROUP_A}, host=host)

    outcome = asyncio.run(feed.handle_payload(issue_payload()))
    assert outcome.status == "failed"
    assert feed.stats["last_error"] == "平台发送失败"

    host.fail = False
    retry = asyncio.run(feed.handle_payload(issue_payload()))
    assert retry.status == "sent"
