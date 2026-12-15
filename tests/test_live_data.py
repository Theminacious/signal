import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from live_data import ProviderError, username_from_url
from live_data.meta import MetaBusinessDiscovery


PROFILE = "https://www.instagram.com/samsungmobile/"


@pytest.mark.parametrize("url", [
    "https://instagram.com@127.0.0.1/samsungmobile",
    "https://instagram.com:443/samsungmobile",
    "https://instagram.com.example.test/samsungmobile",
    "https://instagram.com/%73amsungmobile",
    "https://instagram.com/samsungmobile/more",
    "https://instagram.com/reels/",
    "https://instagram.com/foo..bar",
    "https://instagram.com/a),followers_count",
    "https://instagram.com/aaa\nbbb",
    "http://instagram.com/samsungmobile",
    "instagram.com/samsungmobile",
])
def test_reject_non_profile_urls(url):
    with pytest.raises(ValueError, match="Instagram profile URL"):
        username_from_url(url)


def test_profile_url_normalization():
    assert username_from_url(" HTTPS://Instagram.COM/SamsungMobile/?igsh=abc ") == "samsungmobile"


def page(rows, after=None, **account):
    media = {"data": rows}
    if after is not None:
        media["paging"] = {"cursors": {"after": after}, "next": "https://example.test/"}
    return {"business_discovery": {"username": "samsungmobile", "media": media, **account}}


@pytest.fixture
def fake_meta(monkeypatch):
    client = MetaBusinessDiscovery("dummy-token", "123")
    replies = []
    calls = []

    def open_request(request, timeout):
        calls.append(request)
        assert timeout == 8
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(client._opener, "open", open_request)
    return client, replies, calls


def test_normalizes_deduplicates_and_caches(fake_meta):
    client, replies, calls = fake_meta
    replies.extend([
        page([{
            "id": "1", "caption": "New #Galaxy #夜景 #Galaxy",
            "media_type": "VIDEO", "media_product_type": "REELS",
            "timestamp": "2026-11-01T12:00:00+0000",
            "permalink": "https://www.instagram.com/reel/first/",
            "view_count": 0, "comments_count": 3,
        }], after="abc=", followers_count=100),
        page([{"id": "1", "like_count": 5}, {
            "id": "2", "like_count": -1, "comments_count": False,
            "permalink": "https://example.test/post",
        }]),
    ])
    result = client.collect(PROFILE)
    assert result.requests == 2
    assert result.estimated_cost_usd == 0
    assert result.snapshot.followers_count == 100
    assert result.snapshot.data_source == "meta_business_discovery:v27.0"
    assert result.snapshot.pagination_status == "no_more_pages"
    first, second = result.snapshot.posts
    assert first.post_id == "1"
    assert first.permalink == "https://www.instagram.com/reel/first/"
    assert first.hashtags == ("Galaxy", "夜景")
    assert first.published_at == "2026-11-01T12:00:00+00:00"
    assert first.content_format == "reel"
    assert first.collected_at == result.snapshot.collected_at
    assert first.likes is None
    assert first.views == 0
    assert first.comments_count == 3
    assert second.post_id == "2"
    assert all(getattr(second, name) is None for name in (
        "likes", "views", "comments_count", "caption", "hashtags", "published_at",
        "permalink", "content_format",
    ))
    assert all(urlsplit(call.full_url).netloc == "graph.facebook.com" for call in calls)
    assert "dummy-token" not in calls[0].full_url
    assert ".after(abc=)" in parse_qs(urlsplit(calls[1].full_url).query)["fields"][0]
    cached = client.collect("https://instagram.com/SamsungMobile?igsh=abc")
    assert cached.cache_hit and cached.requests == 0 and cached.snapshot is result.snapshot


@pytest.mark.parametrize(("reply", "error"), [
    (URLError("dummy-token"), "could not be reached"),
    ({"error": {"code": 190, "message": "dummy-token"}}, "authorization failed"),
    ({"error": {"code": 100, "message": "dummy-token"}}, "Graph code 100"),
    (page([{"caption": "missing id"}]), "stable ID"),
    ({}, "did not return"),
])
def test_provider_errors_are_safe_and_uncached(fake_meta, reply, error):
    client, replies, calls = fake_meta
    replies.extend([reply, page([])])
    with pytest.raises(ProviderError, match=error) as raised:
        client.collect(PROFILE)
    assert "dummy-token" not in str(raised.value)
    assert client.collect(PROFILE).snapshot.followers_count is None
    assert len(calls) == 2


def test_http_rate_limit_stops_followup_requests(fake_meta):
    client, replies, calls = fake_meta
    replies.append(HTTPError("https://graph.facebook.com", 429, "", {"Retry-After": "90"}, io.BytesIO()))
    with pytest.raises(ProviderError, match="90 seconds"):
        client.collect(PROFILE)
    with pytest.raises(ProviderError, match="cooldown"):
        client.collect(PROFILE)
    assert len(calls) == 1


def test_nested_page_limit_and_total_request_budget(fake_meta):
    client, replies, calls = fake_meta
    replies.extend([page([{"id": str(i)}], after=f"cursor{i}") for i in range(12)])
    for _ in range(4):
        client._cache.clear()
        assert client.collect(PROFILE).snapshot.pagination_status == "page_limit"
    client._cache.clear()
    with pytest.raises(ProviderError, match="budget exhausted"):
        client.collect(PROFILE)
    assert len(calls) == 12


def test_batch_stops_after_observed_date_boundary(monkeypatch):
    from datetime import date

    from live_data import Selection

    client = MetaBusinessDiscovery("dated-token", "123", batch=True)
    calls = []

    def response(fields):
        calls.append(fields)
        return page([
            {"id": "1", "timestamp": "2026-12-14T00:00:00+00:00"},
            {"id": "2", "timestamp": "2026-12-07T23:59:59+00:00"},
        ], after="next1")

    monkeypatch.setattr(client, "_request", response)
    result = client.collect(PROFILE, Selection(25, date(2026, 12, 8), date(2026, 12, 14)))
    assert len(calls) == 1
    assert "media.limit(25)" in calls[0]
    assert result.snapshot.pagination_status == "date_boundary"
    assert result.snapshot.coverage.date_status == "boundary_observed"
    assert result.snapshot.coverage.outside_window == 1
    assert [post.post_id for post in result.snapshot.posts] == ["1"]


def test_out_of_order_page_continues_and_duplicate_only_page_stops(monkeypatch):
    from datetime import date

    from live_data import Selection

    client = MetaBusinessDiscovery("duplicate-token", "123", batch=True)
    rows = [
        {"id": "1", "timestamp": "2026-12-07T00:00:00+00:00"},
        {"id": "2", "timestamp": "2026-12-14T00:00:00+00:00"},
    ]
    replies = iter([page(rows, after="first"), page(rows, after="different")])
    monkeypatch.setattr(client, "_request", lambda _: next(replies))
    result = client.collect(PROFILE, Selection(25, date(2026, 12, 8), date(2026, 12, 14)))
    assert result.snapshot.pagination_status == "duplicate_page"
    assert result.snapshot.coverage.date_status == "incomplete"
    assert result.snapshot.coverage.duplicates == 2
    assert result.snapshot.coverage.pages == 2


def test_terminal_feed_distinct_from_post_cap(monkeypatch):
    from datetime import date

    from live_data import Selection

    client = MetaBusinessDiscovery("coverage-token", "123", batch=True)
    replies = iter([
        page([{"id": "1", "timestamp": "2026-12-10T00:00:00+00:00"}]),
        page([{"id": "1", "timestamp": "2026-12-10T00:00:00+00:00"}], after="more"),
    ])
    monkeypatch.setattr(client, "_request", lambda _: next(replies))
    first = client.collect(PROFILE, Selection(10, date(2026, 12, 8), date(2026, 12, 14)))
    assert first.snapshot.coverage.date_status == "feed_exhausted"
    second = client.collect(PROFILE, Selection(1, date(2026, 12, 8), date(2026, 12, 14)))
    assert second.snapshot.pagination_status == "post_limit"
    assert second.snapshot.coverage.date_status == "incomplete"
