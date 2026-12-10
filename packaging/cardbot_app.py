"""Entry point for the desktop builds (PyInstaller turns this into CardBot.exe on Windows, CardBot on Mac)."""

from pokemon_card_scraper.desktop import main

if __name__ == "__main__":
    raise SystemExit(main())
