"""Fail-closed zero-model guard for the Scheme A / A1 test subtree.

The repository-wide conftest already blocks non-loopback sockets by default,
but it allows an explicit opt-in.  A1 has a stricter rule: an offline foundation
test may never opt in, may never hold a model credential, and its model double
must raise if anything tries to call it.
"""

from __future__ import annotations

import os
import socket
from typing import Any

import pytest

_MODEL_KEY_NAMES = (
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "QWEN_API_KEY",
    "KIMI_API_KEY",
    "GLM_API_KEY",
    "MINIMAX_API_KEY",
    "ARK_API_KEY",
    "VOLCENGINE_API_KEY",
    "DOUBAO_API_KEY",
    "XLINE_MODEL_API_KEY",
)

_LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}


def _is_loopback(address: Any) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    text = str(host).strip().strip("[]").lower()
    if text in _LOOPBACK:
        return True
    try:
        import ipaddress

        parsed = ipaddress.ip_address(text)
        return parsed.is_loopback or parsed.is_unspecified
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def zero_model_guard(monkeypatch):
    if os.getenv("XLINE_ALLOW_EXTERNAL_TEST_NETWORK", "").strip() == "1":
        pytest.fail("A1 tests must never opt into external test network")
    for name in _MODEL_KEY_NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XLINE_OFFLINE_MODEL_GUARD", "1")

    originals = {
        "connect": socket.socket.connect,
        "connect_ex": socket.socket.connect_ex,
        "create_connection": socket.create_connection,
        "getaddrinfo": socket.getaddrinfo,
    }

    def guard_socket(name):
        original = originals[name]

        def guarded(self, address, *args, **kwargs):
            if not _is_loopback(address):
                raise OSError("A1 zero-model guard: external network is blocked")
            return original(self, address, *args, **kwargs)

        return guarded

    def guard_create_connection(address, *args, **kwargs):
        if not _is_loopback(address):
            raise OSError("A1 zero-model guard: external network is blocked")
        return originals["create_connection"](address, *args, **kwargs)

    def guard_getaddrinfo(host, *args, **kwargs):
        if not _is_loopback(host):
            raise OSError("A1 zero-model guard: DNS/network is blocked")
        return originals["getaddrinfo"](host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", guard_socket("connect"))
    monkeypatch.setattr(socket.socket, "connect_ex", guard_socket("connect_ex"))
    monkeypatch.setattr(socket, "create_connection", guard_create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", guard_getaddrinfo)
    yield


class ModelDouble:
    """A model stand-in that can only be used to prove no call happened."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        raise RuntimeError("A1 model double invoked: real model calls are frozen")


@pytest.fixture
def model_double() -> ModelDouble:
    return ModelDouble()
