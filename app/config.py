"""Central configuration, read once from environment variables (.env supported)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# The only models the competition allows. Anything else is rejected at start-up.
ALLOWED_MODELS = {
    "anthropic": {"claude-haiku-4-5"},
    "google": {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite"},
    "openai": {"gpt-4.1-mini", "gpt-5-mini"},
    "mock": {"mock"},  # offline testing only, never used for the submission
}


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _path(value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else ROOT / p


@dataclass(frozen=True)
class Settings:
    provider: str = field(default_factory=lambda: os.getenv("MODEL_PROVIDER", "google").strip().lower())
    model: str = field(default_factory=lambda: os.getenv("MODEL_NAME", "gemini-3.5-flash-lite").strip())
    api_key: str = field(default_factory=lambda: os.getenv("API_KEY", "").strip())
    requests_per_minute: int = field(default_factory=lambda: int(os.getenv("REQUESTS_PER_MINUTE", "14")))
    max_workers: int = field(default_factory=lambda: int(os.getenv("MAX_WORKERS", "3")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("MAX_RETRIES", "4")))
    request_timeout: int = field(default_factory=lambda: int(os.getenv("REQUEST_TIMEOUT", "120")))
    verify_pass: bool = field(default_factory=lambda: _bool("VERIFY_PASS", True))
    answer_with_image: bool = field(default_factory=lambda: _bool("ANSWER_WITH_IMAGE", True))
    image_max_side: int = field(default_factory=lambda: int(os.getenv("IMAGE_MAX_SIDE", "2000")))
    cache_dir: Path = field(default_factory=lambda: _path(os.getenv("CACHE_DIR", ".cache")))

    def check(self) -> None:
        if self.provider not in ALLOWED_MODELS:
            raise ValueError(f"MODEL_PROVIDER must be one of {sorted(ALLOWED_MODELS)}")
        if self.model not in ALLOWED_MODELS[self.provider]:
            raise ValueError(
                f"MODEL_NAME '{self.model}' is not allowed for '{self.provider}'. "
                f"Allowed: {sorted(ALLOWED_MODELS[self.provider])}"
            )
        if self.provider != "mock" and not self.api_key:
            raise ValueError("API_KEY is empty. Copy .env.example to .env and add your key.")


settings = Settings()
