"""Standalone public Instagram collection for the SIGNAL proof of concept."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from urllib.parse import urlsplit

_USERNAME = r"[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?"
_RESERVED = {
    "about", "accounts", "api", "developer", "direct", "explore", "graphql",
    "legal", "p", "privacy", "reel", "reels", "stories", "tv", "web",
}


def username_from_url(url: str) -> str:
    """Accept an HTTPS profile URL, including ordinary share query parameters."""
    url = url.strip()
    if len(url) > 2048 or any(char.isspace() or ord(char) < 32 for char in url):
        raise ValueError("Enter an HTTPS Instagram profile URL.")
    try:
        parts = urlsplit(url)
    except ValueError:
        raise ValueError("Enter an HTTPS Instagram profile URL.") from None
    match = re.fullmatch(rf"/({_USERNAME})/?", parts.path)
    if parts.scheme != "https" or parts.netloc.lower() not in {"instagram.com", "www.instagram.com"}:
        raise ValueError("Enter an HTTPS Instagram profile URL.")
    if match is None:
        raise ValueError("Enter an Instagram profile URL with one username.")
    username = match[1].lower()
    if username in _RESERVED or ".." in username:
        raise ValueError("Enter an Instagram profile URL with one username.")
    return username


@dataclass(frozen=True)
class Post:
    post_id: str
    permalink: str | None
    caption: str | None
    hashtags: tuple[str, ...] | None
    published_at: str | None
    content_format: str | None
    likes: int | None
    comments_count: int | None
    views: int | None
    collected_at: str
    media_product_type: str | None = None


@dataclass(frozen=True)
class Coverage:
    pages: int
    rows: int
    unique: int
    duplicates: int
    undated: int
    outside_window: int
    oldest_seen: str | None
    newest_seen: str | None
    date_status: str


@dataclass(frozen=True)
class Snapshot:
    username: str
    profile_url: str
    followers_count: int | None
    collected_at: str
    data_source: str
    posts: tuple[Post, ...]
    pagination_status: str
    limitations: tuple[str, ...]
    account_id: str | None = None
    display_name: str | None = None
    following_count: int | None = None
    media_count: int | None = None
    platform: str = "instagram"
    coverage: Coverage | None = None


@dataclass(frozen=True)
class Collection:
    snapshot: Snapshot
    requests: int
    estimated_cost_usd: float
    cache_hit: bool


class ProviderError(RuntimeError):
    """A provider or collection limit prevented completion."""


@dataclass(frozen=True)
class Selection:
    limit: int = 30
    start: date | None = None
    end: date | None = None

    def __post_init__(self):
        if not 1 <= self.limit <= 100:
            raise ValueError("Choose a post limit from 1 to 100.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Provide both dates.")
        if self.start and (self.end - self.start).days not in range(90):
            raise ValueError("Choose an ordered date range of at most 90 days.")


class InstagramProvider(Protocol):
    def collect(self, profile_url: str, selection: Selection = Selection()) -> Collection: ...


def count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def timestamp(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.isoformat() if parsed.tzinfo is not None else None
    except ValueError:
        return None
