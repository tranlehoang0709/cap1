"""Offline faster-whisper settings; model artifacts stay outside the repository."""
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VIETNAMESE_MODEL_DIR = "PhoWhisper-small-ct2"


class LocalSTTSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOCAL_STT_", extra="ignore",
                                     hide_input_in_errors=True, frozen=True)
    engine: Literal["faster-whisper"] = "faster-whisper"
    model: str = "Systran/faster-whisper-small"
    cache_dir: Path = Path.home() / ".cache" / "huggingface" / "hub"
    # "cpu" is the CPU of the inference host (e.g. the Intel Arc B580 PC); no fallback.
    device: Literal["cuda", "cpu"] = "cuda"
    compute_type: Literal["float16", "int8_float16", "int8"] = "float16"
    language: Literal["vi"] = "vi"
    beam_size: int = Field(default=5, ge=1, le=10)
    timeout_seconds: float = Field(default=30, gt=0, le=120, allow_inf_nan=False)
    max_audio_bytes: int = Field(default=5_000_000, gt=0, le=20_000_000)
    max_duration_seconds: float = Field(default=120, gt=0, le=600, allow_inf_nan=False)
    silence_rms_threshold: int = Field(default=80, ge=0, le=5000)
    vad_min_silence_ms: Literal[2000] = 2000

    @property
    def pcm_input_limit_bytes(self) -> int:
        """Existing byte/duration safety limits for decoded 16 kHz mono PCM16.

        Reaching this limit is an input error, never an end-of-speech signal.
        """
        return min(self.max_audio_bytes, int(self.max_duration_seconds * 16000 * 2))

    @field_validator("vad_min_silence_ms", mode="before")
    @classmethod
    def vad_environment(cls, value):
        # ENV values are strings; only the reviewed value is converted.
        return 2000 if value == "2000" else value

    @model_validator(mode="after")
    def supported_device_compute_type(self):
        allowed = {"cuda": ("float16", "int8_float16"), "cpu": ("int8",)}[self.device]
        if self.compute_type not in allowed:
            raise ValueError(f"LOCAL_STT_DEVICE={self.device} requires LOCAL_STT_COMPUTE_TYPE "
                             f"to be one of: {', '.join(allowed)}")
        return self

    @property
    def vietnamese_checkpoint(self) -> bool:
        return Path(self.model).name == VIETNAMESE_MODEL_DIR

    @field_validator("model")
    @classmethod
    def supported_model(cls, value: str) -> str:
        if value == "Systran/faster-whisper-small":
            return value
        # PhoWhisper-small converted to CTranslate2, kept in a local folder outside AI_SERVER.
        folder = Path(value).expanduser().resolve()
        project = Path(__file__).resolve().parents[2]
        if (folder.name == VIETNAMESE_MODEL_DIR and project not in folder.parents
                and (folder / "model.bin").is_file()):
            return value
        raise ValueError("Prompt 03 supports only the reviewed Local STT models")

    @field_validator("cache_dir")
    @classmethod
    def cache_outside_repository(cls, value: Path) -> Path:
        resolved = value.expanduser().resolve()
        project = Path(__file__).resolve().parents[2]
        if resolved == project or project in resolved.parents:
            raise ValueError("Local STT model cache must stay outside AI_SERVER")
        return resolved
