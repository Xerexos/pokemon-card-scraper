"""Load config.yaml, filling ${VARS} from the environment or a .env file."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")


@dataclass
class Watch:
    name: str
    query: str
    require: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    max_price: float | None = None
    sources: list[str] = field(default_factory=lambda: ["ebay", "bestbuy", "shopify", "facebook_email"])


@dataclass
class ProductPage:
    url: str
    name: str | None = None
    max_price: float | None = None


@dataclass
class Config:
    watches: list[Watch]
    product_pages: list[ProductPage]
    shopify_stores: list[str]
    interval_minutes: float = 10
    state_file: str = "state.db"
    request_gap_seconds: float = 5
    respect_robots_txt: bool = True
    alerts: dict[str, Any] = field(default_factory=dict)
    ebay: dict[str, Any] = field(default_factory=dict)
    bestbuy: dict[str, Any] = field(default_factory=dict)
    facebook_email: dict[str, Any] = field(default_factory=dict)


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load(path: str | Path) -> Config:
    path = Path(path)
    load_dotenv(path.parent / ".env")
    text = VAR.sub(lambda m: os.environ.get(m.group(1), ""), path.read_text(encoding="utf-8"))
    raw = yaml.safe_load(text) or {}
    watches = [Watch(**w) for w in raw.pop("watches", []) or []]
    pages = [ProductPage(**p) for p in raw.pop("product_pages", []) or []]
    stores = raw.pop("shopify_stores", []) or []
    if os.environ.get("STATE_FILE"):
        raw["state_file"] = os.environ["STATE_FILE"]  # lets Docker keep state on a volume
    return Config(watches=watches, product_pages=pages, shopify_stores=stores, **raw)
