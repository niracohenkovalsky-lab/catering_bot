"""Load and validate the business catalog (menus, prices, FAQ, tags, media) from YAML."""

from __future__ import annotations

from pathlib import Path

import yaml

from app.catalog.models import Catalog


def load_catalog(path: Path | str) -> Catalog:
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return Catalog.model_validate(raw)
