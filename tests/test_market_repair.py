from pathlib import Path

from streamlit.testing.v1 import AppTest

from components import live_market
from live_data import Selection
from live_data.market import collect_market
from live_data.workspace import Preferences
from test_market import LocalProvider, URL


def market_app(monkeypatch, tmp_path):
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "0")
    monkeypatch.setenv("SIGNAL_PRIVATE_LIVE", "1")
    monkeypatch.setenv("SIGNAL_PUBLIC_DEMO", "0")
    monkeypatch.setenv("SIGNAL_LOCAL_STATE_DIR", str(tmp_path))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "app.py").run()
    app.selectbox(key="workspace_mode").set_value("Market Intelligence").run()
    return app


def click(app, label):
    return next(button for button in app.button if button.label == label).click().run()


def test_navigation_without_data_explains_prerequisite_and_preserves_draft(monkeypatch, tmp_path):
    app = market_app(monkeypatch, tmp_path)
    app.text_input(key="setup_primary").set_value(URL + "infinixindia").run()
    app.radio(key="setup_period").set_value("Last 7 days").run()
    click(app, "Use smartphone competitor preset")
    app.radio(key="market_nav").set_value("Competitors").run()
    assert "Competitors" in [title.value for title in app.title]
    assert any("Collect Instagram posts before viewing Competitors" in caption.value for caption in app.caption)
    click(app, "Go to market setup")
    assert app.text_input(key="setup_primary").value.endswith("infinixindia")
    assert app.radio(key="setup_period").value == "Last 7 days"
    assert len(app.text_area(key="setup_competitors").value.splitlines()) == 5
    assert app.select_slider(key="setup_limit").value == 100


def test_settings_can_return_to_previously_selected_market_pulse(monkeypatch, tmp_path):
    app = market_app(monkeypatch, tmp_path)
    click(app, "Settings and help")
    assert any(title.value == "Settings and help" for title in app.title)
    assert app.radio(key="market_nav").value is None
    app.radio(key="market_nav").set_value("Market Pulse").run()
    assert any(title.value == "Set up your market" for title in app.title)


def test_refresh_bypasses_cache_and_keeps_displayed_scope(monkeypatch, tmp_path):
    long_run = collect_market(LocalProvider(), [URL + "infinixindia"], Selection(25))
    monkeypatch.setenv("SIGNAL_PRIVATE_PILOT", "0")
    monkeypatch.setenv("SIGNAL_LOCAL_STATE_DIR", str(tmp_path))
    app = market_app(monkeypatch, tmp_path)
    app.session_state["live_run"] = long_run
    app.session_state["market_prefs"] = Preferences.verified(URL + "samsungindia", [], "Last 7 days", 10, False)
    calls = []

    class RecordingProvider(LocalProvider):
        def collect(self, url, selection):
            calls.append((url, selection))
            return super().collect(url, selection)

    monkeypatch.setattr(live_market, "configured_provider", lambda **_: RecordingProvider())
    app.run()
    click(app, "Refresh data")
    assert not app.exception
    assert calls == [(URL + "infinixindia/", long_run.selection)]
    assert app.session_state["live_run"].id != long_run.id
    assert app.session_state["market_prefs"].primary.endswith("samsungindia/")
