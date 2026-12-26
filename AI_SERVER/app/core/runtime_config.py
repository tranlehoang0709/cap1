"""Runtime selection is process-local; local settings never read cloud .env."""
from typing import ClassVar, Literal
import ipaddress
import re
import socket
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


from app.personal_assistant.prompt import foundation_chat_prompt


# Only exact hosts under this suffix may be allowlisted; never widen without review.
_REMOTE_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.ngrok-free\.dev")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        # Transition prefixes can embed a private IPv4 destination.
        elif ip.sixtofour is not None or ip.teredo is not None or ip in _NAT64:
            return False
    return ip.is_global and not (ip.is_private or ip.is_loopback or ip.is_link_local
                                 or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


class RuntimeSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    runtime: Literal["cloud", "local"] = Field(default="cloud", validation_alias="AI_RUNTIME")


class LocalLLMSettings(BaseSettings):
    chat_temperature: ClassVar[float] = 0.7
    structured_temperature: ClassVar[float] = 0.0
    top_p: ClassVar[float] = 0.95
    top_k: ClassVar[int] = 64

    model_config = SettingsConfigDict(env_prefix="LOCAL_LLM_", extra="ignore",
                                     hide_input_in_errors=True)
    base_url: str = "http://127.0.0.1:8001/v1"
    remote_host_allowlist: str = ""
    api_key: SecretStr | None = Field(default=None, repr=False)
    timeout_seconds: float = Field(default=90, gt=0, le=300, allow_inf_nan=False)
    connect_timeout_seconds: float = Field(default=5, gt=0, le=30, allow_inf_nan=False)
    max_retries: int = Field(default=1, ge=0, le=2)
    max_output_tokens: int = Field(default=256, gt=0, le=4096)
    text_chat_max_output_tokens: int = Field(default=1024, gt=0, le=4096)
    web_chat_max_output_tokens: int = Field(default=2048, gt=0, le=2048)
    voice_chat_max_output_tokens: int = Field(default=768, gt=0, le=2048)
    voice_chat_max_output_chars: int = Field(default=2400, ge=500, le=6000)
    max_output_chars: int = Field(default=8000, gt=0, le=32000)
    max_context_tokens: int = Field(default=8192, ge=512, le=131072)
    # Generations llama-server can hold at once in its shared KV budget.
    max_parallel_generations: int = Field(default=1, ge=1, le=8)
    max_sessions: int = Field(default=64, gt=0, le=1000)
    max_turns: int = Field(default=20, gt=0, le=100)
    session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    chat_token: SecretStr | None = Field(default=None, repr=False)
    system_prompt: str = Field(default_factory=foundation_chat_prompt)

    @field_validator("base_url")
    @classmethod
    def loopback_or_remote_https(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme == "https":
            # Exact canonical form only: no userinfo, port, query, case or path variants.
            if value != f"https://{parsed.hostname}/v1":
                raise ValueError("Remote Local LLM requires exactly https://<approved-host>/v1")
            return value
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path.rstrip("/") != "/v1"):
            raise ValueError("Local LLM requires a loopback HTTP /v1 URL or approved HTTPS /v1")
        return value.rstrip("/")

    @model_validator(mode="after")
    def approved_remote_destination(self):
        parsed = urlsplit(self.base_url)
        if parsed.scheme != "https":
            return self
        allowed = {host.strip() for host in self.remote_host_allowlist.split(",") if host.strip()}
        if parsed.hostname not in allowed or not all(_REMOTE_HOST.fullmatch(h) for h in allowed):
            raise ValueError("Local LLM remote host is not approved")
        self.resolve_public_remote_address()
        return self

    def resolve_public_remote_address(self) -> str:
        """Resolve before each request; every answer must be public. Caller pins the result."""
        host = urlsplit(self.base_url).hostname
        try:
            answers = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            raise ValueError("Local LLM remote DNS resolution failed") from None
        addresses = [item[4][0] for item in answers]
        if not addresses or not all(_is_public(address) for address in addresses):
            raise ValueError("Local LLM remote DNS destination is not public")
        return next((a for a in addresses if ":" not in a), addresses[0])

    @field_validator("chat_token")
    @classmethod
    def strong_chat_token(cls, value: SecretStr | None):
        if value is not None and len(value.get_secret_value()) < 43:
            raise ValueError("LOCAL_LLM_CHAT_TOKEN must contain at least 43 characters")
        return value


def require_cloud_runtime() -> None:
    if RuntimeSettings().runtime == "local":
        raise RuntimeError("Cloud providers are disabled in local runtime")
