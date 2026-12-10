"""Run by the GitHub build before installing: records which repository and version this app is,
so the app can find its own updates. Tag builds (v0.4.0) use the tag; others use pyproject."""

import os
import pathlib
import re

repo = os.environ.get("GITHUB_REPOSITORY")
if os.environ.get("GITHUB_REF_TYPE") == "tag":
    version = os.environ["GITHUB_REF_NAME"].lstrip("v")
else:
    version = re.search(r'^version = "([^"]+)"', pathlib.Path("pyproject.toml").read_text(), re.M).group(1)
out = pathlib.Path("src/pokemon_card_scraper/_build_info.py")
out.write_text(f"REPO = {repo!r}\nVERSION = {version!r}\n", encoding="utf-8")
print(f"build info: {repo} {version}")
