"""Internet gateway contract, offline: fake Backend, loopback servers, mocked processes.

No ngrok, no Internet, no llama-server and no database.
"""
import json
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from starlette.websockets import WebSocketDisconnect

from app import robot_gateway
from app.clients.backend import BackendCode, BackendError
from app.core.lan_config import LanSettings
from app.main import create_app
from app.models import backend as dto
from app.robot_gateway import PUBLIC_HOST, GatewayPublicSettings, RobotGateway
from tests.test_lan_bootstrap import PROOF, configured, hello  # noqa: F401  (fixture)
from tests.test_local_stt_profile import (KEY, START, STATUS, env_file, fake_server, free_port,
                                          llama_routes, needs_powershell, powershell, status)

HOST = "aiva-fixture.ngrok-free.dev"
TOKENS = {f"AI_SERVER_BACKEND_{name}_TOKEN": char * 43
          for name, char in (("DEVICE", "A"), ("CONFIG", "B"), ("QUOTA", "C"))}


@pytest.fixture(autouse=True)
def clean_gateway_environment(monkeypatch):
    import os
    for name in list(os.environ):
        if name.upper().startswith(("AI_SERVER_GATEWAY_", "AI_SERVER_LOCAL_", "LOCAL_", "NGROK_")):
            monkeypatch.delenv(name)
    monkeypatch.setitem(GatewayPublicSettings.model_config, "env_file", None)


# --- Public host ---------------------------------------------------------------

@pytest.mark.parametrize("value", [HOST, PUBLIC_HOST, "robot.example.com"])
def test_valid_public_host(value, monkeypatch):
    monkeypatch.setenv("AI_SERVER_GATEWAY_PUBLIC_HOST", value)
    assert GatewayPublicSettings().public_host == value


@pytest.mark.parametrize("value", [
    "", " ", "localhost", "192.168.1.10", "8.8.8.8", "::1", "[::1]", "*.ngrok-free.dev", f"https://{HOST}",
    f"{HOST}:443", f"user@{HOST}", f"{HOST}/ws", f"{HOST}.", HOST.upper(), f"{HOST}\r\nX-Evil: 1", "a..com",
])
def test_invalid_public_host_stops_the_gateway(value, monkeypatch):
    monkeypatch.setenv("AI_SERVER_GATEWAY_PUBLIC_HOST", value)
    with pytest.raises(ValidationError):
        robot_gateway.create_gateway()


def test_unset_host_keeps_existing_tailscale_default():
    gateway = robot_gateway.create_gateway()
    assert gateway.public_host == PUBLIC_HOST
    assert gateway.application.state.lan_settings.public_origin == "https://" + PUBLIC_HOST


def test_configured_host_drives_the_advertised_websocket_url(monkeypatch):
    monkeypatch.setenv("AI_SERVER_GATEWAY_PUBLIC_HOST", HOST)
    gateway = robot_gateway.create_gateway()
    assert gateway.application.state.lan_settings.websocket_url() == f"wss://{HOST}/ws/robot"


def client_for(app, host=HOST, peer="127.0.0.1"):
    app.state.lan_settings = LanSettings(public_origin="https://" + host)
    return TestClient(RobotGateway(app, public_host=host), base_url="https://" + host, client=(peer, 1234))


@pytest.mark.parametrize("extra,status_code", [
    ({}, 200),
    ({"X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST, "X-Forwarded-For": "203.0.113.9"}, 200),
    ({"Origin": "https://" + HOST}, 200),
    ({"Forwarded": "host=evil.invalid;proto=http"}, 200),  # ignored and stripped
    ({"Host": "evil.invalid"}, 404),
    ({"Host": PUBLIC_HOST}, 404),
    ({"Host": HOST + "@evil.invalid"}, 404),
    ({"Host": "evil.invalid", "X-Forwarded-Host": HOST}, 404),
    ({"X-Forwarded-Host": "evil.invalid"}, 404),
    ({"X-Forwarded-Host": f"{HOST}, evil.invalid"}, 404),
    ({"X-Forwarded-Proto": "http"}, 404),
    ({"X-Forwarded-Proto": "https, http"}, 404),
    ({"Origin": "https://evil.invalid"}, 404),
])
def test_host_and_proxy_headers_can_only_deny(configured, extra, status_code):
    app, backend = configured
    with client_for(app) as client:
        response = client.post("/xiaozhi/ota/", headers=PROOF | extra)
        assert response.status_code == status_code
    if status_code == 200:
        assert response.json()["websocket"]["url"] == f"wss://{HOST}/ws/robot"
    else:
        assert backend.calls == []


def test_untrusted_peer_cannot_use_forwarded_headers(configured):
    app, backend = configured
    with client_for(app, peer="203.0.113.9") as client:
        forwarded = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST, "X-Forwarded-For": "127.0.0.1"}
        assert client.post("/xiaozhi/ota/", headers=PROOF | forwarded).status_code == 404
        assert client.get("/gateway/health", headers={"Host": "127.0.0.1:8081"}).status_code == 404
    assert backend.calls == []


def test_local_health_is_not_reachable_through_the_tunnel(configured):
    app, backend = configured
    with client_for(app) as client:
        ok = client.get("/gateway/health", headers={"Host": "127.0.0.1:8081"})
        assert ok.json() == {"service": "aiva-robot-gateway", "authorization_ready": True}
        assert client.get("/gateway/health").status_code == 404
        for name in ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded"):
            assert client.get("/gateway/health",
                              headers={"Host": "127.0.0.1:8081", name: "203.0.113.9"}).status_code == 404
    assert backend.calls == []


@pytest.mark.parametrize("path", ["/ws/dev-robot", "/ws/robot?token=x", "/local/chat", "/ws/local"])
def test_only_the_authenticated_robot_path_is_public(configured, path):
    app, backend = configured
    with client_for(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"wss://{HOST}{path}",
                                          headers=PROOF | {"Authorization": "Bearer shared-dev-token"}):
                pytest.fail("Forbidden upgrade")
    assert backend.calls == []


def test_shared_bearer_token_does_not_replace_device_proof(configured):
    app, backend = configured
    with client_for(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"wss://{HOST}/ws/robot",
                                          headers={"Authorization": "Bearer t", "Protocol-Version": "1"}):
                pytest.fail("Bearer accepted")
    assert backend.calls == []


# --- Upstream ------------------------------------------------------------------

@pytest.mark.parametrize("origin", ["http://127.0.0.1:8002", "http://[::1]:8002", "http://127.0.0.1:48002"])
def test_loopback_upstream(origin, monkeypatch):
    monkeypatch.setenv("AI_SERVER_LOCAL_URL", origin)
    assert robot_gateway._upstream_ws_url() == "ws" + origin[4:] + "/ws/robot"
    RobotGateway(None)


@pytest.mark.parametrize("origin", [
    "", "http://0.0.0.0:8002", "http://192.168.1.5:8002", "http://13.229.3.203:8002", "http://localhost:8002",
    "http://ai.example.com:8002", "https://127.0.0.1:8002", "http://127.0.0.2:8002", "http://127.0.0.1",
    "http://127.0.0.1:8001", "http://127.0.0.1:3306", "http://127.0.0.1:8081", "http://127.0.0.1:8002/x",
    "http://127.0.0.1:8002@evil.invalid", "http://user@127.0.0.1:8002", "ws://127.0.0.1:8002",
])
def test_other_upstream_is_rejected_at_startup(origin, monkeypatch):
    monkeypatch.setenv("AI_SERVER_LOCAL_URL", origin)
    with pytest.raises(ValueError):
        RobotGateway(None)


@pytest.mark.parametrize("ws_url", [
    "wss://evil.invalid/ws/robot", "ws://192.168.1.5:8002/ws/robot", "ws://127.0.0.1:48002/ws/robot",
    "ws://127.0.0.1:8002/ws/dev-robot",
])
def test_websocket_override_cannot_redirect_the_proxy(ws_url, monkeypatch):
    monkeypatch.setenv("AI_SERVER_LOCAL_WS_URL", ws_url)
    with pytest.raises(ValueError):
        RobotGateway(None)


def test_upstream_websocket_redirect_is_not_followed():
    import asyncio
    from websockets.exceptions import InvalidStatus
    other = []

    class Target(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            other.append(self.headers.get("Device-Credential"))
            self.send_response(400)
            self.end_headers()

        def log_message(self, *args):
            pass

    target = ThreadingHTTPServer(("127.0.0.1", 0), Target)

    class Redirect(Target):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"ws://127.0.0.1:{target.server_port}/ws/robot")
            self.send_header("Content-Length", "0")
            self.end_headers()

    source = ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
    for server in (target, source):
        threading.Thread(target=server.serve_forever, daemon=True).start()

    async def attempt():
        async with robot_gateway.connect(f"ws://127.0.0.1:{source.server_port}/ws/robot", proxy=None,
                                         additional_headers=[("Device-Credential", "D" * 43)]):
            pass

    try:
        with pytest.raises(InvalidStatus):
            asyncio.run(attempt())
        assert other == []
    finally:
        for server in (target, source):
            server.shutdown()
            server.server_close()


# --- Gateway -> authenticated AI_SERVER Local, real sockets and real session factory ----

@pytest.fixture
def chain(configured, monkeypatch):
    gateway_app, backend = configured
    backend.resolved = dto.ResolvedConfig.model_validate(dict(
        userId="7", provider=dict(id="3", code="LOCAL", name="Local"),
        model=dict(id="31", modelCode="gemma-4-test", capability="llm"),
        profile=dict(assistantName="AIVA", systemPrompt="Respond briefly.", preferredProviderId="3",
                     preferredLlmModelId="31", languageCode="vi", voiceCode=None),
        credentialScope="NONE", credentialReference=None, credential=None, credentialSource="NONE"))
    delegations, forwarded, sessions, built = [], [], [], []

    async def authorize(proof, context):
        backend.calls.append(("authorize", proof.deviceUid))
        credential = proof.credential.get_secret_value() if isinstance(proof.credential, SecretStr) \
            else proof.credential
        if backend.fail:
            raise backend.fail
        if proof.deviceUid != "provisioned-sd2" or credential != "D" * 43:
            raise BackendError(BackendCode.HTTP, status=401)
        return dto.Authorization(allowed=True, deviceId="42", ownerUserId="7")

    async def delegate(proof, session_id, request_id, scope, context, **options):
        delegations.append((proof.deviceUid, session_id, scope))
        return SimpleNamespace(delegation_token=SecretStr("delegation"), scope=scope,
                               session_id=session_id, device_id="42")

    backend.authorize, backend.issue_device_delegation, backend._device_delegation = authorize, delegate, True
    monkeypatch.setenv("AI_SERVER_BACKEND_TOOL_SERVICE_TOKEN", "T" * 43)
    monkeypatch.setenv("AI_RUNTIME", "local")
    local_app = create_app()
    monkeypatch.delenv("AI_RUNTIME")

    async def ready(application=None):
        return {"status": "READY", "runtime": "local", "voice": "READY"}

    from app.api import lan_robot, local_runtime
    from app.services import live_local, planning_voice
    monkeypatch.setattr(local_runtime, "local_readiness", ready)

    def spy(module, name):
        original = getattr(module, name)

        def factory(*args, **kwargs):
            built.append(name)
            return original(*args, **kwargs)
        monkeypatch.setattr(module, name, factory)

    spy(planning_voice, "PlanningVoiceFlow")
    spy(live_local, "DialogueManager")

    def create(state, ws, session, session_id, version, **kwargs):
        forwarded.append(dict(ws.headers))
        result = live_local.create_local_robot(state, ws, session, session_id, version, **kwargs)
        sessions.append((session, result[0]))
        return result

    monkeypatch.setattr(lan_robot, "create_local_robot", create)

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(local_app, lifespan="off", proxy_headers=False,
                                           log_level="error"))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    deadline = time.monotonic() + 5
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    with client_for(gateway_app) as client:
        monkeypatch.setattr(robot_gateway, "_upstream_http_origin", lambda: f"http://127.0.0.1:{port}")
        monkeypatch.setattr(robot_gateway, "_upstream_ws_url", lambda: f"ws://127.0.0.1:{port}/ws/robot")
        try:
            yield SimpleNamespace(client=client, backend=backend, delegations=delegations,
                                  forwarded=forwarded, sessions=sessions, built=built)
        finally:
            server.should_exit = True
            worker.join(5)
            listener.close()


def open_robot(chain, headers=PROOF):
    return chain.client.websocket_connect(f"wss://{HOST}/ws/robot", headers=headers)


def test_authenticated_robot_gets_the_full_v9_business_session(chain):
    extra = {"Authorization": "Bearer shared", "Cookie": "a=b", "X-Forwarded-For": "203.0.113.9"}
    with open_robot(chain, PROOF | extra) as first:
        a = hello(first)
        with open_robot(chain) as second:
            b = hello(second)
            second.send_json({"type": "heartbeat", "session_id": b})
            assert second.receive_json()["accepted"] is True
        first.send_json({"type": "heartbeat", "session_id": a})
        assert first.receive_json()["accepted"] is True
    assert a != b
    (one, orch), (two, _) = chain.sessions
    assert (one.key.user_id, one.key.device_id) == ("7", "42")
    assert one.key.session_id != two.key.session_id
    assert chain.built.count("PlanningVoiceFlow") == 2 and chain.built.count("DialogueManager") == 2
    assert orch.native_tools and orch.native_tool_handler is not None
    assert {scope for _, _, scope in chain.delegations} == {"schedule.query"}
    assert {session for _, session, _ in chain.delegations} >= {one.key.session_id, two.key.session_id}
    for headers in chain.forwarded:
        assert headers["device-uid"] == "provisioned-sd2"
        assert not {"authorization", "cookie", "x-forwarded-for"} & headers.keys()


@pytest.mark.parametrize("headers", [
    PROOF | {"Device-Credential": "X" * 43},
    PROOF | {"Device-Uid": "unknown-device"},
    {"Protocol-Version": "1"},
], ids=["wrong-credential", "unknown-uid", "no-proof"])
def test_unauthenticated_robot_never_reaches_local_business(chain, headers):
    with pytest.raises(WebSocketDisconnect):
        with open_robot(chain, headers):
            pytest.fail("Unauthorized upgrade")
    assert chain.sessions == [] and chain.delegations == []


def test_reconnect_is_reauthorized_and_ownership_loss_is_denied(chain):
    with open_robot(chain) as ws:
        hello(ws)
    before = len([c for c in chain.backend.calls if c[0] == "authorize"])
    with open_robot(chain) as ws:
        hello(ws)
    assert len([c for c in chain.backend.calls if c[0] == "authorize"]) == before * 2
    chain.backend.fail = BackendError(BackendCode.HTTP, status=403)
    with pytest.raises(WebSocketDisconnect):
        with open_robot(chain):
            pytest.fail("Revoked ownership accepted")
    assert len(chain.sessions) == 2


# --- Start / status scripts with mocked processes and tunnel --------------------

MOCKS = r"""
param([string]$Script, [string]$Arguments, [string]$Record, [string]$Alias, [string]$Tunnel, [string]$PublicHost)
$ErrorActionPreference = 'Stop'
$global:Record = $Record; $global:Alias = $Alias; $global:PublicHost = $PublicHost
$global:Ports = @{}; $global:Tunnels = @()
if ($Tunnel) { $global:Tunnels = @([pscustomobject]@{ public_url = "https://$PublicHost"; config = @{ addr = $Tunnel } }) }
function Get-NetTCPConnection { param($State, $LocalPort, $ErrorAction) if ($global:Ports[[int]$LocalPort]) { $true } }
function Get-Process { param($Name, $ErrorAction) }
function Start-Sleep { param($Seconds) }
function Stop-Process { Add-Content $global:Record 'STOP' }
function taskkill.exe { Add-Content $global:Record 'STOP' }
function Start-Process {
    param($FilePath, $ArgumentList, $WorkingDirectory, $WindowStyle, [switch]$PassThru,
          $RedirectStandardOutput, $RedirectStandardError)
    $line = $ArgumentList -join ' '
    if ($line -match 'run_local') { $name = 'ai-local'; $global:Ports[8002] = $true }
    elseif ($line -match 'run_robot_gateway') { $name = 'gateway'; $global:Ports[8081] = $true }
    elseif ($line -match '^http ') {
        $name = 'ngrok'
        $global:Tunnels = @([pscustomobject]@{ public_url = "https://$global:PublicHost"; config = @{ addr = 'http://127.0.0.1:8081' } })
    } else { $name = 'llama'; if ($line -match '--port (\d+)') { $global:Ports[[int]$Matches[1]] = $true } }
    Add-Content $global:Record "START $name runtime=$env:AI_RUNTIME :: $line"
    [pscustomobject]@{ HasExited = $false }
}
function Invoke-WebRequest {
    param([switch]$UseBasicParsing, $Uri, $Headers, $TimeoutSec, $MaximumRedirection)
    if (-not $global:Ports[([uri]$Uri).Port]) { throw 'refused' }
    [pscustomobject]@{ StatusCode = 200 }
}
function Invoke-RestMethod {
    param($Uri, $Headers, $TimeoutSec)
    if ($Uri -match '/api/tunnels') { return [pscustomobject]@{ tunnels = $global:Tunnels } }
    if (-not $global:Ports[([uri]$Uri).Port]) { throw 'refused' }
    if ($Uri -match '/v1/models') { return [pscustomobject]@{ data = @(@{ id = $global:Alias }) } }
    [pscustomobject]@{ service = 'aiva-robot-gateway'; authorization_ready = $true }
}
$parameters = @{}
(Get-Content -Raw $Arguments | ConvertFrom-Json).psobject.Properties | ForEach-Object { $parameters[$_.Name] = $_.Value }
& $Script @parameters
"""
SECRET_TOKEN = "ngrok-fixture-authtoken-do-not-print"


def free_ports_available():
    for port in (8001, 8002, 8081):
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return False
    return True


def mocked_start(tmp_path, *switches, tunnel="", env=None, drop=(), **params):
    for name in ("llama-server.exe", "model.gguf", "ngrok.exe"):
        (tmp_path / name).write_text("mock", encoding="ascii")
    (tmp_path / "keys.txt").write_text(KEY + "\n", encoding="ascii")
    (tmp_path / "ngrok.yml").write_text(f"version: 3\nauthtoken: {SECRET_TOKEN}\n", encoding="ascii")
    values = {"AI_SERVER_BACKEND_MODE": "integrated", "AI_SERVER_GATEWAY_PUBLIC_HOST": HOST, **TOKENS,
              **(env or {})}
    llama_port = free_port()
    path = env_file(tmp_path, llama_port, **values)
    if drop:
        path.write_text("".join(line for line in path.read_text().splitlines(True)
                                if line.split("=")[0] not in drop), encoding="ascii")
    arguments = {"LlamaExe": str(tmp_path / "llama-server.exe"), "ModelPath": str(tmp_path / "model.gguf"),
                 "ModelAlias": "gemma-4-test", "ApiKeyFile": str(tmp_path / "keys.txt"),
                 "LlamaPort": llama_port, "Python": __import__("sys").executable, "EnvFile": str(path),
                 "LogDir": str(tmp_path / "logs"), "NgrokExe": str(tmp_path / "ngrok.exe"),
                 "NgrokConfig": str(tmp_path / "ngrok.yml"),
                 **{name: True for name in switches}, **params}
    (tmp_path / "arguments.json").write_text(json.dumps(arguments), encoding="utf-8")
    (tmp_path / "mocks.ps1").write_text(MOCKS, encoding="ascii")
    record = tmp_path / "record.txt"
    result = powershell("-File", tmp_path / "mocks.ps1", "-Script", START, "-Arguments",
                        tmp_path / "arguments.json", "-Record", record, "-Alias", "gemma-4-test",
                        "-Tunnel", tunnel, "-PublicHost", HOST)
    lines = record.read_text(encoding="utf-8-sig").splitlines() if record.exists() else []
    output = result.stdout + result.stderr
    for secret in (KEY, SECRET_TOKEN, *TOKENS.values()):
        assert secret not in output and secret not in "".join(lines)
    return result, lines


def names(lines):
    return [line.split()[1] if line.startswith("START") else line for line in lines]


needs_free_ports = pytest.mark.skipif(not free_ports_available(), reason="Stack ports are in use")


@needs_powershell
@needs_free_ports
def test_default_start_never_touches_gateway_or_ngrok(tmp_path):
    result, lines = mocked_start(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert names(lines) == ["llama", "ai-local"]


@needs_powershell
@needs_free_ports
def test_gateway_and_tunnel_start_order_and_target(tmp_path):
    result, lines = mocked_start(tmp_path, "StartGateway", "StartNgrok")
    assert result.returncode == 0, result.stdout + result.stderr
    assert names(lines) == ["llama", "ai-local", "gateway", "ngrok"]
    assert "runtime=cloud" in lines[2]
    ngrok = lines[3].split(" :: ")[1]
    assert ngrok.startswith(f"http 127.0.0.1:8081 --url=https://{HOST} ")
    assert "8001" not in ngrok and "8002" not in ngrok and "authtoken" not in ngrok


@needs_powershell
@needs_free_ports
def test_dry_run_creates_no_process(tmp_path):
    result, lines = mocked_start(tmp_path, "StartGateway", "StartNgrok", "DryRun")
    assert result.returncode == 0, result.stdout + result.stderr
    assert lines == [] and not (tmp_path / "logs").exists()
    output = result.stdout.replace("\r", "").replace("\n", "")
    assert "[gateway] DRY RUN" in output and "http 127.0.0.1:8081" in output


@needs_powershell
@pytest.mark.parametrize("switches,kwargs,message", [
    (("StartGateway", "StartNgrok"), {"NgrokExe": "C:\\missing\\ngrok.exe"}, "executable not found"),
    (("StartGateway", "StartNgrok"), {"NgrokConfig": "C:\\missing\\ngrok.yml"}, "authtoken is not configured"),
    (("StartNgrok",), {}, "is not ready"),
    (("StartGateway", "StartNgrok"), {"drop": ("AI_SERVER_GATEWAY_PUBLIC_HOST",)}, "Configuration invalid"),
    (("StartGateway",), {"env": {"AI_SERVER_BACKEND_MODE": "development-mock"}}, "Configuration invalid"),
    (("StartGateway",), {"env": {"AI_SERVER_LOCAL_URL": "http://192.168.1.5:8002"}}, "Configuration invalid"),
], ids=["no-ngrok", "no-token", "gateway-down", "no-public-host", "dev-mock", "lan-upstream"])
def test_preflight_failures_start_nothing(tmp_path, switches, kwargs, message):
    result, lines = mocked_start(tmp_path, *switches, **kwargs)
    assert result.returncode != 0
    assert message in " ".join((result.stdout + result.stderr).split())
    assert lines == []


@needs_powershell
@needs_free_ports
@pytest.mark.parametrize("tunnel,ok", [("http://127.0.0.1:8081", True), ("http://127.0.0.1:8001", False),
                                       ("http://localhost:8002", False)])
def test_existing_tunnel_is_reused_or_refused_never_replaced(tmp_path, tunnel, ok):
    result, lines = mocked_start(tmp_path, "StartGateway", "StartNgrok", tunnel=tunnel)
    assert (result.returncode == 0) is ok
    assert "ngrok" not in names(lines) and "STOP" not in lines


@contextmanager
def recording_server(routes, seen):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            code, body = routes.get(self.path, (404, {}))
            payload = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()


OPENAPI = {"/openapi.json": (200, {"info": {"title": "AIVA-IoT AI Server"}, "paths": {"/local/chat": {}}})}
HEALTHY = {"/gateway/health": (200, {"service": "aiva-robot-gateway", "authorization_ready": True})}


def stack_status(tmp_path, tunnel_port, *extra):
    """tunnel_port: callable(gateway_port) -> port the fake ngrok tunnel points at."""
    seen = []
    with fake_server(llama_routes()) as llama, recording_server(OPENAPI, seen) as ai, \
            fake_server(HEALTHY) as gateway:
        api = {"/api/tunnels": (200, {"tunnels": [{"public_url": f"https://{HOST}",
               "config": {"addr": f"http://127.0.0.1:{tunnel_port(gateway, llama)}"}}]})}
        with fake_server(api) as ngrok:
            path = env_file(tmp_path, llama, AI_SERVER_BACKEND_MODE="integrated",
                            AI_SERVER_GATEWAY_PUBLIC_HOST=HOST, **TOKENS)
            result = status(path, llama, ai, "-GatewayPort", gateway, "-NgrokApiPort", ngrok, *extra)
    return result, seen


@needs_powershell
def test_status_full_chain_without_side_effects(tmp_path):
    result, seen = stack_status(tmp_path, lambda gateway, llama: gateway, "-Tunnel")
    assert result.returncode == 0, result.stdout + result.stderr
    for expected in ("state=MODEL_LOADED", "voice_ready=NOT_CHECKED", "tunnel_established=True",
                     "public_endpoint=NOT_CHECKED", "state=TUNNEL_ESTABLISHED"):
        assert expected in result.stdout
    assert seen == ["/openapi.json"]  # neither /health nor /ready
    assert all(secret not in result.stdout for secret in (KEY, *TOKENS.values()))


@needs_powershell
def test_status_flags_a_tunnel_that_exposes_llama(tmp_path):
    result, _ = stack_status(tmp_path, lambda gateway, llama: llama)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "only the gateway port" in result.stdout and "tunnel_established=False" in result.stdout


@needs_powershell
def test_status_tunnel_process_absent_is_not_reported_as_public(tmp_path):
    llama, ai, gateway, ngrok = (free_port() for _ in range(4))
    path = env_file(tmp_path, llama, AI_SERVER_BACKEND_MODE="integrated",
                    AI_SERVER_GATEWAY_PUBLIC_HOST=HOST, **TOKENS)
    result = status(path, llama, ai, "-GatewayPort", gateway, "-NgrokApiPort", ngrok, "-Tunnel")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "tunnel_established=False public_endpoint=NOT_CHECKED state=UNAVAILABLE" in result.stdout
