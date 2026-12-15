from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from components.live_market import _report
from live_data import Collection, Post, ProviderError, Selection, Snapshot
from live_data.analyst import route
from live_data.market import benchmark, campaign_evidence, collect_market, post_frame
from live_data.meta import MetaBusinessDiscovery

ROOT = Path(__file__).resolve().parents[1]
STAMP = "2026-12-14T00:00:00+00:00"
URL = "https://www.instagram.com/"


def snapshot(name="infinixindia", followers=100):
    posts = tuple(
        Post(str(i), URL + f"p/example{i}/", "Gaming #demo", ("demo",), STAMP, "reel",
             likes, comments, None, STAMP)
        for i, (likes, comments) in enumerate([(1, 2), (9, 1), (99, 1), (12, None)])
    )
    return Snapshot(name, URL + name + "/", followers, STAMP, "meta_business_discovery:v27.0",
                    posts, "no_more_pages", ())


class LocalProvider:
    requests_used = 0

    def collect(self, url, selection):
        self.requests_used += 1
        if "samsung" in url:
            raise ProviderError("Meta authorization failed (HTTP 403, Graph code 10).")
        return Collection(snapshot(), 1, 0.0, False)


def test_partial_failure_metrics_campaigns_and_pdf():
    run = collect_market(LocalProvider(), [URL + "infinixindia", URL + "samsungindia"], Selection())
    assert run.requests == 2 and list(run.failures) == ["samsungindia"]
    frame = post_frame(run.snapshots[0])
    table = benchmark(run, [frame])
    row = table.iloc[0]
    assert row["Posts"] == 4
    assert row["Public interactions"] == 113
    assert row["Public interactions measured"] == 3
    assert row["Median interactions"] == row["Median follower rate (%)"] == 10
    assert row["Mean follower rate (%)"] == pytest.approx(113 / 3)
    assert pd.isna(frame.interactions.iloc[-1])
    assert frame.views.isna().all()
    groups = dict(campaign_evidence(frame))
    assert len(groups["Gaming and esports"]) == 4
    assert any("#demo" in label for label in groups)
    assert _report(run, table, frame).startswith(b"%PDF")


def test_missing_column_and_zero_followers():
    snap = snapshot(followers=0)
    frame = post_frame(snap)
    assert frame.follower_rate.isna().all()
    only_missing = Snapshot(snap.username, snap.profile_url, None, STAMP, snap.data_source,
                            (snap.posts[-1],), "no_more_pages", ())
    assert post_frame(only_missing).interactions.isna().all()


def test_date_bounds_retry_and_provider_schema(monkeypatch):
    from live_data.meta import _TemporaryError

    client = MetaBusinessDiscovery("secret", "123", batch=True)
    calls = []

    def request_once(fields):
        calls.append(fields)
        if len(calls) == 1:
            raise _TemporaryError("Temporary")
        return {"business_discovery": {
            "id": "1234", "username": "infinixindia", "follows_count": 10, "media_count": 2,
            "media": {"data": [
                {"id": "1", "timestamp": "2026-12-14T00:15:00+01:00"},
                {"id": "2", "timestamp": "2026-12-14T00:15:00+00:00", "view_count": None},
            ]},
        }}

    monkeypatch.setattr(client, "_request_once", request_once)
    monkeypatch.setattr("live_data.meta.sleep", lambda _: None)
    result = client.collect(URL + "infinixindia", Selection(5, date(2026, 12, 14), date(2026, 12, 14)))
    assert len(calls) == 2
    assert result.snapshot.account_id == "1234"
    assert result.snapshot.following_count == 10
    assert [post.post_id for post in result.snapshot.posts] == ["2"]


def test_route_has_no_caption_payload():
    messages = []

    def request(instruction, payload, response_type):
        messages.append(payload)
        return '{"intent":"formats","fake_total":1234567}'

    assert route("Which posts got most comments?", request) == "comments"
    assert route("Show private reach", request) == "unsupported"
    assert route("A different phrasing", request) == "formats"
    assert messages == [{"question": "A different phrasing"}]


def test_local_dashboard_is_session_bound(monkeypatch, tmp_path):
    monkeypatch.delenv("SIGNAL_PUBLIC_DEMO", raising=False)
    monkeypatch.setenv("SIGNAL_PRIVATE_LIVE", "1")
    monkeypatch.setenv("SIGNAL_LOCAL_STATE_DIR", str(tmp_path))
    monkeypatch.setattr("components.live_market.configured_provider", lambda **_: LocalProvider())
    first = AppTest.from_file(ROOT / "app.py").run()
    first.selectbox(key="workspace_mode").set_value("Market Intelligence").run()
    first.text_input[0].set_value(URL + "infinixindia")
    first.text_area[0].set_value(URL + "samsungindia")
    next(button for button in first.button if button.label == "Analyze my market").click().run()
    assert not first.exception
    assert first.session_state["live_run"].snapshots[0].username == "infinixindia"
    second = AppTest.from_file(ROOT / "app.py").run()
    assert "live_run" not in second.session_state
    hosted = AppTest.from_file(ROOT / "streamlit_app.py").run()
    assert hosted.selectbox(key="workspace_mode").value == "Market Intelligence"
    assert "Market Pulse" in hosted.radio(key="market_nav").options


@pytest.mark.skipif(os.getenv("SIGNAL_RUN_META_INTEGRATION") != "1", reason="Opt-in Meta network check")
def test_live_instagram_profiles():
    from live_data.config import configured_provider

    additional = os.getenv("SIGNAL_META_EXTRA_PROFILE")
    assert additional, "Set SIGNAL_META_EXTRA_PROFILE to a verified third smartphone-brand profile."
    provider = configured_provider(batch=True)
    provider.check_credentials()
    run = collect_market(provider, [URL + "infinixindia", URL + "samsungindia", additional], Selection(50))
    assert not run.failures
    assert run.requests >= 6, "Expected pagination for the two high-volume accounts."
    for profile in run.snapshots:
        assert profile.account_id and profile.followers_count is not None
        assert any(post.permalink for post in profile.posts)
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=13)
    dated = collect_market(provider, [URL + "infinixindia", URL + "samsungindia"], Selection(12, start, today))
    assert not dated.failures
    for profile in dated.snapshots:
        assert profile.posts
        assert all(
            start <= datetime.fromisoformat(post.published_at).astimezone(timezone.utc).date() <= today
            for post in profile.posts
        )
    print(f"Latest-post run: {run.seconds:.2f}s and {run.requests} requests.")
    print(f"Date-filtered run: {dated.seconds:.2f}s and {dated.requests} requests.")


def test_history_atomic_idempotent_and_deletable(tmp_path, monkeypatch):
    from live_data import history

    monkeypatch.setattr(history, "__file__", str(tmp_path / "live_data" / "history.py"))
    run = collect_market(LocalProvider(), [URL + "infinixindia"], Selection())
    history.save_run(run)
    history.save_run(run)
    stored, = history.read_runs()
    assert stored["id"] == run.id
    assert stored["coverage"]["infinixindia"]["missing"]["views"] == 4
    assert stored["snapshots"][0]["posts"][0]["views"] is None
    history.delete_runs()
    assert history.read_runs() == []


def test_batch_empty_public_profile():
    client = MetaBusinessDiscovery("test", "123")
    client._request = lambda _: {"business_discovery": {"username": "infinixindia", "media_count": 0}}
    result = client.collect(URL + "infinixindia")
    assert not result.snapshot.posts
    assert result.snapshot.followers_count is None


def test_briefing_reports_concentration_and_robust_outlier():
    from live_data.market import briefing, engagement_patterns

    run = collect_market(LocalProvider(), [URL + "infinixindia"], Selection())
    frame = post_frame(run.snapshots[0])
    frame = pd.concat([frame, frame], ignore_index=True)
    frame["interactions"] = [140, 190, 238, 355, 4822, None, None, None]
    patterns = engagement_patterns(frame)
    assert patterns[0]["top_share"] == pytest.approx(4822 / 5745)
    assert patterns[0]["median"] == 238 and len(patterns[0]["outliers"]) == 1
    narrative = briefing(run, frame)
    assert "4,822 interactions (84%" in narrative
    assert "median) received 238" in narrative
    assert "72 hours against the control" in narrative


def test_empty_snapshot_produces_an_empty_briefing_without_inventing_counts():
    from dataclasses import replace

    from live_data.market import briefing

    run = collect_market(LocalProvider(), [URL + "infinixindia"], Selection())
    empty = replace(run.snapshots[0], posts=())
    frame = post_frame(empty)
    table = benchmark(replace(run, snapshots=(empty,)), [frame])
    assert pd.isna(table.iloc[0]["Public interactions"])
    assert "0 sampled posts" in briefing(run, frame)
