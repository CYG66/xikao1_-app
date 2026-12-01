from __future__ import annotations

import socket

import pytest


def test_model_double_cannot_be_used(model_double) -> None:
    with pytest.raises(RuntimeError, match="model double invoked"):
        model_double(prompt="draw a circle")
    assert model_double.calls == 1


def test_external_network_is_blocked() -> None:
    with pytest.raises(OSError, match="zero-model guard"):
        socket.create_connection(("example.com", 443), timeout=0.1)
    with pytest.raises(OSError, match="zero-model guard"):
        socket.getaddrinfo("example.com", 443)
