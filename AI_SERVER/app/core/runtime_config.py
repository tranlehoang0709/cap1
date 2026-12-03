"""Runtime selection is process-local; local settings never read cloud .env."""
from typing import ClassVar, Literal
import ipaddress
import socket

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


from app.personal_assistant.prompt import foundation_chat_prompt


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
    voice_chat_max_output_tokens: int = Field(default=768, gt=0, le=2048)
    voice_chat_max_output_chars: int = Field(default=2400, ge=500, le=6000)
    max_output_chars: int = Field(default=8000, gt=0, le=32000)
    max_context_tokens: int = Field(default=8192, ge=512, le=131072)
    max_sessions: int = Field(default=64, gt=0, le=1000)
    max_turns: int = Field(default=20, gt=0, le=100)
    session_ttl_seconds: int = Field(default=3600, ge=60, le=86400)
    chat_token: SecretStr | None = Field(default=None, repr=False)
    system_prompt: str = Field(default_factory=foundation_chat_prompt)

    @field_validator("base_url")
    @classmethod
    def loopback_only(cls, value: str) -> str:
        from urllib.parse import urlsplit
        parsed = urlsplit(value)
        if (parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path != "/v1" or parsed.hostname is None
                or not parsed.netloc or parsed.netloc.endswith(".")
                or parsed.hostname != parsed.hostname.lower()):
            raise ValueError("Invalid Local LLM /v1 URL")
        try:
            port = parsed.port
        except ValueError:
            raise ValueError("Invalid Local LLM port") from None
        loopback = parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")
        remote = parsed.scheme == "https" and port is None
        if not loopback and not remote:
            raise ValueError("Local LLM requires loopback HTTP or approved HTTPS /v1")
        return value.rstrip("/")

    @model_validator(mode="after")
    def approved_remote_destination(self):
        from urllib.parse import urlsplit
        parsed = urlsplit(self.base_url)
        if parsed.scheme != "https":
            return self
        allowed = {host.strip().lower() for host in self.remote_host_allowlist.split(",") if host.strip()}
        host = parsed.hostname
        if host not in allowed or any(not name.endswith(".ngrok-free.dev") for name in allowed):
            raise ValueError("Local LLM remote host is not approved")
        self.resolve_public_remote_address()
        return self

    def resolve_public_remote_address(self) -> str:
        """Resolve immediately before each connection; callers pin this IP with the original TLS SNI."""
        from urllib.parse import urlsplit
        host = urlsplit(self.base_url).hostname
        try:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError:
            raise ValueError("Local LLM remote DNS resolution failed") from None
        if not addresses or any(not ipaddress.ip_address(item[4][0]).is_global for item in addresses):
            raise ValueError("Local LLM remote DNS destination is not public")
        return addresses[0][4][0]

    @field_validator("chat_token")
    @classmethod
    def strong_chat_token(cls, value: SecretStr | None):
        if value is not None and len(value.get_secret_value()) < 43:
            raise ValueError("LOCAL_LLM_CHAT_TOKEN must contain at least 43 characters")
        return value


def require_cloud_runtime() -> None:
    if RuntimeSettings().runtime == "local":
        raise RuntimeError("Cloud providers are disabled in local runtime")
