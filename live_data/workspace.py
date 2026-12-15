"""Single-owner workspace state and durable pilot usage accounting."""

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from time import time

from live_data import ProviderError, username_from_url

PERIODS = ("Last 7 days", "Last 30 days", "Last 90 days", "Custom range", "Last 14 days", "Latest posts")
PRESETS = ("samsungindia", "realmeindia", "xiaomiindia", "oneplus_india", "iqooind")
_DAILY_CAP = 192
_HOURLY_CAP = 64
_RETENTION = 30 * 86400


def profile_url(username):
    return f"https://www.instagram.com/{username}/"


def pilot_enabled():
    return os.getenv("SIGNAL_PRIVATE_PILOT") == "1"


def pilot_identity(claims, issuer, subject, now=None):
    """Match the single invited principal against verified OIDC claims."""
    now = time() if now is None else now
    if not issuer or not subject or claims.get("iss") != issuer or claims.get("sub") != subject:
        return None
    issued, expiry = claims.get("iat"), claims.get("exp")
    if not all(type(value) in (float, int) for value in (issued, expiry)):
        return None
    if not (now - 8 * 3600 < issued <= now + 60 and now < expiry):
        return None
    return "pilot-" + hashlib.sha256(f"{issuer}\0{subject}".encode()).hexdigest()


def workspace_owner():
    if not pilot_enabled():
        return "local"
    import streamlit as st

    if os.getenv("SIGNAL_PILOT_META_APPROVED") != "1" or not st.user.is_logged_in:
        raise PermissionError("Pilot sign-in required.")
    owner = pilot_identity(st.user, os.getenv("SIGNAL_PILOT_ISSUER"), os.getenv("SIGNAL_PILOT_SUBJECT"))
    if not owner:
        raise PermissionError("Pilot workspace access is unavailable.")
    return owner


@dataclass(frozen=True)
class Preferences:
    primary: str = ""
    competitors: tuple[str, ...] = ()
    period: str = "Last 30 days"
    limit: int = 100
    retain: bool = False
    custom: tuple[str, ...] = ()

    @classmethod
    def verified(cls, primary, competitors, period, limit, retain, custom=()):
        brand = username_from_url(primary)
        peers = tuple(username_from_url(url) for url in competitors if url.strip())
        if len(peers) > 5 or len(set((brand, *peers))) != len(peers) + 1:
            raise ValueError("Use up to five distinct competitors outside your own brand.")
        if period not in PERIODS or limit not in {10, 25, 50, 100}:
            raise ValueError("Choose a supported period and post limit.")
        return cls(profile_url(brand), tuple(map(profile_url, peers)), period, limit, bool(retain), tuple(custom))


def storage_root():
    return Path(os.getenv("SIGNAL_LOCAL_STATE_DIR") or Path(__file__).resolve().parents[1] / "private_data")


class WorkspaceStore:
    def __init__(self, root, owner):
        if owner != "local" and (not owner.startswith("pilot-") or
                                 len(owner) != 70 or any(char not in "0123456789abcdef" for char in owner[6:])):
            raise ValueError("Invalid workspace owner.")
        self.root = Path(root)
        self.owner = owner

    @contextmanager
    def _transaction(self):
        directory = self.root / self.owner
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = directory / "workspace.sqlite3"
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        db = sqlite3.connect(path, timeout=5)
        try:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY, payload TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS events (ts REAL, kind TEXT, value TEXT)")
            db.execute("CREATE INDEX IF NOT EXISTS events_window ON events(kind, ts)")
            db.commit()
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events WHERE ts < ?", (time() - _RETENTION,))
            yield db
            db.commit()
        finally:
            db.close()

    def load(self):
        with self._transaction() as db:
            row = db.execute("SELECT payload FROM preferences WHERE id = 1").fetchone()
        if not row:
            return Preferences()
        values = json.loads(row[0])
        values["competitors"] = tuple(values.get("competitors", ()))
        values["custom"] = tuple(values.get("custom", ()))
        return Preferences(**values)

    def save(self, prefs):
        with self._transaction() as db:
            db.execute("INSERT OR REPLACE INTO preferences VALUES (1, ?)", (json.dumps(asdict(prefs)),))

    def reserve_request(self):
        now = time()
        try:
            with self._transaction() as db:
                hourly, daily = (db.execute(
                    "SELECT count(*) FROM events WHERE kind = 'meta_request' AND ts > ?", (now - window,)
                ).fetchone()[0] for window in (3600, 86400))
                if hourly >= _HOURLY_CAP or daily >= _DAILY_CAP:
                    raise ProviderError("This workspace has reached its Instagram request allowance. Try again later.")
                db.execute("INSERT INTO events VALUES (?, 'meta_request', '')", (now,))
        except (OSError, sqlite3.Error):
            raise ProviderError("The pilot usage ledger is unavailable. No request was sent.") from None

    def feedback(self, category, rating):
        if category not in FEEDBACK_TOPICS or rating not in {"Helpful", "Needs work"}:
            raise ValueError("Choose a listed feedback option.")
        with self._transaction() as db:
            db.execute("INSERT INTO events VALUES (?, 'feedback', ?)", (time(), f"{category}/{rating}"))

    def event(self, kind):
        if kind not in {"collection_finished", "report_exported"}:
            raise ValueError("Unknown workspace event.")
        with self._transaction() as db:
            db.execute("INSERT INTO events VALUES (?, ?, '')", (time(), kind))


FEEDBACK_TOPICS = (
    "Usefulness of findings", "Accuracy of interpretations", "Missing competitor information",
    "Recommendations", "Ease of navigation", "Report usefulness",
)


def workspace_store():
    from live_data.hosted import is_hosted

    if is_hosted():
        from live_data.cloud_store import hosted_store

        return hosted_store()
    return WorkspaceStore(storage_root(), workspace_owner())
