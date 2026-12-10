"""Recommended searches for upcoming and current drops, with max prices.

Max price = what's worth paying: retail at a store, about 10% over retail from a person.
Researched December 2026. Flowing Fists prices aren't confirmed yet: once the real retail
price is listed, set its searches' max to that price plus 10%.
"""

from __future__ import annotations

from .config import Watch

UPDATED = "Dec 2026"

ALL = ["ebay", "bestbuy", "shopify", "facebook_email", "store_email"]
NO_BESTBUY = ["ebay", "shopify", "facebook_email", "store_email"]  # Pokémon Center exclusives
ETB = "elite trainer box|etb"
SKIP = ["empty", "wtb", "iso", "looking for", "code card", "codes only", "proxy", "custom", "repack",
        "resealed", "box only", "no packs", "japanese", "korean", "chinese"]


def _w(name, query, require, max_price, sources=ALL, extra_skip=()):
    return Watch(name=name, query=query, require=require, exclude=SKIP + list(extra_skip),
                 max_price=max_price, sources=list(sources))


PRESETS: list[Watch] = [
    # 30th Celebration: out now, restocks
    _w("30th Celebration ETB", "30th celebration elite trainer box", ["30th celebration", ETB], 55,
       extra_skip=["pokemon center"]),
    _w("30th Celebration Pokémon Center ETB", "30th celebration pokemon center elite trainer box",
       ["30th celebration", "pokemon center", ETB], 65, NO_BESTBUY),
    _w("30th Celebration Booster Bundle", "30th celebration booster bundle",
       ["30th celebration", "booster bundle"], 30),
    _w("30th Celebration ex Box", "30th celebration ex box", ["30th celebration", "ex box"], 25),
    _w("30th Celebration Mini Tin", "30th celebration mini tin", ["30th celebration", "mini tin"], 12,
       extra_skip=["display"]),
    _w("30th Celebration Ultra-Premium Collection", "30th celebration ultra premium collection",
       ["30th celebration", "ultra premium|ultra-premium|upc"], 190),
    # Mega Evolution: Flowing Fists, Feb 6 2027 (prices expected, not confirmed)
    _w("Flowing Fists ETB", "flowing fists elite trainer box", ["flowing fists", ETB], 55,
       extra_skip=["pokemon center"]),
    _w("Flowing Fists Pokémon Center ETB", "flowing fists pokemon center elite trainer box",
       ["flowing fists", "pokemon center", ETB], 65, NO_BESTBUY),
    _w("Flowing Fists Booster Bundle", "flowing fists booster bundle", ["flowing fists", "booster bundle"], 30),
    _w("Flowing Fists Booster Box", "flowing fists booster box",
       ["flowing fists", "booster box|booster display"], 170, extra_skip=["bundle"]),
]


def missing_from(watches: list[Watch]) -> list[Watch]:
    """Presets not already in the list (matched by name, ignoring case)."""
    have = {w.name.lower() for w in watches}
    return [w for w in PRESETS if w.name.lower() not in have]
