"""Load config.yaml, filling ${VARS} from the environment or a .env file."""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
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
    sources: list[str] = field(default_factory=lambda: ["ebay", "bestbuy", "shopify", "facebook_email", "store_email"])
    enabled: bool = True


@dataclass
class ProductPage:
    url: str
    name: str | None = None
    max_price: float | None = None
    enabled: bool = True
    every_minutes: float | None = None  # blank: the store's default (Target/Costco 45 min)


@dataclass
class Config:
    watches: list[Watch]
    product_pages: list[ProductPage]
    shopify_stores: list[str]
    interval_minutes: float = 10
    state_file: str = "state.db"
    request_gap_seconds: float = 3
    request_gap_max_seconds: float = 8
    respect_robots_txt: bool = True
    alerts: dict[str, Any] = field(default_factory=dict)
    ebay: dict[str, Any] = field(default_factory=dict)
    bestbuy: dict[str, Any] = field(default_factory=dict)
    facebook_email: dict[str, Any] = field(default_factory=dict)
    store_email: dict[str, Any] = field(default_factory=dict)
    paused: bool = False
    all_store_restocks: bool = False  # alert on every store restock email, not just ones matching a search
    watches_file: str = "watches.yaml"


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _fill_vars(node: Any) -> Any:
    """Replace ${NAME} after parsing, so values with ':' '#' or quotes can't break the YAML."""
    if isinstance(node, dict):
        return {k: _fill_vars(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_fill_vars(v) for v in node]
    if isinstance(node, str):
        whole = VAR.fullmatch(node.strip())
        if whole:
            return os.environ.get(whole.group(1)) or None
        return VAR.sub(lambda m: os.environ.get(m.group(1), ""), node)
    return node


def load(path: str | Path) -> Config:
    path = Path(path)
    load_dotenv(path.parent / ".env")
    raw = _fill_vars(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    watches = [Watch(**w) for w in raw.pop("watches", []) or []]
    pages = [ProductPage(**p) for p in raw.pop("product_pages", []) or []]
    stores = raw.pop("shopify_stores", []) or []
    if os.environ.get("STATE_FILE"):
        raw["state_file"] = os.environ["STATE_FILE"]  # lets Docker keep state on a volume
    conf = Config(watches=watches, product_pages=pages, shopify_stores=stores, **raw)
    conf.watches_file = os.environ.get("WATCHES_FILE") or str(path.parent / "watches.yaml")
    load_watches(conf)
    return conf


def load_watches(conf: Config) -> None:
    """watches.yaml (written by the phone app) replaces the lists in config.yaml once it exists."""
    wp = Path(conf.watches_file)
    if not wp.exists():
        return
    data = yaml.safe_load(wp.read_text(encoding="utf-8")) or {}
    conf.watches = [Watch(**w) for w in data.get("watches") or []]
    conf.product_pages = [ProductPage(**p) for p in data.get("product_pages") or []]
    conf.shopify_stores = list(data.get("shopify_stores") or [])
    conf.interval_minutes = float(data.get("interval_minutes", conf.interval_minutes))
    conf.paused = bool(data.get("paused", False))
    conf.all_store_restocks = bool(data.get("all_store_restocks", conf.all_store_restocks))


def save_watches(conf: Config) -> None:
    data = {
        "interval_minutes": conf.interval_minutes,
        "paused": conf.paused,
        "all_store_restocks": conf.all_store_restocks,
        "watches": [asdict(w) for w in conf.watches],
        "product_pages": [asdict(p) for p in conf.product_pages],
        "shopify_stores": conf.shopify_stores,
    }
    wp = Path(conf.watches_file)
    wp.parent.mkdir(parents=True, exist_ok=True)
    tmp = wp.with_suffix(".tmp")
    tmp.write_text("# Managed by the phone app. Edit there, or stop the bot before editing by hand.\n"
                   + yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(wp)
