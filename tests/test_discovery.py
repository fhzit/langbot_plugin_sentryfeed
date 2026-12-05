"""组件发现与插件装配：按运行时的方式加载 manifest、Webhook 与指令。"""

import asyncio
import os
from pathlib import Path

import pytest

pytest.importorskip("langbot_plugin")

from langbot_plugin.utils.discover.engine import ComponentDiscoveryEngine  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    """按运行时的方式加载一个组件清单并实例化其类。"""
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        engine = ComponentDiscoveryEngine()
        manifest = engine.load_component_manifest(str(ROOT / name))
        assert manifest is not None, name
        cls = manifest.get_python_component_class()
        return cls
    finally:
        os.chdir(cwd)


def test_webhook_component_is_discoverable():
    cls = load("components/webhooks/sentry.yaml")
    assert cls.__name__ == "SentryWebhook"


def test_command_components_are_discoverable():
    expected = {
        "components/commands/status.yaml": "SentryStatus",
        "components/commands/test_push.yaml": "SentryTest",
        "components/commands/target.yaml": "SentryTarget",
    }
    for path, name in expected.items():
        assert load(path).__name__ == name


def test_plugin_class_boots_with_config():
    import main

    plugin = main.SentryFeedPlugin()
    plugin.config = {"webhook_token": "secret", "group_umos": "aiocqhttp:GroupMessage:1"}
    asyncio.run(plugin.initialize())

    assert plugin.config_snapshot.webhook_token == "secret"
    assert plugin.channel_text().startswith("Webhook 组件已就绪")


def test_manifest_declares_send_permission_and_components():
    text = (ROOT / "manifest.yaml").read_text(encoding="utf-8")
    assert "bot.message.send" in text
    assert "Webhook:" in text and "Command:" in text
    assert "attr: SentryFeedPlugin" in text
