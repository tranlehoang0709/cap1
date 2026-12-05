"""Analysis budgets independent of chat, speech and Cloud generation."""
from typing import ClassVar

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class UnderstandingSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='LOCAL_PA_', extra='ignore')
    timeout_seconds: float = Field(default=300, gt=0, le=300)
    max_output_tokens: int = Field(default=2048, ge=256, le=4096)

    # JSON profiles cap output without changing the schema or trimming results.
    # Complex interpretation, extraction, planning and coordination use the
    # configured analysis ceiling.
    PROFILE_LIMITS: ClassVar[dict[str, int | None]] = {
        'interpretation': None,
        'interpretation_compact': 768,
        'single_operation': 512,
        'recognition': 1536,
        'extraction': None,
        'context': 1024,
        'context_compact': 384,
        'confirmation': 384,
        'confirmation_compact': 128,
        'planning': None,
        'planning_compact': 1024,
        'planning_patch': 512,
        'planning_patch_compact': 384,
        'coordination': None,
        'coordination_compact': 1024,
        'report': 1024,
        'report_compact': 512,
        'memory_review': 64,
        'memory_selection': 128,
    }

    @classmethod
    def output_tokens(cls, profile: str, ceiling: int = 2048) -> int:
        limit = cls.PROFILE_LIMITS[profile]
        return ceiling if limit is None else min(ceiling, limit)
