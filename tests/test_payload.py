"""载荷解析与文案渲染（与 AstrBot 版共享同一套语义）。"""

from lib.config import SentryFeedConfig
from lib.format import format_alert
from lib.payload import PayloadError, parse_alert

import pytest


def issue_payload(action="created", count="7", users=2):
    return {
        "action": action,
        "data": {
            "issue": {
                "id": "4512345678",
                "shortId": "VOICEHUB-12",
                "title": "TypeError: 'NoneType' object is not subscriptable",
                "culprit": "app/api/voicehub.py in song_search",
                "level": "error",
                "count": count,
                "userCount": users,
                "permalink": "https://sentry.io/organizations/fhz/issues/4512345678/",
                "metadata": {
                    "type": "TypeError",
                    "value": "'NoneType' object is not subscriptable",
                    "filename": "app/api/voicehub.py",
                    "function": "song_search",
                },
                "project": {"id": "42", "name": "VoiceHub Web", "slug": "voicehub-web"},
            }
        },
    }


def cfg(**overrides):
    raw = {"webhook_token": "secret"}
    raw.update(overrides)
    return SentryFeedConfig.from_mapping(raw)


def test_parse_issue_webhook():
    alert = parse_alert(issue_payload())

    assert alert.action == "created"
    assert alert.project == "voicehub-web"
    assert alert.issue_id == "4512345678"
    assert alert.event_count == 7
    assert alert.user_count == 2
    assert alert.location == "app/api/voicehub.py in song_search"
    assert alert.dedup_key == "issue:4512345678"


def test_parse_event_and_legacy_payloads():
    event_alert = {
        "action": "triggered",
        "data": {
            "event": {
                "event_id": "c0ffee",
                "title": "ValueError: boom",
                "culprit": "app/song.py in parse",
                "level": "warning",
                "tags": [["environment", "production"]],
            }
        },
    }
    alert = parse_alert(event_alert)
    assert alert.kind == "event"
    assert alert.environment == "production"
    assert alert.dedup_key == "event:c0ffee"

    legacy = {
        "project_name": "voicehub-web",
        "message": "boom",
        "id": "123",
        "level": "fatal",
        "event": {"event_id": "abc", "title": "TypeError: boom", "tags": []},
    }
    alert = parse_alert(legacy)
    assert alert.kind == "legacy"
    assert alert.level == "fatal"


def test_unknown_payload_raises():
    with pytest.raises(PayloadError):
        parse_alert({"hello": "world"})


def test_markdown_layout():
    text = format_alert(parse_alert(issue_payload()), cfg())
    lines = text.split("\n")

    assert lines[0] == "🚨 **Sentry 告警 · 新问题**"
    assert lines[1].startswith("**TypeError")
    assert lines[2] == ""
    assert "`voicehub-web`" in text
    assert "🔴 错误" in text
    assert "[查看详情](https://sentry.io/organizations/fhz/issues/4512345678/)" in text


def test_plain_layout_has_no_markdown():
    text = format_alert(parse_alert(issue_payload()), cfg(format_style="plain"))

    assert text.startswith("🚨 Sentry 告警 · 新问题")
    for symbol in ("**", "`", "[查看详情]"):
        assert symbol not in text


def test_resolved_uses_check_icon():
    text = format_alert(parse_alert(issue_payload("resolved")), cfg())
    assert text.startswith("✅")
    assert "已恢复" in text
