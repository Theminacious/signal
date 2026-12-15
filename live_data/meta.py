"""Read-only Meta Business Discovery adapter."""

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from math import ceil
from threading import Lock, local
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from live_data import Collection, Coverage, Post, ProviderError, Selection, Snapshot, count, timestamp, username_from_url

_PAGE_SIZE = 10
_MAX_PAGES = 3
_MAX_REQUESTS = 12
_BATCH_REQUESTS = 64
_CACHE_SECONDS = 300
_TIMEOUT_SECONDS = 8
_MAX_BODY = 512 * 1024
_MEDIA_FIELDS = (
    "id,permalink,caption,timestamp,media_type,media_product_type,like_count,comments_count,view_count"
)
_RATE_CODES = {4, 17, 32, 613, 80002}
_COOLDOWNS: dict[bytes, float] = {}
_COOLDOWN_LOCK = Lock()
_FORMATS = {"CAROUSEL_ALBUM": "carousel", "IMAGE": "image", "VIDEO": "video"}


class _TemporaryError(ProviderError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class _Cached:
    expires_at: float
    snapshot: Snapshot


def _normalize_post(row, collected_at):
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not re.fullmatch(r"[0-9]+", row["id"]):
        raise ProviderError("Meta returned a media record without a valid stable ID.")
    caption = row.get("caption")
    caption = caption if isinstance(caption, str) else None
    hashtags = None if caption is None else tuple(dict.fromkeys(re.findall(r"(?<!\w)#(\w+)", caption)))
    media_type = row.get("media_type")
    content_format = _FORMATS.get(media_type) if isinstance(media_type, str) else None
    if row.get("media_product_type") == "REELS":
        content_format = "reel"
    permalink = row.get("permalink")
    if not isinstance(permalink, str) or not re.fullmatch(
        r"https://(?:www\.)?instagram\.com/(?:p|reel|tv)/[A-Za-z0-9_-]+/?", permalink
    ):
        permalink = None
    return Post(
        row["id"], permalink, caption, hashtags, timestamp(row.get("timestamp")), content_format,
        count(row.get("like_count")), count(row.get("comments_count")), count(row.get("view_count")),
        collected_at, row.get("media_product_type") if isinstance(row.get("media_product_type"), str) else None,
    )


class MetaBusinessDiscovery:
    def __init__(self, access_token: str, ig_user_id: str, api_version: str = "v27.0",
                 *, app_secret: str = "", batch: bool = False, request_guard=None, health_hook=None):
        if not re.fullmatch(r"[A-Za-z0-9._~+/=-]+", access_token) or not re.fullmatch(r"[0-9]+", ig_user_id):
            raise ValueError("Set SIGNAL_META_ACCESS_TOKEN and SIGNAL_META_IG_USER_ID to valid Meta credentials.")
        if not re.fullmatch(r"v[0-9]{1,3}\.[0-9]{1,3}", api_version):
            raise ValueError("Set SIGNAL_META_API_VERSION to a Graph API version such as v27.0.")
        self._token = access_token
        self._url = f"https://graph.facebook.com/{api_version}/{ig_user_id}"
        self._source = f"meta_business_discovery:{api_version}"
        self._app_secret = app_secret
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())
        self._cache: dict[tuple[str, Selection], _Cached] = {}
        self._remaining_requests = _BATCH_REQUESTS if batch else _MAX_REQUESTS
        self._request_budget = self._remaining_requests
        self._batch = batch
        self._request_guard = request_guard
        self._health_hook = health_hook
        self.workers = 2 if batch else 1
        self._thread = local()
        self._cooldown_key = hashlib.sha256(access_token.encode()).digest()
        self._blocked_until = 0.0
        self._lock = Lock()

    @property
    def requests_used(self):
        return self._request_budget - self._remaining_requests

    def check_credentials(self):
        """Read an own-account field without accessing any competitor data."""
        payload = self._request("id,username")
        if not isinstance(payload.get("username"), str):
            raise ProviderError("Meta did not confirm the configured Instagram account.")

    def profile_identity(self, profile_url):
        username = username_from_url(profile_url)
        fields = f"business_discovery.username({username}){{id,username,name,followers_count}}"
        found = self._request(fields).get("business_discovery")
        if not isinstance(found, dict) or str(found.get("username", "")).lower() != username or not found.get("id"):
            raise ProviderError("Instagram could not verify this professional profile.")
        return {"username": username, "name": found["name"] if isinstance(found.get("name"), str) else username,
                "profile_url": f"https://www.instagram.com/{username}/"}

    def _request(self, fields):
        for attempt in range(3):
            try:
                return self._request_once(fields)
            except _TemporaryError:
                if attempt == 2 or not self._batch:
                    raise
                sleep(0.5 * 2 ** attempt)

    def _request_once(self, fields):
        with _COOLDOWN_LOCK:
            until = max(self._blocked_until, _COOLDOWNS.get(self._cooldown_key, 0))
        remaining = ceil(until - monotonic())
        if remaining > 0:
            raise ProviderError(f"Meta rate limit cooldown is active. Wait at least {remaining} seconds.")
        with self._lock:
            if self._remaining_requests <= 0:
                raise ProviderError("Meta request budget exhausted for this collector.")
            if self._request_guard:
                self._request_guard()
            self._remaining_requests -= 1
        self._thread.requests = getattr(self._thread, "requests", 0) + 1
        params = {"fields": fields}
        if self._app_secret:
            params["appsecret_proof"] = hmac.digest(
                self._app_secret.encode(), self._token.encode(), "sha256"
            ).hex()
        request = Request(f"{self._url}?{urlencode(params)}", headers={
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        })
        try:
            with self._opener.open(request, timeout=_TIMEOUT_SECONDS) as response:
                return self._decode(response)
        except HTTPError as error:
            with error:
                try:
                    return self._decode(error, status=error.code)
                except ProviderError as sanitized:
                    raise sanitized from None
        except (URLError, OSError, HTTPException):
            self._record_health("unavailable")
            raise _TemporaryError("Meta could not be reached or the request timed out.") from None

    def _record_health(self, status, seconds=0):
        if self._health_hook:
            self._health_hook(status, seconds)

    def _decode(self, response, status=200):
        if status == 429 or (status == 503 and response.headers.get("Retry-After")):
            self._rate_limited(response)
        if status in (500, 502, 503, 504):
            self._record_health("unavailable")
            raise _TemporaryError(f"Meta is temporarily unavailable (HTTP {status}).")
        if 300 <= status < 400:
            raise ProviderError("Meta returned an unexpected redirect.")
        try:
            body = response.read(_MAX_BODY + 1)
            if len(body) > _MAX_BODY:
                raise ProviderError("Meta response exceeded the size limit.")
            payload = json.loads(body)
        except (ValueError, OSError, HTTPException, RecursionError):
            raise ProviderError(f"Meta returned an unreadable response (HTTP {status}).") from None
        if not isinstance(payload, dict):
            raise ProviderError("Meta returned an unexpected response.")
        error = payload.get("error")
        code = count(error.get("code")) if isinstance(error, dict) else None
        if code in _RATE_CODES:
            self._rate_limited(response)
        if status >= 400 or "error" in payload:
            if code == 190 or status == 401:
                self._record_health("invalid")
                if self._health_hook:
                    raise ProviderError("Meta rejected the hosted credential. Contact the workspace owner.")
            if code == 190:
                raise ProviderError("Meta authorization failed (Graph code 190). Renew the Facebook User token.")
            if status in (401, 403) or code in (10, 190, 200):
                self._record_health("unavailable")
                raise ProviderError(f"Meta authorization failed (HTTP {status}, Graph code {code}).")
            raise ProviderError(f"Meta rejected the Business Discovery request (HTTP {status}, Graph code {code}).")
        self._record_health("healthy")
        return payload

    def _rate_limited(self, response):
        retry_after = response.headers.get("Retry-After", "")
        if re.fullmatch(r"[0-9]{1,9}", retry_after):
            seconds = int(retry_after)
        else:
            try:
                retry_at = parsedate_to_datetime(retry_after)
                seconds = ceil((retry_at - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                seconds = 60
        seconds = max(seconds, 1)
        now = monotonic()
        self._blocked_until = now + seconds
        if self._batch:
            with _COOLDOWN_LOCK:
                for key, expiry in tuple(_COOLDOWNS.items()):
                    if expiry <= now:
                        del _COOLDOWNS[key]
                _COOLDOWNS[self._cooldown_key] = max(
                    self._blocked_until, _COOLDOWNS.get(self._cooldown_key, 0)
                )
        self._record_health("throttled", seconds)
        raise ProviderError(f"Meta rate limited the request. Wait at least {seconds} seconds before retrying.")

    def collect(self, profile_url: str, selection: Selection = Selection()) -> Collection:
        username = username_from_url(profile_url)
        key = (username, selection)
        with self._lock:
            cached = self._cache.get(key)
        if cached and monotonic() < cached.expires_at:
            return Collection(cached.snapshot, 0, 0.0, True)
        before = getattr(self._thread, "requests", 0)
        snapshot = self._collect(username, selection)
        if snapshot.pagination_status in {"no_more_pages", "date_boundary", "page_limit", "post_limit"}:
            with self._lock:
                self._cache[key] = _Cached(monotonic() + _CACHE_SECONDS, snapshot)
        return Collection(snapshot, getattr(self._thread, "requests", 0) - before, 0.0, False)

    def _collect(self, username, selection):
        posts, seen_ids, seen_cursors = {}, set(), set()
        cursor, status = "", "page_limit"
        metadata = {}
        page_size = 25 if self._batch and (selection.start or selection.limit > 10) else _PAGE_SIZE
        pages = rows_seen = duplicates = undated = outside = 0
        oldest = newest = previous = None
        chronological = True
        for page in range(10 if self._batch else _MAX_PAGES):
            edge = f"media.limit({page_size}){cursor}{{{_MEDIA_FIELDS}}}"
            fields = f"business_discovery.username({username}){{id,username,name,followers_count,follows_count,media_count,{edge}}}"
            try:
                account = self._request(fields).get("business_discovery")
            except ProviderError as error:
                if page == 0:
                    raise
                status = str(error)
                break
            observed_at = datetime.now(timezone.utc).isoformat()
            if not isinstance(account, dict) or str(account.get("username", "")).lower() != username:
                if page and self._batch:
                    status = "Partial profile: Meta omitted the requested profile on a later page."
                    break
                raise ProviderError("Meta did not return the requested professional Instagram profile.")
            if page == 0:
                followers = count(account.get("followers_count"))
                collected_at = observed_at
                metadata = {
                    "account_id": account.get("id") if isinstance(account.get("id"), str) else None,
                    "display_name": account.get("name") if isinstance(account.get("name"), str) else None,
                    "following_count": count(account.get("follows_count")),
                    "media_count": count(account.get("media_count")),
                }
            media = account.get("media")
            if media is None and account.get("media_count") == 0:
                media = {"data": []}
            rows = media.get("data") if isinstance(media, dict) else None
            if not isinstance(rows, list) or len(rows) > page_size:
                if self._batch:
                    status = "Partial profile: Meta returned a missing or oversized media page."
                    break
                raise ProviderError("Meta returned a missing or oversized media page.")

            pages += 1
            rows_seen += len(rows)
            page_unique, invalid = 0, False
            for row in rows:
                try:
                    post = _normalize_post(row, observed_at)
                except ProviderError:
                    if not self._batch:
                        raise
                    invalid = True
                    continue
                if post.post_id in seen_ids:
                    duplicates += 1
                    continue
                seen_ids.add(post.post_id)
                page_unique += 1
                published = datetime.fromisoformat(post.published_at).astimezone(timezone.utc) if post.published_at else None
                if published is None:
                    undated += 1
                else:
                    chronological &= previous is None or published <= previous
                    previous = published
                    oldest = min(oldest, published) if oldest else published
                    newest = max(newest, published) if newest else published
                if selection.start and (published is None or not selection.start <= published.date() <= selection.end):
                    outside += published is not None
                    continue
                posts[post.post_id] = post

            paging = media.get("paging", {})
            cursors = paging.get("cursors", {}) if isinstance(paging, dict) else {}
            after = cursors.get("after") if isinstance(cursors, dict) else None
            more = after is not None or (isinstance(paging, dict) and bool(paging.get("next")))
            if invalid:
                status = "invalid_media"
            elif rows and not page_unique:
                status = "duplicate_page"
            elif len(posts) > selection.limit or (len(posts) == selection.limit and more):
                status = "post_limit"
            elif not more and (rows or page > 0 or account.get("media_count") == 0):
                status = "no_more_pages"
            elif not rows:
                status = "empty_page"
            elif not isinstance(after, str) or not re.fullmatch(r"[A-Za-z0-9_+/=-]{1,2048}", after):
                status = "invalid_cursor"
            elif after in seen_cursors:
                status = "repeated_cursor"
            elif selection.start and chronological and not undated and oldest and oldest.date() < selection.start:
                status = "date_boundary"
            else:
                seen_cursors.add(after)
                cursor = f".after({after})"
                continue
            break

        date_status = "latest_posts"
        if selection.start:
            if status == "no_more_pages" and not undated:
                date_status = "feed_exhausted"
            elif status == "date_boundary":
                date_status = "boundary_observed"
            else:
                date_status = "incomplete"
        coverage = Coverage(
            pages, rows_seen, len(seen_ids), duplicates, undated, outside,
            oldest.isoformat() if oldest else None, newest.isoformat() if newest else None, date_status,
        )
        return Snapshot(
            username, f"https://www.instagram.com/{username}/", followers, collected_at,
            self._source, tuple(posts.values())[:selection.limit], status,
            (
                "Public professional accounts supported by Meta only.",
                "Counts reflect collection time. Unavailable fields are null.",
                "Meta Reel views can include paid, organic, and eligible Facebook crosspost views.",
                "Hashtags are derived from the returned caption.",
                "The media sample is bounded and may omit posts.",
            ),
            coverage=coverage,
            **metadata,
        )
