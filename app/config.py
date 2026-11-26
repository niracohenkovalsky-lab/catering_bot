"""Settings from environment variables (12-factor). Secrets never live in code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CATALOG = ROOT / "data" / "catalog.example.yaml"


def _bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    bot_enabled: bool = True
    catalog_path: Path = EXAMPLE_CATALOG
    owner_active_hours: int = 24
    classifier_threshold: float = 0.8
    personal_strikes_to_learn: int = 2
    max_media_per_reply: int = 3

    @classmethod
    def from_env(cls) -> "Settings":
        catalog = os.getenv("CATALOG_PATH")
        catalog_path = (ROOT / catalog) if catalog else EXAMPLE_CATALOG
        if not catalog_path.exists():
            catalog_path = EXAMPLE_CATALOG
        return cls(
            bot_enabled=_bool(os.getenv("BOT_ENABLED"), True),
            catalog_path=catalog_path,
            owner_active_hours=int(os.getenv("OWNER_ACTIVE_HOURS", "24")),
            classifier_threshold=float(os.getenv("CLASSIFIER_THRESHOLD", "0.8")),
        )
