"""Entry point for the Windows build (PyInstaller turns this into CardBot.exe)."""

from pokemon_card_scraper.desktop import main

if __name__ == "__main__":
    raise SystemExit(main())
