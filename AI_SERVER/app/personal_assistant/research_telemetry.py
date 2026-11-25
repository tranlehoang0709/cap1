"""Opt-in, privacy-minimized JSONL telemetry for offline PA research."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ALGORITHM_VERSION = "pa-semantic-algorithms-v1"
_LOCK = threading.Lock()


def research_enabled() -> bool:
    return os.getenv("PA_RESEARCH_COLLECTION", "").strip().lower() == "true"


def raw_text_enabled() -> bool:
    return research_enabled() and os.getenv("PA_RESEARCH_STORE_RAW_TEXT", "").strip().lower() == "true"


def research_path() -> Path:
    configured = os.getenv("PA_RESEARCH_ARTIFACT_DIR")
    return Path(configured) if configured else Path(__file__).resolve().parents[2] / "artifacts" / "research"


def record_research_event(event: str, *, request_id: str, fields: dict[str, Any] | None = None,
                          transcript: str | None = None, business_content: str | None = None) -> bool:
    """Append one bounded JSONL event; never raise into the user request path."""
    if not research_enabled():
        return False
    try:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "request_id": request_id,
            "algorithm_version": ALGORITHM_VERSION,
            "fields": fields or {},
        }
        if raw_text_enabled():
            if transcript is not None:
                payload["transcript"] = transcript
            if business_content is not None:
                payload["business_content"] = business_content
        target = research_path()
        target.mkdir(parents=True, exist_ok=True)
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)
        with _LOCK, target.joinpath("pa-research.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
        return True
    except Exception:
        # Research collection is strictly observational and fail-open.
        return False
