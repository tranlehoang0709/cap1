"""Security contract for the approved remote llama.cpp endpoint."""
import socket
from unittest.mock import patch

import httpx
import pytest
from pydantic import ValidationError

from app.clients.local.llama import LlamaServerAdapter, LocalLLMError
from app.core.runtime_config import LocalLLMSettings


HOST = "thickness-outshine-gathering.ngrok-free.dev"
URL = f"https://{HOST}/v1"
REMOTE = {"base_url": URL, "remote_host_allowlist": HOST}


def dns(*addresses):
    return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 443))
            for address in addresses]


@pytest.fixture
def public_dns():
    with patch("socket.getaddrinfo", return_value=dns("13.229.3.203")):
        yield


def test_approved_remote_and_loopback(public_dns):
    assert LocalLLMSettings(**REMOTE).base_url == URL
    assert LocalLLMSettings(base_url="http://127.0.0.1:8001/v1").base_url.endswith("/v1")


@pytest.mark.parametrize("url", [
    "https://evil.ngrok-free.dev/v1",
    f"http://{HOST}/v1",
    f"https://{HOST}:8443/v1",
    f"https://user:pass@{HOST}/v1",
    f"https://{HOST}/v1?next=http://127.0.0.1",
    f"https://{HOST}/v1#fragment",
    f"https://{HOST}/v1/../private",
    f"https://{HOST}.evil.test/v1",
    "https://127.0.0.1/v1",
    "http://192.168.1.1/v1",
])
def test_unapproved_urls_rejected(url, public_dns):
    with pytest.raises(ValidationError):
        LocalLLMSettings(base_url=url, remote_host_allowlist=HOST)


@pytest.mark.parametrize("addresses", [
    ("127.0.0.1",),
    ("13.229.3.203", "10.0.0.1"),
    ("169.254.169.254",),
])
def test_private_or_mixed_dns_rejected(addresses):
    with patch("socket.getaddrinfo", return_value=dns(*addresses)):
        with pytest.raises(ValidationError, match="not public"):
            LocalLLMSettings(**REMOTE)


def test_request_pins_public_ip_and_preserves_tls_host(public_dns):
    settings = LocalLLMSettings(**REMOTE, api_key="test-key")
    adapter = LlamaServerAdapter(settings)
    request = adapter._request("GET", "/models", headers=adapter._headers())
    assert str(request.url) == "https://13.229.3.203/v1/models"
    assert request.headers["host"] == HOST
    assert request.headers["ngrok-skip-browser-warning"] == "true"
    assert request.extensions["sni_hostname"] == HOST
    assert adapter._http().follow_redirects is False


def test_rebinding_is_rechecked_before_each_request(public_dns):
    settings = LocalLLMSettings(**REMOTE, api_key="test-key")
    adapter = LlamaServerAdapter(settings)
    with patch("socket.getaddrinfo", return_value=dns("10.0.0.1")):
        with pytest.raises(LocalLLMError, match="unsafe_or_unavailable_remote_dns"):
            adapter._request("POST", "/chat/completions", headers=adapter._headers(), json={})
