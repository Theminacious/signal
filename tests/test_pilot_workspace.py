from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import time

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from components.live_market import _report_bytes
from live_data import ProviderError, Selection
from live_data.market import benchmark, collect_market, post_frame
from live_data.meta import MetaBusinessDiscovery
from live_data.workspace import Preferences, WorkspaceStore, pilot_identity
from test_market import LocalProvider


def test_invite_matches_issuer_subject_and_live_claims():
    claims = {"iss": "https://issuer.test", "sub": "owner", "iat": 900, "exp": 1200}
    assert pilot_identity(claims, "https://issuer.test", "owner", 1000).startswith("pilot-")
    assert pilot_identity(claims, "https://other.test", "owner", 1000) is None
    assert pilot_identity(claims, "https://issuer.test", "not-owner", 1000) is None
    assert pilot_identity(claims, "https://issuer.test", "owner", 1200) is None
    assert pilot_identity({**claims, "iat": 1400}, "https://issuer.test", "owner", 1000) is None


def test_workspace_preferences_are_canonical_and_owner_isolated(tmp_path):
    urls = ["https://instagram.com/SamsungIndia/?source=share"]
    prefs = Preferences.verified("https://instagram.com/InfinixIndia/", urls, "Last 30 days", 100, True)
    first = WorkspaceStore(tmp_path, "pilot-" + "a" * 64)
    second = WorkspaceStore(tmp_path, "pilot-" + "b" * 64)
    first.save(prefs)
    assert first.load().competitors == ("https://www.instagram.com/samsungindia/",)
    assert first.load().retain and not second.load().primary
    with pytest.raises(ValueError, match="distinct"):
        Preferences.verified(urls[0], urls, "Last 30 days", 100, False)
    with pytest.raises(ValueError, match="Instagram profile"):
        Preferences.verified("https://127.0.0.1/profile", urls, "Last 30 days", 100, False)


def test_quota_is_durable_and_atomic(tmp_path, monkeypatch):
    monkeypatch.setattr("live_data.workspace._HOURLY_CAP", 3)
    owner = "pilot-" + "c" * 64

    def request(_):
        try:
            WorkspaceStore(tmp_path, owner).reserve_request()
            return True
        except ProviderError:
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(request, range(10))) == 3
    WorkspaceStore(tmp_path, "pilot-" + "d" * 64).reserve_request()


def test_expired_local_feedback_is_pruned(tmp_path, monkeypatch):
    store = WorkspaceStore(tmp_path, "local")
    now = time()
    monkeypatch.setattr("live_data.workspace.time", lambda: now - 31 * 86400)
    store.feedback("Report usefulness", "Helpful")
    monkeypatch.setattr("live_data.workspace.time", lambda: now)
    with store._transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_denied_budget_prevents_network_dispatch(monkeypatch):
    def blocked():
        raise ProviderError("Budget exhausted.")

    provider = MetaBusinessDiscovery("not-a-real-token", "123", request_guard=blocked)
    monkeypatch.setattr(provider._opener, "open", lambda *_args, **_kw: pytest.fail("Network dispatched"))
    with pytest.raises(ProviderError, match="Budget exhausted"):
        provider.profile_identity("https://www.instagram.com/infinixindia/")
    assert provider.requests_used == 0


def test_unapproved_pilot_fails_closed(monkeypatch):
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "1")
    monkeypatch.setenv("SIGNAL_PRIVATE_LIVE", "1")
    monkeypatch.setenv("SIGNAL_PILOT_META_APPROVED", "0")
    monkeypatch.setenv("SIGNAL_PUBLIC_DEMO", "0")
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    assert not app.exception
    assert any("pilot is closed" in error.value for error in app.error)
    assert not app.get("file_uploader")
    assert not app.radio


def test_summary_is_one_page_with_clickable_market_evidence(monkeypatch):
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "0")
    run = collect_market(LocalProvider(), ["https://www.instagram.com/infinixindia/"], Selection())
    frame = post_frame(run.snapshots[0])
    from live_data.strategy import analyze

    pdf = _report_bytes(run, benchmark(run, [frame]), frame, analyze(run, frame), summary_only=True)
    document = pymupdf.open(stream=pdf, filetype="pdf")
    assert len(document) == 1
    assert any(link.get("uri", "").startswith("https://www.instagram.com/p/") for link in document[0].get_links())


def test_pilot_history_is_owned_and_pruned(monkeypatch, tmp_path):
    from dataclasses import replace

    from live_data import history

    monkeypatch.setenv("SIGNAL_LOCAL_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "0")
    original = collect_market(LocalProvider(), ["https://www.instagram.com/infinixindia/"], Selection())
    history.save_run(original)
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "1")
    monkeypatch.setattr(history, "workspace_owner", lambda: "pilot-" + "a" * 64)
    assert history.read_runs() == []
    previous = replace(original, id="expired", collected_at="2000-01-01T00:00:00Z")
    history.save_run(previous)
    assert history.read_runs() == []
    history.save_run(original)
    assert [run["id"] for run in history.read_runs()] == [original.id]
    monkeypatch.setattr(history, "workspace_owner", lambda: "pilot-" + "b" * 64)
    assert history.read_runs() == []


def test_market_setup_saves_preset_without_api_calls(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "0")
    monkeypatch.setenv("SIGNAL_PRIVATE_LIVE", "1")
    monkeypatch.setenv("SIGNAL_PUBLIC_DEMO", "0")
    monkeypatch.setenv("SIGNAL_LOCAL_STATE_DIR", str(tmp_path))
    monkeypatch.setattr("components.live_market.configured_provider",
                        lambda **_: pytest.fail("Saving setup must not call Meta."))
    path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(path).run()
    app.selectbox(key="workspace_mode").set_value("Market Intelligence").run()
    app.text_input(key="setup_primary").set_value("https://www.instagram.com/infinixindia/")
    next(button for button in app.button if button.label == "Use smartphone competitor preset").click().run()
    next(button for button in app.button if button.label == "Save workspace preferences").click().run()
    assert not app.exception
    fresh = AppTest.from_file(path).run()
    fresh.selectbox(key="workspace_mode").set_value("Market Intelligence").run()
    assert len(fresh.text_area(key="setup_competitors").value.splitlines()) == 5
    assert fresh.text_input(key="setup_primary").value == "https://www.instagram.com/infinixindia/"
    assert "live_run" not in fresh.session_state
