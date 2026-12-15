"""Security contract for the remote llama.cpp endpoint, offline only.

DNS and transport are faked; TLS cases do a real handshake on loopback with
throw-away certificates generated per run.
"""
import asyncio
import datetime
import json
import logging
import socket
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from pydantic import ValidationError

from app.clients.local.llama import LlamaServerAdapter, LocalLLMError
from app.core.llm_config import LLMSettings
from app.core.runtime_config import LocalLLMSettings
from app.models.llm import (ConversationKey, LLMError, LLMErrorCode, LLMRequest,
                            ProviderToolCall)
from app.services.audio_context import AudioContext

HOST = "thickness-outshine-gathering.ngrok-free.dev"
URL = f"https://{HOST}/v1"
PUBLIC = "13.229.3.203"
KEY = "fixture-key-never-logged"
MODEL = "ggml-org/gemma-4-e4b-it-GGUF:Q4_0"
TOOL = {"type": "function", "function": {"name": "calendar_create_proposal",
                                         "parameters": {"type": "object"}}}


@pytest.fixture(autouse=True)
def isolated_llm_environment(monkeypatch):
    for name in ("LOCAL_LLM_BASE_URL", "LOCAL_LLM_API_KEY", "LOCAL_LLM_REMOTE_HOST_ALLOWLIST"):
        monkeypatch.delenv(name, raising=False)


class DNS:
    def __init__(self):
        self.addresses = [PUBLIC]
        self.lookups = 0

    def __call__(self, host, port, *args, **kwargs):
        self.lookups += 1
        if not self.addresses:
            raise socket.gaierror("fixture failure")
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 0, "", (a, port))
                for a in self.addresses]


@pytest.fixture
def dns(monkeypatch):
    fake = DNS()
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    return fake


def remote(**extra):
    return LocalLLMSettings(base_url=URL, remote_host_allowlist=HOST, api_key=KEY, **extra)


def loopback():
    return LocalLLMSettings(base_url="http://127.0.0.1:8001/v1", api_key=KEY)


def llm_request(tools=(TOOL,)):
    return LLMRequest(ConversationKey("u", "s", "d"), "t", "Đặt lịch họp", "Prompt", (), LLMSettings(model=MODEL),
                      tools=tools,
                      reference_time=datetime.datetime(2026, 1, 5, 8, 0, tzinfo=datetime.timezone.utc))


def sse(*choices):
    body = "".join(f"data: {json.dumps({'choices': [c]})}\n\n" for c in choices)
    return httpx.Response(200, text=body + "data: [DONE]\n\n")


TOOL_STREAM = (
    {"delta": {"reasoning_content": "hidden", "tool_calls": [
        {"index": 0, "id": "c1", "type": "function",
         "function": {"name": "calendar_create_proposal", "arguments": '{"title":'}}]}},
    {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"Họp"}'}}]}},
    {"delta": {}, "finish_reason": "tool_calls"},
)


def llama_server(seen, model=MODEL):
    def handle(request):
        seen.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": model}]})
        if request.url.path.endswith("/tokenize"):
            return httpx.Response(200, json={"tokens": [100]})
        return sse(*TOOL_STREAM)
    return handle


async def run(adapter, request):
    context = AudioContext(deadline=time.monotonic() + 5)
    return [event async for event in adapter.stream(request, context)]


def adapter_with(settings, handler, **client_options):
    adapter = LlamaServerAdapter(settings)
    adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), **client_options)
    return adapter


# --- URL and DNS validation --------------------------------------------------

def test_loopback_http_needs_no_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: pytest.fail("no DNS for loopback"))
    for url in ("http://127.0.0.1:8001/v1", "http://localhost:8001/v1/", "http://[::1]:8001/v1"):
        assert LocalLLMSettings(base_url=url).base_url == url.rstrip("/")
    assert LocalLLMSettings().base_url == "http://127.0.0.1:8001/v1"


def test_approved_public_https(dns):
    assert remote().base_url == URL


@pytest.mark.parametrize("url", [
    "https://evil.ngrok-free.dev/v1", "https://example.com/v1", f"http://{HOST}/v1",
    f"https://{HOST}:8443/v1", f"https://{HOST}:443/v1", f"https://user:pass@{HOST}/v1",
    f"https://127.0.0.1@{HOST}/v1", f"https://{HOST}/v1?next=http://127.0.0.1",
    f"https://{HOST}/v1?", f"https://{HOST}/v1#x", f"https://{HOST}/v1/", f"https://{HOST}/v1/../x",
    f"https://{HOST}./v1", f"https://{HOST.upper()}/v1", f"https://{HOST}.evil.test/v1",
    f"https://{PUBLIC}/v1", "https://127.0.0.1/v1", "https://[::1]/v1", "https://localhost/v1",
    "http://192.168.1.1/v1", "http://13.229.3.203/v1", "ftp://127.0.0.1/v1",
])
def test_unapproved_urls_rejected(url, dns):
    with pytest.raises(ValidationError):
        LocalLLMSettings(base_url=url, remote_host_allowlist=HOST)


@pytest.mark.parametrize("allowlist", [
    "", "*.ngrok-free.dev", f"{HOST},example.com", f"{HOST},*.ngrok-free.dev"])
def test_allowlist_cannot_be_empty_or_widened(allowlist, dns):
    with pytest.raises(ValidationError):
        LocalLLMSettings(base_url=URL, remote_host_allowlist=allowlist)


@pytest.mark.parametrize("address", [
    "10.0.0.1", "172.16.0.1", "192.168.1.1", "100.64.0.1", "127.0.0.1", "169.254.169.254",
    "224.0.0.1", "224.0.1.1", "239.255.255.250", "240.0.0.1", "255.255.255.255", "0.0.0.0",
    "::", "::1", "fc00::1", "fd12::1", "fe80::1", "ff02::1", "ff0e::1", "::ffff:10.0.0.1",
    "::ffff:127.0.0.1", "64:ff9b::a00:1", "2002:a00:1::", "2001:db8::1",
])
def test_non_public_dns_answers_rejected(address, dns):
    for answers in ([address], [PUBLIC, address]):
        dns.addresses = answers
        with pytest.raises(ValidationError, match="not public"):
            remote()


def test_public_ipv6_and_ipv4_preference(dns):
    dns.addresses = ["2606:4700::1111"]
    assert remote().resolve_public_remote_address() == "2606:4700::1111"
    dns.addresses = ["2606:4700::1111", PUBLIC]
    assert remote().resolve_public_remote_address() == PUBLIC


def test_dns_failure_is_fail_closed(dns):
    dns.addresses = []
    with pytest.raises(ValidationError, match="resolution failed"):
        remote()


# --- Pinning and endpoint coverage -------------------------------------------

def test_every_endpoint_is_pinned_with_original_host_and_sni(dns):
    seen = []
    adapter = adapter_with(remote(), llama_server(seen))
    events = asyncio.run(run(adapter, llm_request()))
    assert any(isinstance(e, ProviderToolCall) for e in events)
    assert [r.url.path for r in seen] == ["/v1/models", "/tokenize", "/v1/chat/completions"]
    for request in seen:
        assert request.url.host == PUBLIC and request.url.scheme == "https"
        assert request.headers["host"] == HOST
        assert request.extensions["sni_hostname"] == HOST
        assert request.headers["ngrok-skip-browser-warning"] == "true"
        assert "read" in request.extensions["timeout"]


def test_real_client_defaults_verify_tls_and_do_not_follow_redirects(dns):
    adapter = LlamaServerAdapter(remote(connect_timeout_seconds=3, timeout_seconds=11))
    client = adapter._http()
    context = client._transport._pool._ssl_context
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert client.follow_redirects is False and client._trust_env is False
    assert client.timeout.connect == 3 and client.timeout.read == 11


@pytest.mark.parametrize("path,server_root", [
    ("/models", False), ("/chat/completions", False), ("/tokenize", True)])
def test_rebinding_to_private_address_blocks_the_next_request(path, server_root, dns):
    adapter = LlamaServerAdapter(remote())
    first = asyncio.run(adapter._request("POST", path, server_root=server_root))
    dns.addresses = ["10.0.0.1"]
    assert first.url.host == PUBLIC  # already pinned; connecting cannot re-resolve it
    with pytest.raises(LocalLLMError, match="unsafe_or_unavailable_remote_dns"):
        asyncio.run(adapter._request("POST", path, server_root=server_root))


def test_rebinding_after_model_discovery_sends_no_chat_request(dns):
    seen = []
    adapter = adapter_with(remote(), llama_server(seen))
    asyncio.run(adapter.discover_model())
    seen.clear()
    dns.addresses = ["127.0.0.1"]
    with pytest.raises(LLMError) as error:
        asyncio.run(run(adapter, llm_request()))
    assert error.value.code == LLMErrorCode.NETWORK_FAILURE and seen == []


def test_unsafe_dns_before_discovery_sends_nothing_and_never_tokenizes(dns):
    seen = []
    adapter = adapter_with(remote(), llama_server(seen))
    dns.addresses = []
    with pytest.raises(LocalLLMError):
        asyncio.run(adapter.discover_model())
    assert asyncio.run(adapter._discover_channel_token()) is None and seen == []


def test_slow_dns_is_bounded_by_connect_timeout(dns, monkeypatch):
    adapter = LlamaServerAdapter(remote(connect_timeout_seconds=0.05))
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: time.sleep(0.5) or [])
    with pytest.raises(LocalLLMError):
        asyncio.run(adapter._request("GET", "/models"))


# --- Redirects ---------------------------------------------------------------

@pytest.mark.parametrize("status", [301, 302, 307, 308])
@pytest.mark.parametrize("target", [
    "http://localhost:8001/v1/models", "https://10.0.0.1/v1/models", "https://evil.example/v1/models"])
def test_redirects_are_never_followed_on_any_endpoint(status, target, dns):
    seen = []

    def redirect(request):
        seen.append(request)
        return httpx.Response(status, headers={"Location": target})

    # follow_redirects=True on the client proves the per-request override.
    adapter = adapter_with(remote(), redirect, follow_redirects=True)
    with pytest.raises(LocalLLMError, match="http_error"):
        asyncio.run(adapter.discover_model())
    assert asyncio.run(adapter._discover_channel_token()) is None
    adapter._model_id = MODEL
    with pytest.raises(LLMError):
        asyncio.run(run(adapter, llm_request()))
    assert [r.url.path for r in seen] == ["/v1/models", "/tokenize", "/v1/chat/completions"]
    assert all(r.url.host == PUBLIC and r.headers["host"] == HOST for r in seen)


# --- Native tool calling, model alias and reasoning --------------------------

def test_remote_and_loopback_send_the_same_native_payload(dns):
    bodies, events = {}, {}
    for name, settings in (("remote", remote()), ("loopback", loopback())):
        seen = []
        events[name] = asyncio.run(run(adapter_with(settings, llama_server(seen)), llm_request()))
        bodies[name] = json.loads(seen[-1].content)
        if name == "loopback":
            for request in seen:
                assert request.url.host == "127.0.0.1" and request.url.port == 8001
                assert "sni_hostname" not in request.extensions
                assert "ngrok-skip-browser-warning" not in request.headers
    assert bodies["remote"] == bodies["loopback"]
    assert events["remote"] == events["loopback"]
    body = bodies["remote"]
    assert body["model"] == MODEL and body["tools"] == [TOOL] and body["stream"] is True
    assert body["logit_bias"] == [[100, -100]]
    call = next(e for e in events["remote"] if isinstance(e, ProviderToolCall)).call
    assert (call.name, call.arguments) == ("calendar_create_proposal", '{"title":"Họp"}')


@pytest.mark.parametrize("model,suppressed", [
    (MODEL, True), ("gemma-4-12b", True),
    (r"F:\ai-models\gemma4-12b-q4_k_m.gguf", False),  # no "gemma-4": alias is required
])
def test_reasoning_suppression_depends_on_the_advertised_id(model, suppressed):
    seen = []
    adapter = adapter_with(loopback(), llama_server(seen, model))
    asyncio.run(run(adapter, llm_request()))
    assert any(r.url.path == "/tokenize" for r in seen) is suppressed
    assert ("logit_bias" in json.loads(seen[-1].content)) is suppressed


def test_windows_gguf_model_id_is_accepted():
    model = r"F:\ai-models\gemma4-12b-q4_k_m.gguf"
    assert LLMSettings(_env_file=None, model=model).model == model


@pytest.mark.parametrize("model", [
    r"F:\ai-models\..\secrets.gguf", r"F:\ai-models\model.gguf\other", "F:\\ai-models\\model.gguf\n",
    r"\\server\share\model.gguf", r"F:\ai-models\model.gguf?x=1", "bad model", "a;b", "",
])
def test_unsafe_model_ids_are_rejected(model):
    with pytest.raises(ValidationError):
        LLMSettings(_env_file=None, model=model)


def test_api_key_is_not_logged_or_exposed(dns, caplog):
    caplog.set_level(logging.DEBUG)
    adapter = adapter_with(remote(), llama_server([]))
    asyncio.run(run(adapter, llm_request()))
    assert KEY not in caplog.text and KEY not in repr(adapter.settings)


# --- TLS: real handshake on loopback with throw-away certificates ------------

def certificate(tmp_path, name, hostname):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())

    def builder(subject, issuer, public_key):
        return (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
                .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer)]))
                .public_key(public_key).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(hours=1)))

    ski = x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key())
    ca = (builder(name + " CA", name + " CA", ca_key.public_key())
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(ski, critical=False)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False),
                         critical=True)
          .sign(ca_key, hashes.SHA256()))
    leaf = (builder(hostname, name + " CA", key.public_key())
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski),
                           critical=False)
            .sign(ca_key, hashes.SHA256()))
    ca_pem, chain, private = (tmp_path / f"{name}-{part}.pem" for part in ("ca", "leaf", "key"))
    ca_pem.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    chain.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return ca_pem, chain, private


def tls_exchange(tmp_path, monkeypatch, *, cert_host, trust_test_ca):
    ca, chain, private = certificate(tmp_path, "fixture", cert_host)
    server_names, requests, lookups = [], [], []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.headers["Host"])
            body = json.dumps({"data": [{"id": "fixture-model"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    class Server(ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            pass  # rejected handshakes are expected

    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(chain, private)
    tls.sni_callback = lambda sock, name, context: server_names.append(name)
    server = Server(("127.0.0.1", 0), Handler)
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # The "pinned public address" is the loopback fixture; port 443 is remapped.
    monkeypatch.setattr(LocalLLMSettings, "resolve_public_remote_address", lambda self: "127.0.0.1")
    original = LlamaServerAdapter._request

    async def to_fixture_port(self, *args, **kwargs):
        request = await original(self, *args, **kwargs)
        request.url = request.url.copy_with(port=server.server_port)
        return request

    monkeypatch.setattr(LlamaServerAdapter, "_request", to_fixture_port)
    real_getaddrinfo = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, *a, **k: lookups.append(host) or real_getaddrinfo(host, *a, **k))
    adapter = LlamaServerAdapter(remote(max_retries=0))
    if trust_test_ca:
        adapter._client = httpx.AsyncClient(verify=ssl.create_default_context(cafile=str(ca)),
                                            trust_env=False, timeout=5)

    async def discover():
        try:
            return await adapter.discover_model()
        finally:
            await adapter.aclose()

    try:
        try:
            result = asyncio.run(discover())
        except LocalLLMError as error:
            result = error
    finally:
        server.shutdown()
        server.server_close()
    assert HOST not in [str(h) for h in lookups]  # connect never re-resolves the name
    return result, server_names, requests


def test_tls_valid_certificate_keeps_sni_and_host(tmp_path, monkeypatch):
    result, server_names, requests = tls_exchange(
        tmp_path, monkeypatch, cert_host=HOST, trust_test_ca=True)
    assert result == "fixture-model"
    assert server_names == [HOST] and requests == [HOST]


@pytest.mark.parametrize("cert_host,trust", [
    ("other.ngrok-free.dev", True),  # wrong hostname
    (HOST, False),                   # untrusted issuer against the default client
], ids=["wrong-hostname", "untrusted-issuer"])
def test_tls_invalid_certificate_sends_no_request(cert_host, trust, tmp_path, monkeypatch):
    result, _, requests = tls_exchange(tmp_path, monkeypatch, cert_host=cert_host, trust_test_ca=trust)
    assert isinstance(result, LocalLLMError) and requests == []
