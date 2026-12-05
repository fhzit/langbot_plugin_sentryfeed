"""鉴权：令牌、签名与来源 IP。"""

import hashlib
import hmac

from lib.auth import ip_allowed, parse_networks, token_matches, verify_signature


def test_token_matches_is_strict():
    assert token_matches("abc", "abc") is True
    assert token_matches(" abc ", "abc") is True
    assert token_matches("abd", "abc") is False
    assert token_matches("", "abc") is False
    assert token_matches(None, "abc") is False
    assert token_matches("abc", "") is False
    assert token_matches("x" * 300, "x" * 300) is False


def test_signature_verification():
    body = b'{"action":"created"}'
    signature = hmac.new(b"secret", body, hashlib.sha256).hexdigest()

    assert verify_signature("", body, None) is True  # 未配置密钥时不校验
    assert verify_signature("secret", body, signature) is True
    assert verify_signature("secret", body, signature.upper()) is True
    assert verify_signature("secret", body, "deadbeef") is False
    assert verify_signature("secret", body, None) is False
    assert verify_signature("other", body, signature) is False


def test_ip_allowlist():
    networks = parse_networks(["172.18.0.0/16", "127.0.0.1", "2001:db8::/32", "nonsense"])
    assert ip_allowed("172.18.5.9", networks) is True
    assert ip_allowed("127.0.0.1", networks) is True
    assert ip_allowed("2001:db8::1", networks) is True
    assert ip_allowed("8.8.8.8", networks) is False
    assert ip_allowed(None, networks) is False
    assert ip_allowed("8.8.8.8", []) is True
