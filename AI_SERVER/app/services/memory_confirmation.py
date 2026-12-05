"""Server-side memory confirmation proof issuer.

The secret is read from configuration only; proofs are never model-generated.
Payload keys mirror Backend MemoryConfirmationService exactly.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryConfirmationBinding:
    operation: str
    ownerId: str
    deviceId: str
    memoryId: str
    expectedType: str
    expectedContent: str
    newType: str | None = None
    newContent: str | None = None
    expectedUpdatedAt: str | None = None
    expiresAt: str | None = None

    def payload(self) -> bytes:
        values = {k: v for k, v in self.__dict__.items() if v is not None}
        return json.dumps(values, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class MemoryConfirmationIssuer:
    """Issues a proof only when explicitly called after trusted confirmation."""

    def __init__(self, secret: str | None = None):
        self._secret = secret or os.getenv("AI_SERVER_MEMORY_CONFIRMATION_SECRET")

    def issue(self, binding: MemoryConfirmationBinding) -> str:
        if not self._secret:
            raise RuntimeError("MEMORY_CONFIRMATION_SECRET_UNAVAILABLE")
        digest = hmac.new(self._secret.encode("utf-8"), binding.payload(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

