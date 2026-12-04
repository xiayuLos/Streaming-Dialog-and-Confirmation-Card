"""Runtime configuration read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_list(name: str, default: str) -> tuple[str, ...]:
    raw = os.getenv(name, default)
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    """All tunables for the demo. Every value has a safe default."""

    search_delay: float = field(default_factory=lambda: _env_float("SEARCH_DELAY", 1.4))
    generate_delay: float = field(default_factory=lambda: _env_float("GENERATE_DELAY", 4.0))
    char_delay: float = field(default_factory=lambda: _env_float("CHAR_DELAY", 0.03))
    static_dir: str | None = field(default_factory=lambda: os.getenv("STATIC_DIR") or None)
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: _env_list(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
    )


settings = Settings()
