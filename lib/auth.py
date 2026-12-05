"""Webhook 鉴权：来源 IP、推送令牌与 Sentry HMAC 签名。"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from typing import Any, List, Optional

SIGNATURE_HEADER = "sentry-hook-signature"  # LangBot 会把请求头键转成小写
TOKEN_HEADER = "x-sentry-token"
MAX_TOKEN_LENGTH = 256


def parse_networks(values: List[str]) -> List[Any]:
    """把 IP / CIDR 字符串解析为网段对象，非法项忽略。"""
    networks: List[Any] = []
    for item in values:
        candidate = str(item or "").strip()
        if not candidate:
            continue
        try:
            if "/" not in candidate:
                candidate = candidate + ("/128" if ":" in candidate else "/32")
            networks.append(ipaddress.ip_network(candidate, strict=False))
        except ValueError:
            continue
    return networks


def ip_allowed(remote: Optional[str], networks: List[Any]) -> bool:
    """判断来源 IP 是否在白名单内；未配置白名单时恒为 True。"""
    if not networks:
        return True
    if not remote:
        return False
    try:
        address = ipaddress.ip_address(remote)
    except ValueError:
        return False
    return any(address in network for network in networks)


def verify_signature(secret: str, body: bytes, signature: Optional[str]) -> bool:
    """校验 Sentry 的 HMAC-SHA256 签名。

    未配置客户端密钥时不做校验（此时仍要求推送令牌）。

    Args:
        secret: 集成里的 Client Secret。
        body: 原始请求体字节。
        signature: 请求头 ``Sentry-Hook-Signature`` 的值。

    Returns:
        校验通过为 True。
    """
    if not secret:
        return True
    provided = (signature or "").strip().lower()
    if not provided:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided)


def token_matches(supplied: Optional[str], expected: str) -> bool:
    """常数时间比对推送令牌，空令牌一律不通过。"""
    candidate = (supplied or "").strip()
    if not candidate or not expected or len(candidate) > MAX_TOKEN_LENGTH:
        return False
    return hmac.compare_digest(candidate, expected)
