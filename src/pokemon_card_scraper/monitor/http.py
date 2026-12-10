"""Polite HTTP: honest User-Agent, a minimum gap per host, robots.txt, block detection."""

from __future__ import annotations

import random
import time
import urllib.robotparser
from urllib.parse import urlsplit

import requests

from .models import Blocked, WaitingRoom

USER_AGENT = "pokemon-card-scraper/0.2 (stock watcher)"
BLOCK_STATUSES = {401, 403, 429, 503}
BLOCK_MARKERS = ("captcha", "px-captcha", "access denied", "are you a robot", "verify you are human")


class PoliteSession:
    def __init__(self, min_gap: float = 5.0, timeout: float = 20.0, check_robots: bool = True,
                 max_gap: float | None = None) -> None:
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"})
        self.min_gap = min_gap
        self.max_gap = max(max_gap if max_gap is not None else min_gap, min_gap)
        self.timeout = timeout
        self.check_robots = check_robots
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}

    def _wait(self, host: str) -> None:
        wanted = random.uniform(self.min_gap, self.max_gap)  # spread requests out, never bunch them
        gap = time.monotonic() - self._last.get(host, 0.0)
        if gap < wanted:
            time.sleep(wanted - gap)
        self._last[host] = time.monotonic()

    def allowed(self, url: str) -> bool:
        if not self.check_robots:
            return True
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                resp = self.session.get(base + "/robots.txt", timeout=self.timeout)
                rp.parse(resp.text.splitlines() if resp.status_code == 200 else [])
                self._robots[base] = rp
            except requests.RequestException:
                self._robots[base] = None  # unreachable robots.txt: treat as allowed
        rp = self._robots[base]
        return rp is None or rp.can_fetch(USER_AGENT, url)

    def get(self, url: str, *, polite: bool = True, **kwargs) -> requests.Response:
        """GET a page. polite=False skips robots.txt and the per-host gap (for official APIs)."""
        host = urlsplit(url).netloc
        if polite:
            if not self.allowed(url):
                raise Blocked(f"robots.txt disallows {url}")
            self._wait(host)
        kwargs.setdefault("timeout", self.timeout)
        resp = self.session.get(url, **kwargs)
        if "queue-it" in resp.url.lower() or (
            "text/html" in resp.headers.get("Content-Type", "") and "queue-it" in resp.text[:20000].lower()
        ):
            raise WaitingRoom(f"{host} has its waiting room up")
        if resp.status_code in BLOCK_STATUSES:
            raise Blocked(f"{host} answered HTTP {resp.status_code}")
        if "text/html" in resp.headers.get("Content-Type", ""):
            head = resp.text[:5000].lower()
            if any(m in head for m in BLOCK_MARKERS):
                raise Blocked(f"{host} served a bot check page")
        resp.raise_for_status()
        return resp

    def post(self, url: str, **kwargs) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout)
        resp = self.session.post(url, **kwargs)
        resp.raise_for_status()
        return resp
