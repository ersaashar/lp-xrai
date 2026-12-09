"""Pure-function tests for local API hardening helpers."""

from types import SimpleNamespace

from app.core.local_auth import (
    TOKEN_ENV,
    client_token_valid,
    http_request_authorized,
    is_loopback_client,
    origin_allowed,
    websocket_authorized,
)


def _request(host):
    return SimpleNamespace(client=SimpleNamespace(host=host))


def test_loopback_hosts_allowed():
    assert is_loopback_client(_request("127.0.0.1")) is True
    assert is_loopback_client(_request("::1")) is True


def test_non_loopback_hosts_rejected():
    assert is_loopback_client(_request("192.168.1.5")) is False
    assert is_loopback_client(SimpleNamespace(client=None)) is False


def test_origin_allowed():
    assert origin_allowed(None) is True
    assert origin_allowed("") is True
    assert origin_allowed("null") is True
    assert origin_allowed("http://localhost:5173") is True
    assert origin_allowed("http://127.0.0.1:18000") is True
    assert origin_allowed("http://localhost:18000") is True
    assert origin_allowed("https://evil.example") is False
    assert origin_allowed("http://localhost:3000") is False


def test_token_requires_match(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, "launch-token")
    assert client_token_valid("launch-token") is True
    assert client_token_valid("wrong") is False
    assert client_token_valid(None) is False


def test_token_fails_closed_without_config(monkeypatch):
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    assert client_token_valid("launch-token") is False
    monkeypatch.setenv(TOKEN_ENV, "   ")
    assert client_token_valid("   ") is False


def test_preflight_always_passes(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, "launch-token")
    assert http_request_authorized("OPTIONS", None, True) is True


def test_token_required_for_every_method(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, "launch-token")
    for method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"):
        assert http_request_authorized(method, "launch-token", True) is True
        assert http_request_authorized(method, "wrong", True) is False
        assert http_request_authorized(method.lower(), None, True) is False


def test_dev_without_token_allows_reads(monkeypatch):
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    assert http_request_authorized("GET", None, False) is True
    assert http_request_authorized("POST", None, False) is True


def test_packaged_without_token_refuses_writes(monkeypatch):
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    assert http_request_authorized("GET", None, True) is True
    assert http_request_authorized("POST", None, True) is False


def test_websocket_token_rule(monkeypatch):
    monkeypatch.setenv(TOKEN_ENV, "launch-token")
    assert websocket_authorized("launch-token") is True
    assert websocket_authorized("wrong") is False
    assert websocket_authorized(None) is False
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    assert websocket_authorized(None) is True
