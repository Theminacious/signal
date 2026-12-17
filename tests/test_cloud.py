from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import time
import os
import tomllib
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from live_data import ProviderError
from live_data.auth import (
    LoginAttemptStore, auth_ready, authenticate_password, authorized_session, password_hash,
)
from live_data.cloud_store import CloudStore
from live_data.config import configured_provider
from live_data.hosted import (
    HostedAccess, hosted_database_enabled, hosted_meta_enabled, hosted_render,
    is_hosted, meta_configuration_status,
)
from live_data.history import read_runs
from live_data.workspace import Preferences, workspace_store

CONFIG = {
    "enabled": True, "meta_approved": True, "security_verified": True,
    "database_url": "postgresql://placeholder.invalid/signal",
    "meta_system_user_token": "dummy-secret", "meta_ig_user_id": "123",
    "health_profile_url": "https://www.instagram.com/samsungindia/", "meta_api_version": "v27.0",
}
PASSWORD = "a-long-test-password"
AUTH_CONFIG = {
    "enabled": True, "auth_revision": "revision-for-unit-tests",
    "rate_limit_key": "unit-test-rate-limit-key-that-is-at-least-32-bytes",
    "password_hashes": {"stakeholder": password_hash(PASSWORD)},
    "max_login_attempts": 5, "login_window_seconds": 900, "session_ttl_seconds": 28800,
}


class MemoryAttemptStore:
    def __init__(self):
        self.attempts = {}

    def allow_attempt(self, username, limit, window_seconds):
        count = self.attempts.get(username, 0)
        if count >= limit:
            return False
        self.attempts[username] = count + 1
        return True

    def clear_attempts(self, username):
        self.attempts.pop(username, None)


def test_password_auth_requires_postgres_but_not_meta_approval():
    pending_meta = {
        **CONFIG, "meta_approved": False, "security_verified": False,
        "meta_system_user_token": "", "meta_ig_user_id": "",
    }
    assert auth_ready(pending_meta, AUTH_CONFIG)
    assert not auth_ready({**pending_meta, "enabled": False}, AUTH_CONFIG)
    assert not auth_ready({**pending_meta, "database_url": ""}, AUTH_CONFIG)


@pytest.mark.parametrize("flag", ["meta_approved", "security_verified"])
def test_meta_access_remains_closed_until_each_release_gate_is_approved(flag):
    access = HostedAccess("stakeholder", time() + 180)
    with hosted_render({**CONFIG, flag: False}, access):
        assert hosted_database_enabled()
        assert not hosted_meta_enabled()
        with pytest.raises(PermissionError, match="release checks"):
            configured_provider()
    with hosted_render(CONFIG, access):
        assert hosted_meta_enabled()


def test_developer_test_mode_uses_user_token_only_for_allowlisted_authenticated_users():
    config = {
        **CONFIG,
        "meta_approved": False,
        "security_verified": False,
        "developer_test_mode": True,
        "developer_test_users": ["developer"],
        "meta_developer_user_access_token": "facebook-user-access-token",
    }
    auth_config = {
        **AUTH_CONFIG,
        "password_hashes": {
            "developer": password_hash("developer-test-password"),
            "stakeholder": password_hash("stakeholder-test-password"),
        },
    }
    developer_session = authenticate_password(
        config, auth_config, "developer", "developer-test-password", MemoryAttemptStore()
    )
    stakeholder_session = authenticate_password(
        config, auth_config, "stakeholder", "stakeholder-test-password", MemoryAttemptStore()
    )
    developer = authorized_session(config, auth_config, asdict_session(developer_session))
    stakeholder = authorized_session(config, auth_config, asdict_session(stakeholder_session))
    assert developer.username == "developer"

    with hosted_render(config, developer):
        assert hosted_meta_enabled()
        provider = configured_provider()
        assert provider._token == "facebook-user-access-token"
        assert "Developer Facebook User token field populated" in meta_configuration_status(config, developer)

    with hosted_render(config, stakeholder):
        assert not hosted_meta_enabled()
        with pytest.raises(PermissionError):
            configured_provider()

    with hosted_render(config):
        assert not hosted_meta_enabled()
        with pytest.raises(PermissionError):
            configured_provider()


def test_production_meta_gates_take_precedence_over_developer_test_settings():
    config = {
        **CONFIG,
        "developer_test_mode": True,
        "developer_test_users": ["developer"],
        "meta_developer_user_access_token": "facebook-user-access-token",
    }
    developer = HostedAccess("developer-owner", time() + 180, "developer")
    with hosted_render(config, developer):
        assert configured_provider()._token == CONFIG["meta_system_user_token"]


@pytest.mark.parametrize("flag", ["meta_approved", "security_verified"])
def test_developer_mode_cannot_override_a_partially_enabled_production_gate(flag):
    config = {
        **CONFIG,
        "meta_approved": False,
        "security_verified": False,
        "developer_test_mode": True,
        "developer_test_users": ["developer"],
        "meta_developer_user_access_token": "facebook-user-access-token",
    }
    config[flag] = True
    developer = HostedAccess("developer-owner", time() + 180, "developer")
    with hosted_render(config, developer):
        assert not hosted_meta_enabled()
        with pytest.raises(PermissionError, match="release checks"):
            configured_provider()


def test_meta_configuration_status_reports_presence_without_secret_values():
    status = meta_configuration_status(CONFIG)
    assert all(status.values())
    assert "dummy-secret" not in repr(status)
    assert not all(meta_configuration_status({**CONFIG, "meta_system_user_token": "<placeholder>"}).values())
    developer_config = {
        **CONFIG,
        "meta_approved": False,
        "security_verified": False,
        "developer_test_mode": True,
        "developer_test_users": ["developer"],
        "meta_developer_user_access_token": "private-user-token",
    }
    developer = HostedAccess("developer-owner", time() + 180, "developer")
    developer_status = meta_configuration_status(developer_config, developer)
    assert all(developer_status.values())
    assert "private-user-token" not in repr(developer_status)
    pending_status = meta_configuration_status({
        **CONFIG, "meta_approved": False, "security_verified": False,
    })
    assert pending_status["Meta token field populated"]


def test_community_cloud_template_uses_password_auth_with_gates_closed():
    template = Path(__file__).resolve().parents[1] / "docs" / "streamlit-secrets.example.toml"
    values = tomllib.loads(template.read_text())
    assert "auth" not in values
    assert values["signal_auth"]["enabled"] is False
    assert values["signal_cloud"]["enabled"] is False
    assert values["signal_cloud"]["meta_approved"] is False
    assert values["signal_cloud"]["security_verified"] is False
    assert values["signal_cloud"]["developer_test_mode"] is False
    assert values["signal_cloud"]["developer_test_users"] == []
    assert values["signal_cloud"]["meta_developer_user_access_token"].startswith("<")
    assert isinstance(values["signal_auth"]["password_hashes"]["stakeholder"], str)


def test_scrypt_hashes_verify_without_exposing_password_and_use_unique_salts():
    first = password_hash(PASSWORD)
    second = password_hash(PASSWORD)
    assert first.startswith("scrypt$32768$8$1$")
    assert first != second
    with pytest.raises(ValueError, match="between"):
        password_hash("short")
    assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", "short", MemoryAttemptStore()) is None
    assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, MemoryAttemptStore())
    assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", "wrong password", MemoryAttemptStore()) is None
    assert authenticate_password(CONFIG, AUTH_CONFIG, "unknown-user", PASSWORD, MemoryAttemptStore()) is None


def test_login_fails_closed_when_durable_throttling_is_unavailable():
    class Unavailable:
        def allow_attempt(self, *_):
            raise ProviderError("Sign-in protection is unavailable. Try again later.")

    with pytest.raises(ProviderError, match="Sign-in protection is unavailable"):
        authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, Unavailable())


def test_password_sessions_have_stable_owners_and_revoke_on_expiry_or_config_change():
    store = MemoryAttemptStore()
    pending_meta = {
        **CONFIG, "meta_approved": False, "security_verified": False,
        "meta_system_user_token": "", "meta_ig_user_id": "",
    }
    session = authenticate_password(pending_meta, AUTH_CONFIG, " StakeHolder ", PASSWORD, store, now=1000)
    encoded = asdict_session(session)
    authorized = authorized_session(pending_meta, AUTH_CONFIG, encoded, now=1001)
    assert authorized.owner == session.owner
    assert authorized.owner.startswith("stakeholder-")
    assert authorized.username == "stakeholder"
    assert authorized_session(
        pending_meta, AUTH_CONFIG, encoded, now=1000 + AUTH_CONFIG["session_ttl_seconds"]
    ) is None
    assert authorized_session(
        pending_meta, {**AUTH_CONFIG, "auth_revision": "rotated-revision"}, encoded, now=1001
    ) is None
    changed_hashes = {"stakeholder": password_hash("another-long-test-password")}
    assert authorized_session(
        pending_meta, {**AUTH_CONFIG, "password_hashes": changed_hashes}, encoded, now=1001
    ) is None
    assert authorized_session({**pending_meta, "enabled": False}, AUTH_CONFIG, encoded, now=1001) is None
    rotated = authenticate_password(
        pending_meta, {**AUTH_CONFIG, "password_hashes": changed_hashes}, "stakeholder",
        "another-long-test-password", MemoryAttemptStore(), now=1002,
    )
    assert rotated.owner == session.owner


def asdict_session(session):
    from dataclasses import asdict

    return asdict(session)


def test_invalid_password_attempts_are_limited_and_success_clears_the_lockout():
    store = MemoryAttemptStore()
    for _ in range(AUTH_CONFIG["max_login_attempts"]):
        assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", "wrong password", store) is None
    assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, store) is None
    assert next(iter(store.attempts.values())) == AUTH_CONFIG["max_login_attempts"]
    store.attempts.clear()
    assert authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, store)
    assert not store.attempts


def test_unknown_usernames_share_one_attempt_limit(monkeypatch):
    calls = []
    monkeypatch.setattr("live_data.auth.verify_password", lambda *args: calls.append(args) or False)
    store = MemoryAttemptStore()
    for index in range(AUTH_CONFIG["max_login_attempts"]):
        assert authenticate_password(CONFIG, AUTH_CONFIG, f"unknown-{index}", PASSWORD, store) is None
    assert authenticate_password(CONFIG, AUTH_CONFIG, "unknown-next", PASSWORD, store) is None
    assert len(calls) == AUTH_CONFIG["max_login_attempts"]
    assert len(store.attempts) == 1


def test_anonymous_services_fail_closed_even_with_valid_local_environment(monkeypatch):
    monkeypatch.setenv("SIGNAL_META_ACCESS_TOKEN", "local-secret")
    monkeypatch.setenv("SIGNAL_META_IG_USER_ID", "123")
    with hosted_render(CONFIG):
        for operation in (configured_provider, workspace_store, read_runs):
            with pytest.raises(PermissionError):
                operation()
    assert not is_hosted()


def test_authenticated_services_are_bound_to_their_session(monkeypatch):
    session = authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, MemoryAttemptStore())
    access = authorized_session(CONFIG, AUTH_CONFIG, asdict_session(session))
    calls = []
    monkeypatch.setattr(CloudStore, "reserve_request", lambda self: calls.append(self._access.owner))
    with hosted_render(CONFIG, access):
        provider = configured_provider()
        assert provider._token == CONFIG["meta_system_user_token"]
        provider._request_guard()
        assert calls == [access.owner]
    with hosted_render(CONFIG):
        with pytest.raises(PermissionError):
            configured_provider()


def test_hosted_routing_blocks_uninvited_session_and_clears_previous_live_results(monkeypatch):
    import streamlit as st

    monkeypatch.setattr(st, "secrets", {"signal_cloud": CONFIG, "signal_auth": AUTH_CONFIG})
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py")
    app.session_state["_signal_live_requested"] = True
    app.session_state["_signal_live_owner"] = "prior-owner"
    app.session_state["live_run"] = "private-sentinel"
    app.run()
    assert not app.exception
    assert "live_run" not in app.session_state
    assert not any(item.label == "Live Market Intelligence Mode" for item in app.button)


def test_anonymous_hosted_market_preview_uses_no_private_storage(monkeypatch):
    import streamlit as st
    from components import live_market

    closed_config = {
        **CONFIG, "enabled": False, "meta_approved": False, "security_verified": False,
        "developer_test_mode": True, "developer_test_users": ["stakeholder"],
        "meta_developer_user_access_token": "facebook-user-access-token",
    }
    monkeypatch.setattr(st, "secrets", {"signal_cloud": closed_config, "signal_auth": AUTH_CONFIG})
    monkeypatch.setattr(live_market, "_store", lambda: pytest.fail("anonymous preview accessed private storage"))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py").run()
    assert not app.exception
    assert app.selectbox(key="workspace_mode").value == "Market Intelligence"
    assert tuple(app.radio(key="market_nav").options) == (
        "Market Pulse", "Competitors", "Campaigns", "Content Explorer", "Product Intelligence",
        "Opportunities", "Content Studio", "Ask SIGNAL", "Market History", "Reports",
    )
    assert any(item.label == "Your brand’s Instagram profile URL" for item in app.text_input)
    assert any(item.proto.disabled for item in app.button if item.label == "Analyze my market")
    assert any(item.proto.disabled for item in app.button if item.label == "Verify Instagram account")
    assert any("Market preview · live access remains closed pending approval and security review" in item.value
               for item in app.caption)
    app.radio(key="market_nav").set_value("Market History").run()
    assert any("required to access saved history" in item.value for item in app.info)
    assert not app.exception


def test_hosted_authorized_ui_defaults_to_market_and_can_return_to_demo(monkeypatch):
    import streamlit as st
    from components import live_market
    from live_data.workspace import Preferences

    session = authenticate_password(CONFIG, AUTH_CONFIG, "stakeholder", PASSWORD, MemoryAttemptStore())

    class Store:
        def load(self):
            return Preferences()

    monkeypatch.setattr(st, "secrets", {"signal_cloud": CONFIG, "signal_auth": AUTH_CONFIG})
    monkeypatch.setattr(live_market, "_store", Store)
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py")
    app.session_state["_signal_auth_session"] = asdict_session(session)
    app.run()
    assert tuple(app.radio(key="market_nav").options) == (
        "Market Pulse", "Competitors", "Campaigns", "Content Explorer", "Product Intelligence",
        "Opportunities", "Content Studio", "Ask SIGNAL", "Market History", "Reports",
    )
    assert any(item.label == "Your brand’s Instagram profile URL" for item in app.text_input)
    assert any(item.label == "Competitor profile URLs, one per line" for item in app.text_area)
    assert not any(item.label == "Live Market Intelligence Mode" for item in app.button)
    app.session_state["live_run"] = "private-sentinel"
    next(item for item in app.button if item.label == "Public Demo Mode").click().run()
    assert "live_run" not in app.session_state
    assert any(item.key == "market_nav" for item in app.radio)
    assert "_signal_auth_session" in app.session_state
    next(item for item in app.button if item.label == "Sign out").click().run()
    assert "_signal_auth_session" not in app.session_state
    assert any(item.label == "Sign in" for item in app.button)


def test_authenticated_neon_acceptance_ui_works_while_meta_is_gated(monkeypatch):
    import streamlit as st
    from components import live_market
    from live_data.workspace import Preferences

    config = {
        **CONFIG, "meta_approved": False, "security_verified": False,
        "meta_system_user_token": "", "meta_ig_user_id": "",
    }
    session = authenticate_password(config, AUTH_CONFIG, "stakeholder", PASSWORD, MemoryAttemptStore())
    saved = {}

    class Store:
        def load(self):
            return Preferences()

        def save(self, preferences):
            saved["preferences"] = preferences

        def read_runs(self):
            return []

        def feedback(self, topic, rating):
            saved["feedback"] = (topic, rating)

    monkeypatch.setattr(st, "secrets", {"signal_cloud": config, "signal_auth": AUTH_CONFIG})
    monkeypatch.setattr(live_market, "_store", Store)
    monkeypatch.setattr(
        "live_data.config.MetaBusinessDiscovery",
        lambda *_args, **_kwargs: pytest.fail("Meta provider must not be constructed in acceptance mode"),
    )
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py")
    app.session_state["_signal_auth_session"] = asdict_session(session)
    app.run()
    assert not app.exception
    assert any(item.label == "Save workspace preferences" and not item.proto.disabled for item in app.button)
    assert any(item.label == "Analyze my market" and item.proto.disabled for item in app.button)
    assert any(item.label == "Verify Instagram account" and item.proto.disabled for item in app.button)

    app.text_input(key="setup_primary").set_value("https://www.instagram.com/examplebrand/")
    next(item for item in app.button if item.label == "Save workspace preferences").click().run()
    assert not app.exception
    assert saved["preferences"].primary == "https://www.instagram.com/examplebrand/"

    next(item for item in app.button if item.label == "Settings and help").click().run()
    assert not app.exception
    assert any("Presence and format only" in item.value for item in app.caption)
    next(item for item in app.button if item.label == "Save feedback").click().run()
    assert not app.exception
    assert saved["feedback"][1] == "Helpful"
    assert not any(item.label == "Check Business Discovery access" for item in app.button)

    next(item for item in app.button if item.label == "Sign out").click().run()
    assert "_signal_auth_session" not in app.session_state
    assert any(item.label == "Sign in" for item in app.button)


def test_developer_live_ui_is_enabled_only_for_allowlisted_signal_account(monkeypatch):
    import streamlit as st
    from components import live_market

    config = {
        **CONFIG,
        "meta_approved": False,
        "security_verified": False,
        "developer_test_mode": True,
        "developer_test_users": ["developer"],
        "meta_developer_user_access_token": "facebook-user-access-token",
    }
    auth_config = {
        **AUTH_CONFIG,
        "password_hashes": {
            "developer": password_hash("developer-test-password"),
            "stakeholder": password_hash("stakeholder-test-password"),
        },
    }

    class Store:
        def load(self):
            return Preferences()

    monkeypatch.setattr(st, "secrets", {"signal_cloud": config, "signal_auth": auth_config})
    monkeypatch.setattr(live_market, "_store", Store)

    for username, password, expected in (
        ("developer", "developer-test-password", False),
        ("stakeholder", "stakeholder-test-password", True),
    ):
        session = authenticate_password(
            config, auth_config, username, password, MemoryAttemptStore()
        )
        app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py")
        app.session_state["_signal_auth_session"] = asdict_session(session)
        app.run()
        assert not app.exception
        assert any(
            item.label == "Analyze my market" and item.proto.disabled is expected
            for item in app.button
        )
        assert any(
            item.label == "Verify Instagram account" and item.proto.disabled is expected
            for item in app.button
        )


def test_password_login_ui_does_not_retain_submitted_password(monkeypatch):
    import streamlit as st
    from components import live_market

    class AttemptStore(MemoryAttemptStore):
        def __init__(self, _database_url):
            super().__init__()

    monkeypatch.setattr(st, "secrets", {"signal_cloud": CONFIG, "signal_auth": AUTH_CONFIG})
    monkeypatch.setattr("live_data.auth.LoginAttemptStore", AttemptStore)
    monkeypatch.setattr(live_market, "market_page", lambda *_, **__: st.title("Authorized workspace"))
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py").run()
    assert not app.exception
    app.text_input(key="_signal_login_username").set_value("stakeholder")
    app.text_input(key="_signal_login_password").set_value(PASSWORD)
    next(item for item in app.button if item.label == "Sign in").click().run()
    assert not app.exception
    assert "_signal_login_password" not in app.session_state
    assert any(item.value == "Authorized workspace" for item in app.title)
    assert not any(item.label == "Live Market Intelligence Mode" for item in app.button)


@pytest.mark.skipif(not os.getenv("SIGNAL_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL integration is opt-in")
def test_database_transactions_and_failure_closed(monkeypatch):
    from live_data.market import collect_market
    from live_data import Selection
    from test_market import LocalProvider, URL

    config = dict(CONFIG, database_url=os.environ["SIGNAL_TEST_POSTGRES_DSN"],
                  meta_system_user_token=f"integration-{uuid4().hex}")
    alice_owner = f"alice-{uuid4().hex}"
    bob_owner = f"bob-{uuid4().hex}"
    alice = CloudStore(config, HostedAccess(alice_owner, time() + 180))
    bob = CloudStore(config, HostedAccess(bob_owner, time() + 180))
    limiter = LoginAttemptStore(config["database_url"])
    principal = f"auth-test-{uuid4().hex}"
    assert all(limiter.allow_attempt(principal, 3, 900) for _ in range(3))
    assert not LoginAttemptStore(config["database_url"]).allow_attempt(principal, 3, 900)
    limiter.clear_attempts(principal)
    assert limiter.allow_attempt(principal, 3, 900)
    limiter.clear_attempts(principal)
    concurrent_principal = f"auth-concurrent-{uuid4().hex}"
    with ThreadPoolExecutor(max_workers=8) as pool:
        allowed = list(pool.map(lambda _: limiter.allow_attempt(concurrent_principal, 3, 900), range(12)))
    assert sum(allowed) == 3
    limiter.clear_attempts(concurrent_principal)
    preferences = Preferences(primary=URL + "infinixindia/")
    alice.save(preferences)
    assert bob.load() == Preferences()
    assert CloudStore(config, HostedAccess(alice_owner, time() + 180)).load() == preferences
    run = collect_market(LocalProvider(), [URL + "infinixindia"], Selection())
    alice.save_run(run)
    assert len(alice.read_runs()) == 1 and not bob.read_runs()
    assert len(CloudStore(config, HostedAccess(alice_owner, time() + 180)).read_runs()) == 1
    bob.delete_runs()
    assert len(alice.read_runs()) == 1
    with alice._transaction() as db:
        hourly, daily = db.execute("""SELECT count(*) FILTER (
                WHERE ts > clock_timestamp() - interval '1 hour'), count(*)
            FROM signal_cloud.events WHERE kind = 'meta_request'
            AND ts > clock_timestamp() - interval '1 day'""").fetchone()
    monkeypatch.setattr("live_data.cloud_store._HOURLY_CAP", hourly + 3)
    monkeypatch.setattr("live_data.cloud_store._DAILY_CAP", daily + 3)
    def reserve(store):
        try:
            store.reserve_request()
        except ProviderError as error:
            assert "allowance is exhausted" in str(error)
            return False
        return True
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(reserve, [alice, bob] * 5)) == 3
    rotated = CloudStore(dict(config, meta_system_user_token="new-placeholder"), HostedAccess("alice", time() + 180))
    with pytest.raises(ProviderError, match="allowance"):
        rotated.reserve_request()
    alice.record_health("throttled", 60)
    with pytest.raises(ProviderError, match="cooldown"):
        bob.reserve_request()
    bob.record_health("invalid")
    alice.record_health("healthy")
    with pytest.raises(ProviderError, match="rejected"):
        alice.reserve_request()
    assert bob.health()[0] == "invalid"
    assert rotated.health() is None
    alice.delete_runs()
    assert not alice.read_runs()
    with pytest.raises(ProviderError, match="expired"):
        CloudStore(config, HostedAccess(alice_owner, time() - 1)).reserve_request()
    with alice._transaction() as db:
        db.execute("DELETE FROM signal_cloud.preferences WHERE owner IN (%s, %s)", (alice_owner, bob_owner))
        db.execute("DELETE FROM signal_cloud.events WHERE owner IN (%s, %s)", (alice_owner, bob_owner))
        db.execute("DELETE FROM signal_cloud.credential_health WHERE fingerprint = %s",
                   (alice._fingerprint,))


@pytest.mark.skipif(not os.getenv("SIGNAL_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL integration is opt-in")
def test_neon_persistence_auth_revocation_and_throttling_without_meta_requests():
    import hashlib
    import hmac

    dsn = os.environ["SIGNAL_TEST_POSTGRES_DSN"]
    username = f"acceptance-{uuid4().hex}"
    password = "integration-acceptance-password"
    config = {
        **CONFIG, "database_url": dsn, "meta_approved": False, "security_verified": False,
        "meta_system_user_token": "", "meta_ig_user_id": "",
    }
    auth_config = {
        **AUTH_CONFIG,
        "auth_revision": f"revision-{uuid4().hex}",
        "rate_limit_key": uuid4().hex + uuid4().hex,
        "password_hashes": {username: password_hash(password)},
        "max_login_attempts": 2,
    }
    limiter = LoginAttemptStore(dsn)
    throttle_key = hmac.new(
        auth_config["rate_limit_key"].encode(), username.encode(), hashlib.sha256
    ).hexdigest()
    session = None
    owner = None
    try:
        assert auth_ready(config, auth_config)
        assert authenticate_password(config, auth_config, username, "incorrect-password", limiter) is None
        assert authenticate_password(config, auth_config, username, "incorrect-password", limiter) is None
        assert authenticate_password(config, auth_config, username, password, limiter) is None
        limiter.clear_attempts(throttle_key)
        session = authenticate_password(config, auth_config, username, password, limiter)
        assert session is not None
        encoded = asdict_session(session)
        access = authorized_session(config, auth_config, encoded)
        assert access is not None
        owner = access.owner

        with hosted_render(config, access):
            assert hosted_database_enabled()
            assert not hosted_meta_enabled()
            with pytest.raises(PermissionError, match="release checks"):
                configured_provider()

        store = CloudStore(config, access)
        preferences = Preferences(primary="https://www.instagram.com/examplebrand/")
        store.save(preferences)
        assert CloudStore(config, HostedAccess(owner, time() + 180)).load() == preferences
        other = CloudStore(config, HostedAccess(f"other-{uuid4().hex}", time() + 180))
        assert other.load() == Preferences()
        store.feedback("Usefulness of findings", "Helpful")
        with store._transaction() as db:
            assert db.execute(
                "SELECT count(*) FROM signal_cloud.events WHERE owner = %s AND kind = 'feedback'",
                (owner,),
            ).fetchone()[0] == 1

        revoked = {**auth_config, "auth_revision": f"revoked-{uuid4().hex}"}
        assert authorized_session(config, revoked, encoded) is None
    finally:
        limiter.clear_attempts(throttle_key)
        if owner:
            store = CloudStore(config, HostedAccess(owner, time() + 180))
            with store._transaction() as db:
                db.execute("DELETE FROM signal_cloud.preferences WHERE owner = %s", (owner,))
                db.execute("DELETE FROM signal_cloud.runs WHERE owner = %s", (owner,))
                db.execute("DELETE FROM signal_cloud.events WHERE owner = %s", (owner,))


def test_credential_failure_recording_redacts_provider_message():
    from io import BytesIO

    from live_data.meta import MetaBusinessDiscovery

    states = []
    provider = MetaBusinessDiscovery("dummy-secret", "123", health_hook=lambda *args: states.append(args))
    with pytest.raises(ProviderError, match="Contact the workspace owner") as error:
        provider._decode(BytesIO(b'{"error":{"code":190,"message":"dummy-secret"}}'), status=401)
    assert "dummy-secret" not in str(error.value)
    assert states == [("invalid", 0)]


@pytest.mark.skipif(not os.getenv("SIGNAL_TEST_POSTGRES_DSN"), reason="Isolated PostgreSQL integration is opt-in")
def test_authorized_dashboard_with_tls_database_and_stubbed_meta(monkeypatch):
    import io
    import json
    from datetime import datetime, timezone

    import streamlit as st

    class FixtureGraph:
        def open(self, request, timeout):
            assert request.host == "graph.facebook.com"
            assert request.get_header("Authorization") == "Bearer dashboard-fixture"
            payload = {"business_discovery": {
                "username": "infinixindia", "followers_count": 100, "media_count": 1,
                "media": {"data": [{"id": "1", "caption": "Gaming",
                                    "timestamp": datetime.now(timezone.utc).isoformat()}]},
            }}
            return io.BytesIO(json.dumps(payload).encode())

    config = {
        **CONFIG, "meta_system_user_token": "dashboard-fixture",
        "database_url": os.environ["SIGNAL_TEST_POSTGRES_DSN"],
    }
    username = f"dashboard-{uuid4().hex}"
    auth_config = {
        **AUTH_CONFIG,
        "password_hashes": {username: password_hash("dashboard-test-password")},
    }
    session = authenticate_password(
        config, auth_config, username, "dashboard-test-password", MemoryAttemptStore()
    )
    monkeypatch.setattr(st, "secrets", {"signal_cloud": config, "signal_auth": auth_config})
    monkeypatch.setattr("live_data.meta.build_opener", lambda *_: FixtureGraph())
    app = AppTest.from_file(Path(__file__).resolve().parents[1] / "streamlit_app.py").run(timeout=30)
    app.session_state["_signal_auth_session"] = asdict_session(session)
    app.run(timeout=30)
    assert any(item.label == "Public Demo Mode" for item in app.button)
    app.text_input(key="setup_primary").set_value("https://www.instagram.com/infinixindia/")
    next(item for item in app.button if item.label == "Analyze my market").click().run(timeout=30)
    assert not app.exception
    assert len(app.session_state["live_run"].snapshots[0].posts) == 1
    assert CloudStore(config, authorized_session(config, auth_config, asdict_session(session))).health()[0] == "healthy"
    app.radio(key="market_nav").set_value("Reports").run(timeout=30)
    assert any(item.label == "Detailed intelligence PDF" for item in app.button)
    next(item for item in app.button if item.label == "Public Demo Mode").click().run(timeout=30)
    assert not app.exception
    assert "live_run" not in app.session_state
    assert not any(item.label == "Detailed intelligence PDF" for item in app.button)
    access = authorized_session(config, auth_config, asdict_session(session))
    with CloudStore(config, access)._transaction() as db:
        db.execute("DELETE FROM signal_cloud.preferences WHERE owner = %s", (access.owner,))
        db.execute("DELETE FROM signal_cloud.runs WHERE owner = %s", (access.owner,))
        db.execute("DELETE FROM signal_cloud.events WHERE owner = %s", (access.owner,))
        db.execute("DELETE FROM signal_cloud.credential_health WHERE fingerprint = %s",
                   (CloudStore(config, access)._fingerprint,))
