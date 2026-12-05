"""插件配置解析。

LangBot 的配置来自 ``manifest.yaml`` 的 ``spec.config``；``text`` 字段会以字符串
保存，多行内容里常出现全角逗号与多余空格。这里统一归一化，并把「被丢弃的取值」
回报给调用方，避免管理员以为配置已生效却收不到消息。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

DEFAULT_COOLDOWN_SECONDS = 300
DEFAULT_MAX_MESSAGE_CHARS = 1200
DEFAULT_MIN_LEVEL = "warning"
DEFAULT_PREFIX = "Sentry 告警"

# 与 LangBot 会话类型保持一致：person / group。
UMO_MESSAGE_TYPES = frozenset({"FriendMessage", "GroupMessage", "OtherMessage"})
MAX_UMO_LENGTH = 512

LEVEL_ORDER = {
    "debug": 10,
    "info": 20,
    "warning": 30,
    "error": 40,
    "fatal": 50,
}


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
    return default


def _as_int(value: Any, default: int, minimum: Optional[int] = None) -> int:
    try:
        if value is None or value == "":
            return default
        result = int(value)
    except (TypeError, ValueError):
        return default
    if minimum is not None and result < minimum:
        return minimum
    return result


def _as_list(value: Any) -> List[str]:
    """把配置里的 ``text`` 字段解析为去空、去重列表。"""
    if isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    elif isinstance(value, str):
        items = value.replace("，", ",").replace("\n", ",").split(",")
    else:
        return []

    result: List[str] = []
    for item in items:
        stripped = item.strip()
        if stripped and stripped not in result:
            result.append(stripped)
    return result


def parse_umo(value: Any) -> Optional[Tuple[str, str, str]]:
    """把 ``adapter:MessageType:session_id`` 拆成三段。

    Args:
        value: 待解析的取值，通常来自插件配置。

    Returns:
        形状合法时返回三元组，否则返回 None。
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if (
        not candidate
        or len(candidate) > MAX_UMO_LENGTH
        or any(ch.isspace() for ch in candidate)
    ):
        return None
    parts = candidate.split(":", 2)
    if len(parts) != 3 or not all(parts):
        return None
    platform_id, message_type, session_id = parts
    if message_type not in UMO_MESSAGE_TYPES:
        return None
    return platform_id, message_type, session_id


def dropped_umo_values(value: Any) -> List[str]:
    """返回配置里形状非法、因而会被忽略的会话取值。"""
    return [item for item in _as_list(value) if parse_umo(item) is None]


def parse_route_rules(value: Any) -> Tuple[Dict[str, List[str]], List[str]]:
    """解析「项目 → 会话」路由规则。

    每行一条：``项目=会话1,会话2``，分隔符也可以是 ``->`` 或空白；``*`` 为兜底。
    项目标识支持 Sentry 的项目 slug / 名称 / 数字 ID，``#`` 开头为注释。

    Args:
        value: 配置里的原始取值（多行文本）。

    Returns:
        ``(规则字典, 被丢弃的行列表)``；键统一小写。
    """
    if isinstance(value, (list, tuple)):
        text = "\n".join(str(item) for item in value)
    elif isinstance(value, str):
        text = value
    else:
        return {}, []

    text = text.replace("，", ",")
    rules: Dict[str, List[str]] = {}
    dropped: List[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "->" in line:
            key, rest = line.split("->", 1)
        elif "=" in line:
            key, rest = line.split("=", 1)
        elif re.search(r"\s", line):
            key, rest = line.split(None, 1)
        else:
            dropped.append(raw_line.strip())
            continue

        key = key.strip().strip("\"'")
        if not key:
            dropped.append(raw_line.strip())
            continue

        umos = [item for item in re.split(r"[,\s]+", rest.strip()) if item]
        valid = [umo for umo in umos if parse_umo(umo)]
        if len(valid) != len(umos) or not valid:
            dropped.append(raw_line.strip())
        if not valid:
            continue

        bucket = rules.setdefault(key.lower(), [])
        for umo in valid:
            if umo not in bucket:
                bucket.append(umo)

    return rules, dropped


def _prefix_value(value: Any) -> str:
    """解析消息前缀；显式留空表示不要前缀。"""
    if value is None:
        return DEFAULT_PREFIX
    return str(value).strip()


def _format_style(value: Any) -> str:
    """只接受 markdown / plain，非法值回落到 markdown。"""
    style = str(value or "").strip().lower()
    return style if style in {"markdown", "plain"} else "markdown"


@dataclass
class SentryFeedConfig:
    """插件运行期配置。"""

    webhook_token: str = ""
    client_secret: str = ""
    allowed_ips: List[str] = field(default_factory=list)
    group_umos: List[str] = field(default_factory=list)
    route_rules: Dict[str, List[str]] = field(default_factory=dict)
    dropped_targets: List[str] = field(default_factory=list)
    dropped_rules: List[str] = field(default_factory=list)
    min_level: str = DEFAULT_MIN_LEVEL
    include_tags: bool = True
    include_environment: bool = True
    message_prefix: str = DEFAULT_PREFIX
    format_style: str = "markdown"
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS
    max_message_chars: int = DEFAULT_MAX_MESSAGE_CHARS
    send_resolved: bool = True

    @classmethod
    def from_mapping(cls, raw: Any) -> "SentryFeedConfig":
        """从 LangBot 注入的配置字典构造配置对象。"""
        mapping: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}

        min_level = str(mapping.get("min_level") or DEFAULT_MIN_LEVEL).strip().lower()
        if min_level not in LEVEL_ORDER:
            min_level = DEFAULT_MIN_LEVEL

        rules, dropped_rules = parse_route_rules(mapping.get("route_rules"))
        raw_groups = mapping.get("group_umos")
        group_umos = [umo for umo in _as_list(raw_groups) if parse_umo(umo)]

        return cls(
            webhook_token=str(mapping.get("webhook_token") or "").strip(),
            client_secret=str(mapping.get("client_secret") or "").strip(),
            allowed_ips=_as_list(mapping.get("allowed_ips")),
            group_umos=group_umos,
            route_rules=rules,
            dropped_targets=dropped_umo_values(raw_groups),
            dropped_rules=dropped_rules,
            min_level=min_level,
            include_tags=_as_bool(mapping.get("include_tags"), True),
            include_environment=_as_bool(mapping.get("include_environment"), True),
            message_prefix=_prefix_value(mapping.get("message_prefix")),
            format_style=_format_style(mapping.get("format_style")),
            cooldown_seconds=_as_int(
                mapping.get("cooldown_seconds"), DEFAULT_COOLDOWN_SECONDS, minimum=0
            ),
            max_message_chars=_as_int(
                mapping.get("max_message_chars"),
                DEFAULT_MAX_MESSAGE_CHARS,
                minimum=200,
            ),
            send_resolved=_as_bool(mapping.get("send_resolved"), True),
        )

    @property
    def enabled(self) -> bool:
        """是否具备运行条件：没有令牌等于任何人可伪造告警，直接拒绝服务。"""
        return bool(self.webhook_token)

    @property
    def has_targets(self) -> bool:
        """是否配置了至少一个推送目标。"""
        return bool(self.group_umos or any(self.route_rules.values()))

    def level_passes(self, level: str) -> bool:
        """判断级别是否达到推送阈值，未知级别按 warning 处理。"""
        current = LEVEL_ORDER.get((level or "").strip().lower(), LEVEL_ORDER["warning"])
        return current >= LEVEL_ORDER.get(self.min_level, LEVEL_ORDER[DEFAULT_MIN_LEVEL])
