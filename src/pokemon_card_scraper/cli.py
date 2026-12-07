"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .client import PokemonTCGClient
from .export import write


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pokemon-card-scraper",
        description="Fetch Pokémon TCG cards and save them as JSON or CSV.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    cards = sub.add_parser("cards", help="search cards and save them")
    cards.add_argument("-q", "--query", help='search query, e.g. "name:pikachu" or "set.id:base1"')
    cards.add_argument("-o", "--output", type=Path, default=Path("output/cards.json"),
                       help="output file; .csv writes CSV, anything else JSON (default: output/cards.json)")
    cards.add_argument("-n", "--limit", type=int, help="stop after this many cards")
    cards.add_argument("--order-by", help='sort field, e.g. "set.releaseDate,number"')

    sub.add_parser("sets", help="list all sets (id and name)")

    watch = sub.add_parser("watch", help="watch stores and marketplaces and send alerts")
    watch.add_argument("-c", "--config", type=Path, default=Path("config.yaml"))
    watch.add_argument("--once", action="store_true", help="run one check and exit")
    watch.add_argument("--web", action="store_true", help="also serve the phone app (needs WEB_PASSWORD)")
    watch.add_argument("--port", type=int, default=8080)

    page = sub.add_parser("check-page", help="show what the bot reads from one product page")
    page.add_argument("url")

    args = parser.parse_args(argv)

    if args.command in ("watch", "check-page"):
        return _monitor(args)

    client = PokemonTCGClient()

    if args.command == "sets":
        for s in client.list_sets():
            print(f"{s['id']:<12} {s['releaseDate']}  {s['name']}")
        return 0

    count = write(client.iter_cards(args.query, limit=args.limit, order_by=args.order_by), args.output)
    print(f"Saved {count} cards to {args.output}", file=sys.stderr)
    return 0


def _monitor(args: argparse.Namespace) -> int:
    import logging

    from .monitor import config as monitor_config
    from .monitor.http import PoliteSession
    from .monitor.models import Blocked
    from .monitor.runner import Bot
    from .monitor.sources import ProductPageSource

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    if args.command == "check-page":
        try:
            listing = ProductPageSource(PoliteSession(min_gap=0)).check(args.url)
        except Blocked as exc:
            print(f"Blocked: {exc}")
            return 1
        if listing is None:
            print("No product data found. The page may fill in stock with JavaScript, so this bot can't watch it.")
            return 1
        stock = "IN STOCK" if listing.in_stock else "out of stock"
        print(f"{listing.title}\n{stock}, price {listing.price}")
        return 0

    if not args.config.exists():
        print(f"{args.config} not found. Copy config.example.yaml to config.yaml and edit it.", file=sys.stderr)
        return 1
    bot = Bot(monitor_config.load(args.config))
    if args.once:
        bot.run_once()
    elif args.web:
        from .monitor.web import serve

        logging.info("phone app on port %d", args.port)
        serve(bot, port=args.port)
    else:
        bot.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
