"""Funnel-only ASGI entrypoint. No general reverse proxy or forwarded-header trust."""
import asyncio
import ipaddress
import json
import logging
import os
import re
import time

import httpx
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from websockets.asyncio.client import connect as websocket_connect
from websockets.exceptions import ConnectionClosed

from app.core.config import PROJECT_ROOT
from app.models.backend import DeviceProof
from app.services.audio_context import AudioContext
from app.services.device_auth import authorize_device
from app.core.logging import get_logger, log_event

# Default of the existing Tailscale deployment; override with AI_SERVER_GATEWAY_PUBLIC_HOST.
PUBLIC_HOST = "desktop-m27leua.tail022082.ts.net"
PUBLIC_ORIGIN = "https://" + PUBLIC_HOST
logger = get_logger("gateway")

_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
# The gateway forwards device credentials, so AI_SERVER Local must be on this host.
_UPSTREAM = re.compile(r"http://(?:127\.0\.0\.1|\[::1\]):(?:8002|48002)")
_LOCAL_HEALTH_HOST = re.compile(rb"(?:127\.0\.0\.1|localhost|\[::1\]):[0-9]{1,5}")


class GatewayPublicSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AI_SERVER_GATEWAY_", env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True)
    public_host: str | None = None

    @field_validator("public_host")
    @classmethod
    def dns_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        labels = value.split(".")
        # A bare lowercase DNS name: no scheme, port, userinfo, wildcard or IP literal.
        if (len(value) > 253 or len(labels) < 2 or not all(map(_DNS_LABEL.fullmatch, labels))
                or not re.search("[a-z]", labels[-1])):
            raise ValueError("AI_SERVER_GATEWAY_PUBLIC_HOST must be a DNS host name")
        return value


def _upstream_http_origin() -> str:
    origin = os.getenv("AI_SERVER_LOCAL_URL", "http://127.0.0.1:8002").rstrip("/")
    if not _UPSTREAM.fullmatch(origin):
        raise ValueError("AI_SERVER_LOCAL_URL must be loopback HTTP on an approved AI_SERVER port")
    return origin


def _upstream_ws_url() -> str:
    expected = "ws://" + _upstream_http_origin().removeprefix("http://") + "/ws/robot"
    configured = os.getenv("AI_SERVER_LOCAL_WS_URL", "").strip()
    if configured and configured != expected:
        raise ValueError("AI_SERVER_LOCAL_WS_URL must match the loopback AI_SERVER_LOCAL_URL")
    return expected


class connect(websocket_connect):
    """Upstream WebSocket that never follows a redirect (headers carry device proof)."""

    def process_redirect(self, exc):
        return exc


def _forwarded_consistent(headers, host: str) -> bool:
    """Proxy headers can only deny a request; they never grant identity or scheme."""
    found = {name: [v for k, v in headers if k.lower() == name]
             for name in (b"x-forwarded-proto", b"x-forwarded-host", b"origin")}
    hosts = {host.encode(), host.split(":")[0].encode()}
    forwarded = found[b"x-forwarded-host"]
    return (found[b"x-forwarded-proto"] in ([], [b"https"])
            and (not forwarded or (len(forwarded) == 1 and forwarded[0] in hosts))
            and found[b"origin"] in ([], [b"https://" + host.encode()]))


class RobotGateway:
    def __init__(self, application, *, authorization_ready=True, public_host=None):
        _upstream_ws_url()  # Fail at startup, not at the first robot connection.
        self.application = application
        self.authorization_ready = authorization_ready
        self._public_host = public_host

    @property
    def public_host(self) -> str:
        return self._public_host or PUBLIC_HOST

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            return await self.application(scope, receive, send)
        if kind not in ("http", "websocket"):
            return
        path = scope.get("raw_path", b"").split(b"?", 1)[0]
        expected = b"/xiaozhi/ota/" if kind == "http" else b"/ws/robot"
        hosts = [v for k, v in scope["headers"] if k.lower() == b"host"]
        try:
            local = ipaddress.ip_address(scope["client"][0]).is_loopback
        except (ValueError, TypeError, KeyError):
            local = False
        public_host = self.public_host
        # Side-effect free local probe; a tunnelled request has another Host and X-Forwarded-*.
        if (kind == "http" and local and path == b"/gateway/health" and scope.get("path") == "/gateway/health"
                and scope.get("method") == "GET" and not scope.get("query_string")
                and len(hosts) == 1 and _LOCAL_HEALTH_HOST.fullmatch(hosts[0])
                and not any(k.lower().startswith(b"x-forwarded-") or k.lower() == b"forwarded"
                            for k, _ in scope["headers"])):
            body = json.dumps({"service": "aiva-robot-gateway",
                               "authorization_ready": self.authorization_ready}).encode()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"cache-control", b"no-store"), (b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": body})
            return
        proxied = _forwarded_consistent(scope["headers"], public_host)
        if (kind == "http" and local and proxied and self.authorization_ready
                and hosts == [public_host.encode()]
                and path == b"/internal/robot/reminder-audio"
                and scope.get("path") == "/internal/robot/reminder-audio"
                and not scope.get("query_string") and scope.get("method") == "GET"):
            keys = [value for name, value in scope["headers"] if name.lower() == b"x-aiva-notify-key"]
            status, body = 404, b""
            if len(keys) == 1 and len(keys[0]) == 48:
                try:
                    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
                        response = await client.get(_upstream_http_origin() + "/internal/robot/reminder-audio",
                                                    headers={"X-AIVA-Notify-Key": keys[0].decode("ascii")})
                    if response.status_code == 200 and len(response.content) <= 500_000:
                        status, body = 200, response.content
                except (httpx.HTTPError, UnicodeError):
                    pass
            await send({"type": "http.response.start", "status": status,
                        "headers": [(b"cache-control", b"private, no-store"), (b"content-type", b"audio/ogg")]})
            await send({"type": "http.response.body", "body": body})
            return
        allowed = (local and proxied and hosts == [public_host.encode()] and path == expected
                   and scope.get("path") == expected.decode()
                   and not scope.get("query_string")
                   and (kind == "websocket" or scope.get("method") == "POST"))
        if not allowed or not self.authorization_ready:
            log_event(logger, logging.WARNING, "gateway.request.denied", "Gateway request denied", stage=kind, error_code="NOT_ALLOWED" if not allowed else "AUTH_UNAVAILABLE")
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await send({"type": "http.response.start", "status": 503 if allowed else 404,
                            "headers": [(b"cache-control", b"no-store")]})
                await send({"type": "http.response.body", "body":
                            b"Device authorization unavailable" if allowed else b"Not found"})
            return
        if kind == "websocket":
            try:
                provider = await self._provider(scope)
            except Exception:
                log_event(logger, logging.WARNING, "gateway.route.denied",
                          "Gateway could not resolve an authenticated route",
                          stage="websocket", error_code="ROUTE_UNAVAILABLE")
                await send({"type": "websocket.close", "code": 1013})
                return
            if provider == "LOCAL":
                await self._proxy_local(scope, receive, send)
                return
            if provider != "GEMINI":
                await send({"type": "websocket.close", "code": 1008})
                return
        # TLS ends at the local tunnel agent (tailscaled or ngrok). This assertion applies only to the dedicated
        # loopback listener; X-Forwarded-* never controls identity or scheme.
        secured = dict(scope, scheme="wss" if kind == "websocket" else "https")
        secured["headers"] = [(k, v) for k, v in scope["headers"]
                              if not k.lower().startswith(b"x-forwarded-")
                              and k.lower() != b"forwarded"]
        log_event(logger, logging.INFO, "gateway.upstream.forward", "Gateway forwarding request upstream", stage=kind)
        async def logged_send(message):
            if message.get("type") == "http.response.start":
                log_event(logger, logging.INFO if message.get("status", 500) < 400 else logging.WARNING,
                          "gateway.ota.response", "Gateway OTA response", http_status=message.get("status"), stage="ota")
            elif message.get("type") == "websocket.accept":
                log_event(logger, logging.INFO, "gateway.wss.accepted", "Gateway WSS handshake accepted", stage="websocket")
            elif message.get("type") == "websocket.close":
                log_event(logger, logging.INFO, "gateway.wss.closed", "Gateway WSS closed", close_code=message.get("code"), stage="websocket")
            await send(message)
        return await self.application(secured, receive, logged_send)

    async def _provider(self, scope) -> str:
        values = {}
        for name in (b"device-uid", b"device-credential"):
            found = [value.decode("utf-8") for key, value in scope["headers"]
                     if key.lower() == name]
            if len(found) != 1:
                raise ValueError("Device proof required")
            values[name] = found[0]
        state = self.application.state
        context = AudioContext(deadline=time.monotonic() + state.backend_settings.timeout_seconds)
        session = await authorize_device(state.backend_client,
            DeviceProof(deviceUid=values[b"device-uid"],
                        credential=values[b"device-credential"]), context)
        try:
            provider_id, model_id = state.gateway_routing.target_for(values[b"device-uid"])
            await session.resolve(context, provider_id=provider_id, model_id=model_id)
            return session.config.provider.code
        finally:
            await session.invalidate()

    async def _proxy_local(self, scope, receive, send):
        peer_disconnected = False
        try:
            async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
                ready = await client.get(_upstream_http_origin() + "/ready")
                body = ready.json() if ready.status_code == 200 else {}
                if (ready.status_code != 200 or body.get("runtime") != "local"
                        or body.get("voice") != "READY"):
                    raise RuntimeError("Local voice not ready")
            first = await receive()
            if first.get("type") != "websocket.connect":
                return
            forwarded = [(key.decode("latin-1"), value.decode("latin-1"))
                         for key, value in scope["headers"]
                         if key.lower() in (b"device-uid", b"device-credential",
                                            b"protocol-version", b"device-id", b"client-id")]
            async with connect(_upstream_ws_url(),
                    additional_headers=forwarded, proxy=None, compression=None,
                    max_size=4096, max_queue=16, ping_interval=20, ping_timeout=20) as upstream:
                await send({"type": "websocket.accept"})

                async def to_local():
                    nonlocal peer_disconnected
                    while True:
                        event = await receive()
                        if event["type"] == "websocket.disconnect":
                            peer_disconnected = True
                            return
                        if event.get("bytes") is not None:
                            await upstream.send(event["bytes"])
                        elif event.get("text") is not None:
                            text = event["text"]
                            await upstream.send(text)
                            try:
                                control = json.loads(text)
                            except (ValueError, TypeError):
                                continue
                            if (isinstance(control, dict) and control.get("type") == "listen"
                                    and control.get("state") == "stop"
                                    and isinstance(control.get("session_id"), str)):
                                log_event(logger, logging.INFO, "gateway.listen_stop.forwarded",
                                          "Forwarded listen.stop", session_id=control["session_id"])

                async def to_robot():
                    try:
                        async for message in upstream:
                            await send({"type": "websocket.send",
                                        "bytes": message if isinstance(message, bytes) else None,
                                        "text": message if isinstance(message, str) else None})
                    except ConnectionClosed as closed:
                        if closed.rcvd is not None:
                            return closed.rcvd.code

                tasks = [asyncio.create_task(to_local()), asyncio.create_task(to_robot())]
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in tasks:
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                # Normal upstream EOF also terminates the robot transport. Use
                # a wire-safe code even when the upstream vanished without one.
                if not peer_disconnected:
                    reader = tasks[1]
                    code = reader.result() if reader in done and not reader.exception() else None
                    await send({"type": "websocket.close", "code": code if code not in (None, 1005, 1006, 1015) else 1013})
        except Exception as error:
            log_event(logger, logging.WARNING, "gateway.local_proxy.failed",
                      "Gateway Local proxy failed", stage="websocket",
                      error_type=type(error).__name__)
            if not peer_disconnected:
                await send({"type": "websocket.close", "code": 1013})


def create_gateway():
    from app.main import create_app
    from app.core.lan_config import LanSettings
    configured_host = GatewayPublicSettings().public_host
    application = create_app()
    application.state.lan_settings = LanSettings(public_origin="https://" + (configured_host or PUBLIC_HOST))
    ready = application.state.backend_settings.mode == "integrated"
    if not ready:
        import logging
        logging.getLogger(__name__).warning(
            "Public robot authorization unavailable: integrated Backend configuration required")
    return RobotGateway(application, authorization_ready=ready, public_host=configured_host)
