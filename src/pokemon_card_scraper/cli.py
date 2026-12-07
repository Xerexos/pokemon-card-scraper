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

    args = parser.parse_args(argv)
    client = PokemonTCGClient()

    if args.command == "sets":
        for s in client.list_sets():
            print(f"{s['id']:<12} {s['releaseDate']}  {s['name']}")
        return 0

    count = write(client.iter_cards(args.query, limit=args.limit, order_by=args.order_by), args.output)
    print(f"Saved {count} cards to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
