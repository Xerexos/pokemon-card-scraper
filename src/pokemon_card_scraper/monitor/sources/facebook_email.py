"""Facebook group posts and store restock emails, read from your inbox.

Facebook: the notification emails Facebook sends for new group posts.
Stores: the "back in stock" emails Target, Costco and others send after you tap
"Notify me" on a product page.

Nothing here touches Facebook. The bot reads your own inbox over IMAP, read-only: emails
are not marked as read, moved or deleted. Turn on email notifications for "All posts" in
each group you want to follow.
"""

from __future__ import annotations

import email
import email.utils
import html
import imaplib
import re
from datetime import date, timedelta
from email.message import EmailMessage
from email.policy import default as default_policy
from typing import Any, Callable

from ..models import Listing

PRICE = re.compile(r"\$\s?(\d{1,5}(?:,\d{3})*(?:\.\d{1,2})?)")
URL = re.compile(r"https?://[^\s<>\"')\]]+")
TAG = re.compile(r"<[^>]+>")
BOILERPLATE = ("unsubscribe", "notification settings", "this message was sent to", "facebook, inc",
               "meta platforms", "view on facebook", "reply to this email", "to help keep your account secure",
               "manage notifications", "see all comments", "1 hacker way", "1601 willow")


class FacebookEmailSource:
    def __init__(self, host: str, username: str, password: str, *, folder: str = "INBOX",
                 from_contains: str | list[str] = "facebookmail.com", lookback_days: int = 2,
                 name: str = "facebook_email",
                 group_names: list[str] | None = None,
                 connect: Callable[[str], Any] = imaplib.IMAP4_SSL) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.folder = folder
        self.senders = [from_contains] if isinstance(from_contains, str) else list(from_contains)
        self.name = name
        self.lookback_days = lookback_days
        self.group_names = [g.lower() for g in group_names or []]
        self.connect = connect
        self._cache: list[Listing] | None = None
        self._last_uid = 0

    def reset(self) -> None:
        self._cache = None

    def search(self, query: str, **_: Any) -> list[Listing]:
        if self._cache is None:
            self._cache = self._fetch_new()
        return self._cache  # the runner filters by each watch's words and price

    def _fetch_new(self) -> list[Listing]:
        since = (date.today() - timedelta(days=self.lookback_days)).strftime("%d-%b-%Y")
        conn = self.connect(self.host)
        try:
            conn.login(self.username, self.password)
            conn.select(self.folder, readonly=True)
            _, data = conn.uid("SEARCH", None, f"(SINCE {since} {from_query(self.senders)})")
            uids = [int(u) for u in (data[0] or b"").split() if int(u) > self._last_uid]
            out = []
            for uid in uids:
                _, parts = conn.uid("FETCH", str(uid), "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw is None:
                    continue
                msg = email.message_from_bytes(raw, policy=default_policy)
                listing = parse_message(msg, self.name)
                if listing and self._wanted_group(listing):
                    out.append(listing)
            if uids:
                self._last_uid = max(uids)
            return out
        finally:
            try:
                conn.logout()
            except Exception:  # noqa: BLE001 - closing is best effort
                pass

    def _wanted_group(self, listing: Listing) -> bool:
        if not self.group_names:
            return True
        where = (listing.seller or "").lower() + " " + listing.title.lower()
        return any(g in where for g in self.group_names)


def from_query(senders: list[str]) -> str:
    """IMAP search for mail from any of the senders: OR FROM "a" (OR FROM "b" FROM "c")."""
    query = f'FROM "{senders[-1]}"'
    for sender in reversed(senders[:-1]):
        query = f'OR FROM "{sender}" ({query})'
    return query


def parse_message(msg: EmailMessage, source: str = "facebook_email") -> Listing | None:
    subject = str(msg.get("Subject", "")).strip()
    msg_id = str(msg.get("Message-ID", "")).strip() or subject
    body = _body_text(msg)
    if not subject and not body:
        return None
    lines = [ln.strip() for ln in body.splitlines()]
    text = [ln for ln in lines if ln and not URL.fullmatch(ln) and not any(b in ln.lower() for b in BOILERPLATE)]
    post = " ".join(text)[:500]
    urls = URL.findall(body)
    if source == "facebook_email":
        link = next((u for u in urls if "/groups/" in u), None) or next((u for u in urls if "facebook.com" in u), "")
        seller = _group_name(subject)
    else:
        sender = email.utils.parseaddr(str(msg.get("From", "")))[1]
        seller = ".".join(sender.rsplit("@", 1)[-1].split(".")[-2:]) if "@" in sender else None
        link = next((u for u in urls if seller and seller in u and "unsubscribe" not in u.lower()), urls[0] if urls else "")
    price = PRICE.search(post) or PRICE.search(subject)
    return Listing(
        source=source,
        id=msg_id,
        title=f"{subject} — {post}" if post else subject,
        url=link,
        price=float(price.group(1).replace(",", "")) if price else None,
        in_stock=True,
        seller=seller,
    )


def _body_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_type() == "text/html":
        content = re.sub(r"(?is)<(script|style).*?</\1>", " ", content)
        content = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", content)
        content = html.unescape(TAG.sub(" ", content))
        content = "\n".join(" ".join(line.split()) for line in content.splitlines())
    return content


def _group_name(subject: str) -> str | None:
    # e.g. "Ash Ketchum posted in Pokémon TCG Deals" or "New post in Pokémon TCG Deals"
    match = re.search(r"\b(?:posted in|post in|shared .* in)\s+(.+)$", subject, re.I)
    return match.group(1).strip() if match else None
