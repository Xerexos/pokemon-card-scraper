"""One-tap updates for the Windows and Mac apps, from the repository's GitHub releases.

The build writes _build_info.py (which repository, which version). The app checks
releases/latest, downloads the asset for this system, checks its SHA-256 fingerprint
when GitHub gives one, swaps the program file and restarts. Settings live elsewhere
(%APPDATA%\\CardBot, ~/Library/Application Support/CardBot) and are never touched.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

import requests

from . import __version__

log = logging.getLogger("cardbot.update")
CHECK_EVERY = 12 * 3600
API = "https://api.github.com"

try:  # written by the GitHub build; missing when run from source
    from ._build_info import REPO, VERSION  # type: ignore[import-not-found]
except ImportError:
    REPO, VERSION = None, __version__


def version_tuple(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text.split("-")[0].split("+")[0])
    return tuple(int(n) for n in nums[:3]) or (0,)


def asset_name() -> str | None:
    if os.name == "nt":
        return "CardBot.exe"
    if sys.platform == "darwin":
        return "CardBot-mac.zip"
    return None


@dataclass
class Update:
    version: str
    asset_url: str
    size: int
    digest: str | None  # "sha256:…" when GitHub provides it
    page_url: str


class Updater:
    def __init__(self, token=lambda: os.environ.get("UPDATE_GITHUB_TOKEN"), repo: str | None = REPO,
                 current: str = VERSION, session: requests.Session | None = None,
                 executable: str | None = None, frozen: bool | None = None) -> None:
        self.token = token
        self.repo = repo
        self.current = current
        self.http = session or requests.Session()
        self.executable = Path(executable or sys.executable)
        self.frozen = getattr(sys, "frozen", False) if frozen is None else frozen
        self.available: Update | None = None
        self.error: str | None = None
        self.status = "idle"  # idle, checking, downloading, ready, failed
        self.last_checked: float | None = None
        self.prepared: Path | None = None
        self._lock = threading.Lock()

    @property
    def can_update(self) -> bool:
        return bool(self.frozen and self.repo and asset_name())

    def _headers(self, accept: str = "application/vnd.github+json") -> dict[str, str]:
        headers = {"Accept": accept, "User-Agent": "card-bot-updater", "X-GitHub-Api-Version": "2022-11-28"}
        token = (self.token() or "").strip() if self.token else ""
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def check(self) -> Update | None:
        if not self.can_update:
            return None
        self.status, self.error = "checking", None
        try:
            r = self.http.get(f"{API}/repos/{self.repo}/releases/latest", headers=self._headers(), timeout=15)
            if r.status_code == 404:
                self.error = ("Can't see Card Bot's releases. The repository is private: add a GitHub token in "
                              "Settings → Change Discord, email & keys, or publish a release first.")
                self.available = None
                return None
            r.raise_for_status()
            release = r.json()
            name = asset_name()
            asset = next((a for a in release.get("assets", []) if a.get("name") == name), None)
            newer = version_tuple(release.get("tag_name", "")) > version_tuple(self.current)
            self.available = Update(
                version=release["tag_name"].lstrip("v"), asset_url=asset["url"], size=int(asset.get("size", 0)),
                digest=asset.get("digest"), page_url=release.get("html_url", ""),
            ) if newer and asset else None
            if newer and not asset:
                self.error = f"Version {release['tag_name']} is out, but its {name} isn't attached yet."
            return self.available
        except (requests.RequestException, KeyError, ValueError) as exc:
            self.error = f"Couldn't check for updates: {exc.__class__.__name__}"
            log.warning("update check failed: %s", exc)
            return None
        finally:
            self.last_checked = time.time()
            self.status = "idle"

    def start_background_checks(self) -> None:
        if not self.can_update:
            return

        def loop():
            while True:
                self.check()
                time.sleep(CHECK_EVERY)

        threading.Thread(target=loop, name="update-check", daemon=True).start()

    def download(self) -> Path:
        """Fetch the new program next to the current one, ready to swap in."""
        update = self.available
        if update is None:
            raise RuntimeError("no update available")
        r = self.http.get(update.asset_url, headers=self._headers("application/octet-stream"), timeout=300)
        r.raise_for_status()  # requests drops the token when GitHub redirects to its download server
        data = r.content
        if update.digest:
            algo, _, expected = update.digest.partition(":")
            if algo != "sha256" or hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError("The download doesn't match GitHub's fingerprint, so it wasn't installed.")
        if asset_name() == "CardBot-mac.zip":
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                member = next(n for n in zf.namelist() if n.endswith("/CardBot") or n == "CardBot")
                data = zf.read(member)
        target = self.executable.with_name(self.executable.stem + ".new" + self.executable.suffix)
        target.write_bytes(data)
        target.chmod(0o755)
        self.prepared = target
        return target

    def install_in_background(self, when_ready) -> bool:
        """Download, then call when_ready() so the app can shut down and relaunch()."""
        if not self._lock.acquire(blocking=False):
            return False

        def work():
            try:
                self.status = "downloading"
                self.download()
                self.status = "ready"
                when_ready()
            except Exception as exc:  # noqa: BLE001 - shown in the dashboard
                self.status, self.error = "failed", str(exc)
                log.warning("update failed: %s", exc)
            finally:
                self._lock.release()

        threading.Thread(target=work, name="update", daemon=True).start()
        return True

    def windows_script(self) -> str:
        exe, new = self.executable, self.prepared
        pid = os.getpid()
        return (
            "@echo off\r\n"
            ":wait\r\n"
            f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul && (timeout /t 1 /nobreak >nul & goto wait)\r\n'
            f'move /Y "{new}" "{exe}" >nul\r\n'
            f'start "Card Bot" "{exe}" --no-browser\r\n'
            'del "%~f0"\r\n'
        )

    def relaunch(self) -> None:
        """Swap in the new program and start it. Call after the web server has stopped."""
        if self.prepared is None:
            return
        if os.name == "nt":
            # Windows can't replace a running .exe: a helper waits for us to exit, swaps, restarts
            script = Path(tempfile.gettempdir()) / "cardbot-update.cmd"
            script.write_bytes(self.windows_script().encode("utf-8"))
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            subprocess.Popen(["cmd", "/c", str(script)], creationflags=flags, close_fds=True)
        else:
            os.replace(self.prepared, self.executable)
            os.execv(str(self.executable), [str(self.executable), "--no-browser"])
