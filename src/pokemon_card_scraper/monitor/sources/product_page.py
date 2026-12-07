"""A single product page on any store (Target, Walmart, Costco, Pokémon Center, GameStop, ...).

Reads the schema.org Product data (JSON-LD) that most stores put in the page for search
engines, and falls back to Open Graph product meta tags. Pages that only fill in stock with
JavaScript, or that sit behind bot protection, come back as Blocked or unknown and are skipped.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import urlsplit

from ..http import PoliteSession
from ..models import Listing

LD_JSON = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
META = re.compile(r'<meta\s+[^>]*?(?:property|name)=["\']([^"\']+)["\'][^>]*?content=["\']([^"\']*)["\']', re.I)
IN_STOCK = ("instock", "in stock", "limitedavailability", "onlineonly", "instoreonly", "preorder", "presale")


class ProductPageSource:
    def __init__(self, http: PoliteSession) -> None:
        self.http = http

    def check(self, url: str, name: str | None = None) -> Listing | None:
        page = self.http.get(url).text
        return parse_page(page, url, name)


def parse_page(page: str, url: str, name: str | None = None) -> Listing | None:
    host = urlsplit(url).netloc.removeprefix("www.")
    product = _find_product(page)
    title = name
    price = availability = image = None
    if product:
        title = title or product.get("name")
        image = product.get("image")
        if isinstance(image, list):
            image = image[0] if image else None
        if isinstance(image, dict):
            image = image.get("url")
        offers = product.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        if offers.get("@type") == "AggregateOffer" and isinstance(offers.get("offers"), list) and offers["offers"]:
            offers = {**offers, **offers["offers"][0]}
        availability = offers.get("availability")
        price = offers.get("price", offers.get("lowPrice"))
    if availability is None or price is None:
        meta = {k.lower(): v for k, v in META.findall(page)}
        availability = availability or meta.get("product:availability") or meta.get("og:availability")
        price = price if price is not None else (meta.get("product:price:amount") or meta.get("og:price:amount"))
        title = title or html.unescape(meta.get("og:title", "")) or None
    if availability is None:
        return None  # could not tell; the caller logs it
    try:
        price_value = float(str(price).replace(",", "").replace("$", "")) if price not in (None, "") else None
    except ValueError:
        price_value = None
    flat = str(availability).lower().rsplit("/", 1)[-1].replace("_", "").replace("-", "").replace(" ", "")
    return Listing(
        source=f"page:{host}",
        id=url,
        title=title or url,
        url=url,
        price=price_value,
        in_stock=any(word.replace(" ", "") in flat for word in IN_STOCK) and "outofstock" not in flat,
        image=image if isinstance(image, str) else None,
    )


def _find_product(page: str) -> dict[str, Any] | None:
    for raw in LD_JSON.findall(page):
        try:
            data = json.loads(html.unescape(raw.strip()))
        except json.JSONDecodeError:
            continue
        found = _walk(data)
        if found:
            return found
    return None


def _walk(node: Any) -> dict[str, Any] | None:
    if isinstance(node, list):
        for item in node:
            found = _walk(item)
            if found:
                return found
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "Product" in kinds or "ProductGroup" in kinds:
            if "offers" not in node and isinstance(node.get("hasVariant"), list) and node["hasVariant"]:
                return {**node["hasVariant"][0], "name": node.get("name")}
            return node
        for key in ("@graph", "mainEntity", "itemListElement"):
            if key in node:
                found = _walk(node[key])
                if found:
                    return found
    return None
